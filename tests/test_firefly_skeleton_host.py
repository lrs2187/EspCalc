#!/usr/bin/env python3
"""Pure-host tests for the first Firefly service skeleton. No board is used."""
from pathlib import Path
import importlib.util
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from firefly import Application, Dispatcher, InputService, KeyKind  # noqa: E402
from firefly.core import (Binding, Host, IDisplay, IKeyboard, IRenderer,  # noqa: E402
                          Invalidation, KeyEvent, KeyEventKind, Property)
from firefly.platform.espcalc import EspCalcKeyboard  # noqa: E402
from firefly.platform.st7789 import DisplayST7789  # noqa: E402


def _load_legacy_key_roles():
    # Loading core.keyboard normally executes core/__init__, which pulls in the
    # board ST7789 driver and its machine import.  Read just the role table.
    path = ROOT / "src" / "core" / "keyboard.py"
    spec = importlib.util.spec_from_file_location("firefly_contract_keyboard", str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.KEY_ROLES


KEY_ROLES = _load_legacy_key_roles()


class FakeKeyboard(IKeyboard):
    def __init__(self, polls=None):
        self.polls = list(polls or [])
        self.now_args = []
        self.close_calls = 0

    def poll(self, now_ms=None):
        self.now_args.append(now_ms)
        if not self.polls:
            return []
        return self.polls.pop(0)

    def close(self):
        self.close_calls += 1


class RawKeyboard:
    def __init__(self, polls):
        self.polls = list(polls)
        self.now_args = []
        self.close_calls = 0

    def poll(self, now_ms=None):
        self.now_args.append(now_ms)
        return self.polls.pop(0) if self.polls else []

    def close(self):
        self.close_calls += 1


class RecordingPanel:
    def __init__(self):
        self.width = 320
        self.height = 240
        self.calls = []

    def show(self, surface):
        self.calls.append(("show", surface))

    def show_region(self, surface, x, y):
        self.calls.append(("show_region", surface, x, y))


class FakeDisplay(IDisplay):
    def __init__(self):
        self.calls = []

    def show(self, surface):
        self.calls.append(("show", surface))

    def show_region(self, surface, x, y):
        self.calls.append(("show_region", surface, x, y))


class FakeRenderer(IRenderer):
    def __init__(self):
        self.calls = []

    def render(self, root, surface, clip=None):
        self.calls.append((root, surface, clip))


class ManualClock:
    def __init__(self, value):
        self.value = value
        self.calls = 0

    def __call__(self):
        self.calls += 1
        value = self.value
        self.value += 1
        return value


class DemoApp(Application):
    def __init__(self, keyboard=None, clock=None):
        super().__init__(clock=clock)
        self.keyboard = FakeKeyboard() if keyboard is None else keyboard
        self.display = FakeDisplay()
        self.renderer = FakeRenderer()
        self.log = []

    def initialize_host(self, host):
        self.log.append(("host", Application.current() is self))
        host.register(IKeyboard, self.keyboard)
        host.register(InputService, InputService(self.keyboard))
        host.register(IDisplay, self.display)
        host.register(IRenderer, self.renderer)

    def initialize_app(self):
        self.log.append(("app", Application.current() is self))


class HostTests(unittest.TestCase):
    def test_register_get_and_has_by_class_key(self):
        host = Host()
        keyboard = FakeKeyboard()
        self.assertIs(host.register(IKeyboard, keyboard), keyboard)
        self.assertTrue(host.has_service(IKeyboard))
        self.assertIs(host.get_service(IKeyboard), keyboard)
        self.assertFalse(host.has_service(IDisplay))

    def test_duplicate_and_missing_services_are_errors(self):
        host = Host()
        host.register(IKeyboard, FakeKeyboard())
        with self.assertRaises(ValueError):
            host.register(IKeyboard, FakeKeyboard())
        with self.assertRaises(KeyError):
            host.get_service(IDisplay)


class KeyContractTests(unittest.TestCase):
    def test_key_kinds_cover_the_existing_roles_exactly_once(self):
        names = [name for name in dir(KeyKind) if name.isupper()]
        values = [getattr(KeyKind, name) for name in names]
        self.assertEqual(len(names), 23)
        self.assertEqual(len(values), len(set(values)))
        self.assertEqual(set(values), set(KEY_ROLES.values()))

    def test_key_event_has_no_timestamp_and_validates_its_edges(self):
        event = KeyEvent(KeyKind.OK)
        self.assertEqual(event.kind, KeyEventKind.DOWN)
        self.assertEqual(event, KeyEvent(KeyKind.OK, KeyEventKind.DOWN))
        self.assertNotEqual(event, KeyEvent(KeyKind.OK, KeyEventKind.UP))
        self.assertFalse(hasattr(event, "timestamp"))
        self.assertIn("KeyEvent", repr(event))
        with self.assertRaises(ValueError):
            KeyEvent(None)
        with self.assertRaises(ValueError):
            KeyEvent(KeyKind.OK, "repeat")


class PropertyTests(unittest.TestCase):
    def test_set_updates_first_notifies_once_and_skips_equal_values(self):
        prop = Property(1, invalidation=Invalidation.AFFECTS_RENDER)
        calls = []

        def listener(changed, old, new):
            calls.append((changed is prop, old, new, changed.get()))

        subscription = prop.subscribe(listener)
        self.assertEqual(prop.value, 1)
        self.assertTrue(prop.set(2))
        self.assertEqual(calls, [(True, 1, 2, 2)])
        self.assertFalse(prop.set(2))
        self.assertEqual(len(calls), 1)
        prop.value = 3
        self.assertEqual(calls[-1], (True, 2, 3, 3))
        self.assertEqual(prop.invalidation, Invalidation.AFFECTS_RENDER)
        self.assertIsNone(Property().get())
        self.assertEqual(Property().invalidation, Invalidation.NONE)
        self.assertEqual(Property(invalidation=None).invalidation, Invalidation.NONE)
        self.assertTrue(subscription.dispose())
        self.assertFalse(subscription.dispose())
        self.assertFalse(subscription.active)
        prop.set(4)
        self.assertEqual(len(calls), 2)

    def test_listeners_added_during_notification_wait_for_next_set(self):
        prop = Property(0)
        calls = []

        def late(changed, old, new):
            calls.append(("late", new))

        def first(changed, old, new):
            calls.append(("first", new))
            if new == 1:
                changed.subscribe(late)

        prop.subscribe(first)
        prop.set(1)
        self.assertEqual(calls, [("first", 1)])
        prop.set(2)
        self.assertEqual(calls, [("first", 1), ("first", 2), ("late", 2)])

    def test_listener_disposed_during_notification_is_skipped(self):
        prop = Property(0)
        calls = []
        holder = {}

        def first(changed, old, new):
            calls.append(("first", new))
            holder["second"].dispose()

        def second(changed, old, new):
            calls.append(("second", new))

        prop.subscribe(first)
        holder["second"] = prop.subscribe(second)
        prop.set(1)
        prop.set(2)
        self.assertEqual(calls, [("first", 1), ("first", 2)])
        self.assertFalse(holder["second"].active)


class BindingTests(unittest.TestCase):
    def test_one_way_initial_sync_conversion_and_explicit_detach(self):
        source = Property(2)
        target = Property(0)
        target_changes = []
        target.subscribe(lambda p, old, new: target_changes.append((old, new)))
        binding = Binding(source, target, convert=lambda value: value * 10)
        self.assertTrue(binding.active)
        self.assertEqual(target.get(), 20)
        self.assertEqual(target_changes, [(0, 20)])
        source.set(3)
        self.assertEqual(target.get(), 30)
        self.assertEqual(source.get(), 3)
        self.assertTrue(source.set(4))
        self.assertEqual(target.get(), 40)
        self.assertEqual(target_changes[-1], (30, 40))

        target.set(7)
        self.assertEqual(source.get(), 4)
        binding.detach()
        self.assertFalse(binding.active)
        binding.detach()
        self.assertTrue(source.set(5))
        self.assertEqual(target.get(), 7)

    def test_source_can_be_retargeted_only_by_rebinding(self):
        source = Property("a")
        target = Property(None)
        binding = Binding(source, target)
        self.assertEqual(target.get(), "a")
        target.set("b")
        self.assertEqual(source.get(), "a")
        binding.detach()


class DispatcherTests(unittest.TestCase):
    def test_fifo_now_and_work_posted_during_flush_waits_for_next_frame(self):
        dispatcher = Dispatcher()
        calls = []

        def first(now):
            calls.append(("first", now))
            dispatcher.post(second)

        def second(now):
            calls.append(("second", now))

        def later(now):
            calls.append(("later", now))

        dispatcher.post(first)
        dispatcher.post(later)
        self.assertEqual(dispatcher.flush(10), 2)
        self.assertEqual(calls, [("first", 10), ("later", 10)])
        self.assertEqual(dispatcher.now, 10)
        self.assertEqual(dispatcher.flush(11), 1)
        self.assertEqual(calls[-1], ("second", 11))
        self.assertEqual(dispatcher.now, 11)

    def test_no_explicit_now_reads_the_clock_once(self):
        clock = ManualClock(50)
        dispatcher = Dispatcher(clock=clock)
        self.assertEqual(dispatcher.flush(), 0)
        self.assertEqual(clock.calls, 1)
        self.assertEqual(dispatcher.now, 50)
        self.assertEqual(dispatcher.flush(60), 0)
        self.assertEqual(clock.calls, 1)
        self.assertEqual(dispatcher.now, 60)

    def test_render_requests_coalesce_after_tasks_and_survive_a_missing_handler(self):
        dispatcher = Dispatcher()
        calls = []
        dispatcher.request_render()
        self.assertEqual(dispatcher.flush(1), 0)
        dispatcher.post(lambda now: calls.append(("task", now)))

        def frame(now):
            calls.append(("frame", now))
            dispatcher.request_render()
            dispatcher.post(lambda when: calls.append(("from_frame", when)))

        dispatcher.set_frame_handler(frame)
        dispatcher.request_render()
        self.assertEqual(dispatcher.flush(2), 2)
        self.assertEqual(calls, [("task", 2), ("frame", 2)])
        self.assertEqual(dispatcher.flush(3), 2)
        self.assertEqual(calls[-2:], [("from_frame", 3), ("frame", 3)])

    def test_flush_is_not_reentrant_and_recovers(self):
        dispatcher = Dispatcher()
        calls = []

        def nested(now):
            dispatcher.flush(now)

        dispatcher.post(nested)
        with self.assertRaises(RuntimeError):
            dispatcher.flush(7)
        dispatcher.post(lambda now: calls.append(now))
        self.assertEqual(dispatcher.flush(8), 1)
        self.assertEqual(calls, [8])


class InputServiceTests(unittest.TestCase):
    def test_priority_then_registration_order_and_handler_receives_now(self):
        event = KeyEvent(KeyKind.OK)
        keyboard = FakeKeyboard([[event]])
        service = InputService(keyboard)
        calls = []

        def record(name):
            def hook(received, now):
                calls.append((name, received, now))
            return hook

        service.add_hook(record("late-a"), priority=5)
        service.add_hook(record("early"), priority=1)
        service.add_hook(record("late-b"), priority=5)
        service.set_key_handler(lambda received, now: calls.append(("handler", received, now)))
        self.assertEqual(service.pump(123), 1)
        self.assertEqual([name for name, _, _ in calls],
                         ["early", "late-a", "late-b", "handler"])
        self.assertTrue(all(received is event and now == 123 for _, received, now in calls))
        self.assertEqual(keyboard.now_args, [123])

    def test_handled_hook_stops_later_hooks_and_fallback(self):
        event = KeyEvent(KeyKind.DOWN)
        service = InputService(FakeKeyboard())
        calls = []
        service.add_hook(lambda received, now: calls.append("first"), priority=1)

        def stop(received, now):
            calls.append("stop")
            return True

        service.add_hook(stop, priority=2)
        service.add_hook(lambda received, now: calls.append("unreachable"), priority=3)
        service.set_key_handler(lambda received, now: calls.append("handler"))
        self.assertTrue(service.dispatch(event, 4))
        self.assertEqual(calls, ["first", "stop"])

    def test_hook_subscription_disposal_including_during_dispatch(self):
        event = KeyEvent(KeyKind.UP)
        service = InputService(FakeKeyboard())
        calls = []
        holder = {}

        def first(received, now):
            calls.append("first")
            holder["second"].dispose()

        service.add_hook(first, priority=1)
        second = service.add_hook(lambda received, now: calls.append("second"), priority=2)
        holder["second"] = second
        # Nothing handled this event; dispatch reports consumption, not delivery.
        self.assertFalse(service.dispatch(event, 1))
        self.assertEqual(calls, ["first"])
        self.assertFalse(second.active)
        self.assertFalse(second.dispose())
        alone = []
        subscription = service.add_hook(lambda received, now: alone.append(now), priority=0)
        self.assertTrue(subscription.dispose())
        self.assertFalse(subscription.dispose())
        self.assertFalse(service.dispatch(event, 2))
        self.assertEqual(alone, [])

    def test_fallback_handler_can_be_replaced_and_cleared(self):
        service = InputService(FakeKeyboard())
        event = KeyEvent(KeyKind.BACK, KeyEventKind.UP)
        seen = []
        service.set_key_handler(lambda received, now: seen.append((received, now)) or True)
        self.assertTrue(service.dispatch(event, 99))
        self.assertEqual(seen, [(event, 99)])
        service.set_key_handler(None)
        self.assertFalse(service.dispatch(event, 100))

    def test_pump_requires_now_and_reuses_it_for_every_event(self):
        first = KeyEvent(KeyKind.DIGIT_1)
        second = KeyEvent(KeyKind.DIGIT_1, KeyEventKind.UP)
        keyboard = FakeKeyboard([[first, second]])
        service = InputService(keyboard)
        seen = []
        service.set_key_handler(lambda received, now: seen.append((received, now)))
        with self.assertRaises(ValueError):
            service.pump(None)
        self.assertEqual(keyboard.now_args, [])
        self.assertEqual(service.pump(55), 2)
        self.assertEqual([now for _, now in seen], [55, 55])
        self.assertEqual(keyboard.now_args, [55])
        self.assertEqual(service.pump(56), 0)
        self.assertEqual(keyboard.now_args, [55, 56])


class ApplicationTests(unittest.TestCase):
    def tearDown(self):
        current = Application._current
        if current is not None:
            current.stop()

    def test_start_exposes_services_initializes_once_and_stop_clears_current(self):
        app = DemoApp()
        with self.assertRaises(RuntimeError):
            Application.current()
        self.assertIs(app.start(), app)
        self.assertIs(Application.current(), app)
        self.assertEqual(app.log, [("host", True), ("app", True)])
        self.assertIs(app.host.get_service(Dispatcher), app.dispatcher)
        self.assertIsInstance(app.host.get_service(InputService), InputService)
        self.assertIs(app.host.get_service(IKeyboard), app.keyboard)
        self.assertIs(app.host.get_service(IDisplay), app.display)
        self.assertIs(app.host.get_service(IRenderer), app.renderer)
        self.assertIs(app.start(), app)
        self.assertEqual(len(app.log), 2)
        app.stop()
        app.stop()
        with self.assertRaises(RuntimeError):
            Application.current()
        with self.assertRaises(RuntimeError):
            app.pump(1)
        self.assertIs(app.start(), app)
        self.assertEqual(len(app.log), 2)
        self.assertIs(Application.current(), app)

    def test_one_active_app_and_a_new_app_can_start_after_stop(self):
        first = DemoApp()
        second = DemoApp()
        first.start()
        with self.assertRaises(RuntimeError):
            second.start()
        self.assertIs(Application.current(), first)
        self.assertEqual(second.log, [])
        first.stop()
        second.start()
        self.assertIs(Application.current(), second)

    def test_failed_start_leaves_no_current_app(self):
        class BrokenApp(Application):
            def initialize_host(self, host):
                raise ValueError("broken setup")

        app = BrokenApp()
        with self.assertRaisesRegex(ValueError, "broken setup"):
            app.start()
        with self.assertRaises(RuntimeError):
            Application.current()
        with self.assertRaises(RuntimeError):
            app.pump(1)
        healthy = DemoApp()
        healthy.start()
        self.assertIs(Application.current(), healthy)

    def test_pump_samples_clock_once_and_chains_input_task_render_and_display(self):
        keyboard = FakeKeyboard([[KeyEvent(KeyKind.OK)]])
        clock = ManualClock(100)
        app = DemoApp(keyboard, clock=clock)
        app.start()
        calls = []

        def on_key(event, now):
            calls.append(("key", event.key, now))
            app.dispatcher.post(lambda when: calls.append(("task", when)))
            app.dispatcher.request_render()

        def present(now):
            calls.append(("render", now))
            app.renderer.render("root", "surface", (1, 2, 8, 8))
            app.display.show_region("surface", 1, 2)

        app.host.get_service(InputService).set_key_handler(on_key)
        app.dispatcher.set_frame_handler(present)
        app.dispatcher.post(lambda when: calls.append(("queued", when)))
        self.assertEqual(app.pump(), 3)
        self.assertEqual(clock.calls, 1)
        self.assertEqual(app.dispatcher.now, 100)
        self.assertEqual(keyboard.now_args, [100])
        self.assertEqual(calls, [("key", KeyKind.OK, 100), ("queued", 100),
                                  ("task", 100), ("render", 100)])
        self.assertEqual(app.renderer.calls, [("root", "surface", (1, 2, 8, 8))])
        self.assertEqual(app.display.calls, [("show_region", "surface", 1, 2)])
        self.assertEqual(app.pump(), 0)
        self.assertEqual(clock.calls, 2)
        self.assertEqual(app.dispatcher.now, 101)
        self.assertEqual(keyboard.now_args, [100, 101])


class AdapterTests(unittest.TestCase):
    def test_display_adapter_only_delegates_full_and_region_uploads(self):
        panel = RecordingPanel()
        display = DisplayST7789(panel)
        surface = object()
        self.assertIsInstance(display, IDisplay)
        display.show(surface)
        display.show_region(surface, 17, 9)
        self.assertEqual(panel.calls, [("show", surface),
                                         ("show_region", surface, 17, 9)])

    def test_keyboard_adapter_maps_all_23_roles_and_both_edges(self):
        raw_events = [("down", index, index + 3, role)
                      for index, role in enumerate(KEY_ROLES.values())]
        raw_events.extend([
            ("down", 0, 3, None),
            ("up", 1, 4, "not-a-role"),
            ("repeat", 2, 5, "ok"),
            ("up", 3, 6, "shift"),
        ])
        raw = RawKeyboard([raw_events])
        adapter = EspCalcKeyboard(raw)
        self.assertIsInstance(adapter, IKeyboard)
        events = adapter.poll(1234)
        expected = []
        for role in KEY_ROLES.values():
            if role.startswith("digit"):
                kind = getattr(KeyKind, "DIGIT_" + role[5:])
            else:
                kind = getattr(KeyKind, role.upper())
            expected.append((kind, KeyEventKind.DOWN))
        expected.append((KeyKind.SHIFT, KeyEventKind.UP))
        self.assertEqual([(event.key, event.kind) for event in events], expected)
        self.assertEqual(len(events), 24)
        self.assertEqual(raw.now_args, [1234])
        adapter.close()
        self.assertEqual(raw.close_calls, 1)

    def test_keyboard_adapter_forwards_poll_time_and_drops_unmapped_edges(self):
        raw = RawKeyboard([[("down", 0, 3, None), ("sideways", 1, 4, "ok")]])
        adapter = EspCalcKeyboard(raw)
        self.assertEqual(adapter.poll(), [])
        self.assertEqual(raw.now_args, [None])


if __name__ == "__main__":
    unittest.main()
