#!/usr/bin/env python3
"""Host tests for retained controls, dirty regions and clipped presentation."""
import hashlib
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(HERE))

import native_host  # noqa: E402
from firefly import Dispatcher, themes as theme  # noqa: E402
from firefly.core import Binding, DirtyRegion, Invalidation, Property, RGB565Surface  # noqa: E402
from firefly.controls import Canvas, TextBlock  # noqa: E402
from views.home import build_home  # noqa: E402
from firefly.native import NativeRenderer  # noqa: E402
from firefly.rendering import RetainedHost  # noqa: E402

GOLDEN_TIME = "19:42"
GOLDEN_REST = "082cc2768fe56f3832238d0688851d00a224f45fc656ed25787e3c5dcd85ccc9"
GOLDEN_FOCUSED = "9026f2b9f79dba873f6d34311ccb7d4a200148783f09b10c0558dbc7a206281a"



def digest_bytes(pixels):
    return hashlib.sha256(pixels).hexdigest()


def crop_bytes(pixels, stride, x, y, width, height):
    result = bytearray()
    for row in range(y, y + height):
        start = (row * stride + x) * 2
        result.extend(pixels[start:start + width * 2])
    return bytes(result)


def bounds_union(rects):
    x0 = min(rect[0] for rect in rects)
    y0 = min(rect[1] for rect in rects)
    x1 = max(rect[0] + rect[2] for rect in rects)
    y1 = max(rect[1] + rect[3] for rect in rects)
    return (x0, y0, x1 - x0, y1 - y0)


def changed_bounds(before, after, width, height):
    x0 = width
    y0 = height
    x1 = -1
    y1 = -1
    for y in range(height):
        for x in range(width):
            i = (y * width + x) * 2
            if before[i:i + 2] != after[i:i + 2]:
                if x < x0: x0 = x
                if y < y0: y0 = y
                if x + 1 > x1: x1 = x + 1
                if y + 1 > y1: y1 = y + 1
    if x1 < 0:
        return None
    return (x0, y0, x1 - x0, y1 - y0)


class RecordingDisplay:
    def __init__(self):
        self.calls = []
        self.on_region = None

    def show(self, surface):
        self.calls.append(("show", 0, 0, surface.width, surface.height, bytes(surface.pixels)))

    def show_region(self, surface, x, y):
        self.calls.append(("region", x, y, surface.width, surface.height, bytes(surface.pixels)))
        if self.on_region is not None:
            self.on_region(surface, x, y)


class DirtyRegionTests(unittest.TestCase):
    def test_clips_ignores_empty_and_merges_touching_rectangles(self):
        dirty = DirtyRegion(100, 100)
        dirty.add((-10, -10, 20, 20))
        self.assertEqual(dirty.rects, ((0, 0, 10, 10),))
        dirty.add((10, 0, 5, 5))
        self.assertEqual(dirty.rects, ((0, 0, 15, 10),))
        dirty.add((15, 0, 3, 4))
        self.assertEqual(dirty.rects, ((0, 0, 18, 10),))
        dirty.add((80, 80, 10, 10))
        dirty.add((50, 50, 5, 5))
        dirty.add((5, 5, 0, 3))
        dirty.add((5, 5, 3, 0))
        dirty.add((-20, 20, 10, 10))
        dirty.add((200, 200, 10, 10))
        self.assertEqual(len(dirty.rects), 3)
        self.assertEqual(set(dirty.rects), {(0, 0, 18, 10), (80, 80, 10, 10), (50, 50, 5, 5)})
        self.assertTrue(dirty.pending)
        self.assertFalse(dirty.full)
        dirty.clear()
        self.assertFalse(dirty.pending)
        self.assertEqual(dirty.rects, ())

    def test_coverage_cap_falls_back_to_one_frame_and_diagonal_touch_merges(self):
        dirty = DirtyRegion(100, 100, max_dirty_fraction=0.1)
        dirty.add((0, 0, 5, 5))
        dirty.add((5, 5, 5, 5))
        self.assertEqual(dirty.rects, ((0, 0, 10, 10),))
        dirty.add((20, 0, 2, 2))
        self.assertEqual(len(dirty.rects), 2)
        dirty.add((40, 0, 40, 25))
        self.assertTrue(dirty.full)
        self.assertEqual(dirty.rects, ((0, 0, 100, 100),))
        dirty.add((0, 0, 1, 1))
        self.assertEqual(dirty.rects, ((0, 0, 100, 100),))
        dirty.clear()
        self.assertFalse(dirty.full)
        self.assertFalse(dirty.pending)


