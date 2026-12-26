#!/usr/bin/env python3
"""Host tests for manual multi-tap pinyin and exact-reading Chinese candidates."""
import hashlib
import importlib.util
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tests'))

from firefly.core import font as fonts
from firefly.input_method.key_input import ALPHA_GROUPS, T9_CODE_DIGITS, TextKeyboard, LANGUAGE_CHINESE
from firefly.input_method.session import InputMethodSession
from firefly.input_method.t9_service import T9Service
from firefly.input_method.t9_input import (PINYIN_JOIN, PINYIN_MAX_LETTERS, LETTER_DIGITS,
                                PinyinComposer, T9Composer, default_pinyin_search,
                                _pinyin_letters, _with_syllable_separators)


_spec = importlib.util.spec_from_file_location('t9_keyboard_map_under_test', str(ROOT / 'src/core/keyboard.py'))
_keyboard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_keyboard)
KEY_ROLES, home_logical_key = _keyboard.KEY_ROLES, _keyboard.home_logical_key
SHIFT, ALPHA, UP, RIGHT, BACK, OK, LEFT, DOWN, EXE = 3, 4, 5, 6, 9, 10, 11, 12, 52
DEL, AC = 36, 37
DIGIT = {1: 43, 2: 44, 3: 45, 4: 38, 5: 39, 6: 40, 7: 33, 8: 34, 9: 35, 0: 48}
FULL_FONT_DIR = ROOT / 'resources' / 'fonts' / 'EspCalcSans'
REAL_T9_DIR = ROOT / 'resources' / 't9'
# (Figma ALPHA digit, taps required to reach the concrete letter).
LETTER_TAPS = {letter: (digit, index + 1) for digit, letters in ALPHA_GROUPS.items()
               for index, letter in enumerate(letters)}


# Deliberately contains mixed readings sharing the digit code.  The composer
# must return only the readings that spell exactly the letters it was given.
DEMO_TABLE = {
    'm': (('米', 'mi'),),
    'n': (('你', 'ni'), ('嗯', 'n')),
    'ni': (('你', 'ni'), ('米', 'mi'), ('泥', 'ni'), ('你好', 'ni hao')),
    'mi': (('米', 'mi'), ('你', 'ni'), ('谜', 'mi')),
    'nihao': (('你好', 'ni hao'), ('你', 'ni')),
    'hao': (('好', 'hao'), ('高', 'gao')),
}


def demo_search(letters):
    return DEMO_TABLE.get(letters, ())


def enable_chinese(stack):
    stack.press(ALPHA)
    stack.press(DIGIT[7])
    assert stack.method.indicators == ('chinese', 'alpha'), stack.method.indicators


def tap_letter(stack, letter):
    digit, taps = LETTER_TAPS[letter]
    if stack.method.keyboard.pending_digit == digit:
        # A different physical multi-tap group is not used here; let the same
        # key's 500 ms cycle expire exactly as for English multi-tap.
        stack.clock.now += 600
    for _ in range(taps):
        stack.press(DIGIT[int(digit)])


