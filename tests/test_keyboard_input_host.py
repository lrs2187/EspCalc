#!/usr/bin/env python3
"""Host tests for the reusable multi-tap TextKeyboard engine."""
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from firefly.input_method.key_input import (ALPHA_GROUPS, LANGUAGE_CHINESE, LANGUAGE_ENGLISH, MULTI_TAP_TIMEOUT_MS, TextKeyboard)

GROUPS = {'1': 'pqrs', '2': 'tuv', '3': 'wxyz', '4': 'ghi', '5': 'jkl', '6': 'mno', '8': 'abc', '9': 'def'}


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




if __name__ == '__main__':
    unittest.main(verbosity=2)
