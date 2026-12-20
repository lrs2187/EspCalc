#!/usr/bin/env python3
"""Host tests for real physical-keyboard input in the generic editor.

Run with the bundled Pillow Python: python tests/test_keyboard_input_host.py
The native C renderer is unchanged by keyboard logic; the pure renderer and a
real Runtime + Navigator are used to check what the status bar and draft show.
"""
from pathlib import Path
import importlib.util
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from firefly_ui import Navigator, Runtime, render_tree, theme
from firefly_ui.key_input import (ALPHA_GROUPS, DIGIT_ROLES, LANGUAGE_CHINESE,
                                  LANGUAGE_ENGLISH, MULTI_TAP_TIMEOUT_MS, TextKeyboard)
from mini_apps.navigation import (CLEAR_CANCEL_LABEL, CLEAR_CONFIRM_LABEL, CLEAR_HEADER,
                                  CLEAR_MESSAGE, HomePage, InputMethodApp)

# core/__init__.py imports the LCD driver; load the pure mapping file directly.
_spec = importlib.util.spec_from_file_location("keyboard_mapping_under_test", str(ROOT / "src/core/keyboard.py"))
_keyboard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_keyboard)
KEY_ROLES, home_logical_key = _keyboard.KEY_ROLES, _keyboard.home_logical_key

# Board key numbers for the tests that press physical keys.
SHIFT, ALPHA, UP, RIGHT, BACK, OK, LEFT, DOWN, EXE = 3, 4, 5, 6, 9, 10, 11, 12, 52
DEL, AC = 36, 37
DIGIT = {1: 43, 2: 44, 3: 45, 4: 38, 5: 39, 6: 40, 7: 33, 8: 34, 9: 35, 0: 48}
GROUPS = {"1": "pqrs", "2": "tuv", "3": "wxyz", "4": "ghi", "5": "jkl",
          "6": "mno", "8": "abc", "9": "def"}


def find(root, key):
    if root.key == key:
        return root
    for child in getattr(root, "children", ()):
        found = find(child, key)
        if found is not None:
            return found
    return None


class FakeClock:
    def __init__(self):
        self.now = 0

    def __call__(self):
        return self.now


class EditorStack:
    def __init__(self, *, text="", composition="", candidates=(), selected_index=None, page_name="测试", clock=None, cursor=None):
        page = HomePage()
        self.runtime = Runtime(page.build("19:42"), 320, 240)
        self.nav = Navigator(self.runtime, "19:42", root=page, adopt=True)
        self.clock = FakeClock() if clock is None else clock
        self.method = InputMethodApp(text=text, composition=composition, candidates=candidates,
                                     selected_index=selected_index if selected_index is not None else 0,
                                     page_name=page_name, clock=self.clock, cursor=cursor)
        self.nav.push(self.method)
        self.depth = self.nav.depth

    def press(self, physical_key):
        self.clock.now += 10
        return self.nav.handle_key(home_logical_key(KEY_ROLES[physical_key]))

    def press_at(self, physical_key, now):
        self.clock.now = now
        return self.nav.handle_key(home_logical_key(KEY_ROLES[physical_key]))

    @property
    def status(self):
        return self.runtime.view.children[0]


