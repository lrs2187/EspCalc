#!/usr/bin/env python3
"""Host tests for the retained editor, its session and view lifecycle."""
import hashlib
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(HERE))

import native_host  # noqa: E402
from firefly import Dispatcher, KeyKind  # noqa: E402
from firefly.core import KeyEvent, Invalidation  # noqa: E402
from views.common.input_method import InputMethodView  # noqa: E402
from firefly.input import InputService  # noqa: E402
from firefly.input_method.session import InputMethodSession  # noqa: E402
from firefly.native import NativeRenderer  # noqa: E402
from firefly.rendering import RetainedHost  # noqa: E402
from firefly.core.surface import RGB565Surface  # noqa: E402
from firefly.input_method.layout import (INPUT_DEFAULT_TEXT, INPUT_DEFAULT_COMPOSITION,
    INPUT_DEFAULT_CANDIDATES, INPUT_DEFAULT_SELECTED, candidate_window)  # noqa: E402


def demo_search(letters):
    table = {
        'm': (('米', 'mi'),),
        'n': (('你', 'ni'), ('嗯', 'n')),
        'ni': (('你', 'ni'), ('米', 'mi'), ('泥', 'ni'), ('你好', 'ni hao')),
        'mi': (('米', 'mi'), ('你', 'ni'), ('谜', 'mi')),
        'nihao': (('你好', 'ni hao'), ('你', 'ni')),
        'hao': (('好', 'hao'), ('高', 'gao')),
    }
    return table.get(letters, ())


class ScriptedKeyboard:
    def __init__(self):
        self.polls = []
        self.times = []
        self.closed = 0

    def poll(self, now_ms=None):
        self.times.append(now_ms)
        if not self.polls:
            return []
        return self.polls.pop(0)

    def close(self):
        self.closed += 1


class RecordingDisplay:
    def __init__(self):
        self.calls = []

    def show(self, surface):
        self.calls.append(("show", 0, 0, surface.width, surface.height, bytes(surface.pixels)))

    def show_region(self, surface, x, y):
        self.calls.append(("region", x, y, surface.width, surface.height, bytes(surface.pixels)))


def full_frame(root, backend):
    surface = RGB565Surface(320, 240)
    NativeRenderer(backend).render(root, surface)
    return bytes(surface.pixels)


def snapshot(app):
    keyboard = getattr(app, 'keyboard', None) or app.t9.keyboard
    indicators = app.indicators() if callable(app.indicators) else app.indicators
    return (app.text, app.cursor, app.scroll_top, app.composition,
            tuple(app.candidates), app.selected_index, tuple(indicators),
            keyboard.pending_digit, keyboard.alpha, keyboard.language)


