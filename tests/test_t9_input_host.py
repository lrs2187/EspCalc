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

from firefly_ui import Navigator, Runtime, fonts, render_tree
from firefly_ui import surface as surface_backend
from firefly_ui.key_input import ALPHA_GROUPS, T9_CODE_DIGITS, TextKeyboard, LANGUAGE_CHINESE
from firefly_ui.t9_input import (PINYIN_JOIN, PINYIN_MAX_LETTERS, LETTER_DIGITS,
                                PinyinComposer, T9Composer, default_pinyin_search,
                                _pinyin_letters)
from firefly_ui.renderer import measure_text
from mini_apps.navigation import HomePage, InputMethodApp

_spec = importlib.util.spec_from_file_location('t9_keyboard_map_under_test', str(ROOT / 'src/core/keyboard.py'))
_keyboard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_keyboard)
KEY_ROLES, home_logical_key = _keyboard.KEY_ROLES, _keyboard.home_logical_key
SHIFT, ALPHA, UP, RIGHT, BACK, OK, LEFT, DOWN, EXE = 3, 4, 5, 6, 9, 10, 11, 12, 52
DEL, AC = 36, 37
DIGIT = {1: 43, 2: 44, 3: 45, 4: 38, 5: 39, 6: 40, 7: 33, 8: 34, 9: 35, 0: 48}
FULL_FONT_DIR = ROOT / 'design' / 'fonts' / 'EspCalcSans'
REAL_T9_DIR = ROOT / 'resources' / 't9'
# (Figma ALPHA digit, taps required to reach the concrete letter).
LETTER_TAPS = {letter: (digit, index + 1) for digit, letters in ALPHA_GROUPS.items()
               for index, letter in enumerate(letters)}


def find(root, key):
    if root.key == key:
        return root
    for child in getattr(root, 'children', ()):
        found = find(child, key)
        if found is not None:
            return found
    return None


def digest(surface):
    return hashlib.sha256(bytes(surface.pixels)).hexdigest()


