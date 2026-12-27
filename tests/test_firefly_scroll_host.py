#!/usr/bin/env python3
"""Host tests for ScrollViewer and native per-node clipping (step 4)."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(HERE))

import native_host  # noqa: E402
from firefly import Dispatcher, KeyKind  # noqa: E402
from firefly.controls import Border, Button, Canvas, FocusWrapper, ScrollViewer, StackPanel  # noqa: E402
from firefly.core import FocusManager, KeyEvent, KeyEventKind, RGB565Surface  # noqa: E402
from firefly.native import NativeRenderer, compile_controls, compile_node_clips  # noqa: E402
from firefly.rendering import RetainedHost  # noqa: E402
from firefly import themes as theme  # noqa: E402

WIDTH = 160
HEIGHT = 120
VIEW_X = 10
VIEW_Y = 20
VIEW_W = 140
VIEW_H = 80
VIEW = (VIEW_X, VIEW_Y, VIEW_W, VIEW_H)
HEADER_RECT = (8, 2, 120, 16)
FOOTER_RECT = (8, 104, 120, 16)


def pattern(byte_count, seed):
    return bytearray(((i * 73 + seed * 29 + (i >> 3) * 11) & 0xff) for i in range(byte_count))


def crop_bytes(pixels, stride, x, y, width, height):
    result = bytearray()
    for row in range(y, y + height):
        start = (row * stride + x) * 2
        result.extend(pixels[start:start + width * 2])
    return bytes(result)


def inside(x, y, rect):
    return (rect[0] <= x < rect[0] + rect[2] and
            rect[1] <= y < rect[1] + rect[3])


def clip_intersection(clip, width, height):
    x0 = max(0, clip[0])
    y0 = max(0, clip[1])
    x1 = min(width, clip[0] + clip[2])
    y1 = min(height, clip[1] + clip[3])
    if x0 >= x1 or y0 >= y1:
        return None
    return (x0, y0, x1, y1)


def make_scroll_fixture():
    manager = FocusManager()
    root = FocusWrapper(manager, width=WIDTH, height=HEIGHT)
    surface = Canvas(width=WIDTH, height=HEIGHT)
    header = Border(width=HEADER_RECT[2], height=HEADER_RECT[3],
                    background=theme.LIGHT_THEME.color('primary'))
    footer = Border(width=FOOTER_RECT[2], height=FOOTER_RECT[3],
                    background=theme.LIGHT_THEME.color('primary'))
    scroll = ScrollViewer(width=VIEW_W, height=VIEW_H,
                          background=theme.LIGHT_THEME.color('surface-variant'))
    buttons = []
    content = StackPanel(spacing=4, padding=(8, 4, 8, 0))
    for index in range(5):
        button = Button("Button %d" % (index + 1), width=120, height=28,
                        style="default", icon="none")
        buttons.append(button)
        content.add(button)
    scroll.add(content)
    surface.place(header, HEADER_RECT[0], HEADER_RECT[1])
    surface.place(scroll, VIEW_X, VIEW_Y)
    surface.place(footer, FOOTER_RECT[0], FOOTER_RECT[1])
    root.add(surface)
    manager.push_scope(root)
    return root, manager, scroll, buttons, header, footer


def layout_for_native(root):
    root.measure(WIDTH, HEIGHT)
    root.arrange(0, 0, WIDTH, HEIGHT)


class RecordingDisplay:
    def __init__(self):
        self.calls = []

    def show(self, surface):
        self.calls.append(("show", 0, 0, surface.width, surface.height,
                           bytes(surface.pixels)))

    def show_region(self, surface, x, y):
        self.calls.append(("region", x, y, surface.width, surface.height,
                           bytes(surface.pixels)))


class NativeNodeClipHostTests(unittest.TestCase):
    def setUp(self):
        self.backend = native_host.HostNativeModule()

    def test_node_clips_match_expected_frame_keep_guards_and_restore_siblings(self):
        root, manager, scroll, buttons, header, footer = make_scroll_fixture()
        layout_for_native(root)
        scene = compile_controls(root)
        clips = compile_node_clips(root, WIDTH, HEIGHT)
        self.assertEqual(len(clips), len(scene[0]))
        self.assertEqual(tuple(clips[3]), VIEW)
        for index in range(4, 10):
            self.assertEqual(tuple(clips[index]), VIEW)
        self.assertEqual(tuple(clips[10]), (0, 0, WIDTH, HEIGHT))

        sw = WIDTH + 9
        sh = HEIGHT + 7
        reference = bytearray(sw * sh * 2)
        self.backend.render_clip(scene, WIDTH, HEIGHT, reference, sw, sh,
                                 (0, 0, WIDTH, HEIGHT))
        initial = pattern(sw * sh * 2, 3)
        pixels = bytearray(initial)
        self.backend.render_nodes_clip(scene, WIDTH, HEIGHT, pixels, sw, sh,
                                       (0, 0, WIDTH, HEIGHT), clips)
        self.assertNotEqual(bytes(pixels), bytes(initial))
        expected = bytearray(initial)
        bg = theme.color("background")
        accent = theme.color("primary")
        bg_bytes = bytes((bg >> 8, bg & 0xff))
        accent_bytes = bytes((accent >> 8, accent & 0xff))
        for y in range(HEIGHT):
            for x in range(WIDTH):
                pos = (y * sw + x) * 2
                if inside(x, y, VIEW):
                    expected[pos:pos + 2] = reference[pos:pos + 2]
                elif inside(x, y, HEADER_RECT) or inside(x, y, FOOTER_RECT):
                    expected[pos:pos + 2] = accent_bytes
                else:
                    expected[pos:pos + 2] = bg_bytes
        self.assertEqual(bytes(pixels), bytes(expected))
        # The unclipped reference really would leak content below the viewport,
        # so this comparison is exercising the per-node clip rather than a
        # fixture whose content already fits.
        self.assertTrue(any(reference[(y * sw + x) * 2:(y * sw + x) * 2 + 2] !=
                            expected[(y * sw + x) * 2:(y * sw + x) * 2 + 2]
                            for y in range(HEIGHT) for x in range(WIDTH)
                            if not inside(x, y, VIEW)))

    def test_nodes_none_falls_back_and_global_clip_only_writes_its_intersection(self):
        root, unused_manager, scroll, buttons, header, footer = make_scroll_fixture()
        layout_for_native(root)
        scene = compile_controls(root)
        clips = compile_node_clips(root, WIDTH, HEIGHT)
        sw = WIDTH + 9
        sh = HEIGHT + 7

        without_nodes = pattern(sw * sh * 2, 7)
        baseline = bytearray(without_nodes)
        self.backend.render_nodes_clip(scene, WIDTH, HEIGHT, without_nodes, sw, sh,
                                       (0, 0, WIDTH, HEIGHT), None)
        self.backend.render_clip(scene, WIDTH, HEIGHT, baseline, sw, sh,
                                 (0, 0, WIDTH, HEIGHT))
        self.assertEqual(bytes(without_nodes), bytes(baseline))

        full = pattern(sw * sh * 2, 11)
        self.backend.render_nodes_clip(scene, WIDTH, HEIGHT, full, sw, sh,
                                       (0, 0, WIDTH, HEIGHT), clips)
        full_bytes = bytes(full)
        for clip in [(0, 0, WIDTH, HEIGHT), (4, 10, 60, 40),
                     (-7, 14, 50, 40), (140, 85, 40, 30),
                     (WIDTH + 2, 4, 10, 10), (-30, 4, 20, 20)]:
            with self.subTest(clip=clip):
                pixels = pattern(sw * sh * 2, 17)
                original = bytes(pixels)
                self.backend.render_nodes_clip(scene, WIDTH, HEIGHT, pixels,
                                               sw, sh, clip, clips)
                expected = bytearray(original)
                bounds = clip_intersection(clip, WIDTH, HEIGHT)
                if bounds is not None:
                    x0, y0, x1, y1 = bounds
                    for y in range(y0, y1):
                        start = (y * sw + x0) * 2
                        end = (y * sw + x1) * 2
                        expected[start:end] = full_bytes[start:end]
                    self.assertNotEqual(bytes(pixels), original)
                self.assertEqual(bytes(pixels), bytes(expected))


class ScrollViewerHostTests(unittest.TestCase):
    def setUp(self):
        self.backend = native_host.HostNativeModule()

    def make_host(self, display=None):
        root, manager, scroll, buttons, header, footer = make_scroll_fixture()
        display = display if display is not None else RecordingDisplay()
        dispatcher = Dispatcher(clock=lambda: 0)
        renderer = NativeRenderer(self.backend)
        # The fixture viewport is over half the frame.  Raise the fallback
        # threshold so scrolling exercises the clipped region path; the
        # retained-host tests already cover the default full-frame fallback.
        host = RetainedHost(root, renderer, display, width=WIDTH, height=HEIGHT,
                            dispatcher=dispatcher, max_dirty_fraction=1.0)
        return host, display, manager, scroll, buttons, header, footer

    def full_frame(self, root):
        surface = RGB565Surface(WIDTH, HEIGHT)
        NativeRenderer(self.backend).render(root, surface, None)
        return bytes(surface.pixels)

    def assert_full_render_matches(self, host, root):
        self.assertEqual(bytes(host.surface.pixels), self.full_frame(root))

    def assert_region_calls_match(self, calls, frame):
        self.assertTrue(calls)
        for call in calls:
            kind, x, y, width, height, pixels = call
            self.assertEqual(kind, "region")
            self.assertGreaterEqual(x, VIEW_X)
            self.assertGreaterEqual(y, VIEW_Y)
            self.assertLessEqual(x + width, VIEW_X + VIEW_W)
            self.assertLessEqual(y + height, VIEW_Y + VIEW_H)
            self.assertEqual(pixels, crop_bytes(frame, WIDTH, x, y, width, height))

    def test_scroll_to_clamps_and_defers_all_painting_until_flush(self):
        host, display, manager, scroll, buttons, header, footer = self.make_host()
        host.flush(1)
        before = bytes(host.surface.pixels)
        display.calls.clear()
        self.assertFalse(scroll.scroll_to(-50))
        self.assertEqual(scroll.scroll_y, 0)
        self.assertFalse(scroll.scroll_by(0))
        self.assertTrue(scroll.scroll_to(9999))
        self.assertEqual(scroll.scroll_y, scroll.max_scroll)
        self.assertEqual(scroll.scroll_y, 80)
        self.assertTrue(host.measure_pending)
        self.assertEqual(host.layout_count, 1)
        self.assertEqual(display.calls, [])
        self.assertEqual(bytes(host.surface.pixels), before)
        self.assertEqual(host.flush(2), 1)
        self.assertEqual(host.layout_count, 2)
        self.assert_full_render_matches(host, host._root)
        self.assert_region_calls_match(display.calls, bytes(host.surface.pixels))
        self.assertFalse(host.measure_pending)
        self.assertTrue(scroll.scroll_by(-9999))
        self.assertEqual(scroll.scroll_y, 0)
        display.calls.clear()
        host.flush(3)
        self.assert_full_render_matches(host, host._root)
        self.assert_region_calls_match(display.calls, bytes(host.surface.pixels))

    def test_focus_moves_keep_the_focused_ring_visible_with_clipped_damage(self):
        host, display, manager, scroll, buttons, header, footer = self.make_host()
        self.assertIs(manager.focused, buttons[0])
        host.flush(10)
        self.assertEqual(len(display.calls), 1)
        self.assertEqual(display.calls[0][0], "show")
        self.assert_full_render_matches(host, host._root)
        display.calls.clear()

        self.assertTrue(manager.handle_key(KeyEvent(KeyKind.DOWN), 101))
        self.assertIs(manager.focused, buttons[1])
        self.assertEqual(scroll.scroll_y, 0)
        self.assertFalse(host.measure_pending)
        self.assertEqual(display.calls, [])
        self.assertEqual(host.flush(101), 1)
        self.assertEqual(host.layout_count, 1)
        self.assert_region_calls_match(display.calls, bytes(host.surface.pixels))
        self.assert_full_render_matches(host, host._root)
        before_scroll = bytes(host.surface.pixels)
        self.assertTrue(host.last_regions)
        self.assertFalse(host.last_full)
        display.calls.clear()

        self.assertTrue(manager.handle_key(KeyEvent(KeyKind.DOWN), 102))
        self.assertIs(manager.focused, buttons[2])
        # The third focused row would put three pixels of its ring below the
        # viewport, so focus moves the minimum distance: 119 - 100 = 19.
        self.assertEqual(scroll.scroll_y, 19)
        self.assertTrue(host.measure_pending)
        self.assertEqual(host.layout_count, 1)
        self.assertEqual(display.calls, [])
        self.assertEqual(bytes(host.surface.pixels), before_scroll)
        self.assertEqual(host.flush(102), 1)
        self.assertEqual(host.layout_count, 2)
        frame = bytes(host.surface.pixels)
        self.assert_region_calls_match(display.calls, frame)
        self.assertFalse(host.last_full)
        self.assertNotEqual(frame, before_scroll)
        self.assert_full_render_matches(host, host._root)
        self.assertEqual(crop_bytes(frame, WIDTH, 0, 0, WIDTH, VIEW_Y),
                         crop_bytes(before_scroll, WIDTH, 0, 0, WIDTH, VIEW_Y))
        self.assertEqual(crop_bytes(frame, WIDTH, 0, VIEW_Y + VIEW_H,
                                    WIDTH, HEIGHT - VIEW_Y - VIEW_H),
                         crop_bytes(before_scroll, WIDTH, 0, VIEW_Y + VIEW_H,
                                    WIDTH, HEIGHT - VIEW_Y - VIEW_H))
        # Only the viewport may be uploaded, even though the scrolled child
        # rows' logical bounds extend both above and below it.
        for rect in host.last_regions:
            self.assertGreaterEqual(rect[0], VIEW_X)
            self.assertGreaterEqual(rect[1], VIEW_Y)
            self.assertLessEqual(rect[0] + rect[2], VIEW_X + VIEW_W)
            self.assertLessEqual(rect[1] + rect[3], VIEW_Y + VIEW_H)
        display.calls.clear()
        self.assertEqual(host.flush(103), 0)
        self.assertEqual(display.calls, [])

    def test_page_down_and_page_up_match_four_downs_with_flushes_between(self):
        page = self.make_host()
        stepwise = self.make_host()
        page_host, page_display, page_fm, page_scroll, page_buttons = page[:5]
        step_host, step_display, step_fm, step_scroll, step_buttons = stepwise[:5]
        page_host.flush(1)
        step_host.flush(1)
        page_display.calls.clear()
        step_display.calls.clear()
        self.assertEqual(bytes(page_host.surface.pixels),
                         bytes(step_host.surface.pixels))

        self.assertTrue(page_fm.handle_key(KeyEvent(KeyKind.PAGE_DOWN), 555))
        self.assertEqual(page_scroll.scroll_y, 80)
        self.assertIs(page_fm.focused, page_buttons[4])
        self.assertEqual(page_display.calls, [])  # all four presses are coalesced
        for unused in range(4):
            self.assertTrue(step_fm.handle_key(KeyEvent(KeyKind.DOWN), 555))
            step_host.flush(555)
            step_display.calls.clear()
        self.assertEqual(step_scroll.scroll_y, 80)
        self.assertEqual(step_fm.focused.label.value, page_fm.focused.label.value)
        self.assertEqual(step_host.layout_count, 4)
        self.assertEqual(page_host.layout_count, 1)
        self.assertEqual(page_host.flush(555), 1)
        self.assertEqual(page_host.layout_count, 2)
        self.assert_full_render_matches(page_host, page_host._root)
        self.assert_full_render_matches(step_host, step_host._root)
        self.assertEqual(bytes(page_host.surface.pixels),
                         bytes(step_host.surface.pixels))
        self.assert_region_calls_match(page_display.calls,
                                       bytes(page_host.surface.pixels))

        page_display.calls.clear()
        self.assertTrue(page_fm.handle_key(KeyEvent(KeyKind.PAGE_UP), 777))
        self.assertEqual(page_scroll.scroll_y, 1)
        self.assertIs(page_fm.focused, page_buttons[0])
        for unused in range(4):
            self.assertTrue(step_fm.handle_key(KeyEvent(KeyKind.UP), 777))
            step_host.flush(777)
            step_display.calls.clear()
        self.assertEqual(step_scroll.scroll_y, 1)
        self.assertEqual(step_fm.focused.label.value, page_fm.focused.label.value)
        page_host.flush(777)
        self.assert_full_render_matches(page_host, page_host._root)
        self.assert_full_render_matches(step_host, step_host._root)
        self.assertEqual(bytes(page_host.surface.pixels),
                         bytes(step_host.surface.pixels))
        self.assert_region_calls_match(page_display.calls,
                                       bytes(page_host.surface.pixels))


if __name__ == "__main__":
    unittest.main()