class EditorHostTests(unittest.TestCase):
    def setUp(self):
        self.backend = native_host.HostNativeModule()
        self.keyboard = ScriptedKeyboard()
        self.display = RecordingDisplay()
        self.dispatcher = Dispatcher(clock=lambda: 0)
        self.service = InputService(self.keyboard)
        self.session = None
        self.view = None
        self.host = None

    def make(self, text="", composition="", candidates=(), selected_index=None,
             page_name="输入法", parent="Parent", time_text="--:--", colon=True,
             t9_service=None):
        self.session = InputMethodSession(
            text=text, cursor=len(text), composition=composition,
            candidates=candidates, selected_index=selected_index,
            page_name=page_name, t9_search=demo_search, service=t9_service)
        self.view = InputMethodView(self.session, clock_text=time_text,
                                    colon_visible=colon, parent_page_name=parent,
                                    input_service=self.service)
        self.host = RetainedHost(self.view, NativeRenderer(self.backend), self.display,
                                 dispatcher=self.dispatcher)
        self.service.set_key_handler(self.view.handle_key)
        return self.view

    def tearDown(self):
        if self.host is not None:
            self.host.dispose()

    def press(self, key, now):
        self.keyboard.polls.append([KeyEvent(key)])
        self.service.pump(now)
        return self.host.flush(now)

    def assert_frame(self):
        # Compare the incrementally presented frame with a fresh full paint of
        # the same retained tree.  This catches stale pixels without relying on
        # the retired immediate renderer as an oracle.
        expected = full_frame(self.view, self.backend)
        actual = bytes(self.host.surface.pixels)
        self.assertEqual(actual, expected)
        return actual

    def assert_recent_region_calls_match(self, frame, start):
        # Old calls belonged to older frames.  At presentation time a region
        # must equal the corresponding crop of the then-current full frame.
        for call in self.display.calls[start:]:
            kind, x, y, width, height, pixels = call
            if kind == "show":
                self.assertEqual((x, y, width, height), (0, 0, 320, 240))
                expected = frame
            else:
                expected = bytearray()
                for row in range(y, y + height):
                    at = (row * 320 + x) * 2
                    expected.extend(frame[at:at + width * 2])
                expected = bytes(expected)
            self.assertEqual(pixels, expected)

    def test_default_sample_and_empty_editor_match_legacy_frames(self):
        view = self.make(text=INPUT_DEFAULT_TEXT, composition=INPUT_DEFAULT_COMPOSITION,
                         candidates=INPUT_DEFAULT_CANDIDATES,
                         selected_index=INPUT_DEFAULT_SELECTED)
        self.host.flush(1000)
        first = self.assert_frame()
        self.assertEqual(hashlib.sha256(first).hexdigest(),
                         "1551e2f4686bf6bb29710da5a1c4a4e1681bd46a699e7e22ce07ef7669c17247")
        self.assertEqual(len(self.display.calls), 1)
        self.assertEqual(self.display.calls[0][:4], ("show", 0, 0, 320))
        view.dispose()
        self.host.dispose()
        self.session = None; self.view = None; self.host = None
        self.backend = native_host.HostNativeModule()
        self.keyboard = ScriptedKeyboard(); self.display = RecordingDisplay()
        self.dispatcher = Dispatcher(clock=lambda: 0)
        self.service = InputService(self.keyboard)
        self.make()
        self.host.flush(2000)
        empty = self.assert_frame()
        self.assertEqual(hashlib.sha256(empty).hexdigest(),
                         "e67087daf807b5a38dbd1f39a32a8b0619f999c17c5385e18fb326c4cad1426e")

    def test_multi_tap_timeout_repaints_without_rebuild_and_next_key_inserts(self):
        view = self.make()
        self.host.flush(1000)
        line = view._line_controls[0]
        self.press(KeyKind.ALPHA, 1010)
        self.assertEqual(self.session.indicators(), ("english", "alpha"))
        before = self.assert_frame()
        calls = len(self.display.calls)
        self.press(KeyKind.DIGIT_8, 1020)
        self.assertEqual(self.session.text, "a")
        self.assertEqual(self.session.t9.keyboard.pending_digit, '8')
        self.assertEqual(self.display.calls[-1][:5], ("region", 8, 32, 304, 23))
        self.assertEqual(self.host.last_present_reason, "region")
        frame = self.assert_frame()
        self.assert_recent_region_calls_match(frame, len(self.display.calls) - 1)
        self.assertTrue(self.service.pump(1600) == 0)
        self.assertTrue(self.host._dirty.pending)
        self.assertIsNone(self.session.t9.keyboard.pending_digit)
        self.assertEqual(len(self.display.calls), calls + 1)
        renders = self.host.render_count
        layouts = self.host.layout_count
        self.host.flush(1600)
        self.assertIn("region", [c[0] for c in self.display.calls[calls + 1:]])
        self.assertEqual(self.host.render_count, renders + 1)
        self.assertEqual(self.host.layout_count, layouts)
        frame = self.assert_frame()
        self.assert_recent_region_calls_match(frame, calls + 1)
        self.press(KeyKind.DIGIT_8, 1610)
        self.assertEqual(self.session.text, "aa")
        self.assert_frame()
        self.press(KeyKind.DIGIT_8, 1620)
        self.assertEqual(self.session.text, "ab")
        self.assert_frame()
        self.assertIs(view.children[0].children[0], view.status)
        self.assertIn(line, view._body.children)
        view.dispose()
        self.assertIsNone(view._tick_subscription)
        self.assertEqual(len(self.service._ticks), 0)
        self.assertEqual(self.session._subscriptions, [])
        self.assertTrue(self.session._disposed)
        self.assertIsNone(view.session)
        self.assertEqual(view.children, [])
        calls = len(self.display.calls); renders = self.host.render_count
        self.service.pump(3000); self.host.flush(3000)
        # No tick reached the session after disposal, so expiry did not run.
        self.assertEqual(self.session.t9.keyboard.pending_digit, '8')
        self.assertEqual(len(self.display.calls), calls)
        self.assertEqual(self.host.render_count, renders)

    def test_candidate_strip_cycles_confirms_and_keeps_controls(self):
        view = self.make(candidates=INPUT_DEFAULT_CANDIDATES,
                         selected_index=INPUT_DEFAULT_SELECTED)
        self.host.flush(1000)
        strip = view._candidate_strip
        status = view.status
        self.assert_frame()
        for step in (1, -1, 1):
            self.press(KeyKind.RIGHT if step > 0 else KeyKind.LEFT, 1100)
            self.assertEqual(self.assert_frame(), self.assert_frame())
            expected = candidate_window(tuple(self.session.candidates), self.session.selected_index)
            self.assertEqual([(c.label.value, c.selected.value) for c in strip.children],
                             [(label, index == self.session.selected_index) for index, label, x, w in expected])
            self.assertIs(view.children[0].children[0], status)
            self.assertIs(view._candidate_strip, strip)
        chosen = self.session.candidates[self.session.selected_index]
        self.press(KeyKind.OK, 1200)
        self.assertEqual(self.session.text, chosen)
        self.assertEqual(strip.children, [])
        self.assert_frame()

    def test_chinese_candidates_select_insert_and_detach(self):
        view = self.make()
        self.host.flush(1000)
        for key, now in ((KeyKind.ALPHA, 1010), (KeyKind.DIGIT_7, 1020),
                         (KeyKind.DIGIT_6, 1030), (KeyKind.DIGIT_6, 1040),
                         (KeyKind.DIGIT_4, 1050), (KeyKind.DIGIT_4, 1060),
                         (KeyKind.DIGIT_4, 1070)):
            self.press(key, now)
        self.assertEqual(self.session.indicators(), ("chinese", "alpha"))
        self.assertEqual(self.session.composition, "ni")
        # The baked font filters out the other exact-reading candidate.
        self.assertEqual(tuple(self.session.candidates), ("你",))
        self.assertEqual(self.session.selected_index, 0)
        strip = view._candidate_strip
        expected = candidate_window(tuple(self.session.candidates), self.session.selected_index)
        self.assertEqual(len(strip.children), len(expected))
        self.assertEqual([(c.label.value, c.selected.value) for c in strip.children],
                         [(label, index == self.session.selected_index) for index, label, x, w in expected])
        self.assert_frame()
        chosen = self.session.candidates[self.session.selected_index]
        self.press(KeyKind.OK, 1200)
        self.assertEqual(self.session.text, chosen)
        self.assertEqual(self.session.composition, "")
        self.assertEqual(tuple(self.session.candidates), ())
        self.assertEqual(strip.children, [])
        self.assert_frame()
        view.dispose()
        self.assertEqual(len(self.service._ticks), 0)
        self.assertEqual(self.session._subscriptions, [])
        self.assertTrue(self.session._disposed)