class TextKeyboardEngineTests(unittest.TestCase):
    def test_normal_state_hides_all_indicators_and_both_latches_toggle(self):
        k = TextKeyboard()
        self.assertEqual(k.indicators, ())
        self.assertEqual(k.language, LANGUAGE_ENGLISH)
        self.assertEqual(k.press("shift", 0), ("mode",))
        self.assertEqual(k.indicators, ("shift",))
        self.assertEqual(k.press("alpha", 1), ("mode",))
        self.assertEqual(k.indicators, ("english", "shift", "alpha"))
        self.assertEqual(k.press("shift", 2), ("mode",))
        self.assertEqual(k.indicators, ("english", "alpha"))
        self.assertEqual(k.press("alpha", 3), ("mode",))
        self.assertEqual(k.indicators, ())
        self.assertEqual(k.language, LANGUAGE_ENGLISH)
        self.assertEqual(k.press("shift", 4), ("mode",))
        self.assertEqual(k.indicators, ("shift",))

    def test_default_english_mode_all_digits_are_plain_numbers(self):
        k = TextKeyboard()
        for digit in "0123456789":
            with self.subTest(digit=digit):
                self.assertEqual(k.press("digit" + digit, 100), ("insert", digit))
        self.assertEqual(k.language, LANGUAGE_ENGLISH)
        self.assertEqual(k.indicators, ())

    def test_alpha_digits_multi_tap_full_groups_and_wrap(self):
        for digit, letters in GROUPS.items():
            with self.subTest(digit=digit):
                k = TextKeyboard()
                k.press("alpha", 0)
                actions = [k.press("digit" + digit, 10 + i * 100) for i in range(len(letters) + 1)]
                self.assertEqual(actions, [("insert", letters[0])] + [("replace", ch) for ch in letters[1:] + letters[:1]])
                self.assertEqual(k.indicators, ("english", "alpha"))

    def test_nine_is_d_e_f_then_d_and_zero_stays_a_number(self):
        k = TextKeyboard()
        k.press("alpha", 0)
        self.assertEqual([k.press("digit9", 10 + i * 100) for i in range(4)],
                         [("insert", "d"), ("replace", "e"), ("replace", "f"), ("replace", "d")])
        self.assertEqual(k.press("digit0", 500), ("insert", "0"))
        self.assertEqual(k.press("digit9", 600), ("insert", "d"))

    def test_another_digit_clears_the_cycle_immediately(self):
        k = TextKeyboard()
        k.press("alpha", 0)
        self.assertEqual(k.press("digit9", 10), ("insert", "d"))
        self.assertEqual(k.press("digit8", 20), ("insert", "a"))
        self.assertEqual(k.press("digit9", 30), ("insert", "d"))
        self.assertEqual(k.press("digit9", 40), ("replace", "e"))

    def test_timeout_is_more_than_500ms_and_keeps_exact_boundary(self):
        self.assertEqual(MULTI_TAP_TIMEOUT_MS, 500)
        k = TextKeyboard()
        k.press("alpha", 0)
        self.assertEqual(k.press("digit9", 100), ("insert", "d"))
        self.assertFalse(k.expire(600))
        self.assertEqual(k.press("digit9", 600), ("replace", "e"))
        self.assertTrue(k.expire(1101))
        self.assertIsNone(k.pending_digit)
        self.assertEqual(k.press("digit9", 1102), ("insert", "d"))
        self.assertTrue(k.expire(1603))
        self.assertEqual(k.press("digit9", 1603), ("insert", "d"))

    def test_negative_or_invalid_time_and_role_are_validated(self):
        k = TextKeyboard()
        k.press("alpha", 0)
        k.press("digit9", 1000)
        with self.assertRaises(TypeError):
            k.expire(None)
        with self.assertRaises(TypeError):
            k.expire(True)
        self.assertTrue(k.expire(500))
        self.assertEqual(k.press("digit9", 499), ("insert", "d"))
        for bad in (None, 3, True):
            with self.assertRaises(TypeError):
                k.press(bad, 0)

    def test_non_digit_keys_clear_pending_and_keep_latches(self):
        for role in ("del", "ac", "shift", "left", "right", "unknown"):
            with self.subTest(role=role):
                k = TextKeyboard()
                k.press("alpha", 0)
                k.press("digit9", 100)
                k.press(role, 110)
                self.assertIsNone(k.pending_digit)
                self.assertEqual(k.press("digit9", 120), ("insert", "D" if role == "shift" else "d"))

    def test_alpha_seven_toggles_language_but_plain_seven_inserts_number(self):
        k = TextKeyboard()
        self.assertEqual(k.press("digit7", 0), ("insert", "7"))
        self.assertEqual(k.language, LANGUAGE_ENGLISH)
        k.press("alpha", 1)
        self.assertEqual(k.press("digit7", 2), ("language",))
        self.assertEqual(k.indicators, ("chinese", "alpha"))
        self.assertEqual(k.language, LANGUAGE_CHINESE)
        self.assertEqual(k.press("digit7", 3), ("language",))
        self.assertEqual(k.indicators, ("english", "alpha"))
        k.press("alpha", 4)
        self.assertEqual(k.indicators, ())
        self.assertEqual(k.press("digit7", 5), ("insert", "7"))
        self.assertEqual(k.language, LANGUAGE_ENGLISH)

    def test_shift_alpha_uppercases_and_reset_returns_to_default(self):
        k = TextKeyboard()
        k.press("shift", 0)
        k.press("alpha", 1)
        self.assertEqual(k.press("digit9", 2), ("insert", "D"))
        self.assertEqual(k.press("digit9", 3), ("replace", "E"))
        k.press("shift", 4)
        self.assertEqual(k.press("digit9", 5), ("insert", "d"))
        k.press("digit9", 6)
        k.reset()
        self.assertEqual((k.language, k.shift, k.alpha, k.indicators, k.pending_digit),
                         (LANGUAGE_ENGLISH, False, False, (), None))