class RetainedHostTests(unittest.TestCase):
    def setUp(self):
        self.backend = native_host.HostNativeModule()
        self.display = RecordingDisplay()

    def make_host(self, root, width=320, height=240):
        self.dispatcher = Dispatcher(clock=lambda: 0)
        renderer = NativeRenderer(self.backend)
        host = RetainedHost(root, renderer, self.display, width=width, height=height,
                            dispatcher=self.dispatcher)
        return host, renderer

    def full_frame(self, root, width=320, height=240):
        if root.bounds is None:
            root.measure(width, height)
            root.arrange(0, 0, width, height)
        surface = RGB565Surface(width, height)
        NativeRenderer(self.backend).render(root, surface, None)
        return bytes(surface.pixels)

    def assert_only_region_changed(self, before, after, width, rect):
        x, y, w, h = rect
        row_bytes = width * 2
        for row in range(len(before) // row_bytes):
            start = row * row_bytes
            if y <= row < y + h:
                left = start + x * 2
                right = left + w * 2
                self.assertEqual(before[start:left], after[start:left])
                self.assertEqual(before[right:start + row_bytes], after[right:start + row_bytes])
            else:
                self.assertEqual(before[start:start + row_bytes], after[start:start + row_bytes])

    def test_first_home_frame_is_golden_and_one_full_presentation(self):
        view = build_home(GOLDEN_TIME)
        host, renderer = self.make_host(view)
        self.assertEqual(host.layout_count, 1)
        self.assertEqual(host.render_count, 0)
        self.assertEqual(self.backend.render_calls, 0)
        self.assertEqual(self.display.calls, [])
        self.assertEqual(host.dirty.rects, ((0, 0, 320, 240),))
        self.assertTrue(host.dirty.full)
        self.assertEqual(view.bounds, (0, 0, 320, 240))
        self.assertEqual(view.status.bounds, (0, 0, 320, 24))
        self.assertEqual(view.children, [view.layout])
        self.assertEqual(view.layout.children, [view.status, view.body])
        self.assertEqual(len(view.body.children), 5)
        self.assertEqual(view.status.clock.bounds[1:4], (0, 41, 23))
        self.assertTrue(hasattr(view.background, "subscribe"))
        self.assertFalse(hasattr(host, "presented_history"))
        self.assertEqual(host.flush(10), 1)
        self.assertEqual(host.layout_count, 1)
        self.assertEqual(host.render_count, 1)
        self.assertEqual(self.backend.render_calls, 1)
        self.assertEqual(len(self.display.calls), 1)
        call = self.display.calls[0]
        self.assertEqual(call[:5], ("show", 0, 0, 320, 240))
        self.assertEqual(digest_bytes(call[5]), GOLDEN_REST)
        self.assertEqual(bytes(host.surface.pixels), call[5])
        self.assertTrue(host.last_full)
        self.assertEqual(host.last_regions, ((0, 0, 320, 240),))
        self.assertEqual((host.present_count, host.presented_regions), (1, 0))
        self.assertEqual(host.flush(11), 0)
        self.assertEqual(len(self.display.calls), 1)
        self.assertEqual(host.render_count, 1)

    def test_clock_change_marks_and_uploads_only_48_by_24(self):
        view = build_home(GOLDEN_TIME)
        host, renderer = self.make_host(view)
        host.flush(1)
        before = bytes(host.surface.pixels)
        self.display.calls.clear()
        self.assertTrue(view.set_clock("19:43", False))
        # The setter queues work and invalidates only the text measure; it
        # neither lays out, renders, nor uploads synchronously.
        self.assertEqual(host.dirty.rects, ((272, 0, 48, 24),))
        self.assertFalse(host.dirty.full)
        self.assertTrue(host.measure_pending)
        self.assertEqual((host.layout_count, host.render_count), (1, 1))
        self.assertEqual((self.backend.render_calls, self.display.calls), (1, []))
        self.assertEqual(host.flush(2), 1)
        self.assertEqual((host.layout_count, host.render_count), (2, 2))
        self.assertEqual(self.backend.render_calls, 2)
        self.assertEqual(len(self.display.calls), 1)
        call = self.display.calls[0]
        self.assertEqual(call[:5], ("region", 272, 0, 48, 24))
        expected = self.full_frame(build_home("19:43", colon_visible=False))
        after = bytes(host.surface.pixels)
        self.assertEqual(after, expected)
        self.assertEqual(call[5], crop_bytes(expected, 320, 272, 0, 48, 24))
        self.assert_only_region_changed(before, after, 320, (272, 0, 48, 24))
        self.assertEqual((host.present_count, host.presented_regions), (2, 1))
        self.assertFalse(host.last_full)
        self.assertEqual(host.last_regions, ((272, 0, 48, 24),))
        self.assertEqual(host.dirty.rects, ())
        self.assertFalse(host.measure_pending)
        # Fallback clock text also stays in the same dirty slot.
        self.assertTrue(view.set_clock("--:--", False))
        self.assertEqual(host.dirty.rects, ((272, 0, 48, 24),))
        self.assertEqual(host.flush(3), 1)
        self.assertEqual(self.display.calls[-1][:5], ("region", 272, 0, 48, 24))

    def test_focus_ring_change_is_render_only_and_uses_expanded_dirty_region(self):
        view = build_home(GOLDEN_TIME)
        button = view.buttons[0]
        host, renderer = self.make_host(view)
        host.flush(1)
        self.display.calls.clear()
        before = bytes(host.surface.pixels)
        outset = button._focus_outset
        x, y, w, h = button.bounds
        expanded = (x - outset, y - outset, w + outset * 2, h + outset * 2)
        self.assertTrue(button.state.set("focused"))
        self.assertFalse(host.measure_pending)
        self.assertEqual((host.layout_count, host.render_count), (1, 1))
        self.assertEqual(self.backend.render_calls, 1)
        self.assertEqual(self.display.calls, [])
        self.assertEqual(host.dirty.rects, (expanded,))
        self.assertEqual(host.flush(2), 1)
        self.assertEqual(host.layout_count, 1)
        self.assertEqual(host.render_count, 2)
        self.assertEqual(self.backend.render_calls, 2)
        self.assertEqual(len(self.display.calls), 1)
        call = self.display.calls[0]
        self.assertEqual(call[:5], ("region",) + expanded)
        after = bytes(host.surface.pixels)
        self.assertEqual(digest_bytes(after), GOLDEN_FOCUSED)
        fresh_focus = build_home(GOLDEN_TIME)
        fresh_focus.buttons[0].state.set("focused")
        expected = self.full_frame(fresh_focus)
        self.assertEqual(after, expected)
        self.assertEqual(call[5], crop_bytes(expected, 320, *expanded))
        changed = changed_bounds(before, after, 320, 240)
        self.assertIsNotNone(changed)
        self.assertLess(changed[0], x)
        self.assertEqual(bounds_union([changed]), expanded)
        self.assert_only_region_changed(before, after, 320, expanded)
        # Restoring the old state must erase the ring outside the button body.
        self.display.calls.clear()
        self.assertTrue(button.state.set("rest"))
        self.assertEqual(host.dirty.rects, (expanded,))
        self.assertEqual(host.flush(3), 1)
        self.assertEqual(host.layout_count, 1)
        self.assertEqual(self.display.calls[0][:5], ("region",) + expanded)
        self.assertEqual(digest_bytes(host.surface.pixels), GOLDEN_REST)
        self.assertEqual(bytes(host.surface.pixels), before)

    def test_measure_change_double_buffers_old_union_new_bounds(self):
        root = Canvas(width=300, height=60, background=theme.color("background"))
        text = TextBlock("主页", font="regular16", color=theme.color("on-background"))
        root.place(text, 10, 10)
        host, renderer = self.make_host(root, 300, 60)
        host.flush(1)
        old_bounds = text.bounds
        self.assertIsNotNone(old_bounds)
        initial = bytes(host.surface.pixels)
        self.display.calls.clear()
        self.assertTrue(text.text.set("欢迎使用 ESP32-S3 Calc!"))
        self.assertTrue(host.measure_pending)
        self.assertEqual(host.dirty.rects, (old_bounds,))
        self.assertEqual(host.layout_count, 1)
        self.assertEqual((host.render_count, self.backend.render_calls), (1, 1))
        self.assertEqual(self.display.calls, [])
        self.assertEqual(host.flush(2), 1)
        new_bounds = text.bounds
        self.assertGreater(new_bounds[2], old_bounds[2])
        union = bounds_union([old_bounds, new_bounds])
        self.assertEqual(host.last_regions, (union,))
        self.assertFalse(host.last_full)
        self.assertEqual(host.layout_count, 2)
        self.assertEqual(host.render_count, 2)
        self.assertEqual(self.backend.render_calls, 2)
        self.assertEqual(len(self.display.calls), 1)
        call = self.display.calls[0]
        self.assertEqual(call[:5], ("region",) + union)
        grown = bytes(host.surface.pixels)
        expected_grown = self.full_frame(root, 300, 60)
        self.assertEqual(grown, expected_grown)
        self.assertEqual(call[5], crop_bytes(expected_grown, 300, *union))
        self.assert_only_region_changed(initial, grown, 300, union)
        # Shrinking uses the larger old bounds so pixels of the old glyphs
        # outside the new bounds are cleared too.
        self.display.calls.clear()
        self.assertTrue(text.text.set("主页"))
        self.assertEqual(host.dirty.rects, (new_bounds,))
        self.assertEqual(host.flush(3), 1)
        self.assertEqual(text.bounds, old_bounds)
        self.assertEqual(host.last_regions, (union,))
        self.assertEqual(host.layout_count, 3)
        self.assertEqual(self.display.calls[0][:5], ("region",) + union)
        self.assertEqual(bytes(host.surface.pixels), initial)
        self.assertEqual(self.display.calls[0][5], crop_bytes(initial, 300, *union))

    def test_binding_changes_property_lazily_and_detach_stops_invalidation(self):
        root = Canvas(width=200, height=60, background=theme.color("background"))
        text = TextBlock("主菜单", font="regular16", color=theme.color("on-background"))
        root.place(text, 4, 4)
        host, renderer = self.make_host(root, 200, 60)
        host.flush(1)
        self.display.calls.clear()
        source = Property(text.text.value)
        binding = Binding(source, text.text)
        self.assertFalse(host.dirty.pending)
        self.assertEqual(self.display.calls, [])
        old_bounds = text.bounds
        old = bytes(host.surface.pixels)
        self.assertTrue(source.set("设置"))
        self.assertEqual(text.text.value, "设置")
        self.assertEqual(host.dirty.rects, (old_bounds,))
        self.assertTrue(host.measure_pending)
        self.assertEqual((host.layout_count, host.render_count), (1, 1))
        self.assertEqual(self.backend.render_calls, 1)
        self.assertEqual(self.display.calls, [])
        self.assertEqual(host.flush(2), 1)
        self.assertEqual(host.layout_count, 2)
        self.assertEqual(self.display.calls[0][:5], ("region",) + old_bounds)
        expected = self.full_frame(root, 200, 60)
        self.assertEqual(bytes(host.surface.pixels), expected)
        self.assertEqual(self.display.calls[0][5], crop_bytes(expected, 200, *old_bounds))
        self.assertNotEqual(bytes(host.surface.pixels), old)
        self.display.calls.clear()
        binding.detach()
        self.assertEqual(source.set("主页"), True)
        self.assertEqual(text.text.value, "设置")
        self.assertFalse(host.dirty.pending)
        self.assertFalse(host.measure_pending)
        self.assertEqual(self.display.calls, [])
        self.assertEqual(self.backend.render_calls, 3)
        self.assertEqual(host.flush(3), 0)
        renderer.invalidate(root)

    def test_disjoint_regions_upload_separately_then_large_area_falls_back_full(self):
        root = Canvas(width=320, height=240, background=theme.color("background"))
        a = TextBlock("主页", font="regular16", color=theme.color("on-background"))
        b = TextBlock("设置", font="regular16", color=theme.color("on-background"))
        root.place(a, 5, 5)
        root.place(b, 250, 180)
        host, renderer = self.make_host(root)
        host.flush(1)
        self.display.calls.clear()
        self.assertTrue(a.color.set(theme.color("primary")))
        self.assertTrue(b.color.set(theme.color("outline-variant")))
        self.assertFalse(host.measure_pending)
        self.assertEqual(host.dirty.rects, (a.bounds, b.bounds))
        self.assertEqual((host.layout_count, host.render_count), (1, 1))
        self.assertEqual(self.display.calls, [])
        self.assertEqual(host.flush(2), 1)
        self.assertEqual(host.layout_count, 1)
        self.assertEqual(host.render_count, 3)
        self.assertEqual(self.backend.render_calls, 3)
        self.assertEqual(len(self.display.calls), 2)
        self.assertEqual(self.display.calls[0][:5], ("region",) + a.bounds)
        self.assertEqual(self.display.calls[1][:5], ("region",) + b.bounds)
        expected = self.full_frame(root)
        self.assertEqual(bytes(host.surface.pixels), expected)
        self.assertEqual(self.display.calls[0][5], crop_bytes(expected, 320, *a.bounds))
        self.assertEqual(self.display.calls[1][5], crop_bytes(expected, 320, *b.bounds))
        self.assertEqual(host.presented_regions, 2)
        self.assertFalse(host.last_full)
        # A change covering the whole root exceeds the cap: exactly one root
        # paint and one full display.show, never a per-area show_region storm.
        self.display.calls.clear()
        self.assertTrue(root.background.set(theme.color("primary")))
        self.assertTrue(host.dirty.full)
        self.assertEqual(host.dirty.rects, ((0, 0, 320, 240),))
        self.assertEqual(host.render_count, 3)
        self.assertEqual(self.display.calls, [])
        backend_before = self.backend.render_calls
        self.assertEqual(host.flush(3), 1)
        self.assertEqual(host.render_count, 4)
        self.assertEqual(self.backend.render_calls, backend_before + 1)
        self.assertEqual(host.layout_count, 1)
        self.assertEqual(len(self.display.calls), 1)
        self.assertEqual(self.display.calls[0][:5], ("show", 0, 0, 320, 240))
        self.assertTrue(host.last_full)
        self.assertEqual(host.last_regions, ((0, 0, 320, 240),))
        self.assertEqual(bytes(host.surface.pixels), self.full_frame(root))

    def test_invalidation_during_region_upload_is_preserved_for_next_flush(self):
        root = Canvas(width=200, height=80, background=theme.color("background"))
        a = TextBlock("主页", font="regular16", color=theme.color("on-background"))
        b = TextBlock("设置", font="regular16", color=theme.color("on-background"))
        root.place(a, 5, 5)
        root.place(b, 120, 40)
        host, renderer = self.make_host(root, 200, 80)
        host.flush(1)
        self.display.calls.clear()
        self.assertTrue(a.color.set(theme.color("primary")))
        fired = []
        def mutate_during_present(surface, x, y):
            if not fired:
                fired.append((x, y))
                b.color.value = theme.color("outline-variant")
        self.display.on_region = mutate_during_present
        self.assertEqual(host.flush(2), 1)
        self.assertEqual(len(fired), 1)
        self.assertEqual(self.display.calls[0][:5], ("region",) + a.bounds)
        self.assertEqual(host.dirty.rects, (b.bounds,))
        self.assertFalse(host.measure_pending)
        self.assertEqual(host.render_count, 2)
        self.assertEqual(host.flush(3), 1)
        self.assertEqual(len(self.display.calls), 2)
        self.assertEqual(self.display.calls[1][:5], ("region",) + b.bounds)
        expected = self.full_frame(root, 200, 80)
        self.assertEqual(bytes(host.surface.pixels), expected)
        self.assertEqual(host.render_count, 3)
        self.assertEqual(host.dirty.rects, ())
        self.display.on_region = None

    def test_runtime_added_child_is_measured_without_old_bounds(self):
        root = Canvas(width=300, height=60, background=theme.color("background"))
        host, renderer = self.make_host(root, 300, 60)
        host.flush(1)
        text = TextBlock("主页", font="regular16", color=theme.color("on-background"))
        self.assertIsNone(text.bounds)
        root.place(text, 5, 5)
        self.assertTrue(host.measure_pending)
        self.assertIsNone(text.bounds)
        self.assertEqual(host.layout_count, 1)
        self.assertEqual(host.flush(2), 1)
        self.assertEqual(host.layout_count, 2)
        self.assertEqual(text.bounds[:2], (5, 5))
        self.assertEqual(bytes(host.surface.pixels), self.full_frame(root, 300, 60))
        self.assertEqual(self.display.calls[-1][:5], ("show", 0, 0, 300, 60))

    def test_display_failure_keeps_dirty_region_queued_for_retry(self):
        root = Canvas(width=200, height=80, background=theme.color("background"))
        text = TextBlock("主页", font="regular16", color=theme.color("on-background"))
        root.place(text, 5, 5)
        host, renderer = self.make_host(root, 200, 80)
        host.flush(1)
        self.display.calls.clear()
        self.assertTrue(text.color.set(theme.color("primary")))
        dirty_before = host.dirty.rects
        def fail_upload(surface, x, y):
            raise RuntimeError("display busy")
        self.display.on_region = fail_upload
        with self.assertRaisesRegex(RuntimeError, "display busy"):
            host.flush(2)
        self.assertEqual(host.dirty.rects, dirty_before)
        self.assertEqual(host.present_count, 1)
        self.assertEqual(host.render_count, 2)
        self.display.calls.clear()
        self.display.on_region = None
        self.assertEqual(host.flush(3), 1)
        self.assertEqual(host.render_count, 3)
        self.assertEqual(host.present_count, 2)
        self.assertEqual(len(self.display.calls), 1)
        self.assertEqual(self.display.calls[0][:5], ("region",) + dirty_before[0])
        expected = self.full_frame(root, 200, 80)
        self.assertEqual(bytes(host.surface.pixels), expected)
        self.assertEqual(self.display.calls[0][5], crop_bytes(expected, 200, *dirty_before[0]))
        self.assertFalse(host.dirty.pending)

    def test_dispose_removes_subscriptions_and_frame_handler_once(self):
        root = Canvas(width=120, height=40, background=theme.color("background"))
        text = TextBlock("主页", font="regular14", color=theme.color("on-background"))
        root.place(text, 3, 3)
        host, renderer = self.make_host(root, 120, 40)
        host.flush(1)
        self.display.calls.clear()
        renders = self.backend.render_calls
        host.dispose()
        host.dispose()
        self.assertEqual(root.children, [])
        self.assertIsNone(text._host)
        self.assertIsNone(text.parent)
        self.assertEqual(text._property_subscriptions, [])
        self.assertTrue(text.text.set("设置"))
        self.assertTrue(text.color.set(theme.color("primary")))
        self.assertFalse(host.dirty.pending)
        self.assertFalse(host.measure_pending)
        self.assertEqual(self.display.calls, [])
        self.assertEqual(self.backend.render_calls, renders)
        self.assertEqual(host.flush(2), 0)
        host.invalidate()
        self.assertFalse(host.dirty.pending)
        self.assertEqual(self.display.calls, [])
        self.assertEqual(host.render_count, 1)


if __name__ == "__main__":
    unittest.main()
