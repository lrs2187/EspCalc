#!/usr/bin/env python3
"""Pure-host tests for Firefly observable binding modes and retained integration."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(HERE))

import native_host  # noqa: E402
from firefly import Dispatcher, themes as theme  # noqa: E402
from firefly.controls import Canvas, TextBlock  # noqa: E402
from firefly.core import Binding, BindingMode, Invalidation, Property, RGB565Surface  # noqa: E402
from firefly.native import NativeRenderer  # noqa: E402
from firefly.rendering import RetainedHost  # noqa: E402


def listener_count(prop):
    return sum(1 for entry in prop._listeners if entry[0].active)


def crop_bytes(pixels, stride, x, y, width, height):
    result = bytearray()
    for row in range(y, y + height):
        start = (row * stride + x) * 2
        result.extend(pixels[start:start + width * 2])
    return bytes(result)


class RecordingDisplay:
    def __init__(self):
        self.calls = []

    def show(self, surface):
        self.calls.append(("show", 0, 0, surface.width, surface.height, bytes(surface.pixels)))

    def show_region(self, surface, x, y):
        self.calls.append(("region", x, y, surface.width, surface.height, bytes(surface.pixels)))


class BindingModeTests(unittest.TestCase):
    def test_constants_include_amber_aliases_and_constructor_validates(self):
        self.assertEqual(BindingMode.OneWay, BindingMode.ONE_WAY)
        self.assertEqual(BindingMode.OneWayToSource, BindingMode.ONE_WAY_TO_SOURCE)
        self.assertEqual(BindingMode.TwoWay, BindingMode.TWO_WAY)
        source = Property(1)
        target = Property(2)
        for args, error in [
            ((object(), target), TypeError),
            ((source, object()), TypeError),
            ((source, source), ValueError),
            ((source, target, None, "push"), ValueError),
            ((source, target, 3), TypeError),
            ((source, target, None, BindingMode.ONE_WAY, 4), TypeError),
            ((source, target, lambda value: value * 10, BindingMode.TWO_WAY), ValueError),
        ]:
            with self.subTest(args=args):
                with self.assertRaises(error):
                    Binding(*args)
        self.assertEqual(listener_count(source), 0)
        self.assertEqual(listener_count(target), 0)
        self.assertEqual((source.get(), target.get()), (1, 2))

    def test_binding_is_slot_only_and_exposes_mode(self):
        binding = Binding(Property(1), Property(0), mode=BindingMode.OneWay)
        self.addCleanup(binding.detach)
        self.assertFalse(hasattr(binding, "__dict__"))
        self.assertEqual(binding.mode, BindingMode.ONE_WAY)
        self.assertTrue(binding.active)


class DirectionalBindingTests(unittest.TestCase):
    def test_one_way_only_source_pushes_through_convert_and_detaches(self):
        source = Property(3)
        target = Property(0)
        reverse_calls = []
        binding = Binding(source, target, convert=lambda value: value * 10,
                          mode=BindingMode.ONE_WAY,
                          reverse_convert=lambda value: reverse_calls.append(value) or value)
        self.assertEqual(target.get(), 30)
        self.assertEqual(listener_count(source), 1)
        self.assertEqual(listener_count(target), 0)
        self.assertTrue(target.set(7))
        self.assertEqual((source.get(), target.get()), (3, 7))
        self.assertEqual(reverse_calls, [])
        self.assertTrue(source.set(4))
        self.assertEqual((source.get(), target.get()), (4, 40))
        self.assertTrue(binding.detach())
        self.assertFalse(binding.detach())
        self.assertFalse(binding.active)
        self.assertEqual((listener_count(source), listener_count(target)), (0, 0))
        self.assertTrue(source.set(5))
        self.assertEqual(target.get(), 40)
        self.assertEqual(reverse_calls, [])

    def test_one_way_to_source_seeds_and_tracks_only_the_target(self):
        source = Property(0)
        target = Property(4)
        calls = []

        def reverse(value):
            calls.append(value)
            return value * 10

        binding = Binding(source, target, mode=BindingMode.ONE_WAY_TO_SOURCE,
                          reverse_convert=reverse)
        self.addCleanup(binding.detach)
        self.assertEqual((source.get(), target.get()), (40, 4))
        self.assertEqual(calls, [4])
        self.assertEqual((listener_count(source), listener_count(target)), (0, 1))
        self.assertTrue(source.set(99))
        self.assertEqual((source.get(), target.get()), (99, 4))
        self.assertEqual(calls, [4])
        self.assertTrue(target.set(5))
        self.assertEqual((source.get(), target.get()), (50, 5))
        self.assertEqual(calls, [4, 5])
        self.assertTrue(source.set(77))
        self.assertEqual((source.get(), target.get()), (77, 5))
        self.assertEqual(calls, [4, 5])
        binding.detach()
        target.set(6)
        self.assertEqual(source.get(), 77)
        self.assertEqual(calls, [4, 5])

    def test_property_bind_defaults_to_two_way_and_converges_without_echo(self):
        source = Property(1)
        target = Property(0)
        source_changes = []
        target_changes = []
        source.subscribe(lambda prop, old, new: source_changes.append((old, new)))
        target.subscribe(lambda prop, old, new: target_changes.append((old, new)))
        binding = target.bind(source)
        self.addCleanup(binding.detach)
        self.assertEqual(binding.mode, BindingMode.TWO_WAY)
        self.assertEqual(binding.source, source)
        self.assertEqual(binding.target, target)
        # Source seeds target once during construction.
        self.assertEqual((source.get(), target.get()), (1, 1))
        self.assertEqual(source_changes, [])
        self.assertEqual(target_changes, [(0, 1)])

        self.assertTrue(source.set(2))
        self.assertEqual((source.get(), target.get()), (2, 2))
        self.assertEqual(source_changes, [(1, 2)])
        self.assertEqual(target_changes, [(0, 1), (1, 2)])
        self.assertTrue(target.set(3))
        self.assertEqual((source.get(), target.get()), (3, 3))
        self.assertEqual(source_changes, [(1, 2), (2, 3)])
        self.assertEqual(target_changes, [(0, 1), (1, 2), (2, 3)])
        # Equality skips notifications in both directions.
        self.assertFalse(source.set(3))
        self.assertFalse(target.set(3))
        self.assertEqual(source_changes, [(1, 2), (2, 3)])
        self.assertEqual(target_changes, [(0, 1), (1, 2), (2, 3)])
        # One observer on each Property, plus one subscription from the binding.
        self.assertEqual((listener_count(source), listener_count(target)), (2, 2))
        binding.detach()
        self.assertEqual((listener_count(source), listener_count(target)), (1, 1))
        self.assertTrue(source.set(4))
        self.assertEqual(target.get(), 3)
        self.assertTrue(target.set(5))
        self.assertEqual(source.get(), 4)

    def test_two_way_converters_round_trip_without_reverse_echo(self):
        def to_display(cents):
            return "%d.%02d" % (cents // 100, cents % 100)

        def to_cents(text):
            whole, fraction = text.split(".")
            return int(whole) * 100 + int(fraction)

        source = Property(1250)
        target = Property("0.00")
        source_changes = []
        target_changes = []
        source.subscribe(lambda prop, old, new: source_changes.append((old, new)))
        target.subscribe(lambda prop, old, new: target_changes.append((old, new)))
        binding = target.bind(source, mode=BindingMode.TwoWay,
                              convert=to_display, reverse_convert=to_cents)
        self.addCleanup(binding.detach)
        self.assertEqual((source.get(), target.get()), (1250, "12.50"))
        self.assertEqual(source_changes, [])
        self.assertEqual(target_changes, [("0.00", "12.50")])

        source.set(999)
        self.assertEqual(target.get(), "9.99")
        self.assertEqual(source_changes, [(1250, 999)])
        self.assertEqual(target_changes[-1], ("12.50", "9.99"))
        self.assertEqual(len(target_changes), 2)
        target.set("7.05")
        self.assertEqual(source.get(), 705)
        self.assertEqual(target.get(), "7.05")
        self.assertEqual(source_changes, [(1250, 999), (999, 705)])
        self.assertEqual(target_changes[-1], ("9.99", "7.05"))
        self.assertEqual(len(target_changes), 3)


class ReentrantBindingTests(unittest.TestCase):
    def test_target_observer_rewrite_is_not_lost_in_either_subscription_order(self):
        for before in (True, False):
            with self.subTest(observer_before_binding=before):
                source = Property(0)
                target = Property(0)
                rewritten = [False]

                def rewrite(prop, old, new):
                    if new == 2 and not rewritten[0]:
                        rewritten[0] = True
                        prop.set(20)

                if before:
                    target.subscribe(rewrite)
                    binding = target.bind(source)
                else:
                    binding = target.bind(source)
                    target.subscribe(rewrite)
                self.addCleanup(binding.detach)
                source.set(2)
                self.assertTrue(rewritten[0])
                self.assertEqual((source.get(), target.get()), (20, 20))

    def test_source_observer_redirect_during_reverse_write_converges(self):
        for before in (True, False):
            with self.subTest(observer_before_binding=before):
                source = Property(0)
                target = Property(0)
                redirected = [False]

                def redirect(prop, old, new):
                    if new == 5 and not redirected[0]:
                        redirected[0] = True
                        prop.set(7)

                if before:
                    source.subscribe(redirect)
                    binding = target.bind(source)
                else:
                    binding = target.bind(source)
                    source.subscribe(redirect)
                self.addCleanup(binding.detach)
                target.set(5)
                self.assertTrue(redirected[0])
                self.assertEqual((source.get(), target.get()), (7, 7))

    def test_source_observer_rewrite_during_forward_write_converges(self):
        for before in (True, False):
            with self.subTest(observer_before_binding=before):
                source = Property(1)
                target = Property(0)
                rewritten = [False]

                def rewrite(prop, old, new):
                    if new == 10 and not rewritten[0]:
                        rewritten[0] = True
                        source.set(3)

                if before:
                    target.subscribe(rewrite)
                    binding = Binding(source, target)
                else:
                    binding = Binding(source, target)
                    target.subscribe(rewrite)
                self.addCleanup(binding.detach)
                source.set(10)
                self.assertTrue(rewritten[0])
                self.assertEqual((source.get(), target.get()), (3, 3))

    def test_detach_from_listener_during_propagation_stops_both_directions(self):
        for before in (True, False):
            with self.subTest(observer_before_binding=before):
                source = Property(0)
                target = Property(0)
                holder = {}

                def stop(prop, old, new):
                    if new == 2:
                        holder["binding"].detach()

                if before:
                    target.subscribe(stop)
                    binding = target.bind(source)
                else:
                    binding = target.bind(source)
                    target.subscribe(stop)
                holder["binding"] = binding
                self.addCleanup(binding.detach)
                source.set(2)
                self.assertFalse(binding.active)
                self.assertEqual((source.get(), target.get()), (2, 2))
                self.assertEqual(listener_count(source), 0)
                self.assertEqual(listener_count(target), 1)
                source.set(3)
                target.set(4)
                self.assertEqual((source.get(), target.get()), (3, 4))

    def test_detach_from_convert_stops_before_the_destination_is_written(self):
        source = Property(1)
        target = Property(0)
        holder = {}

        def convert(value):
            if value == 2:
                holder["binding"].detach()
            return value * 10

        binding = Binding(source, target, convert=convert)
        holder["binding"] = binding
        self.addCleanup(binding.detach)
        self.assertEqual(target.get(), 10)
        source.set(2)
        self.assertFalse(binding.active)
        self.assertEqual((source.get(), target.get()), (2, 10))
        self.assertEqual((listener_count(source), listener_count(target)), (0, 0))
        source.set(3)
        self.assertEqual(target.get(), 10)


class BindingFailureTests(unittest.TestCase):
    def test_initial_conversion_failure_leaves_no_subscriptions_or_partial_write(self):
        source = Property(1)
        target = Property(0)

        def fail(value):
            raise RuntimeError("bad conversion")

        with self.assertRaisesRegex(RuntimeError, "bad conversion"):
            Binding(source, target, convert=fail)
        self.assertEqual((source.get(), target.get()), (1, 0))
        self.assertEqual((listener_count(source), listener_count(target)), (0, 0))

    def test_runtime_conversion_failure_keeps_source_value_and_binding_can_retry(self):
        source = Property(1)
        target = Property(0)
        broken = [False]

        def checked(value):
            if broken[0]:
                raise ValueError("temporarily bad input")
            return value * 10

        binding = Binding(source, target, convert=checked)
        self.addCleanup(binding.detach)
        self.assertEqual(target.get(), 10)
        broken[0] = True
        with self.assertRaisesRegex(ValueError, "temporarily bad input"):
            source.set(2)
        self.assertEqual((source.get(), target.get()), (2, 10))
        self.assertTrue(binding.active)
        broken[0] = False
        source.set(3)
        self.assertEqual((source.get(), target.get()), (3, 30))


class RetainedBindingTests(unittest.TestCase):
    def setUp(self):
        self.backend = native_host.HostNativeModule()
        self.display = RecordingDisplay()
        self.dispatcher = Dispatcher(clock=lambda: 0)

    def make_tree(self, label):
        root = Canvas(width=200, height=60, background=theme.color("background"))
        text = TextBlock(label, font="regular16", color=theme.color("on-background"))
        root.place(text, 4, 4)
        return root, text

    def expected_frame(self, root):
        surface = RGB565Surface(200, 60)
        NativeRenderer(self.backend).render(root, surface)
        return bytes(surface.pixels)

    def test_two_way_control_binding_only_dirties_until_flush_and_detaches(self):
        root, text = self.make_tree("主页")
        renderer = NativeRenderer(self.backend)
        host = RetainedHost(root, renderer, self.display, width=200, height=60,
                            dispatcher=self.dispatcher)
        self.addCleanup(host.dispose)
        self.assertEqual(host.flush(1), 1)
        self.assertEqual(self.display.calls[0][0], "show")
        self.display.calls.clear()
        baseline = bytes(host.surface.pixels)
        old_bounds = text.bounds
        render_calls = self.backend.render_calls
        layout_count = host.layout_count

        model = Property("主页")
        binding = text.text.bind(model)
        self.addCleanup(binding.detach)
        self.assertEqual(binding.mode, BindingMode.TWO_WAY)
        self.assertFalse(host.dirty.pending)
        self.assertEqual(host.flush(2), 0)
        self.assertEqual(self.display.calls, [])

        # Model -> control only writes the Property synchronously.
        self.assertTrue(model.set("设置"))
        self.assertEqual(text.text.value, "设置")
        self.assertEqual(host.dirty.rects, (old_bounds,))
        self.assertTrue(host.measure_pending)
        self.assertEqual(host.layout_count, layout_count)
        self.assertEqual(self.backend.render_calls, render_calls)
        self.assertEqual(self.display.calls, [])
        self.assertEqual(bytes(host.surface.pixels), baseline)

        expected = self.expected_frame(root)
        self.assertNotEqual(expected, baseline)
        self.assertEqual(host.flush(3), 1)
        self.assertEqual(len(self.display.calls), 1)
        call = self.display.calls[0]
        self.assertEqual(call[:5], ("region", 4, 4) + old_bounds[2:])
        self.assertEqual(call[5], crop_bytes(expected, 200, *old_bounds))
        self.assertEqual(bytes(host.surface.pixels), expected)
        self.assertEqual(host.layout_count, layout_count + 1)

        # Control -> model uses the same binding, and still waits for flush.
        self.display.calls.clear()
        render_calls = self.backend.render_calls
        self.assertTrue(text.text.set("主菜单"))
        self.assertEqual(model.get(), "主菜单")
        self.assertTrue(host.dirty.pending)
        self.assertEqual(self.backend.render_calls, render_calls)
        self.assertEqual(self.display.calls, [])
        self.assertEqual(host.flush(4), 1)
        expected = self.expected_frame(root)
        self.assertEqual(bytes(host.surface.pixels), expected)
        self.assertTrue(self.display.calls)
        for call in self.display.calls:
            self.assertEqual(call[0], "region")
            x, y, width, height, payload = call[1:]
            self.assertEqual(payload, crop_bytes(expected, 200, x, y, width, height))

        # An explicit detach breaks both live directions.
        self.assertTrue(binding.detach())
        self.display.calls.clear()
        render_calls = self.backend.render_calls
        snapshot = bytes(host.surface.pixels)
        model.set("设置")
        self.assertEqual(text.text.value, "主菜单")
        self.assertFalse(host.dirty.pending)
        self.assertEqual(host.flush(5), 0)
        self.assertEqual(self.display.calls, [])
        self.assertEqual(self.backend.render_calls, render_calls)
        self.assertEqual(bytes(host.surface.pixels), snapshot)
        self.assertTrue(text.text.set("主页"))
        self.assertEqual(model.get(), "设置")


if __name__ == "__main__":
    unittest.main(verbosity=2)