def load_real_lexicon():
    spec = importlib.util.spec_from_file_location('t9_real_resource_under_test', str(ROOT / 'src/core/t9.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.load_lexicon('zh', 'full', base_dir=str(REAL_T9_DIR))


class FakeClock:
    def __init__(self):
        self.now = 0

    def __call__(self):
        return self.now


class EditorStack:
    def __init__(self, *, text='', cursor=None, t9_search=None, on_commit=None):
        page = HomePage()
        self.runtime = Runtime(page.build('19:42'), 320, 240)
        self.nav = Navigator(self.runtime, '19:42', root=page, adopt=True)
        self.clock = FakeClock()
        self.method = InputMethodApp(text=text, composition='', candidates=(), page_name='测试',
                                     cursor=cursor, clock=self.clock, t9_search=t9_search,
                                     on_commit=on_commit)
        self.nav.push(self.method)

    def press(self, physical_key):
        self.clock.now += 10
        return self.nav.handle_key(home_logical_key(KEY_ROLES[physical_key]))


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


class ManualPinyinEditorIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import native_host
        cls.backend = native_host.HostNativeModule()
        fonts.install_ttf_fonts(str(FULL_FONT_DIR), backend=cls.backend)
        surface_backend._native = None

    @classmethod
    def tearDownClass(cls):
        fonts.uninstall_ttf_fonts()

    def stack(self, **kwargs):
        kwargs.setdefault('t9_search', demo_search)
        return EditorStack(**kwargs)

    def test_manual_66_becomes_n_and_444_becomes_i_before_any_candidate_is_offered(self):
        s = self.stack(text='')
        enable_chinese(s)
        root = s.runtime.view
        self.assertIsNotNone(find(root, 'status-chinese'))
        self.assertIsNotNone(find(root, 'status-alpha'))
        self.assertIsNone(find(root, 'status-english'))
        self.assertIsNone(find(root, 'input-composition'))
        s.press(DIGIT[6])
        m = s.method
        self.assertEqual((m.t9.letters, m.composition, m.candidates, m.selected_index, m.text, m.dirty),
                         ('m', 'm', (), None, '', False))
        s.press(DIGIT[6])
        self.assertEqual((m.t9.letters, m.composition, m.candidates, m.selected_index), ('n', 'n', ('嗯',), 0))
        s.press(DIGIT[4])
        self.assertEqual((m.t9.letters, m.composition, m.candidates), ('ng', 'ng', ()))
        s.press(DIGIT[4])
        self.assertEqual((m.t9.letters, m.composition, m.candidates), ('nh', 'nh', ()))
        s.press(DIGIT[4])
        self.assertEqual((m.t9.letters, m.composition, m.candidates, m.selected_index), ('ni', 'ni', ('你', '泥'), 0))
        self.assertEqual(m.text, '')
        self.assertFalse(m.dirty)
        root = s.runtime.view
        self.assertEqual(find(root, 'input-composition').content, 'ni')
        chips = find(root, 'input-candidates')
        self.assertEqual([c.label for c in chips.children], ['你', '泥'])
        self.assertEqual([c.selected for c in chips.children], [True, False])
        surface = render_tree(root, 320, 240)
        self.assertEqual((surface.width, surface.height, len(surface.pixels)), (320, 240, 153600))

    def test_shift_keeps_pinyin_lowercase_and_same_key_cycles_the_chosen_letter(self):
        s = self.stack(text='')
        enable_chinese(s)
        s.press(SHIFT)
        s.press(DIGIT[6])
        s.press(DIGIT[6])
        m = s.method
        self.assertEqual((m.indicators, m.t9.letters, m.composition, m.candidates, m.text),
                         (('chinese', 'shift', 'alpha'), 'n', 'n', ('嗯',), ''))
        s.press(DIGIT[6])
        self.assertEqual((m.t9.letters, m.composition, m.candidates), ('o', 'o', ()))
        s.press(DIGIT[6])
        self.assertEqual((m.t9.letters, m.composition), ('m', 'm'))

    def test_left_right_pick_candidates_and_up_down_move_the_caret_only(self):
        s = self.stack(text='ab')
        enable_chinese(s)
        tap_letter(s, 'n')
        tap_letter(s, 'i')
        s.press(RIGHT)
        self.assertEqual((s.method.selected_index, s.method.composition), (1, 'ni'))
        s.press(RIGHT)
        self.assertEqual((s.method.selected_index, s.method.composition), (0, 'ni'))
        s.press(LEFT)
        self.assertEqual((s.method.selected_index, s.method.candidates[s.method.selected_index]), (1, '泥'))
        cursor = s.method.cursor
        s.press(UP)
        s.press(DOWN)
        self.assertEqual((s.method.cursor, s.method.selected_index, s.method.t9.letters, s.method.composition), (cursor, 1, 'ni', 'ni'))
        self.assertEqual(s.method.text, 'ab')

    def test_ok_inserts_selected_chinese_candidate_at_caret_and_clears_composition(self):
        s = self.stack(text='ab', cursor=1)
        enable_chinese(s)
        tap_letter(s, 'n')
        tap_letter(s, 'i')
        s.press(RIGHT)
        self.assertEqual(s.method.candidates, ('你', '泥'))
        s.press(OK)
        m = s.method
        self.assertEqual(m.text, 'a泥b')
        self.assertEqual(m.cursor, 2)
        self.assertTrue(m.dirty)
        self.assertEqual((m.composition, m.candidates, m.selected_index), ('', (), None))
        self.assertFalse(m.t9.active)
        self.assertIs(s.nav.current, m)
        root = s.runtime.view
        self.assertIsNone(find(root, 'input-composition'))
        self.assertIsNone(find(root, 'input-candidates'))
        self.assertEqual(find(root, 'input-line-0').content, 'a泥b')
        caret = find(root, 'input-caret')
        self.assertEqual((caret.x, caret.width), (8 + measure_text('a泥', 'regular16') + 1, 1))
        s.press(OK)
        self.assertEqual(s.nav.current.title, '消息')
        self.assertEqual(s.nav.current.header, '保存并退出？')
        self.assertEqual(s.nav.current.message, '是否保存当前修改并退出？')
        self.assertEqual(s.nav.depth, 3)
        self.assertEqual(s.nav.titles, ('主页', '测试', '消息'))

    def test_del_walks_back_chosen_letters_then_deletes_text_only_after_composition_is_empty(self):
        s = self.stack(text='ab')
        enable_chinese(s)
        tap_letter(s, 'n')
        tap_letter(s, 'i')
        s.press(DEL)
        self.assertEqual((s.method.t9.letters, s.method.candidates, s.method.text), ('n', ('嗯',), 'ab'))
        self.assertIsNone(s.method.keyboard.pending_digit)
        s.press(DEL)
        self.assertEqual((s.method.t9.letters, s.method.composition, s.method.candidates, s.method.selected_index), ('', '', (), None))
        self.assertEqual(s.method.text, 'ab')
        self.assertFalse(s.method.dirty)
        s.press(DEL)
        self.assertEqual((s.method.text, s.method.cursor), ('a', 1))
        self.assertTrue(s.method.dirty)

    def test_back_cancels_uncommitted_composition_then_asks_about_dirty_draft(self):
        s = self.stack(text='ab')
        enable_chinese(s)
        tap_letter(s, 'n')
        s.press(BACK)
        m = s.method
        self.assertIs(s.nav.current, m)
        self.assertEqual((m.text, m.cursor, m.composition, m.candidates, m.selected_index), ('ab', 2, '', (), None))
        self.assertFalse(m.t9.active)
        self.assertFalse(m.dirty)
        self.assertEqual(s.nav.titles, ('主页', '测试'))
        s.press(BACK)
        self.assertEqual((s.nav.depth, type(s.nav.current).__name__), (1, 'HomePage'))
        s2 = self.stack(text='ab')
        enable_chinese(s2)
        tap_letter(s2, 'n')
        s2.press(OK)
        self.assertEqual(s2.method.text, 'ab嗯')
        self.assertIsNone(s2.method.keyboard.pending_digit)
        tap_letter(s2, 'n')
        s2.press(RIGHT)
        s2.press(BACK)
        self.assertIs(s2.nav.current, s2.method)
        self.assertEqual((s2.method.text, s2.method.composition, s2.method.candidates), ('ab嗯', '', ()))
        self.assertTrue(s2.method.dirty)
        s2.press(BACK)
        self.assertEqual(s2.nav.current.title, '消息')
        self.assertEqual((s2.nav.current.header, s2.nav.current.message), ('放弃修改？', '当前修改尚未确定，返回将丢失这些修改。'))

    def test_ac_asks_and_clears_pinyin_composition_only_after_confirmation(self):
        s = self.stack(text='')
        enable_chinese(s)
        tap_letter(s, 'n')
        tap_letter(s, 'i')
        s.press(AC)
        self.assertEqual(s.nav.current.title, '消息')
        self.assertEqual((s.nav.current.header, s.nav.current.message), ('清空文本？', '是否清空全部输入内容？'))
        self.assertEqual(s.runtime.focused_key, 'message-confirm')
        s.press(BACK)
        self.assertIs(s.nav.current, s.method)
        self.assertEqual((s.method.t9.letters, s.method.composition, s.method.candidates), ('ni', 'ni', ('你', '泥')))
        self.assertIsNone(s.method.keyboard.pending_digit)
        s.press(AC)
        s.press(OK)
        self.assertIs(s.nav.current, s.method)
        self.assertEqual((s.method.text, s.method.cursor, s.method.t9.letters, s.method.composition, s.method.candidates, s.method.selected_index),
                         ('', 0, '', '', (), None))
        self.assertEqual(s.method.indicators, ('chinese', 'alpha'))

    def test_alpha_off_or_language_switch_cancels_composition_but_keeps_latches(self):
        s = self.stack(text='ab')
        enable_chinese(s)
        tap_letter(s, 'n')
        s.press(ALPHA)
        self.assertEqual((s.method.composition, s.method.candidates, s.method.t9.letters, s.method.text), ('', (), '', 'ab'))
        self.assertEqual(s.method.indicators, ())
        self.assertEqual(s.method.keyboard.language, 'zh')
        s.press(ALPHA)
        self.assertEqual(s.method.indicators, ('chinese', 'alpha'))
        tap_letter(s, 'n')
        s.press(DIGIT[7])
        self.assertEqual((s.method.composition, s.method.candidates, s.method.indicators, s.method.keyboard.language), ('', (), ('english', 'alpha'), 'en'))
        s.press(DIGIT[9])
        self.assertEqual((s.method.text, s.method.composition), ('abd', ''))
        self.assertEqual(s.method.indicators, ('english', 'alpha'))

    def test_tick_expiry_only_ends_the_multi_tap_cycle_not_pinyin_composition(self):
        s = self.stack(text='')
        enable_chinese(s)
        s.press(DIGIT[6])
        s.press(DIGIT[6])
        self.assertEqual((s.method.t9.letters, s.method.candidates, s.method.keyboard.pending_digit), ('n', ('嗯',), '6'))
        s.clock.now += 5000
        self.assertTrue(s.nav.tick())
        self.assertEqual((s.method.t9.letters, s.method.composition, s.method.candidates, s.method.keyboard.pending_digit),
                         ('n', 'n', ('嗯',), None))
        self.assertFalse(s.nav.tick())
        s.press(DIGIT[6])
        self.assertEqual((s.method.t9.letters, s.method.candidates, s.method.keyboard.pending_digit), ('nm', (), '6'))

    def test_lookup_failure_stays_editable_and_ok_without_candidates_still_asks_to_save(self):
        def flaky(letters):
            if letters == 'ni':
                raise OSError('injected flash failure')
            return DEMO_TABLE.get(letters, ())
        s = self.stack(text='', t9_search=flaky)
        enable_chinese(s)
        tap_letter(s, 'n')
        tap_letter(s, 'i')
        m = s.method
        self.assertEqual((m.t9.letters, m.composition, m.candidates, m.selected_index, m.text), ('ni', 'ni', (), None, ''))
        self.assertIsInstance(m.t9.error, OSError)
        render_tree(s.runtime.view, 320, 240)
        s.press(OK)
        self.assertEqual((s.nav.current.title, s.nav.current.header), ('消息', '保存并退出？'))
        s.press(BACK)
        self.assertIs(s.nav.current, m)
        self.assertEqual((m.t9.letters, m.composition, m.candidates), ('ni', 'ni', ()))
        s.press(BACK)
        self.assertIs(s.nav.current, m)
        self.assertFalse(m.t9.active)
        self.assertEqual((m.composition, m.candidates, m.t9.error), ('', (), None))

    def test_exe_accepts_the_selected_candidate_then_inserts_a_newline_only_without_candidates(self):
        s = self.stack(text='')
        enable_chinese(s)
        tap_letter(s, 'n')
        tap_letter(s, 'i')
        self.assertEqual((s.method.composition, s.method.candidates[:3]), ('ni', ('你', '泥')))
        s.press(EXE)
        # EXE accepts the highlighted candidate; it no longer inserts a
        # newline while candidates are on screen. The editor stays active.
        self.assertEqual((s.method.text, s.method.cursor, s.method.dirty, s.method.t9.letters,
                          s.method.composition, s.method.candidates),
                         ('你', 1, True, '', '', ()))
        self.assertIsNone(s.method.keyboard.pending_digit)
        self.assertIsNotNone(find(s.runtime.view, 'input-line-0'))
        self.assertEqual(find(s.runtime.view, 'input-line-0').content, '你')
        self.assertIsNone(find(s.runtime.view, 'input-candidates'))
        self.assertEqual(find(s.runtime.view, 'status-line').content, 'Ln1')
        self.assertIsNotNone(find(s.runtime.view, 'status-chinese'))
        # With no composition left, EXE keeps its newline role at the caret.
        s.press(EXE)
        self.assertEqual((s.method.text, s.method.cursor, s.method.composition), ('你\n', 2, ''))
        self.assertEqual((s.method.current_line, find(s.runtime.view, 'status-line').content), (2, 'Ln2'))
        self.assertEqual((find(s.runtime.view, 'input-caret').x, find(s.runtime.view, 'input-caret').y), (9, 59))
        # A different highlighted choice can also be accepted with EXE.
        tap_letter(s, 'n')
        tap_letter(s, 'i')
        s.press(RIGHT)
        self.assertEqual(s.method.candidates[s.method.selected_index], '泥')
        s.press(EXE)
        self.assertEqual((s.method.text, s.method.cursor, s.method.composition, s.method.candidates),
                         ('你\n泥', 3, '', ()))
        self.assertEqual(find(s.runtime.view, 'status-line').content, 'Ln2')

class RenderedRealChinesePinyinTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import native_host
        cls.native_host_module = native_host
        cls.backend = native_host.HostNativeModule()

    def setUp(self):
        self.saved_backend = surface_backend._native
        surface_backend._native = None
        self.fonts_runtime = fonts.install_ttf_fonts(str(FULL_FONT_DIR), backend=self.backend)
        self.assertEqual(sorted(self.fonts_runtime.faces), ['regular'])

    def tearDown(self):
        fonts.uninstall_ttf_fonts()
        surface_backend._native = self.saved_backend

    def press(self, s, physical_key):
        s.clock.now += 10
        return s.nav.handle_key(home_logical_key(KEY_ROLES[physical_key]))

    def rendered_check(self, s):
        root = s.runtime.view
        surface_backend._native = None
        pure = render_tree(root, 320, 240)
        pure_digest = digest(pure)
        surface_backend._native = self.backend
        calls_before = self.backend.stats()[0]
        native = render_tree(root, 320, 240)
        self.assertGreater(self.backend.stats()[0], calls_before)
        self.assertEqual(bytes(native.pixels), bytes(pure.pixels))
        surface_backend._native = None
        return pure_digest

    def test_manual_64_offers_real_ni_homophones_and_fifth_is_the_fixed_ni_glyph(self):
        s = EditorStack(text='')
        enable_chinese(s)
        for _ in range(2):
            s.press(DIGIT[6])
        for _ in range(3):
            s.press(DIGIT[4])
        m = s.method
        self.assertEqual(m.t9.letters, 'ni')
        self.assertEqual(m.composition, 'ni')
        self.assertEqual(m.candidates, ('你', '泥', '尼', '拟', '逆', '暱', '腻', '妮', '孴', '霓', '倪', '溺', '棿', '妳', '年', '你们', '您', '年代', '牛', '年轻'))
        # Exact ni readings only: former mixed digit-code neighbours 米/密 are
        # gone. Exact-frequency homophones lead; the remaining slots are
        # forward completions (nian/nin/niu readings) from the fuzzy layer.
        # The repaired 尼 glyph is candidate three; fifth is 逆, whose glyph
        # and all visible chips are pinned by the strip golden.
        self.assertEqual((m.candidates[2], m.candidates[4]), ('尼', '逆'))
        self.assertNotIn('米', m.candidates)
        self.assertGreater(self.fonts_runtime.misses, 0)  # candidate probing warmed real TTF masks
        self.assertEqual(self.rendered_check(s), '50cb69c8b1f5cee9c9ba53b1847172f1c2564b997f86b509ded417e2866f3e36')
        for expected in (1, 2):
            s.press(RIGHT)
            self.assertEqual((m.selected_index, m.candidates[m.selected_index], m.composition), (expected, m.candidates[expected], 'ni'))
        self.assertEqual(m.candidates[m.selected_index], '尼')
        pure_selected = self.rendered_check(s)
        self.assertIsInstance(pure_selected, str)
        s.press(OK)
        self.assertEqual((m.text, m.cursor, m.composition, m.candidates, m.dirty), ('尼', 1, '', (), True))
        self.assertEqual(find(s.runtime.view, 'input-line-0').content, '尼')
        self.assertEqual(self.rendered_check(s), '69cb0aa3277b03025a80f411064eda819cc7fe2e3f45851b383bd08aad0e5c97')

    def test_real_editor_scrolls_all_ni_chips_and_tracks_the_selected_reading(self):
        s = EditorStack(text='')
        enable_chinese(s)
        tap_letter(s, 'n')
        tap_letter(s, 'i')
        m = s.method
        self.assertEqual((m.composition, m.candidates[:5]), ('ni', ('你', '泥', '尼', '拟', '逆')))
        initial_chips = find(s.runtime.view, 'input-candidates').children
        self.assertGreater(len(initial_chips), 4)
        self.assertEqual([chip.label for chip in initial_chips], list(m.candidates[:len(initial_chips)]))
        self.assertEqual([chip.selected for chip in initial_chips], [True] + [False] * (len(initial_chips) - 1))
        self.assertEqual(self.rendered_check(s), '50cb69c8b1f5cee9c9ba53b1847172f1c2564b997f86b509ded417e2866f3e36')
        for expected in range(1, len(m.candidates)):
            s.press(RIGHT)
            chips = find(s.runtime.view, 'input-candidates').children
            self.assertEqual(m.selected_index, expected)
            labels = [chip.label for chip in chips]
            start = m.candidates.index(labels[0])
            self.assertEqual(labels, list(m.candidates[start:start + len(chips)]))
            self.assertIn(m.candidates[expected], [chip.label for chip in chips])
            self.assertEqual([chip.label for chip in chips if chip.selected], [m.candidates[expected]])
            # Exact homophones keep the typed reading 'ni'. Forward
            # completions such as 年 spell their full highlighted reading.
            self.assertEqual(m.composition, m.t9.entries[expected][1].replace(' ', PINYIN_JOIN))
            render_tree(s.runtime.view, 320, 240)
        self.assertEqual((m.selected_index, m.candidates[m.selected_index], m.composition), (19, '年轻', 'nian' + PINYIN_JOIN + 'qing'))
        s.press(RIGHT)
        self.assertEqual((m.selected_index, m.composition), (0, 'ni'))
        self.assertEqual(self.rendered_check(s), '50cb69c8b1f5cee9c9ba53b1847172f1c2564b997f86b509ded417e2866f3e36')

    def test_real_nihao_manual_spelling_inserts_chinese_at_caret(self):
        s = EditorStack(text='')
        enable_chinese(s)
        for ch in 'nihao':
            tap_letter(s, ch)
            m = s.method
            if ch == 'h':
                self.assertEqual(m.t9.letters, 'nih')
                self.assertEqual(m.candidates, ('你好', '泥灰岩', '你', '您', '牛', '泥', '尼', '拟', '捏', '扭', '镍', '鑷', '拰', '涅', '钀', '纽', '妞', '钮'))
                self.assertEqual(m.composition, 'ni' + PINYIN_JOIN + 'hao')
            if ch == 'a':
                self.assertEqual(m.t9.letters, 'niha')
                self.assertEqual(m.candidates, ('你好', '泥沙', '尼亚', '泥巴', '尼玛', '嘻哈'))
        m = s.method
        self.assertEqual(m.t9.letters, 'nihao')
        self.assertEqual(m.candidates, ('你好', '鸟', '丝毫', '爱好', '一号', '极好', '自豪', '记号', '旗号', '你老', '利好', '您好', '七号', '几号'))
        self.assertEqual(m.composition, 'ni' + PINYIN_JOIN + 'hao')
        self.assertEqual((m.selected_index, m.text, m.dirty), (0, '', False))
        render_tree(s.runtime.view, 320, 240)
        self.press(s, OK)
        self.assertEqual((m.text, m.cursor, m.composition, m.candidates), ('你好', 2, '', ()))
        self.assertTrue(m.dirty)
        self.assertEqual(find(s.runtime.view, 'input-line-0').content, '你好')
        render_tree(s.runtime.view, 320, 240)
        self.assertIsNotNone(find(s.runtime.view, 'status-chinese'))
        self.assertIsNotNone(find(s.runtime.view, 'status-alpha'))
        self.assertIsNone(find(s.runtime.view, 'status-english'))

    def test_real_default_fuzzy_appends_prefix_completions_after_exact_homophones(self):
        s = EditorStack(text='')
        enable_chinese(s)
        tap_letter(s, 'n')
        tap_letter(s, 'i')
        m = s.method
        self.assertEqual(m.candidates[:14], ('你', '泥', '尼', '拟', '逆', '暱', '腻', '妮', '孴', '霓', '倪', '溺', '棿', '妳'))
        self.assertEqual(m.candidates[14:], ('年', '你们', '您', '年代', '牛', '年轻'))
        self.assertEqual(len(m.candidates), 20)
        self.assertTrue(all(_pinyin_letters(p) == 'ni' for _, p in m.t9.entries[:14]))
        self.assertTrue(all(_pinyin_letters(p).startswith('ni') and len(_pinyin_letters(p)) > 2 for _, p in m.t9.entries[14:]))
        for _ in range(14):
            s.press(RIGHT)
        self.assertEqual((m.selected_index, m.candidates[m.selected_index], m.composition), (14, '年', 'nian'))
        self.assertIsNotNone(find(s.runtime.view, 'input-candidates'))
        s.press(OK)
        self.assertEqual((m.text, m.cursor, m.composition, m.candidates), ('年', 1, '', ()))
        self.assertEqual(find(s.runtime.view, 'input-line-0').content, '年')

    def test_real_welcome_is_first_for_exact_typing_and_one_omitted_letter_typo(self):
        s = EditorStack(text='')
        enable_chinese(s)
        for ch in 'huanying':
            tap_letter(s, ch)
        m = s.method
        self.assertEqual(m.candidates, ('欢迎', '幻影', '欢迎您', '欢迎光临', '环境', '患病', '汉英', '欢庆', '唤醒', '环形', '缓刑', '观影', '专营', '还清'))
        self.assertEqual((m.selected_index, m.composition), (0, 'huan' + PINYIN_JOIN + 'ying'))
        s.press(BACK)
        self.assertEqual((m.text, m.composition, m.candidates), ('', '', ()))
        for ch in 'huanyin':
            tap_letter(s, ch)
        self.assertEqual(m.t9.letters, 'huanyin')
        self.assertEqual(m.candidates, ('欢迎', '幻影', '欢迎您', '欢迎光临', '原因', '婚姻', '观音', '话音', '援引', '欢心', '元音', '欢欣', '混音'))
        self.assertEqual((m.selected_index, m.composition), (0, 'huan' + PINYIN_JOIN + 'ying'))
        s.press(OK)
        self.assertEqual((m.text, m.cursor, m.dirty), ('欢迎', 2, True))
        self.assertEqual(find(s.runtime.view, 'input-line-0').content, '欢迎')

    def test_home_menu_field_editor_real_chinese_commit_and_reopen_preserves_unicode(self):
        page = HomePage()
        rt = Runtime(page.build('19:42'), 320, 240)
        nav = Navigator(rt, '19:42', root=page, adopt=True)
        self.assertEqual(rt.focused_key, 'home-calculator')
        self.assertTrue(nav.handle_key('down'))
        self.assertEqual(rt.focused_key, 'home-menu')
        self.assertTrue(nav.handle_key('ok'))
        menu = nav.current
        self.assertEqual((menu.title, nav.titles), ('主菜单', ('主页', '主菜单')))
        self.assertEqual((rt.focused_key, menu.field_value), ('menu-field', 'Text'))
        nav.handle_key('ok')
        method = nav.current
        self.assertIsInstance(method, InputMethodApp)
        self.assertEqual((method.title, nav.titles, method.indicators), ('测试', ('主页', '主菜单', '测试'), ()))
        for key in (ALPHA, DIGIT[7]):
            nav.handle_key(home_logical_key(KEY_ROLES[key]))
        status = rt.view.children[0]
        self.assertEqual((status.page_name, status.parent_page_name, status.indicators), ('测试', '主菜单', ('chinese', 'alpha')))
        self.assertIsNotNone(find(rt.view, 'status-chinese'))
        self.assertIsNone(find(rt.view, 'status-english'))
        def tap(ch):
            digit, taps = LETTER_TAPS[ch]
            for _ in range(taps):
                nav.handle_key(home_logical_key(KEY_ROLES[DIGIT[int(digit)]]))
        tap('n')
        probe_n = (method.t9.letters, method.composition, method.candidates[:2])
        tap('i')
        probe_ni = (method.t9.letters, method.composition, method.candidates[:3], len(method.candidates))
        # RIGHT selects the next homophone and ends the same-key i cycle; the
        # following h is another digit-4 letter but a fresh insert, not a cycle.
        nav.handle_key('right')
        self.assertEqual(method.selected_index, 1)
        for ch in 'hao':
            if ch == 'h':
                self.assertIsNone(method.keyboard.pending_digit)
            tap(ch)
        self.assertEqual(probe_n, ('n', 'n', ('嗯',)))
        self.assertEqual(probe_ni, ('ni', 'ni', ('你', '泥', '尼'), 20))
        self.assertEqual(method.t9.letters, 'nihao')
        self.assertEqual(method.composition, 'ni' + PINYIN_JOIN + 'hao')
        self.assertEqual(len(method.candidates), 14)
        self.assertEqual((method.candidates[:2], method.selected_index), (('你好', '鸟'), 0))
        self.assertEqual((nav.current, rt.focused_key, method.dirty), (method, None, False))
        render_tree(rt.view, 320, 240)
        # First OK commits the highlighted candidate into the draft, not to Menu.
        nav.handle_key('ok')
        self.assertEqual((method.text, method.cursor, method.composition, method.candidates, method.dirty, menu.field_value), ('Text你好', 6, '', (), True, 'Text'))
        render_tree(rt.view, 320, 240)
        # A second OK with no candidates asks whether to save and exit.
        nav.handle_key('ok')
        dialog = nav.current
        self.assertEqual((dialog.title, nav.titles[-1], dialog.header, dialog.message), ('消息', '消息', '保存并退出？', '是否保存当前修改并退出？'))
        self.assertEqual((rt.focused_key, nav._parent_title()), ('message-confirm', '测试'))
        render_tree(rt.view, 320, 240)
        nav.handle_key('ok')
        self.assertEqual((nav.current, nav.titles), (menu, ('主页', '主菜单')))
        self.assertEqual((menu.field_value, rt.focused_key, rt.last_action), ('Text你好', 'menu-field', 'confirm'))
        self.assertEqual(menu.field_value.encode('utf-8'), b'Text\xe4\xbd\xa0\xe5\xa5\xbd')
        field = find(rt.view, 'menu-field')
        self.assertEqual(field.value, 'Text你好')
        self.assertEqual(render_tree(rt.view, 320, 240).width, 320)
        # Reopening restores the real Chinese value and starts with hidden latches.
        nav.handle_key('ok')
        again = nav.current
        self.assertIsInstance(again, InputMethodApp)
        self.assertEqual((again.title, again.text, again.original_text, again.cursor, again.dirty), ('测试', 'Text你好', 'Text你好', 6, False))
        self.assertEqual((again.composition, again.candidates, again.indicators), ('', (), ()))
        self.assertIsNone(find(rt.view, 'input-candidates'))
        render_tree(rt.view, 320, 240)
        nav.handle_key('back')
        self.assertIs(nav.current, menu)
        self.assertEqual(menu.field_value, 'Text你好')


if __name__ == '__main__':
    unittest.main(verbosity=2)
