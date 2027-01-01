#!/usr/bin/env python3
"""Host tests for step 4: now-driven input, focus routing and navigation stacks."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(HERE))

import native_host  # noqa: E402
from firefly import Application, Dispatcher, InputService, KeyKind  # noqa: E402
from firefly.controls import (Border, Button, Canvas, ContentView, FocusWrapper,  # noqa: E402
                              NavigationView)
from views.calculator import CalculatorView  # noqa: E402
from views.home import build_home  # noqa: E402
from views.menu import MenuView  # noqa: E402
from views.quickapps import QuickAppsView  # noqa: E402
from firefly.core import (Control, FocusManager, KeyEvent, KeyEventKind,  # noqa: E402
                          RGB565Surface)
from firefly.native import NativeRenderer  # noqa: E402
from firefly.rendering import RetainedHost  # noqa: E402
from firefly import themes as theme  # noqa: E402


class ScriptedKeyboard:
    def __init__(self, polls=None, trace=None):
        self.polls = list(polls or [])
        self.now_args = []
        self.trace = trace
        self.close_calls = 0

    def poll(self, now_ms=None):
        self.now_args.append(now_ms)
        if self.trace is not None:
            self.trace.append(("poll", now_ms))
        if not self.polls:
            return []
        return self.polls.pop(0)

    def close(self):
        self.close_calls += 1


class RecordingDisplay:
    def __init__(self):
        self.calls = []

    def show(self, surface):
        self.calls.append(("show", 0, 0, surface.width, surface.height, bytes(surface.pixels)))

    def show_region(self, surface, x, y):
        self.calls.append(("region", x, y, surface.width, surface.height, bytes(surface.pixels)))


class InputTickTests(unittest.TestCase):
    def test_ticks_are_ordered_before_poll_and_share_one_now_with_events(self):
        trace = []
        first = KeyEvent(KeyKind.DOWN)
        second = KeyEvent(KeyKind.OK)
        keyboard = ScriptedKeyboard([[first, second]], trace)
        service = InputService(keyboard)
        service.add_tick(lambda now: trace.append(("tick", 10, now)), priority=10)
        service.add_tick(lambda now: trace.append(("tick", -1, now)), priority=-1)
        service.add_tick(lambda now: trace.append(("tick", 0, now)), priority=0)
        service.add_hook(lambda event, now: trace.append(("hook", now, event.key)) or False)
        service.set_key_handler(lambda event, now: trace.append(("handler", now, event.key)) or False)
        self.assertEqual(service.pump(101), 2)
        self.assertEqual(trace[:4], [("tick", -1, 101), ("tick", 0, 101),
                                     ("tick", 10, 101), ("poll", 101)])
        self.assertEqual(trace[4:], [("hook", 101, "down"), ("handler", 101, "down"),
                                     ("hook", 101, "ok"), ("handler", 101, "ok")])
        trace.clear()
        self.assertEqual(service.pump(202), 0)
        self.assertEqual(trace, [("tick", -1, 202), ("tick", 0, 202),
                                ("tick", 10, 202), ("poll", 202)])
        self.assertEqual(keyboard.now_args, [101, 202])

    def test_tick_detach_disposal_during_tick_and_exception_reset(self):
        trace = []
        keyboard = ScriptedKeyboard()
        service = InputService(keyboard)
        holder = {}

        def first_tick(now):
            trace.append(("first", now))
            holder["second"].dispose()
            service.add_tick(lambda later: trace.append(("added", later)))

        service.add_tick(first_tick, priority=-1)
        holder["second"] = service.add_tick(lambda now: trace.append(("second", now)))
        service.add_tick(lambda now: trace.append(("third", now)), priority=1)
        self.assertEqual(service.pump(11), 0)
        self.assertEqual(trace, [("first", 11), ("third", 11)])
        trace.clear()
        service.pump(12)
        self.assertEqual(trace, [("first", 12), ("added", 12), ("third", 12)])

        def fail(now):
            raise ValueError("tick failed")

        bad = service.add_tick(fail, priority=-5)
        trace.clear()
        with self.assertRaises(ValueError):
            service.pump(13)
        self.assertEqual(trace, [])
        bad.dispose()
        service.pump(14)
        self.assertIn(("third", 14), trace)

    def test_application_pump_reads_clock_once_for_tick_event_and_dispatch(self):
        trace = []
        clock_calls = []

        def clock():
            clock_calls.append(True)
            return 500

        app = Application(clock=clock)
        keyboard = ScriptedKeyboard([[KeyEvent(KeyKind.OK)]], trace)
        service = InputService(keyboard)
        service.add_tick(lambda now: trace.append(("tick", now)))
        service.add_hook(lambda event, now: trace.append(("hook", now)) or False)
        service.set_key_handler(lambda event, now: trace.append(("handler", now)) or False)
        app.host.register(InputService, service)
        app.dispatcher.post(lambda now: trace.append(("task", now)))
        app.dispatcher.request_render()
        app.dispatcher.set_frame_handler(lambda now: trace.append(("frame", now)))
        app.start()
        try:
            self.assertEqual(app.pump(), 2)
        finally:
            app.stop()
        self.assertEqual(clock_calls, [True])
        self.assertEqual(keyboard.now_args, [500])
        self.assertEqual(trace, [("tick", 500), ("poll", 500), ("hook", 500),
                                 ("handler", 500), ("task", 500), ("frame", 500)])


class TracingButton(Button):
    __slots__ = ("trace", "name", "consumed")

    def __init__(self, name, trace, consumed=(), **kwargs):
        self.trace = trace
        self.name = name
        self.consumed = tuple(consumed)
        Button.__init__(self, label=name, **kwargs)

    def handle_key(self, event, now_ms):
        self.trace.append((self.name, event.key, event.kind, now_ms))
        return event.key in self.consumed


class TracingBorder(Border):
    __slots__ = ("trace", "name", "consumed")

    def __init__(self, name, trace, consumed=(), **kwargs):
        self.trace = trace
        self.name = name
        self.consumed = tuple(consumed)
        Border.__init__(self, **kwargs)

    def handle_key(self, event, now_ms):
        self.trace.append((self.name, event.key, event.kind, now_ms))
        return event.key in self.consumed


class PlainFocusable(Control):
    __slots__ = ("activations",)

    def __init__(self, **kwargs):
        Control.__init__(self, **kwargs)
        self.activations = []

    def is_focusable(self):
        return True

    def activate(self, now_ms):
        self.activations.append(now_ms)
        return True


class FocusRoutingTests(unittest.TestCase):
    def setUp(self):
        self.backend = native_host.HostNativeModule()

    def make_host(self, root):
        display = RecordingDisplay()
        host = RetainedHost(root, NativeRenderer(self.backend), display,
                            dispatcher=Dispatcher(clock=lambda: 0))
        return host, display

    def full_frame(self, root):
        surface = RGB565Surface(320, 240)
        NativeRenderer(self.backend).render(root, surface)
        return bytes(surface.pixels)

    def assert_only_changed_inside(self, before, after, regions, width=320, height=240):
        changed = 0
        for y in range(height):
            for x in range(width):
                offset = (y * width + x) * 2
                if before[offset:offset + 2] != after[offset:offset + 2]:
                    changed += 1
                    inside = False
                    for rx, ry, rw, rh in regions:
                        if rx <= x < rx + rw and ry <= y < ry + rh:
                            inside = True
                            break
                    self.assertTrue(inside, "pixel outside focus damage at %d,%d" % (x, y))
        self.assertGreater(changed, 0)

    def test_focus_moves_dirty_old_and_new_ring_render_only_and_wrap(self):
        trace = []
        fm = FocusManager()
        root = FocusWrapper(fm)
        panel = Canvas(width=320, height=240, background=theme.color("background"))
        panel.place(Button("A", width=80, height=24), 24, 30)
        panel.place(Button("B", width=80, height=24), 200, 190)
        root.add(panel)
        a, b = panel.children
        self.assertIs(fm.push_scope(root), a)
        self.assertEqual(a.state.value, "focused")
        self.assertEqual(b.state.value, "rest")
        host, display = self.make_host(root)
        host.flush(0)
        initial = bytes(host.surface.pixels)
        self.assertEqual(initial, self.full_frame(root))
        initial_calls = len(display.calls)
        old_rect = a._visual_bounds()
        new_rect = b._visual_bounds()
        self.assertEqual(old_rect, (21, 27, 86, 30))
        self.assertEqual(new_rect, (197, 187, 86, 30))
        self.assertTrue(fm.handle_key(KeyEvent(KeyKind.RIGHT), 1))
        self.assertIs(fm.focused, b)
        self.assertEqual((a.state.value, b.state.value), ("rest", "focused"))
        self.assertEqual(host.layout_count, 1)
        self.assertEqual(host.render_count, 1)
        self.assertEqual(len(display.calls), initial_calls)
        self.assertEqual(bytes(host.surface.pixels), initial)
        self.assertEqual(sorted(host.dirty.rects), sorted((old_rect, new_rect)))
        host.flush(1)
        self.assertEqual(host.layout_count, 1)
        self.assertEqual(host.render_count, 3)
        self.assertEqual(sorted(host.last_regions), sorted((old_rect, new_rect)))
        self.assertFalse(host.last_full)
        self.assertEqual(display.calls[-1][0], "region")
        self.assertEqual(bytes(host.surface.pixels), self.full_frame(root))
        self.assert_only_changed_inside(initial, bytes(host.surface.pixels), (old_rect, new_rect))
        self.assertTrue(fm.handle_key(KeyEvent(KeyKind.LEFT), 2))
        self.assertIs(fm.focused, a)
        host.flush(2)
        self.assertEqual(bytes(host.surface.pixels), initial)
        self.assertEqual(a.state.value, "focused")
        self.assertEqual(b.state.value, "rest")

    def test_disabled_controls_are_skipped_and_dynamic_disable_falls_forward(self):
        fm = FocusManager()
        root = FocusWrapper(fm)
        panel = Canvas(width=108, height=100)
        for index, name in enumerate(("A", "B", "C")):
            panel.place(Button(name, width=100, height=28), 8, index * 36)
        root.add(panel)
        a, b, c = panel.children
        b.state.set("disabled")
        self.assertIs(fm.push_scope(root), a)
        self.assertTrue(fm.focus_next(1))
        self.assertIs(fm.focused, c)
        self.assertTrue(fm.focus_next(1))
        self.assertIs(fm.focused, a)
        self.assertTrue(fm.focus_next(-1))
        self.assertIs(fm.focused, c)
        self.assertFalse(fm.focus(b))
        self.assertEqual(b.state.value, "disabled")
        c.state.set("disabled")
        self.assertTrue(fm.focus_next(1))
        self.assertIs(fm.focused, a)
        self.assertEqual(c.state.value, "disabled")
        self.assertFalse(fm.focus(Control()))
        fm2 = FocusManager()
        self.assertFalse(fm2.focus_next())
        with self.assertRaises(RuntimeError):
            fm2.pop_scope()

    def test_events_bubble_until_consumed_and_exe_fallback_only_buttons(self):
        trace = []
        actions = []
        fm = FocusManager()
        root = FocusWrapper(fm)
        group = TracingBorder("group", trace, consumed=("digit2",), width=320,
                              height=240, background=theme.color("background"))
        one = TracingButton("one", trace, consumed=("digit1",), width=100,
                            height=28, action=lambda now: actions.append(("one", now)))
        group.add(one)
        root.add(group)
        self.assertIs(fm.push_scope(root), one)
        self.assertTrue(fm.handle_key(KeyEvent(KeyKind.DIGIT_1), 10))
        self.assertEqual(trace, [("one", "digit1", "down", 10)])
        trace.clear()
        self.assertTrue(fm.handle_key(KeyEvent(KeyKind.DIGIT_2), 11))
        self.assertEqual(trace, [("one", "digit2", "down", 11), ("group", "digit2", "down", 11)])
        trace.clear()
        self.assertFalse(fm.handle_key(KeyEvent(KeyKind.DIGIT_3), 12))
        self.assertEqual(trace, [("one", "digit3", "down", 12), ("group", "digit3", "down", 12)])
        self.assertTrue(fm.handle_key(KeyEvent(KeyKind.EXE), 13))
        self.assertEqual(actions, [("one", 13)])
        self.assertEqual(trace[-2:], [("one", "exe", "down", 13), ("group", "exe", "down", 13)])
        trace.clear()
        actions.clear()
        one.consumed = ("exe",)
        self.assertTrue(fm.handle_key(KeyEvent(KeyKind.EXE), 14))
        self.assertEqual(actions, [])
        self.assertEqual(trace, [("one", "exe", "down", 14)])
        trace.clear()
        one.consumed = ()
        self.assertFalse(fm.handle_key(KeyEvent(KeyKind.OK, KeyEventKind.UP), 15))
        self.assertEqual(actions, [])
        self.assertTrue(fm.handle_key(KeyEvent(KeyKind.OK), 16))
        self.assertEqual(actions, [("one", 16)])
        plain = PlainFocusable(width=100, height=28)
        group.add(plain)
        self.assertTrue(fm.focus(plain))
        self.assertFalse(fm.handle_key(KeyEvent(KeyKind.EXE), 17))
        self.assertEqual(plain.activations, [])
        self.assertTrue(fm.handle_key(KeyEvent(KeyKind.OK), 18))
        self.assertEqual(plain.activations, [18])

    def _page_fixture(self, consumed_by_name):
        trace = []
        fm = FocusManager()
        root = FocusWrapper(fm)
        names = ("A", "B", "C", "D", "E")
        panel = Canvas(width=320, height=240, background=theme.color("background"))
        buttons = []
        for index, name in enumerate(names):
            button = panel.place(TracingButton(name, trace,
                                               consumed=tuple(consumed_by_name.get(name, ())),
                                               width=56, height=28), 8 + index * 60, 10)
            buttons.append(button)
        root.add(panel)
        fm.push_scope(root)
        return fm, buttons, trace

    def test_page_down_and_page_up_are_exactly_four_routed_direction_keys(self):
        for consumed in ({}, {"B": ("down",)}, {"D": ("up",)}):
            with self.subTest(consumed=consumed):
                for page_key, step_key in ((KeyKind.PAGE_DOWN, KeyKind.DOWN),
                                           (KeyKind.PAGE_UP, KeyKind.UP)):
                    paged = self._page_fixture(consumed)
                    sequential = self._page_fixture(consumed)
                    for unused in range(2):
                        paged[0].handle_key(KeyEvent(step_key), 90)
                        sequential[0].handle_key(KeyEvent(step_key), 90)
                    paged[2].clear()
                    sequential[2].clear()
                    self.assertTrue(paged[0].handle_key(KeyEvent(page_key), 555))
                    for unused in range(4):
                        sequential[0].handle_key(KeyEvent(step_key), 555)
                    self.assertEqual(paged[2], sequential[2])
                    self.assertEqual(len(paged[2]), 4)
                    self.assertEqual(paged[0].focused.name, sequential[0].focused.name)
                    self.assertEqual([b.state.value for b in paged[1]],
                                     [b.state.value for b in sequential[1]])
        fm, buttons, trace = self._page_fixture({})
        fm.handle_key(KeyEvent(KeyKind.PAGE_DOWN), 1)
        self.assertIs(fm.focused, buttons[4])
        fm.handle_key(KeyEvent(KeyKind.PAGE_UP), 2)
        self.assertIs(fm.focused, buttons[0])

    def test_input_hook_can_consume_before_focus_and_unsubscribe_restores_it(self):
        fm, buttons, trace = self._page_fixture({})
        keyboard = ScriptedKeyboard([[KeyEvent(KeyKind.DOWN)], [KeyEvent(KeyKind.DOWN)]])
        service = InputService(keyboard)
        blocked = service.add_hook(lambda event, now: event.key == KeyKind.DOWN, priority=-5)
        service.set_key_handler(fm.handle_key)
        service.pump(100)
        self.assertIs(fm.focused, buttons[0])
        blocked.dispose()
        service.pump(200)
        self.assertIs(fm.focused, buttons[1])
        self.assertEqual(keyboard.now_args, [100, 200])


class RecordingBorder(Canvas):
    __slots__ = ("records", "back_handler")

    def __init__(self, back_handler=None, **kwargs):
        self.records = []
        self.back_handler = back_handler
        Canvas.__init__(self, **kwargs)

    def handle_key(self, event, now_ms):
        self.records.append(("key", event.key, now_ms))
        return False

    def handle_back(self, now_ms):
        self.records.append(("back", now_ms))
        if self.back_handler is not None:
            return self.back_handler(now_ms)
        return False


class NavigationTests(unittest.TestCase):
    def setUp(self):
        self.backend = native_host.HostNativeModule()
        self.fm = FocusManager()
        self.root = FocusWrapper(self.fm)
        self.nav = NavigationView(self.fm)
        self.root.add(self.nav)
        self.display = RecordingDisplay()

    def full_frame(self):
        surface = RGB565Surface(320, 240)
        NativeRenderer(self.backend).render(self.root, surface)
        return bytes(surface.pixels)

    def page(self, prefix, count=3, back_handler=None, background="background"):
        page = RecordingBorder(back_handler=back_handler, width=320, height=240,
                               background=theme.color(background))
        buttons = []
        actions = []
        for index in range(count):
            name = "%s-%d" % (prefix, index)
            button = page.place(Button(name, width=120, height=28,
                                      action=(lambda now, who=name: actions.append((who, now)))),
                                16, 16 + index * 38)
            buttons.append(button)
        return page, buttons, actions

    def attach_host(self):
        self.host = RetainedHost(self.root, NativeRenderer(self.backend), self.display,
                                 dispatcher=Dispatcher(clock=lambda: 0))
        return self.host

    def test_normal_push_hides_page_and_back_restores_previous_focus_and_pixels(self):
        page1, buttons1, unused = self.page("p1")
        page2, buttons2, unused2 = self.page("p2")
        self.nav.push(page1)
        self.assertIs(self.fm.focused, buttons1[0])
        host = self.attach_host()
        host.flush(0)
        self.assertEqual(bytes(host.surface.pixels), self.full_frame())
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.DOWN), 1))
        self.assertIs(self.fm.focused, buttons1[1])
        host.flush(1)
        page1_focus_frame = bytes(host.surface.pixels)
        self.assertEqual(page1_focus_frame, self.full_frame())
        page1_records = list(page1.records)
        self.nav.push(page2)
        self.assertIs(self.nav.current, page2)
        self.assertEqual(self.nav.depth, 2)
        self.assertEqual(self.nav.children, [page2])
        self.assertIsNone(page1.parent)
        self.assertIs(self.fm.focused, buttons2[0])
        self.assertEqual((buttons1[1].state.value, buttons2[0].state.value), ("rest", "focused"))
        self.assertEqual(page1.records, page1_records)
        before = bytes(host.surface.pixels)
        host.flush(2)
        self.assertEqual(bytes(host.surface.pixels), self.full_frame())
        self.assertNotEqual(bytes(host.surface.pixels), before)
        calls = len(self.display.calls)
        self.assertEqual(host.flush(3), 0)
        self.assertEqual(len(self.display.calls), calls)
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.DOWN), 4))
        self.assertIs(self.fm.focused, buttons2[1])
        host.flush(4)
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.BACK), 55))
        self.assertIs(self.nav.current, page1)
        self.assertEqual(self.nav.depth, 1)
        self.assertEqual(self.nav.children, [page1])
        self.assertIsNone(page2.parent)
        self.assertIs(self.fm.focused, buttons1[1])
        self.assertEqual((buttons2[1].state.value, buttons1[1].state.value), ("rest", "focused"))
        self.assertIn(("back", 55), page2.records)
        self.assertEqual(page1.records, page1_records)
        host.flush(5)
        self.assertEqual(bytes(host.surface.pixels), page1_focus_frame)
        self.assertEqual(buttons1[0].state.value, "rest")

    def test_dialog_overlays_live_background_keys_go_only_to_dialog_and_back_restores(self):
        page1, buttons1, actions1 = self.page("p1")
        dialog, buttons2, actions2 = self.page("dialog", background="surface-variant")
        self.nav.push(page1)
        host = self.attach_host()
        host.flush(0)
        self.fm.handle_key(KeyEvent(KeyKind.DOWN), 1)
        host.flush(1)
        page1_focus_frame = bytes(host.surface.pixels)
        self.assertIs(self.fm.focused, buttons1[1])
        page1_records = list(page1.records)
        self.nav.push(dialog, dialog=True)
        self.assertIs(self.nav.current, dialog)
        self.assertEqual(self.nav.depth, 2)
        self.assertEqual(self.nav.children, [page1, dialog])
        self.assertIs(page1.parent, self.nav)
        self.assertIs(self.fm.focused, buttons2[0])
        self.assertEqual((buttons1[1].state.value, buttons2[0].state.value), ("rest", "focused"))
        self.assertEqual(page1.records, page1_records)
        host.flush(2)
        self.assertEqual(bytes(host.surface.pixels), self.full_frame())
        self.assertNotEqual(bytes(host.surface.pixels), page1_focus_frame)
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.DOWN), 3))
        self.assertIs(self.fm.focused, buttons2[1])
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.OK), 4))
        self.assertEqual(actions2, [("dialog-1", 4)])
        self.assertEqual(actions1, [])
        self.assertEqual(page1.records, page1_records)
        host.flush(4)
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.BACK), 5))
        self.assertIs(self.nav.current, page1)
        self.assertEqual(self.nav.children, [page1])
        self.assertIsNone(dialog.parent)
        self.assertIs(self.fm.focused, buttons1[1])
        self.assertEqual((buttons2[1].state.value, buttons1[1].state.value), ("rest", "focused"))
        self.assertEqual(page1.records, page1_records)
        self.assertIn(("back", 5), dialog.records)
        host.flush(5)
        self.assertEqual(bytes(host.surface.pixels), page1_focus_frame)

    def test_back_offered_to_top_then_falls_back_to_pop_also_without_focus(self):
        bottom, buttons, unused = self.page("bottom")
        self.nav.push(bottom)
        host = self.attach_host()
        host.flush(0)
        self.fm.handle_key(KeyEvent(KeyKind.DOWN), 1)
        self.assertIs(self.fm.focused, buttons[1])
        blocked = []
        holder = {}
        top = RecordingBorder(back_handler=lambda now: blocked.append(now) or True,
                               width=320, height=240,
                               background=theme.color("surface-variant"))
        self.nav.push(top)
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.BACK), 10))
        self.assertIs(self.nav.current, top)
        self.assertEqual(self.nav.depth, 2)
        self.assertEqual(blocked, [10])
        self.assertIn(("key", "back", 10), top.records)
        top.back_handler = lambda now: False
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.BACK), 11))
        self.assertIs(self.nav.current, bottom)
        self.assertIs(self.fm.focused, buttons[1])
        no_focus = RecordingBorder(width=320, height=240,
                                    background=theme.color("surface-variant"))
        self.nav.push(no_focus)
        self.assertIsNone(self.fm.focused)
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.BACK), 12))
        self.assertIs(self.nav.current, bottom)
        self.assertIs(self.fm.focused, buttons[1])
        self.assertEqual(no_focus.records, [("key", "back", 12), ("back", 12)])
        host.flush(12)
        self.assertEqual(bytes(host.surface.pixels), self.full_frame())

    def test_handle_back_may_change_stack_before_returning_false(self):
        bottom, buttons, unused = self.page("bottom")
        self.nav.push(bottom)
        host = self.attach_host()
        host.flush(0)
        opened = []
        new_dialog = RecordingBorder(width=320, height=240,
                                      background=theme.color("surface-variant"))
        new_button = new_dialog.place(Button("new", width=100, height=28), 16, 16)
        top = RecordingBorder(width=320, height=240,
                               background=theme.color("surface-variant"))

        def replace_during_back(now):
            opened.append(now)
            self.nav.push(new_dialog, dialog=True)
            return False

        top.back_handler = replace_during_back
        top.place(Button("top", width=100, height=28), 16, 16)
        self.nav.push(top)
        self.assertEqual(self.nav.depth, 2)
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.BACK), 80))
        self.assertEqual(opened, [80])
        self.assertIs(self.nav.current, new_dialog)
        self.assertEqual(self.nav.depth, 3)
        self.assertIs(self.fm.focused, new_button)
        self.assertEqual(self.nav.children, [top, new_dialog])
        host.flush(1)
        self.assertEqual(bytes(host.surface.pixels), self.full_frame())

    def test_pop_restores_focus_or_selects_first_when_saved_focus_disabled(self):
        page1, buttons1, unused = self.page("p1")
        dialog, buttons2, unused2 = self.page("dialog", background="surface-variant")
        self.nav.push(page1)
        host = self.attach_host()
        host.flush(0)
        self.fm.handle_key(KeyEvent(KeyKind.DOWN), 1)
        self.nav.push(dialog, dialog=True)
        host.flush(2)
        buttons1[1].state.set("disabled")
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.BACK), 3))
        self.assertIs(self.nav.current, page1)
        self.assertIs(self.fm.focused, buttons1[0])
        self.assertEqual(buttons1[0].state.value, "focused")
        self.assertEqual(buttons1[1].state.value, "disabled")
        host.flush(3)
        self.assertEqual(bytes(host.surface.pixels), self.full_frame())

    def test_push_validation_pop_root_and_initial_focus(self):
        page1, buttons1, unused = self.page("p1")
        page2, buttons2, unused2 = self.page("p2")
        with self.assertRaises(RuntimeError):
            self.nav.pop()
        self.nav.push(page1, initial_focus=buttons1[2])
        self.assertIs(self.fm.focused, buttons1[2])
        with self.assertRaises(RuntimeError):
            self.nav.pop()
        with self.assertRaises(ValueError):
            self.nav.push(page2, initial_focus=buttons1[0])
        with self.assertRaises(ValueError):
            self.nav.push(page1)
        with self.assertRaises(TypeError):
            self.nav.push(page2, dialog=1)
        self.assertEqual(self.nav.depth, 1)
        self.assertIs(self.nav.current, page1)
        self.assertIsNone(page2.parent)
        self.assertIs(self.fm.focused, buttons1[2])
        self.nav.push(page2, initial_focus=buttons2[1])
        self.assertIs(self.fm.focused, buttons2[1])
        with self.assertRaises(ValueError):
            self.nav.push(buttons2[0])

    def test_home_menu_action_runs_through_input_service_and_pushes_menu_on_same_pump(self):
        opened = []

        def on_action(name, now):
            opened.append((name, now))

        home = build_home("19:42", on_action=on_action)
        self.nav.push(home)
        keyboard = ScriptedKeyboard()
        service = InputService(keyboard)
        ticks = []
        service.add_tick(lambda now: ticks.append(now))
        service.set_key_handler(self.fm.handle_key)
        app = Application(clock=lambda: 1000)
        app.host.register(InputService, service)
        host2 = RetainedHost(self.root, NativeRenderer(self.backend), self.display,
                             dispatcher=app.dispatcher)
        app.start()
        try:
            self.assertEqual(app.pump(), 1)
            self.assertIs(self.fm.focused, home.buttons[0])
            self.assertEqual(self.fm.focused.label.value, "计算器")
            self.assertEqual(bytes(host2.surface.pixels), self.full_frame())
            keyboard.polls.append([KeyEvent(KeyKind.DOWN)])
            self.assertEqual(app.pump(), 1)
            self.assertEqual(self.fm.focused.label.value, "主菜单")
            self.assertEqual(bytes(host2.surface.pixels), self.full_frame())
            menu_frame = bytes(host2.surface.pixels)
            keyboard.polls.append([KeyEvent(KeyKind.OK)])
            self.assertEqual(app.pump(), 1)
            menu = self.nav.current
            self.assertIsInstance(menu, MenuView)
            self.assertEqual(self.nav.depth, 2)
            self.assertIsNone(home.parent)
            self.assertIs(menu.parent, self.nav)
            self.assertIs(menu.navigator, self.nav)
            self.assertIs(self.fm.focused, menu.field)
            self.assertEqual(opened, [("menu", 1000)])
            self.assertEqual(ticks, [1000, 1000, 1000])
            self.assertEqual(bytes(host2.surface.pixels), self.full_frame())
            keyboard.polls.append([KeyEvent(KeyKind.BACK)])
            self.assertEqual(app.pump(), 1)
            self.assertIs(self.nav.current, home)
            self.assertEqual(self.fm.focused.label.value, "主菜单")
            self.assertEqual(bytes(host2.surface.pixels), menu_frame)
            self.assertEqual(len(keyboard.now_args), 4)
            self.assertEqual(ticks, [1000, 1000, 1000, 1000])
        finally:
            app.stop()

    def test_home_pushes_menu_with_its_input_service_settings_and_clock(self):
        class Store:
            def load(self):
                return {}

            def save(self, data):
                return ("flash", None)

        service = object()
        settings = Store()
        home = build_home("19:42", colon_visible=False,
                          input_service=service, settings=settings)
        self.nav.push(home)
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.DOWN), 1))
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.OK), 2))
        menu = self.nav.current
        self.assertIsInstance(menu, MenuView)
        self.assertIs(menu._input_service, service)
        self.assertIs(menu._settings, settings)
        self.assertEqual(menu.status.parent_page_name, "主页")
        self.assertFalse(menu.status.colon_visible)
        self.assertEqual(menu.status.time_text, "19:42")
        self.assertIs(self.fm.focused, menu.field)

    def test_detached_home_menu_action_only_notifies_observer(self):
        calls = []
        home = build_home("19:42", on_action=lambda name, now: calls.append((name, now)))
        self.addCleanup(home.dispose)
        self.assertTrue(home.handle_action("menu", 7))
        self.assertEqual(calls, [("menu", 7)])
        self.assertIsNone(home.parent)
        self.assertIsNone(home.navigator)

    def test_each_home_button_exposes_its_action_and_receives_same_now(self):
        calls = []
        home = build_home("19:42", on_action=lambda name, now: calls.append((name, now)))
        buttons = list(home.buttons)
        self.assertEqual([button.label.value for button in buttons],
                         ["计算器", "主菜单", "快应用", "设置"])
        self.nav.push(home)
        for index, expected in enumerate(("calculator", "menu", "apps", "settings")):
            self.assertIs(self.fm.focused, buttons[index])
            self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.OK), 20 + index))
            self.assertEqual(calls[-1], (expected, 20 + index))
            if expected == "calculator":
                self.assertIsInstance(self.nav.current, CalculatorView)
                self.assertEqual(self.nav.depth, 2)
                self.assertIsNone(self.fm.focused)
                # With no evaluated history BACK returns straight to Home.
                self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.BACK), 24))
                self.assertIs(self.nav.current, home)
                self.assertIs(self.fm.focused, buttons[0])
            if expected == "menu":
                self.assertIsInstance(self.nav.current, MenuView)
                self.assertEqual(self.nav.depth, 2)
                self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.BACK), 25))
                self.assertIs(self.nav.current, home)
                self.assertIs(self.fm.focused, buttons[1])
            if expected == "apps":
                self.assertIsInstance(self.nav.current, QuickAppsView)
                self.assertEqual(self.nav.depth, 2)
                self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.BACK), 26))
                self.assertIs(self.nav.current, home)
                self.assertIs(self.fm.focused, buttons[2])
            if index < len(buttons) - 1:
                self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.DOWN), 30 + index))
        self.assertEqual(calls, [("calculator", 20), ("menu", 21), ("apps", 22), ("settings", 23)])


class ContentViewNavigatorBindingTests(unittest.TestCase):
    def setUp(self):
        self.fm = FocusManager()
        self.nav = NavigationView(self.fm)

    def content(self, title):
        page = ContentView(title)
        button = page.add(Button(title + " action", width=160, height=28))
        return page, button

    def test_push_assigns_and_pop_or_dispose_releases_read_only_navigator(self):
        root, unused = self.content("root")
        child, unused2 = self.content("child")
        dialog, unused3 = self.content("dialog")
        self.assertIsNone(root.navigator)
        with self.assertRaises(AttributeError):
            root.navigator = self.nav
        self.nav.push(root)
        self.assertIs(root.navigator, self.nav)
        self.nav.push(child)
        # The hidden page keeps its navigator, and the dialog shares the stack.
        self.assertIs(root.navigator, self.nav)
        self.assertIs(child.navigator, self.nav)
        self.nav.push(dialog, dialog=True)
        self.assertIs(dialog.navigator, self.nav)
        self.assertIs(child.navigator, self.nav)
        # Pushed pages cannot be adopted by a different navigation owner.
        other = NavigationView(FocusManager())
        with self.assertRaises(ValueError):
            other.push(dialog)
        self.assertEqual(other.depth, 0)
        self.assertEqual(other.children, [])
        self.assertIs(dialog.parent, self.nav)
        self.nav.pop()
        self.assertTrue(dialog._disposed)
        self.assertIsNone(dialog.navigator)
        self.assertIs(child.navigator, self.nav)
        self.nav.pop()
        self.assertTrue(child._disposed)
        self.assertIsNone(child.navigator)
        self.assertIs(root.navigator, self.nav)
        # Teardown releases the remaining root without leaving a back-reference.
        self.nav.dispose()
        self.assertTrue(root._disposed)
        self.assertIsNone(root.navigator)

    def test_failed_focus_push_rolls_back_navigation_binding_and_parent(self):
        class FailingFocusManager(FocusManager):
            __slots__ = ("fail_next",)

            def __init__(self, fail_next=False):
                FocusManager.__init__(self)
                self.fail_next = fail_next

            def push_scope(self, root, initial_focus=None):
                if self.fail_next:
                    self.fail_next = False
                    raise RuntimeError("focus push failed")
                return FocusManager.push_scope(self, root, initial_focus)

        fm = FailingFocusManager()
        nav = NavigationView(fm)
        root, unused = self.content("root")
        child, unused2 = self.content("child")
        nav.push(root)
        fm.fail_next = True
        with self.assertRaisesRegex(RuntimeError, "focus push failed"):
            nav.push(child)
        self.assertIsNone(child.navigator)
        self.assertIsNone(child.parent)
        self.assertEqual(nav.depth, 1)
        self.assertIs(nav.current, root)
        self.assertEqual(nav.children, [root])
        self.assertEqual(fm.scope_depth, 1)
        self.assertIs(fm.focused, root.children[0])
        # A retry can bind normally once the scope accepts the page.
        nav.push(child)
        self.assertIs(child.navigator, nav)
        self.assertIs(fm.focused, child.children[0])
        nav.dispose()
        self.assertIsNone(root.navigator)
        self.assertIsNone(child.navigator)

    def test_hidden_view_bound_elsewhere_cannot_be_pushed_into_another_stack(self):
        root, unused = self.content("root")
        hidden, unused2 = self.content("hidden")
        top, unused3 = self.content("top")
        self.nav.push(root)
        self.nav.push(hidden)
        self.nav.push(top)
        self.assertIs(hidden.navigator, self.nav)
        self.assertIsNone(hidden.parent)
        other = NavigationView(FocusManager())
        with self.assertRaises(ValueError):
            other.push(hidden)
        self.assertEqual(other.depth, 0)
        self.assertEqual(other.children, [])
        self.assertIsNone(hidden.parent)
        self.assertIs(hidden.navigator, self.nav)
        self.assertIs(top.navigator, self.nav)
        self.nav.dispose()
        self.assertIsNone(hidden.navigator)
        self.assertIsNone(top.navigator)


if __name__ == "__main__":
    unittest.main()