def load_real_lexicon():
    spec = importlib.util.spec_from_file_location('t9_real_resource_under_test', str(ROOT / 'src/core/t9.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.load_lexicon('zh', 'full', base_dir=str(REAL_T9_DIR))


class TextKeyboardChineseTests(unittest.TestCase):
    def chinese_keyboard(self):
        k = TextKeyboard(language=LANGUAGE_CHINESE)
        k.press('alpha', 0)
        self.assertEqual(k.indicators, ('chinese', 'alpha'))
        return k

    def test_chinese_alpha_uses_the_same_concrete_letter_multi_tap_as_english(self):
        for digit in '12345689':
            for language in ('en', 'zh'):
                k = TextKeyboard(language=language)
                k.press('alpha', 0)
                group = ALPHA_GROUPS[digit]
                actions = [k.press('digit' + digit, 10 + 10 * i) for i in range(len(group) + 1)]
                expected = [('insert', group[0])] + [('replace', letter) for letter in group[1:]] + [('replace', group[0])]
                with self.subTest(digit=digit, language=language):
                    self.assertEqual(actions, expected)
                    self.assertNotIn('compose', [action[0] for action in actions])

    def test_chinese_multitap_expires_after_the_same_500ms_gap(self):
        k = self.chinese_keyboard()
        self.assertEqual(k.press('digit4', 100), ('insert', 'g'))
        self.assertEqual(k.press('digit4', 200), ('replace', 'h'))
        self.assertEqual(k.press('digit4', 700), ('replace', 'i'))  # exactly 500 ms still cycles
        self.assertEqual(k.press('digit4', 1201), ('insert', 'g'))  # 501 ms: fresh cycle

    def test_seven_still_switches_language_and_zero_stays_literal(self):
        k = self.chinese_keyboard()
        self.assertEqual(k.press('digit7', 10), ('language',))
        self.assertEqual(k.indicators, ('english', 'alpha'))
        self.assertEqual(k.press('digit7', 20), ('language',))
        self.assertEqual(k.press('digit0', 30), ('insert', '0'))
        self.assertIsNone(k.pending_digit)
        self.assertEqual(k.press('digit6', 40), ('insert', 'm'))
        self.assertEqual(k.press('digit6', 50), ('replace', 'n'))
        self.assertEqual(k.press('alpha', 60), ('mode',))
        self.assertIsNone(k.pending_digit)


class PinyinComposerEngineTests(unittest.TestCase):
    def composer(self, table=None, **kwargs):
        source = DEMO_TABLE if table is None else table
        kwargs.setdefault('renderable', lambda word: True)
        return PinyinComposer(search=lambda letters: source.get(letters, ()), **kwargs)

    def test_inactive_state_and_append_replace_backspace_requery(self):
        calls = []
        c = PinyinComposer(search=lambda letters: calls.append(letters) or DEMO_TABLE.get(letters, ()),
                           renderable=lambda word: True)
        self.assertEqual((c.letters, c.composition, c.candidates, c.selected_index, c.active), ('', '', (), None, False))
        self.assertFalse(c.backspace())
        self.assertFalse(c.replace('i'))
        self.assertTrue(c.append('N'))
        self.assertEqual((c.letters, c.composition, c.candidates), ('n', 'n', ('嗯',)))
        self.assertTrue(c.append('I'))
        self.assertEqual((c.letters, c.composition, c.candidates, c.error), ('ni', 'ni', ('你', '泥'), None))
        self.assertTrue(c.replace('a'))  # replace cycles the last letter even if no candidate exists
        self.assertEqual((c.letters, c.composition, c.candidates), ('na', 'na', ()))
        self.assertTrue(c.backspace())
        self.assertEqual((c.letters, c.composition, c.candidates, c.selected_index), ('n', 'n', ('嗯',), 0))
        self.assertTrue(c.backspace())
        self.assertEqual((c.letters, c.composition, c.candidates, c.selected_index, c.active), ('', '', (), None, False))
        self.assertEqual(calls, ['n', 'ni', 'na', 'n'])

    def test_candidates_are_only_homophones_of_the_manual_spelling(self):
        c = self.composer()
        c.append('n'); c.append('i')
        self.assertEqual(c.letters, 'ni')
        self.assertEqual(c.candidates, ('你', '泥'))
        self.assertNotIn('米', c.candidates)
        self.assertNotIn('你好', c.candidates)
        self.assertTrue(all(_pinyin_letters(p) == 'ni' for _, p in c.entries))
        self.assertTrue(c.select(1))
        self.assertEqual((c.candidates[c.selected_index], c.composition), ('泥', 'ni'))
        self.assertTrue(c.select(-2))
        self.assertEqual((c.selected_index, c.composition), (1, 'ni'))
        c.clear_for_test = None
        c.append('h')
        self.assertEqual((c.letters, c.composition, c.candidates), ('nih', 'nih', ()))
        self.assertIsNone(c.selected_index)
        self.assertFalse(c.select(1))

    def test_phrase_display_uses_syllable_separator_but_matching_ignores_spaces(self):
        c = self.composer()
        for ch in 'nihao':
            c.append(ch)
        self.assertEqual((c.letters, c.candidates, c.composition), ('nihao', ('你好',), 'ni' + PINYIN_JOIN + 'hao'))
        c.backspace()
        self.assertEqual((c.letters, c.candidates, c.composition), ('niha', (), 'niha'))

    def test_limit_renderable_filter_and_raw_reading_filter(self):
        table = {'ni': (('坏字', 'mi'), ('𠀀', 'ni'), ('你', 'ni'), ('好字', 'ni'), ('第三', 'ni'))}
        c = self.composer(table=table, limit=2, renderable=lambda word: word != '𠀀')
        c.append('n'); c.append('i')
        self.assertEqual(c.candidates, ('你', '好字'))
        self.assertEqual(len(c.entries), 2)
        c2 = self.composer(table=table, limit=5, renderable=lambda word: word != '𠀀')
        c2.append('n'); c2.append('i')
        self.assertEqual(c2.candidates, ('你', '好字', '第三'))

    def test_letters_are_capped_at_32_and_invalid_values_never_mutate_state(self):
        calls = []
        c = PinyinComposer(search=lambda letters: calls.append(letters) or (), renderable=lambda word: True)
        for _ in range(PINYIN_MAX_LETTERS):
            self.assertTrue(c.append('a'))
        self.assertEqual(len(c.letters), 32)
        before = list(calls)
        self.assertFalse(c.append('b'))
        self.assertEqual((len(c.letters), calls), (32, before))
        self.assertTrue(c.replace('b'))
        self.assertEqual(c.letters[-1], 'b')
        for bad in ('', 'ab', '1', '0', '7', 'é', None, 3, [], '中'):
            fresh = self.composer()
            with self.assertRaises(ValueError):
                fresh.append(bad)
            self.assertEqual((fresh.letters, fresh.active, fresh.error, fresh.candidates), ('', False, None, ()))
            with self.assertRaises(ValueError):
                fresh.replace(bad)

    def test_lookup_failure_is_contained_and_backspace_or_clear_recovers(self):
        def flaky(letters):
            if letters == 'ni':
                raise OSError('injected flash failure')
            return DEMO_TABLE.get(letters, ())
        c = PinyinComposer(search=flaky, renderable=lambda word: True)
        c.append('n')
        self.assertEqual((c.candidates, c.error), (('嗯',), None))
        c.append('i')
        self.assertIsInstance(c.error, OSError)
        self.assertEqual((c.letters, c.composition, c.candidates, c.selected_index), ('ni', 'ni', (), None))
        self.assertTrue(c.backspace())
        self.assertEqual((c.letters, c.composition, c.candidates, c.selected_index, c.error), ('n', 'n', ('嗯',), 0, None))
        c.append('i')
        self.assertIsInstance(c.error, OSError)
        c.clear()
        self.assertEqual((c.letters, c.composition, c.candidates, c.selected_index, c.error, c.active), ('', '', (), None, None, False))

    def test_constructor_validates_callbacks_and_limit(self):
        for bad in (42, 'search'):
            with self.assertRaises(TypeError):
                PinyinComposer(search=bad)
            with self.assertRaises(TypeError):
                PinyinComposer(search=demo_search, renderable=bad)
        for bad in (0, -1, 101, True, 2.0, '3', None):
            with self.assertRaises(ValueError):
                PinyinComposer(search=demo_search, limit=bad)
        self.assertIs(T9Composer, PinyinComposer)
        self.assertEqual(LETTER_DIGITS, {letter: digit for digit, letters in ALPHA_GROUPS.items() for letter in letters})


class FuzzyCompositionDisplayTests(unittest.TestCase):
    """Candidates may add apostrophes at syllable breaks, never rewrite letters."""

    @classmethod
    def setUpClass(cls):
        cls.search = default_pinyin_search()

    def composed(self, letters):
        c = PinyinComposer(search=self.search, renderable=lambda word: True)
        for ch in letters:
            self.assertTrue(c.append(ch))
        self.assertEqual(c.letters, letters)
        self.assertIsNone(c.error)
        self.assertTrue(c.entries)
        return c

    def assert_only_separators_added(self, shown, letters):
        parts = shown.split(PINYIN_JOIN)
        self.assertTrue(all(part and all('a' <= ch <= 'z' for ch in part)
                                for part in parts), shown)
        self.assertEqual(''.join(parts), letters)

    def assert_all_candidates_preserve_input(self, c):
        letters, entries = c.letters, c.entries
        start = c.selected_index
        for _ in range(len(entries)):
            word, pinyin = entries[c.selected_index]
            syllables = pinyin.split(' ')
            expected = (_with_syllable_separators(letters, syllables)
                        if len(syllables) > 1 else letters)
            self.assertEqual(c.composition, expected, word)
            self.assertLessEqual(c.composition.count(PINYIN_JOIN), max(0, len(syllables) - 1))
            if _pinyin_letters(pinyin) == letters:
                self.assertEqual(c.composition, PINYIN_JOIN.join(syllables), word)
            self.assert_only_separators_added(c.composition, letters)
            self.assertEqual(c.letters, letters)
            self.assertEqual(c.entries, entries)
            self.assertTrue(c.select(1))
        self.assertEqual(c.selected_index, start)
        self.assertEqual(c.letters, letters)

    def test_one_edit_fuzzy_results_only_move_separators(self):
        cases = (('niho', ('鸟', '你好'), 'niho'),
                 ('huanyng', ('欢迎', '幻影'), 'huan' + PINYIN_JOIN + 'yng'),
                 ('huanyingx', ('欢迎', '幻影'), 'huan' + PINYIN_JOIN + 'yingx'))
        for letters, expected, shown in cases:
            with self.subTest(letters=letters):
                c = self.composed(letters)
                self.assertEqual(c.candidates, expected)
                self.assertTrue(any(_pinyin_letters(p) != letters for _, p in c.entries))
                self.assertEqual(c.composition, shown)
                self.assert_all_candidates_preserve_input(c)
                self.assertEqual(c.candidates, expected)
        # For niho the selected 你好 reading supplies the boundary after ni;
        # the single-syllable 鸟 (niao) candidate has no boundary to show.
        c = self.composed('niho')
        self.assertTrue(c.select(1))
        self.assertEqual((c.candidates[c.selected_index], c.composition), ('你好', 'ni' + PINYIN_JOIN + 'ho'))
        self.assertTrue(c.select(-1))
        self.assertEqual((c.candidates[c.selected_index], c.composition), ('鸟', 'niho'))

    def test_prefix_completions_add_only_boundary_apostrophes(self):
        cases = (('huanyin', '欢迎', 'huan' + PINYIN_JOIN + 'yin'),
                 ('zenm', '怎么', 'zen' + PINYIN_JOIN + 'm'),
                 ('nih', '你好', 'ni' + PINYIN_JOIN + 'h'))
        for letters, first_word, shown in cases:
            with self.subTest(letters=letters):
                c = self.composed(letters)
                self.assertEqual(c.candidates[0], first_word)
                self.assertNotEqual(_pinyin_letters(c.entries[0][1]), letters)
                self.assertEqual(c.composition, shown)
                self.assert_all_candidates_preserve_input(c)

    def test_cycling_an_exact_hit_through_fuzzy_neighbours_keeps_letters(self):
        c = self.composed('nihao')
        self.assertEqual(c.candidates[0], '你好')
        self.assertEqual(c.composition, 'ni' + PINYIN_JOIN + 'hao')
        entries = c.entries
        different = [i for i, (_, pinyin) in enumerate(entries)
                     if _pinyin_letters(pinyin) != 'nihao']
        self.assertTrue(different, 'the ranked lookup should include fuzzy neighbours')
        self.assert_all_candidates_preserve_input(c)
        self.assertEqual(c.candidates, tuple(word for word, _ in entries))
        # 鸟 is single-syllable niao; no break inside the typo nihao.
        self.assertEqual(entries[different[0]][0], '鸟')
        self.assertTrue(c.select(different[0]))
        self.assertEqual(c.composition, 'nihao')
        # 丝毫 is the one-edit neighbour si hao: its first boundary falls
        # after the same typed 'ni', so it shows ni’hao, never the corrected si’hao.
        quoted = next(i for i, (word, _) in enumerate(c.entries) if word == '丝毫')
        self.assertTrue(c.select(quoted - c.selected_index))
        self.assertEqual(c.composition, 'ni' + PINYIN_JOIN + 'hao')
        self.assertTrue(c.select(-quoted))
        self.assertEqual(c.composition, 'ni' + PINYIN_JOIN + 'hao')

    def test_longer_completion_keeps_exact_breaks_without_adding_letters(self):
        for word in ('欢迎您', '欢迎光临'):
            with self.subTest(word=word):
                c = self.composed('huanying')
                self.assertEqual(c.candidates[0], '欢迎')
                self.assertEqual(c.composition, 'huan' + PINYIN_JOIN + 'ying')
                longer = next(i for i, (entry, _) in enumerate(c.entries) if entry == word)
                self.assertTrue(c.select(longer))
                self.assertEqual(c.composition, 'huan' + PINYIN_JOIN + 'ying')
                self.assert_only_separators_added(c.composition, c.letters)
                self.assert_all_candidates_preserve_input(c)

    def test_projected_breaks_do_not_depend_on_unmatched_trailing_syllables(self):
        cases = (('huanyin', ('huan', 'ying', 'nin'), 'huan' + PINYIN_JOIN + 'yin'),
                 ('huanying', ('huan', 'ying', 'guang', 'lin'), 'huan' + PINYIN_JOIN + 'ying'),
                 ('huanyng', ('huan', 'ying'), 'huan' + PINYIN_JOIN + 'yng'),
                 ('huanxing', ('huan', 'jing'), 'huan' + PINYIN_JOIN + 'xing'))
        for letters, syllables, expected in cases:
            with self.subTest(letters=letters, syllables=syllables):
                shown = _with_syllable_separators(letters, syllables)
                self.assertEqual(shown, expected)
                self.assertEqual(_pinyin_letters(shown), letters)

    def test_initials_match_one_letter_per_syllable_and_add_only_apostrophes(self):
        class TwoSyllableMatches:
            ranked = True

            def search(self, letters, limit=20, renderable=None):
                return [('你会', 'ni hui'), ('拟好', 'ni hao')] if letters == 'nh' else []

        c = PinyinComposer(search=TwoSyllableMatches(), renderable=lambda word: True)
        self.assertTrue(c.append('n'))
        self.assertEqual(c.candidates, ())
        self.assertEqual(c.composition, 'n')
        self.assertTrue(c.append('h'))
        self.assertEqual(c.letters, 'nh')
        self.assertEqual(c.candidates, ('你会', '拟好'))
        self.assertEqual(c.composition, 'n' + PINYIN_JOIN + 'h')
        self.assertTrue(c.select(1))
        self.assertEqual(c.composition, 'n' + PINYIN_JOIN + 'h')
        self.assertEqual(c.letters, 'nh')
        self.assert_only_separators_added(c.composition, 'nh')

    def test_single_syllables_and_end_boundaries_never_add_quotes(self):
        for letters, syllables in (('nihao', ('niao',)), ('nih', ('nin',)),
                                    ('a', ('ab', 'cd')), ('ab', ('ab', 'cd'))):
            with self.subTest(letters=letters, syllables=syllables):
                shown = _with_syllable_separators(letters, syllables)
                self.assertEqual(shown, letters)
                self.assertNotIn(PINYIN_JOIN, shown)

    def test_editor_session_cycles_and_confirms_a_typo_candidate_without_rewriting_input(self):
        composer = PinyinComposer(search=self.search, renderable=lambda word: True)
        session = InputMethodSession(text='', service=T9Service(pinyin=composer))
        now = 100
        self.assertTrue(session.handle_key('alpha', now)); now += 10
        self.assertTrue(session.handle_key('digit7', now)); now += 10
        for letter in 'niho':
            digit, taps = LETTER_TAPS[letter]
            if session.t9.keyboard.pending_digit == digit:
                now += 600
            for _ in range(taps):
                self.assertTrue(session.handle_key('digit' + digit, now))
                now += 10
        self.assertEqual((session.text, session.composition), ('', 'niho'))
        self.assertEqual(tuple(session.candidates), ('鸟', '你好'))
        self.assertEqual(session.selected_index, 0)
        self.assertTrue(session.handle_key('right', now)); now += 10
        self.assertEqual((session.selected_index, session.composition), (1, 'ni' + PINYIN_JOIN + 'ho'))
        self.assertTrue(session.handle_key('left', now)); now += 10
        self.assertEqual((session.selected_index, session.composition), (0, 'niho'))
        self.assertTrue(session.handle_key('right', now)); now += 10
        self.assertEqual(session.composition, 'ni' + PINYIN_JOIN + 'ho')
        self.assertTrue(session.handle_key('ok', now)); now += 10
        self.assertEqual((session.text, session.composition, session.candidates), ('你好', '', ()))
        self.assertTrue(session.handle_key('right', now))
        self.assertEqual((session.text, session.composition), ('你好', ''))


class RealChineseLexiconTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lexicon = load_real_lexicon()
        cls.provider = staticmethod(cls.raw_provider(cls.lexicon))

    @staticmethod
    def raw_provider(lexicon):
        def lookup(letters):
            code = ''.join(LETTER_DIGITS[ch] for ch in letters)
            return lexicon.all_entries(code)
        return lookup

    @classmethod
    def tearDownClass(cls):
        cls.lexicon.close()

    def composer(self, limit=20):
        return PinyinComposer(search=self.provider, renderable=lambda word: True, limit=limit)

    def comp(self, letters, limit=20):
        c = self.composer(limit)
        for ch in letters:
            self.assertTrue(c.append(ch))
        return c

    def test_real_resource_uses_figma_alpha_codebook_for_pinyin(self):
        # hao = h(4) + a(8) + o(6), not the familiar phone keypad 426.
        self.assertEqual(self.lexicon.allowed_digits, T9_CODE_DIGITS)
        self.assertEqual(self.lexicon.search_entries('64486'), (('你好', 'ni hao'),))
        c = self.comp('nihao')
        self.assertEqual(c.letters, 'nihao')
        self.assertEqual(c.candidates, ('你好',))
        self.assertEqual(c.composition, 'ni' + PINYIN_JOIN + 'hao')
        self.assertEqual(c.error, None)
        self.assertEqual(c.selected_index, 0)
        with self.assertRaises(ValueError):
            c.append('7')

    def test_ni_and_mi_are_separate_exact_spellings_in_frequency_order(self):
        ni = self.comp('ni')
        self.assertEqual(ni.candidates, ('你', '泥', '尼', '拟', '逆', '暱', '腻', '妮', '孴', '霓', '倪', '溺', '棿', '妳'))
        self.assertEqual(ni.candidates[4], '逆')
        self.assertEqual(ni.composition, 'ni')
        self.assertTrue(all(p == 'ni' for _, p in ni.entries))
        mi = self.comp('mi')
        self.assertEqual(mi.candidates, ('米', '密', '迷', '谜', '秘', '觅', '禰', '弥', '眯', '蜜', '咪', '靡', '冪', '糜', '宓', '泌', '幂', '祢'))
        self.assertEqual(mi.candidates[0], '米')
        self.assertNotIn('米', ni.candidates)
        self.assertNotIn('你', mi.candidates)
        self.assertEqual(self.comp('m').candidates, ())
        self.assertEqual(self.comp('n').candidates, ('嗯',))
        self.assertEqual(self.comp('mihuo').candidates, ('迷惑',))
        self.assertEqual(self.comp('mihuo').composition, 'mi' + PINYIN_JOIN + 'huo')

    def test_exact_reading_filter_removes_same_code_different_pinyin(self):
        # The old single-shot digits 486 mixed hao/gao/han/gan readings at once.
        # Spelling hao manually offers only hao words, never gao/gau despite
        # sharing the same digit code with the letters A-H-O (Figma groups).
        raw = self.lexicon.search('486', 100)
        self.assertIn('高', raw)
        self.assertIn('汉', raw)
        hao = self.comp('hao')
        self.assertEqual(hao.candidates, ('好', '号', '灏', '豪', '浩', '鎬', '蒿', '耗', '壕', '毫', '皓', '郝', '滈', '嚎', '濠'))
        self.assertNotIn('高', hao.candidates)
        self.assertNotIn('国', hao.candidates)
        self.assertTrue(all(_pinyin_letters(p) == 'hao' for _, p in hao.entries))
        shi = self.comp('shi')
        self.assertEqual(shi.candidates, ('是', '时', '使', '事', '市', '式', '师', '石', '十', '似', '史', '实', '诗', '世', '食', '势', '室', '始', '试', '失'))
        self.assertEqual(self.comp('eng').candidates, ())
        self.assertEqual(self.comp('eng').composition, 'eng')

    def test_candidate_scroll_selects_homophones_without_changing_spelling(self):
        c = self.comp('ni')
        self.assertEqual(c.composition, 'ni')
        self.assertTrue(c.select(1))
        self.assertEqual((c.candidates[1], c.composition), ('泥', 'ni'))
        self.assertTrue(c.select(-2))
        self.assertEqual((c.selected_index, c.candidates[c.selected_index], c.composition), (len(c.candidates) - 1, '妳', 'ni'))
        self.assertEqual({p for _, p in c.entries}, {'ni'})

    def test_prefix_without_candidates_shows_raw_chosen_letters_and_backspace_recovers(self):
        c = self.comp('nih')
        self.assertEqual((c.letters, c.candidates, c.selected_index, c.composition), ('nih', (), None, 'nih'))
        self.assertTrue(c.backspace())
        self.assertEqual((c.candidates, c.composition), (self.comp('ni').candidates, 'ni'))
        self.assertEqual(self.lexicon.search_entries('644'), ())

    def test_limit_truncates_only_after_exact_filter_and_never_changes_reading(self):
        self.assertEqual(self.comp('ni', limit=3).candidates, ('你', '泥', '尼'))
        self.assertEqual(self.comp('shi', limit=8).candidates, ('是', '时', '使', '事', '市', '式', '师', '石'))
        c = self.composer(limit=1)
        c.append('s'); c.append('h'); c.append('i')
        self.assertEqual(c.candidates, ('是',))

    def test_uncapped_lookup_does_not_lose_readings_beyond_100_raw_postings(self):
        raw = self.lexicon.all_entries('34')
        self.assertEqual(len(raw), 132)
        self.assertEqual(raw[-1], ('壹', 'yi'))
        self.assertEqual(raw[0], ('一', 'yi'))
        # '溢' is at raw rank 101; it must still participate in exact yi.
        self.assertEqual(raw[101], ('溢', 'yi'))
        c = self.comp('yi', limit=100)
        self.assertEqual(len(c.candidates), 67)
        self.assertIn('溢', c.candidates)
        self.assertIn('轶', c.candidates)
        self.assertEqual(c.candidates[-1], '壹')
        self.assertTrue(all(p == 'yi' for _, p in c.entries))
        self.assertEqual(self.lexicon.all_entries('111'), ())
        self.assertEqual(self.lexicon.all_entries('2222'), ())
        self.assertEqual(self.lexicon.all_entries(''), ())
        with self.assertRaises(ValueError):
            self.lexicon.all_entries('7')

    def test_default_provider_uses_real_flash_named_resource_without_injection(self):
        self.assertTrue(callable(default_pinyin_search()))
        self.assertIs(default_pinyin_search(), default_pinyin_search())
        fonts.uninstall_ttf_fonts()
        c = PinyinComposer()
        for ch in 'nihao':
            c.append(ch)
        self.assertEqual((c.candidates, c.composition, c.error), (('你好',), 'ni' + PINYIN_JOIN + 'hao', None))
        c.clear()
        for ch in 'ni':
            c.append(ch)
        # Without a TTF runtime, only the baked renderable subset is offered.
        self.assertIn('你', c.candidates)
        self.assertLessEqual(len(c.candidates), 13)
        self.assertTrue(all(_pinyin_letters(p) == 'ni' for _, p in c.entries))
        self.assertIsNone(c.error)
        for word in c.candidates:
            for ch in word:
                fonts.resolve_glyph('regular16', ch)


if __name__ == '__main__':
    unittest.main(verbosity=2)