class EditorStateTests(unittest.TestCase):
    def test_english_multitap_editing_shift_and_newline(self):
        session = InputMethodSession(text='', composition='', candidates=(), t9_search=demo_search)
        self.assertTrue(session.handle_key('alpha', 10))
        for now in (20, 30, 40, 50):
            self.assertTrue(session.handle_key('digit8', now))
        self.assertEqual((session.text, session.cursor), ('a', 1))
        self.assertEqual(session.t9.keyboard.pending_digit, '8')
        self.assertTrue(session.handle_key('right', 60))
        self.assertEqual(session.cursor, 1)
        self.assertTrue(session.handle_key('left', 70))
        self.assertEqual(session.cursor, 0)
        self.assertTrue(session.handle_key('shift', 100))
        self.assertTrue(session.handle_key('digit4', 110))
        self.assertEqual(session.text, 'Ga')
        self.assertTrue(session.handle_key('digit4', 120))
        self.assertEqual(session.text, 'Ha')
        self.assertTrue(session.handle_key('del', 130))
        self.assertEqual((session.text, session.cursor), ('a', 0))
        self.assertTrue(session.handle_key('digit6', 140))
        self.assertTrue(session.handle_key('digit6', 150))
        self.assertEqual(session.text, 'Na')
        self.assertTrue(session.handle_key('exe', 160))
        self.assertEqual((session.text, session.cursor), ('N\na', 2))
        self.assertTrue(session.handle_key('digit8', 700))
        self.assertEqual(session.text, 'N\nAa')
        self.assertTrue(session.handle_key('digit8', 710))
        self.assertEqual(session.text, 'N\nBa')
        self.assertTrue(session.handle_key('left', 720))
        self.assertEqual(session.cursor, 2)
        self.assertTrue(session.handle_key('ac', 740))
        self.assertEqual((session.text, session.cursor), ('', 0))
        self.assertEqual(session.t9.keyboard.pending_digit, None)

    def test_chinese_candidates_confirm_edit_and_expire_idle_multitap(self):
        session = InputMethodSession(text='', composition='', candidates=(), t9_search=demo_search)
        self.assertTrue(session.handle_key('alpha', 10))
        self.assertTrue(session.handle_key('digit7', 20))
        for now, key in zip((30, 40, 50, 60, 70), ('digit6', 'digit6', 'digit4', 'digit4', 'digit4')):
            self.assertTrue(session.handle_key(key, now))
        self.assertEqual(session.composition, 'ni')
        self.assertEqual(tuple(session.candidates), ('你',))
        self.assertEqual(session.indicators(), ('chinese', 'alpha'))
        self.assertTrue(session.handle_key('right', 80))
        self.assertEqual(session.selected_index, 0)
        self.assertTrue(session.handle_key('left', 90))
        self.assertTrue(session.handle_key('exe', 100))
        self.assertEqual((session.text, session.cursor, session.composition), ('你', 1, ''))
        self.assertEqual(tuple(session.candidates), ())
        self.assertTrue(session.handle_key('del', 110))
        self.assertEqual(session.text, '')
        for now, key in ((120, 'digit6'), (130, 'digit6'), (140, 'digit4'), (150, 'digit4'), (160, 'digit4')):
            self.assertTrue(session.handle_key(key, now))
        self.assertEqual(tuple(session.candidates), ('你',))
        self.assertTrue(session.handle_key('ok', 170))
        self.assertEqual(session.text, '你')
        self.assertEqual(session.composition, '')
        self.assertTrue(session.handle_key('digit8', 180))
        self.assertEqual((session.text, session.composition), ('你', 'a'))
        self.assertEqual(session.t9.keyboard.pending_digit, '8')
        self.assertTrue(session.tick(700))
        self.assertIsNone(session.t9.keyboard.pending_digit)
        self.assertEqual(session.text, '你')
        self.assertFalse(session.tick(710))

if __name__ == "__main__":
    unittest.main(verbosity=2)