class KeyboardIntegrationTests(unittest.TestCase):
    def test_all_twenty_three_physical_keys_map_directly_to_logical_roles(self):
        self.assertEqual(KEY_ROLES, {3: "shift", 4: "alpha", 5: "up", 6: "right", 9: "back",
                                      10: "ok", 11: "left", 12: "down", 33: "digit7", 34: "digit8",
                                      35: "digit9", 36: "del", 37: "ac", 38: "digit4", 39: "digit5",
                                      40: "digit6", 43: "digit1", 44: "digit2", 45: "digit3",
                                      48: "digit0", 52: "exe", 8: "page_up", 14: "page_down"})
        for physical, role in KEY_ROLES.items():
            self.assertEqual(home_logical_key(role), role)
        for unassigned in (1, 2, 7, 13, 15, 41, 42, 46, 49, 50, 51, 53):
            self.assertIsNone(KEY_ROLES.get(unassigned))
        self.assertTrue(set(DIGIT_ROLES).issubset(KEY_ROLES.values()))

    def test_field_editor_has_no_status_icons_until_alpha_or_shift_is_pressed(self):
        s = EditorStack()
        self.assertEqual(self.children(s), ["back", "page-name", "status-line", "clock"])
        self.assertEqual(s.status.indicators, ())
        self.assertEqual(s.status.parent_page_name, "主页")
        self.assertEqual((s.nav.titles, s.status.page_name), (("主页", "测试"), "测试"))
        s.press(SHIFT)
        self.assertEqual(self.children(s), ["back", "page-name", "status-line", "status-shift", "clock"])
        self.assertEqual((find(s.runtime.view, "status-shift").glyph, find(s.runtime.view, "status-shift").color),
                         ("shift", theme.STATUS_FOREGROUND))
        s.press(SHIFT)
        self.assertEqual(self.children(s), ["back", "page-name", "status-line", "clock"])
        s.press(ALPHA)
        self.assertEqual(self.children(s), ["back", "page-name", "status-line", "status-english", "status-alpha", "clock"])
        self.assertEqual((find(s.runtime.view, "status-english").content, find(s.runtime.view, "status-english").font),
                         ("英", "bold14"))
        s.press(SHIFT)
        self.assertEqual(self.children(s), ["back", "page-name", "status-line", "status-english", "status-shift", "status-alpha", "clock"])
        self.assertEqual(s.method.indicators, ("english", "shift", "alpha"))
        s.press(DIGIT[7])
        self.assertEqual(self.children(s), ["back", "page-name", "status-line", "status-chinese", "status-shift", "status-alpha", "clock"])
        self.assertEqual(find(s.runtime.view, "status-chinese").content, "中")
        self.assertEqual(s.method.text, "")
        s.press(SHIFT)
        s.press(ALPHA)
        self.assertEqual(self.children(s), ["back", "page-name", "status-line", "clock"])

    @staticmethod
    def children(stack):
        return [c.key for c in stack.status.children]

    def test_physical_keys_type_digits_multitap_uppercase_and_switch_cycles(self):
        s = EditorStack(clock=None)
        # Use explicit times so the assertion is independent of host speed.
        for digit in "0123456789":
            self.assertTrue(s.press_at(DIGIT[int(digit)], 100 + int(digit)))
        self.assertEqual(s.method.text, "0123456789")
        self.assertEqual(s.method.indicators, ())
        s.press_at(ALPHA, 200)
        self.assertEqual(s.method.indicators, ("english", "alpha"))
        s.press_at(SHIFT, 201)
        self.assertEqual(s.method.indicators, ("english", "shift", "alpha"))
        snapshots = []
        for at in (210, 220, 230, 240):
            self.assertTrue(s.press_at(DIGIT[9], at))
            snapshots.append(s.method.text)
        self.assertEqual(snapshots, ["0123456789D", "0123456789E", "0123456789F", "0123456789D"])
        # The fourth tap wraps back to the first letter in place, never appends.
        self.assertEqual((s.method.cursor, s.method.dirty), (11, True))
        self.assertEqual(s.nav.depth, s.depth)
        s.press_at(DIGIT[8], 300)
        self.assertEqual(s.method.text, "0123456789DA")
        s.press_at(DIGIT[8], 310)
        self.assertEqual(s.method.text, "0123456789DB")
        s.press_at(DIGIT[8], 320)
        s.press_at(DIGIT[8], 330)
        self.assertEqual(s.method.text, "0123456789DA")
        s.press_at(DIGIT[7], 400)
        self.assertEqual(s.method.indicators, ("chinese", "shift", "alpha"))
        self.assertEqual(s.method.text, "0123456789DA")
        s.press_at(DIGIT[7], 410)
        self.assertEqual(s.method.indicators, ("english", "shift", "alpha"))

    def test_timeout_redraws_nothing_but_next_tap_starts_a_new_letter(self):
        s = EditorStack(clock=None)
        s.press_at(ALPHA, 0)
        s.press_at(DIGIT[9], 100)
        self.assertEqual(s.method.text, "d")
        rev = s.runtime.revision
        s.clock.now = 500
        self.assertFalse(s.nav.tick())
        self.assertEqual((s.runtime.revision, s.method.keyboard.pending_digit), (rev, "9"))
        self.assertTrue(s.press_at(DIGIT[9], 590))
        self.assertEqual(s.method.text, "e")  # 490 ms after the tap: replace in place
        rev = s.runtime.revision
        s.clock.now = 1100
        self.assertTrue(s.nav.tick())  # 510 ms after the successful replacement
        self.assertEqual((s.runtime.revision, s.method.keyboard.pending_digit), (rev, None))
        self.assertFalse(s.nav.tick())  # expiry does not repeat
        s.press_at(DIGIT[9], 1152)
        self.assertEqual(s.method.text, "ed")  # new cycle: no in-place replace
        self.assertEqual(s.method.indicators, ("english", "alpha"))

    def test_exe_clears_pending_and_inserts_newline_while_del_removes_last_tapped_letter(self):
        s = EditorStack()
        s.press_at(ALPHA, 0)
        s.press_at(DIGIT[9], 1)
        s.press_at(EXE, 2)
        self.assertEqual((s.method.text, s.method.cursor), ("d\n", 2))
        s.press_at(DIGIT[9], 3)
        self.assertEqual(s.method.text, "d\nd")
        s.press_at(DEL, 4)
        self.assertEqual((s.method.text, s.method.cursor), ("d\n", 2))
        s.press_at(DIGIT[9], 5)
        self.assertEqual(s.method.text, "d\nd")  # DEL also ended the previous cycle

    def test_del_deletes_before_a_mid_draft_caret(self):
        s = EditorStack(text="abcd", cursor=2)
        self.assertTrue(s.press_at(DEL, 10))
        self.assertEqual((s.method.text, s.method.cursor), ("acd", 1))
        self.assertTrue(s.press_at(DEL, 20))
        self.assertEqual((s.method.text, s.method.cursor), ("cd", 0))
        rev = s.runtime.revision
        self.assertTrue(s.press_at(DEL, 30))
        self.assertEqual((s.method.text, s.method.cursor, s.runtime.revision), ("cd", 0, rev + 1))

    def test_ac_asks_before_clear_cancel_keeps_and_confirm_clears_in_place(self):
        s = EditorStack(clock=None)
        s.press_at(ALPHA, 0)
        s.press_at(DIGIT[8], 10)
        self.assertEqual(s.method.text, "a")
        s.press_at(AC, 30)
        self.assertEqual((s.nav.titles, s.nav.current.title, s.method.text),
                         (("主页", "测试", "消息"), "消息", "a"))
        dialog = s.nav.current
        self.assertEqual((dialog.header, dialog.message, dialog.cancel_label, dialog.confirm_label),
                         (CLEAR_HEADER, CLEAR_MESSAGE, CLEAR_CANCEL_LABEL, CLEAR_CONFIRM_LABEL))
        self.assertEqual(s.runtime.focused_key, "message-confirm")
        self.assertEqual(find(s.runtime.view, "page-name").content, "消息")
        self.assertEqual(find(s.runtime.view, "parent-page-name").content, "测试")
        s.press_at(LEFT, 40)
        self.assertEqual(s.runtime.focused_key, "message-cancel")
        self.assertTrue(s.press_at(OK, 50))
        self.assertIs(s.nav.current, s.method)
        self.assertEqual((s.method.text, s.runtime.last_action), ("a", "cancel"))
        s.press_at(AC, 60)
        self.assertIsNot(s.nav.current, s.method)
        self.assertTrue(s.press_at(OK, 70))
        self.assertIs(s.nav.current, s.method)
        self.assertEqual((s.nav.depth, s.method.text, s.method.cursor, s.runtime.last_action), (s.depth, "", 0, "confirm"))
        self.assertEqual((s.method.original_text, s.method.dirty), ("", False))
        # Clearing deletes the draft, not the active input mode.
        self.assertEqual((s.method.keyboard.alpha, s.method.keyboard.language), (True, LANGUAGE_ENGLISH))
        self.assertEqual(s.method.indicators, ("english", "alpha"))

    def test_ac_on_empty_editor_opens_nothing_and_back_cancels_prompt(self):
        s = EditorStack(text="a")
        s.press_at(AC, 10)
        self.assertEqual(s.nav.current.title, "消息")
        self.assertTrue(s.press_at(BACK, 20))
        self.assertIs(s.nav.current, s.method)
        self.assertEqual(s.method.text, "a")
        empty = EditorStack(text="")
        rev = empty.runtime.revision
        self.assertTrue(empty.press_at(AC, 10))
        self.assertIs(empty.nav.current, empty.method)
        self.assertEqual((empty.nav.depth, empty.runtime.revision), (empty.depth, rev + 1))

    def test_ac_also_clears_a_composition_only_draft_after_confirmation(self):
        s = EditorStack(text="", composition="ni", candidates=("你好",), selected_index=0)
        s.press_at(AC, 10)
        self.assertEqual(s.nav.current.title, "消息")
        self.assertTrue(s.press_at(OK, 20))
        self.assertIs(s.nav.current, s.method)
        self.assertEqual((s.method.text, s.method.composition, s.method.candidates, s.method.selected_index),
                         ("", "", (), None))
        self.assertEqual((s.method.indicators, s.method.dirty), ((), False))

    def test_discard_restores_original_draft_and_resets_keyboard_latches(self):
        s = EditorStack(text="ab", clock=None)
        s.press_at(SHIFT, 0)
        s.press_at(ALPHA, 1)
        s.press_at(DIGIT[9], 2)
        self.assertEqual((s.method.text, s.method.indicators), ("abD", ("english", "shift", "alpha")))
        s.press_at(BACK, 3)
        self.assertEqual(s.nav.current.title, "消息")
        self.assertEqual(find(s.runtime.view, "message-header").content, "放弃修改？")
        self.assertTrue(s.press_at(OK, 4))
        self.assertIsInstance(s.nav.current, HomePage)
        self.assertEqual(s.nav.depth, 1)
        self.assertEqual((s.method.text, s.method.cursor, s.method.dirty), ("ab", 2, False))
        self.assertEqual((s.method.indicators, s.method.keyboard.pending_digit), ((), None))
        self.assertEqual((s.method.keyboard.shift, s.method.keyboard.alpha, s.method.keyboard.language),
                         (False, False, LANGUAGE_ENGLISH))


if __name__ == "__main__":
    unittest.main(verbosity=2)
