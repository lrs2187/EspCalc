#!/usr/bin/env python3
"""Host tests for the first retained calculator page and its key mapping."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(HERE))

import native_host  # noqa: E402
from app import EspCalcApp  # noqa: E402
from calc.session import MODE_EDIT, MODE_RESULT  # noqa: E402
from firefly import themes as theme  # noqa: E402
from firefly.constants import KeyKind  # noqa: E402
from firefly.controls import FocusWrapper, NavigationView  # noqa: E402
from firefly.controls.basic import measure_text  # noqa: E402
from firefly.core import FocusManager, KeyEvent  # noqa: E402
from firefly.core.control import flatten_controls  # noqa: E402
from firefly.native import NativeRenderer  # noqa: E402
from firefly.native.scene import compile_node_clips  # noqa: E402
from firefly.platform.espcalc import EspCalcKeyboard  # noqa: E402
from views.calculator import (  # noqa: E402
    CARET_END_MARGIN, CARET_HEIGHT, CARET_TOP, CARET_WIDTH, CONTENT_HEIGHT,
    CONTENT_WIDTH, EXPRESSION_TOP, EXPRESSION_WIDTH, FONT, PAGE_MARGIN,
    RESULT_TOP, STATUS_INDICATORS, CalculatorView)
from views.common.message_box import MessageBoxView  # noqa: E402
from views.home import build_home  # noqa: E402

DIGIT_KEYS = {
    "0": KeyKind.DIGIT_0, "1": KeyKind.DIGIT_1, "2": KeyKind.DIGIT_2,
    "3": KeyKind.DIGIT_3, "4": KeyKind.DIGIT_4, "5": KeyKind.DIGIT_5,
    "6": KeyKind.DIGIT_6, "7": KeyKind.DIGIT_7, "8": KeyKind.DIGIT_8,
    "9": KeyKind.DIGIT_9,
}
PLACEHOLDER_KEYS = (
    KeyKind.SHIFT, KeyKind.ALPHA, KeyKind.SETTINGS, KeyKind.MENU,
    KeyKind.VAR, KeyKind.FUNC, KeyKind.CATALOG, KeyKind.TOOLS,
    KeyKind.INTEGRAL, KeyKind.X, KeyKind.FRAC, KeyKind.SQRT, KeyKind.POW,
    KeyKind.SQUARE, KeyKind.LOG, KeyKind.SIN, KeyKind.COS, KeyKind.TAN,
    KeyKind.EXP10, KeyKind.FORMAT,
)


class CalculatorViewTests(unittest.TestCase):
    def setUp(self):
        self.fm = FocusManager()
        self.root = FocusWrapper(self.fm)
        self.nav = NavigationView(self.fm)
        self.root.add(self.nav)
        self.home = build_home("19:42")
        self.nav.push(self.home, initial_focus=self.home.buttons[0])
        self.addCleanup(self.cleanup)
        self.assertEqual(self.fm.focused, self.home.buttons[0])
        self.assertTrue(self.press(KeyKind.OK, 1))
        self.view = self.nav.current
        self.assertIsInstance(self.view, CalculatorView)
        self.assertIs(self.nav.depth, 2)
        self.assertIsNone(self.fm.focused)

    def cleanup(self):
        self.root.dispose()

    def press(self, key, now=10):
        return self.fm.handle_key(KeyEvent(key), now)

    def type_digits(self, text):
        for ch in text:
            self.assertTrue(self.press(DIGIT_KEYS[ch]))

    def arrange(self, control=None):
        control = self.view if control is None else control
        control.measure(320, 240)
        control.arrange(0, 0, 320, 240)
        return control

    def evaluate_1_plus_2(self):
        self.type_digits("1")
        self.assertTrue(self.press(KeyKind.ADD))
        self.type_digits("2")
        self.assertTrue(self.press(KeyKind.EXE))

    def test_figma_layout_status_icons_and_dimmed_history_flags(self):
        self.arrange()
        view = self.view
        self.assertEqual(view.title, "计算器")
        self.assertEqual((CONTENT_WIDTH, CONTENT_HEIGHT), (320, 216))
        self.assertEqual((PAGE_MARGIN, EXPRESSION_TOP, RESULT_TOP), (8, 8, 185))
        self.assertEqual(view.status.page_name, "计算器")
        self.assertTrue(view.status.show_back)
        self.assertEqual(view.status.parent_page_name, "主页")
        self.assertEqual(tuple(view.status.bounds), (0, 0, 320, 24))
        # Figma: 304x177 expression slot at (8,8) in the 320x216 content
        # slot, i.e. absolute (8,32) under the 24 px status bar.
        self.assertEqual(tuple(view.viewport.bounds), (8, 32, 304, 177))
        self.assertEqual(tuple(view.expression.bounds)[:2], (8, 32))
        self.assertEqual(tuple(view.caret.bounds), (8, 35, 1, 18))
        self.assertEqual((CARET_TOP, CARET_HEIGHT, CARET_WIDTH, CARET_END_MARGIN),
                         (3, 18, 1, 1))
        self.assertEqual(tuple(view.result.bounds), (8, 209, 304, 23))
        self.assertEqual((view.expression.font, view.result.font), (FONT, FONT))
        self.assertEqual((FONT, view.result.align), ("regular16", "right"))
        self.assertEqual((view.expression.text.value, view.result.text.value),
                         ("", ""))
        bar = view.status
        self.assertEqual(bar._indicators, STATUS_INDICATORS)
        self.assertEqual(bar._indicators, ("has_up", "has_down", "shift", "alpha"))
        self.assertEqual(bar._dimmed, ("has_up", "has_down"))
        self.assertEqual(tuple(bar._status_slot.bounds), (201, 0, 70, 24))
        self.assertEqual(len(bar._aux), 4)
        self.assertEqual([control.glyph for control in bar._aux],
                         ["has_up", "has_down", "shift", "alpha"])
        dimmed = theme.blend("on-surface-variant", "surface-variant", 97)
        full = theme.color("on-surface-variant")
        self.assertEqual([control.color.value for control in bar._aux],
                         [dimmed, dimmed, full, full])

    def test_main_layer_keys_edit_and_evaluate_with_all_operators(self):
        # 1.5 + (2 x -3) = -4.5: dot, parentheses, mul/div, NEG and unary minus.
        self.type_digits("1")
        self.assertTrue(self.press(KeyKind.DOT))
        self.type_digits("5")
        self.assertTrue(self.press(KeyKind.ADD))
        self.assertTrue(self.press(KeyKind.LPAREN))
        self.type_digits("2")
        self.assertTrue(self.press(KeyKind.MUL))
        self.assertTrue(self.press(KeyKind.NEG))
        self.type_digits("3")
        self.assertTrue(self.press(KeyKind.RPAREN))
        self.assertEqual(self.view.expression.text.value, "1.5+(2×-3)")
        self.assertTrue(self.press(KeyKind.EXE))
        self.assertEqual(self.view.result.text.value, "-4.5")
        self.assertEqual(self.view.session.mode, MODE_RESULT)
        # AC clears both lines but keeps Ans; the ANS key inserts it.
        self.assertTrue(self.press(KeyKind.AC))
        self.assertEqual((self.view.expression.text.value,
                          self.view.result.text.value), ("", ""))
        self.assertTrue(self.press(KeyKind.ANS))
        self.assertEqual(self.view.expression.text.value, "Ans")
        self.assertTrue(self.press(KeyKind.OK))
        self.assertEqual(self.view.result.text.value, "-4.5")
        # Division is mapped too: Ans / 2 = -2.25.
        self.assertTrue(self.press(KeyKind.DIV))
        self.type_digits("2")
        self.assertEqual(self.view.expression.text.value, "Ans÷2")
        self.assertTrue(self.press(KeyKind.EXE))
        self.assertEqual(self.view.result.text.value, "-2.25")

    def test_result_mode_operator_continues_from_ans(self):
        self.evaluate_1_plus_2()
        self.assertEqual(self.view.result.text.value, "3")
        self.assertTrue(self.press(KeyKind.MUL))
        self.assertEqual(self.view.expression.text.value, "Ans×")
        self.assertEqual(self.view.result.text.value, "")
        self.assertEqual(self.view.session.mode, MODE_EDIT)
        self.type_digits("4")
        self.assertTrue(self.press(KeyKind.EXE))
        self.assertEqual(self.view.expression.text.value, "Ans×4")
        self.assertEqual(self.view.result.text.value, "12")
        # A digit after a result starts a fresh expression.
        self.type_digits("5")
        self.assertEqual(self.view.expression.text.value, "5")
        self.assertEqual(self.view.result.text.value, "")

    def test_del_ac_and_cursor_keys_edit_at_atom_granularity(self):
        self.type_digits("12")
        self.assertTrue(self.press(KeyKind.ADD))
        self.type_digits("3")
        self.assertEqual(self.view.expression.text.value, "12+3")
        self.assertTrue(self.press(KeyKind.LEFT))
        self.assertEqual(self.view.session.cursor, 3)
        self.assertTrue(self.press(KeyKind.RIGHT))
        self.assertEqual(self.view.session.cursor, 4)
        # PageUp/PageDown are claimed by the page (not four arrows).
        self.assertTrue(self.press(KeyKind.PAGE_UP))
        self.assertEqual(self.view.session.cursor, 0)
        self.type_digits("9")
        self.assertEqual(self.view.expression.text.value, "912+3")
        self.assertTrue(self.press(KeyKind.PAGE_DOWN))
        self.assertEqual(self.view.session.cursor, len("912+3"))
        self.assertTrue(self.press(KeyKind.DEL))
        self.assertEqual(self.view.expression.text.value, "912+")
        self.assertTrue(self.press(KeyKind.AC))
        self.assertEqual(self.view.expression.text.value, "")

    def test_history_browse_restores_draft_and_updates_has_up_has_down(self):
        bar = self.view.status
        dim = theme.blend("on-surface-variant", "surface-variant", 97)
        full = theme.color("on-surface-variant")
        self.assertEqual(bar._dimmed, ("has_up", "has_down"))
        self.evaluate_1_plus_2()
        # Fresh result: older history is reachable, newer is not.
        self.assertEqual(bar._dimmed, ("has_down",))
        self.assertEqual((bar._aux[0].color.value, bar._aux[1].color.value),
                         (full, dim))
        self.assertTrue(self.press(KeyKind.AC))
        self.type_digits("3")
        self.assertTrue(self.press(KeyKind.ADD))
        self.type_digits("4")
        self.assertTrue(self.press(KeyKind.EXE))
        self.assertEqual(self.view.result.text.value, "7")
        self.assertEqual(bar._dimmed, ("has_down",))
        # First UP: newest history (3+4); both directions now possible.
        self.assertTrue(self.press(KeyKind.UP))
        self.assertEqual(self.view.expression.text.value, "3+4")
        self.assertEqual(self.view.result.text.value, "")
        self.assertEqual(self.view.session.mode, MODE_EDIT)
        self.assertEqual(bar._dimmed, ())
        self.assertEqual([c.color.value for c in bar._aux[:2]], [full, full])
        # Second UP: oldest (1+2); nothing older remains.
        self.assertTrue(self.press(KeyKind.UP))
        self.assertEqual(self.view.expression.text.value, "1+2")
        self.assertEqual(bar._dimmed, ("has_up",))
        self.assertEqual((bar._aux[0].color.value, bar._aux[1].color.value),
                         (dim, full))
        # UP at the oldest entry is consumed but changes nothing.
        self.assertTrue(self.press(KeyKind.UP))
        self.assertEqual(self.view.expression.text.value, "1+2")
        self.assertEqual(bar._dimmed, ("has_up",))
        self.assertTrue(self.press(KeyKind.DOWN))
        self.assertEqual(self.view.expression.text.value, "3+4")
        self.assertEqual(bar._dimmed, ())
        # DOWN past the newest restores the draft and ends history browsing.
        self.assertTrue(self.press(KeyKind.DOWN))
        self.assertEqual(self.view.expression.text.value, "3+4")
        self.assertEqual(self.view.session.mode, MODE_EDIT)
        self.assertEqual(bar._dimmed, ("has_down",))
        self.assertFalse(self.view.session.can_history_next())

    def test_placeholder_keys_are_ignored_without_changing_state(self):
        self.type_digits("1")
        self.assertTrue(self.press(KeyKind.ADD))
        self.type_digits("2")
        before = (self.view.session.text, self.view.session.cursor,
                  self.view.result.text.value, self.view.session.mode)
        for key in PLACEHOLDER_KEYS:
            with self.subTest(key=key):
                self.assertFalse(self.press(key))
                self.assertEqual((self.view.session.text, self.view.session.cursor,
                                  self.view.result.text.value, self.view.session.mode),
                                 before)
        self.assertIs(self.nav.current, self.view)
        self.assertEqual(self.nav.depth, 2)

    def test_error_result_renders_and_editing_can_fix_expression(self):
        # Implicit multiplication is not in the linear grammar yet: EXE
        # must show the baked error copy instead of raising, keep the buffer
        # and put the caret on the offending atom.  This also exercises the
        # regular16 baked subset without any installed TTF runtime.
        self.type_digits("2")
        self.assertTrue(self.press(KeyKind.LPAREN))
        self.type_digits("9")
        self.assertTrue(self.press(KeyKind.ADD))
        self.type_digits("6")
        self.assertTrue(self.press(KeyKind.RPAREN))
        self.assertTrue(self.press(KeyKind.EXE))
        self.assertEqual(self.view.expression.text.value, "2(9+6)")
        self.assertEqual(self.view.result.text.value, "语法错误")
        self.assertEqual(self.view.session.mode, MODE_EDIT)
        self.assertEqual(self.view.session.cursor, 1)
        self.assertEqual(self.view.session.history, [])
        self.arrange()
        self.assertEqual(tuple(self.view.result.bounds), (8, 209, 304, 23))
        # Inserting the missing multiplication sign at the caret fixes it.
        self.assertTrue(self.press(KeyKind.MUL))
        self.assertEqual(self.view.expression.text.value, "2×(9+6)")
        self.assertEqual(self.view.result.text.value, "")
        self.assertTrue(self.press(KeyKind.EXE))
        self.assertEqual(self.view.result.text.value, "30")
        # Other error messages must render from the same baked subset too.
        self.assertTrue(self.press(KeyKind.AC))
        self.type_digits("1")
        self.assertTrue(self.press(KeyKind.DIV))
        self.type_digits("0")
        self.assertTrue(self.press(KeyKind.EXE))
        self.assertEqual(self.view.result.text.value, "除数不能为零")
        self.arrange()
        self.assertTrue(self.press(KeyKind.EXE))
        self.assertEqual(self.view.result.text.value, "除数不能为零")
        self.assertTrue(self.press(KeyKind.AC))
        self.assertTrue(self.press(KeyKind.ANS))
        self.assertEqual(self.view.expression.text.value, "Ans")
        # Ans still holds the last successful value (30), then define a new
        # clean calculator to exercise the undefined message.
        self.assertTrue(self.press(KeyKind.EXE))
        self.assertEqual(self.view.result.text.value, "30")
        self.assertTrue(self.press(KeyKind.AC))
        fresh = CalculatorView()
        self.addCleanup(fresh.dispose)
        fresh.handle_key(KeyEvent(KeyKind.ANS), 1)
        fresh.handle_key(KeyEvent(KeyKind.EXE), 2)
        self.assertEqual(fresh.result.text.value, "Ans 未定义")
        fresh.measure(320, 240)
        fresh.arrange(0, 0, 320, 240)

    def test_long_expression_scrolls_and_clips_to_the_expression_slot(self):
        # Twenty copies of 1+ makes the text wider than the 304 px slot.
        for index in range(20):
            self.type_digits("1")
            self.assertTrue(self.press(KeyKind.ADD))
        self.type_digits("2")
        self.arrange()
        view = self.view
        text = view.session.text
        caret_x = measure_text(text, FONT)
        self.assertGreater(caret_x, EXPRESSION_WIDTH)
        scroll = caret_x - (EXPRESSION_WIDTH - CARET_END_MARGIN)
        self.assertEqual(tuple(view.expression.bounds),
                         (8 - scroll, 32, measure_text(text, FONT), 23))
        self.assertEqual(tuple(view.caret.bounds),
                         (8 + caret_x - scroll, 35, 1, 18))
        self.assertEqual(view.caret.bounds[0] + view.caret.bounds[2], 312)
        # Home brings the caret (and the scrolled text) back to the left edge.
        self.assertTrue(self.press(KeyKind.PAGE_UP))
        self.arrange()
        self.assertEqual(tuple(view.expression.bounds)[:2], (8, 32))
        self.assertEqual(tuple(view.caret.bounds), (8, 35, 1, 18))
        # The native scene clips text and caret to the expression viewport.
        controls = flatten_controls(view)
        clips = compile_node_clips(view, 320, 240)
        clip_for = {id(control): clip for control, clip in zip(controls, clips)}
        slot = (8, 32, 304, 177)
        self.assertEqual(clip_for[id(view.viewport)], slot)
        self.assertEqual(clip_for[id(view.expression)], slot)
        self.assertEqual(clip_for[id(view.caret)], slot)
        self.assertNotEqual(clip_for[id(view.result)], slot)
        # Layout is stable when the page is arranged again after editing.
        self.arrange()
        self.assertEqual(tuple(view.caret.bounds), (8, 35, 1, 18))

    def test_back_on_clean_page_returns_to_home_without_a_dialog(self):
        view = self.view
        self.assertTrue(self.press(KeyKind.BACK))
        self.assertIs(self.nav.current, self.home)
        self.assertEqual(self.nav.depth, 1)
        self.assertIs(self.fm.focused, self.home.buttons[0])
        self.assertTrue(view._disposed)

    def test_back_with_history_confirms_and_can_cancel_or_return(self):
        self.evaluate_1_plus_2()
        view = self.view
        self.assertTrue(self.press(KeyKind.BACK))
        dialog = self.nav.current
        self.assertIsInstance(dialog, MessageBoxView)
        self.assertEqual(self.nav.depth, 3)
        self.assertIs(view._dialog, dialog)
        self.assertEqual(dialog.header, "丢弃历史记录？")
        self.assertEqual(dialog.message, "返回主页将丢弃这些记录。")
        self.assertEqual((dialog.cancel_label, dialog.confirm_label),
                         ("取消", "丢弃并返回"))
        # Cancel is focused by default, so OK keeps the history.
        self.assertIs(self.fm.focused, dialog.cancel_button)
        self.assertTrue(self.press(KeyKind.OK))
        self.assertIs(self.nav.current, view)
        self.assertIsNone(self.fm.focused)
        self.assertIsNone(view._dialog)
        self.assertEqual(len(view.session.history), 1)
        self.assertEqual((view.expression.text.value, view.result.text.value),
                         ("1+2", "3"))
        # BACK on the dialog also cancels and forgets it, so a later BACK
        # opens a fresh prompt instead of being stuck.
        self.assertTrue(self.press(KeyKind.BACK))
        second = self.nav.current
        self.assertIsInstance(second, MessageBoxView)
        self.assertIsNot(second, dialog)
        self.assertIs(view._dialog, second)
        self.assertTrue(self.press(KeyKind.BACK))
        self.assertIs(self.nav.current, view)
        self.assertIsNone(view._dialog)
        self.assertEqual(len(view.session.history), 1)
        # Move focus to the primary action and confirm with OK.
        self.assertTrue(self.press(KeyKind.BACK))
        third = self.nav.current
        self.fm.focus_next(1)
        self.assertIs(self.fm.focused, third.confirm_button)
        self.assertTrue(self.press(KeyKind.OK))
        self.assertIs(self.nav.current, self.home)
        self.assertEqual(self.nav.depth, 1)
        self.assertIs(self.fm.focused, self.home.buttons[0])
        self.assertTrue(view._disposed)
        # Reopening gives a fresh calculator with no remembered history.
        self.assertTrue(self.press(KeyKind.OK))
        reopened = self.nav.current
        self.assertIsInstance(reopened, CalculatorView)
        self.assertIsNot(reopened, view)
        self.assertEqual(reopened.session.history, [])
        self.assertEqual(reopened.expression.text.value, "")


class RawFeed:
    """Poll batches with the same tuple shape as core.keyboard.MatrixKeyboard."""
    def __init__(self):
        self.polls = []
        self.times = []
        self.closed = 0

    def poll(self, now_ms=None):
        self.times.append(now_ms)
        return self.polls.pop(0) if self.polls else []

    def close(self):
        self.closed += 1


class RecordingDisplay:
    def __init__(self):
        self.calls = []

    def show(self, surface):
        self.calls.append(("full", surface.width, surface.height))

    def show_region(self, surface, x, y):
        self.calls.append(("region", x, y, surface.width, surface.height))


class CalculatorAppTests(unittest.TestCase):
    """End-to-end raw key tuples through the real app and native renderer."""
    def setUp(self):
        self.raw = RawFeed()
        self.display = RecordingDisplay()
        self.backend = native_host.HostNativeModule()
        self.app = EspCalcApp(EspCalcKeyboard(self.raw), self.display,
                              NativeRenderer(self.backend),
                              clock=lambda: 0, time_text="19:42")
        self.app.start()
        self.addCleanup(self.cleanup_app)
        self.pump(100)

    def cleanup_app(self):
        self.app.dispose()
        self.app.stop()

    def pump(self, now, *events):
        if events:
            self.raw.polls.append(list(events))
        self.app.pump(now)
        self.assertEqual(self.raw.times[-1], now)

    def test_raw_keys_open_calculator_edit_evaluate_and_return(self):
        self.pump(105, ("down", 0, 52, "exe"))
        calc = self.app.navigation.current
        self.assertIsInstance(calc, CalculatorView)
        self.assertEqual(self.app.navigation.depth, 2)
        # 7 + 2 EXE from the raw main-layer keys.
        self.pump(110, ("down", 0, 33, "digit7"),
                  ("down", 0, 46, "add"),
                  ("down", 0, 44, "digit2"),
                  ("down", 0, 52, "exe"))
        self.assertIs(self.app.navigation.current, calc)
        self.assertEqual(calc.expression.text.value, "7+2")
        self.assertEqual(calc.result.text.value, "9")
        self.assertEqual(calc.status._dimmed, ("has_down",))
        self.assertIn(("full", 320, 240), self.display.calls)
        # UP reaches history, then BACK asks before discarding it.
        self.pump(115, ("down", 0, 5, "up"))
        self.assertEqual(calc.expression.text.value, "7+2")
        self.assertEqual(calc.status._dimmed, ("has_up",))
        self.pump(120, ("down", 0, 10, "back"))
        self.assertIsInstance(self.app.navigation.current, MessageBoxView)
        self.assertEqual(self.app.navigation.depth, 3)
        # BACK on the prompt cancels; BACK again on the page prompts again;
        # DOWN then EXE confirms the primary action and returns Home.
        self.pump(125, ("down", 0, 10, "back"))
        self.assertIs(self.app.navigation.current, calc)
        self.pump(130, ("down", 0, 10, "back"))
        self.assertIsInstance(self.app.navigation.current, MessageBoxView)
        self.pump(135, ("down", 0, 12, "down"))
        dialog = self.app.navigation.current
        self.assertIs(self.app.focus_manager.focused, dialog.confirm_button)
        self.pump(140, ("down", 0, 52, "exe"))
        self.assertIs(self.app.navigation.current, self.app.home)
        self.assertEqual(self.app.navigation.depth, 1)

    def test_raw_syntax_error_renders_and_does_not_drop_the_page(self):
        self.pump(105, ("down", 0, 52, "exe"))
        calc = self.app.navigation.current
        self.assertIsInstance(calc, CalculatorView)
        # 2, (, 9, +, 6, ) EXE from the raw main-layer keys.
        self.pump(110, ("down", 0, 44, "digit2"),
                  ("down", 0, 31, "lparen"),
                  ("down", 0, 35, "digit9"),
                  ("down", 0, 46, "add"),
                  ("down", 0, 40, "digit6"),
                  ("down", 0, 32, "rparen"),
                  ("down", 0, 52, "exe"))
        self.assertIs(self.app.navigation.current, calc)
        self.assertEqual(self.app.navigation.depth, 2)
        self.assertEqual(calc.expression.text.value, "2(9+6)")
        self.assertEqual(calc.result.text.value, "语法错误")
        self.assertEqual(calc.session.mode, MODE_EDIT)
        self.assertEqual(calc.session.cursor, 1)
        self.assertEqual(calc.status._dimmed, ("has_up", "has_down"))
        self.assertIn(("full", 320, 240), self.display.calls)


if __name__ == "__main__":
    unittest.main()
