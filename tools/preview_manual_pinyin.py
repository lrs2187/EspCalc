#!/usr/bin/env python3
"""Host preview: replay real physical keys through the manual multi-tap pinyin flow."""
from pathlib import Path
import importlib.util, sys, time
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src')); sys.path.insert(0, str(ROOT / 'tests')); sys.path.insert(0, str(ROOT / 'tools'))
import native_host, preview
from firefly_ui import Runtime, Navigator, render_tree, fonts
from firefly_ui.key_input import ALPHA_GROUPS
from mini_apps.navigation import HomePage
_spec = importlib.util.spec_from_file_location('flow_keyboard', str(ROOT / 'src/core/keyboard.py'))
kb = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(kb)
backend = native_host.HostNativeModule()
fonts.install_ttf_fonts(str(ROOT / 'design/fonts/EspCalcSans'), backend=backend)
OUT = ROOT / 'build/ui-pages-work'
LETTER_TAPS = {letter: (digit, index + 1) for digit, letters in ALPHA_GROUPS.items()
               for index, letter in enumerate(letters)}
DIGIT = {1: 43, 2: 44, 3: 45, 4: 38, 5: 39, 6: 40, 7: 33, 8: 34, 9: 35, 0: 48}

class Flow:
    def __init__(self):
        self.page = HomePage(); self.rt = Runtime(self.page.build('19:42'), 320, 240)
        self.nav = Navigator(self.rt, '19:42', root=self.page, adopt=True)
    def shot(self, name):
        surface = render_tree(self.nav.runtime.view, 320, 240)
        preview.save_preview(surface, OUT / ('manual-pinyin-' + name + '.png'))
        print('SHOT', name, self.nav.runtime.revision, self.nav.titles, self.nav.runtime.focused_key)
    def key(self, n):
        return self.nav.handle_key(kb.home_logical_key(kb.KEY_ROLES[n]))
    def enter_chinese_editor(self):
        for k in (12, 10, 10, 4, 33):
            assert self.key(k)
        m = self.nav.current; k = m.keyboard
        assert k.alpha and k.language == 'zh', (k.alpha, k.language)
        return m

# Single-syllable flow: n = two taps of 6 (m -> n); i = three taps of 4 (g -> h -> i).
f = Flow(); f.shot('01-home')
m = f.enter_chinese_editor(); f.shot('02-editor-alpha-chinese')
assert f.key(40); assert m.pinyin.letters == 'm' and m.candidates == ()
assert f.key(40); assert m.pinyin.letters == 'n' and m.candidates == ('嗯',); f.shot('03-letter-n')
assert f.key(38); assert m.pinyin.letters == 'ng' and m.candidates == ()
assert f.key(38); assert m.pinyin.letters == 'nh'
assert f.key(38); assert m.pinyin.letters == 'ni'
print('COMPOSING_NI', m.pinyin.letters, m.composition, m.candidates, m.selected_index); f.shot('04-letter-ni')
assert f.key(6); assert m.selected_index == 1; f.shot('05-select-ni-2')
assert f.key(6); assert m.selected_index == 2 and m.candidates[2] == '尼'; f.shot('06-select-ni-3-glyph-fixed')
assert f.key(10); print('INSERTED', m.text, m.cursor, m.composition, m.candidates, m.dirty)
assert m.text == 'Text尼' and m.cursor == 5 and not m.pinyin.active and m.dirty; f.shot('07-inserted-ni')
assert f.key(10) and f.nav.current.__class__.__name__ == 'MessageBoxApp'; f.shot('08-save-dialog')
assert f.key(10); m = f.nav.current; print('SAVED', m.field_value, m.title, f.nav.titles, f.rt.last_action)
assert m.field_value == 'Text尼'; f.shot('09-menu-saved-ni')

# Two-syllable word: n i | hao. Same-key h after i needs the same 500 ms boundary as English multi-tap.
g = Flow(); m = g.enter_chinese_editor()
for expected in ('m','n'):
    assert g.key(40); assert m.pinyin.letters == expected
for expected in ('ng','nh','ni'):
    assert g.key(38); assert m.pinyin.letters == expected
time.sleep(0.55)
for expected in ('nig','nih'):
    assert g.key(38); assert m.pinyin.letters == expected
assert g.key(34); assert m.pinyin.letters == 'niha'
for expected in ('niham','nihan','nihao'):
    assert g.key(40); assert m.pinyin.letters == expected
print('COMPOSING_NIHAO', m.pinyin.letters, m.composition, m.candidates, m.selected_index); g.shot('10-word-nihao')
assert m.composition == 'ni\u2019hao' and m.candidates[0] == '你好' and len(m.candidates) == 14
assert g.key(10); assert m.text == 'Text你好' and not m.pinyin.active; g.shot('11-inserted-nihao')

# Expanded lexicon + exact-first fuzzy layers, still driven by real multi-tap keys.
def tap(flow, method, letter):
    digit, taps = LETTER_TAPS[letter]
    for _ in range(taps):
        assert flow.key(DIGIT[int(digit)])
    assert method.pinyin.letters.endswith(letter), (letter, method.pinyin.letters)

h = Flow(); m = h.enter_chinese_editor()
for ch in 'huanying':
    tap(h, m, ch)
print('EXACT_WELCOME', m.pinyin.letters, m.composition, m.candidates, m.selected_index); h.shot('12-welcome-exact-huanying')
assert m.pinyin.letters == 'huanying' and m.candidates[0] == '欢迎' and m.composition == 'huan\u2019ying'

k = Flow(); m = k.enter_chinese_editor()
for ch in 'huanyin':
    tap(k, m, ch)
print('FUZZY_WELCOME', m.pinyin.letters, m.composition, m.candidates, m.selected_index); k.shot('13-welcome-fuzzy-huanyin')
assert m.pinyin.letters == 'huanyin' and m.candidates[0] == '欢迎' and '幻影' in m.candidates
for _ in range(4):
    assert k.key(6)
print('FUZZY_ALTERNATIVE', m.composition, m.selected_index, m.candidates[m.selected_index])
k.shot('14-fuzzy-alternative-yuanyin')
assert m.candidates[m.selected_index] == '原因' and m.composition == 'yuan'+chr(0x2019)+'yin'
for _ in range(4):
    assert k.key(11)
assert k.key(10); print('FUZZY_INSERTED', m.text, m.cursor, m.dirty); k.shot('15-inserted-welcome')
assert m.text == 'Text欢迎' and m.cursor == 6 and m.dirty and not m.pinyin.active
fonts.uninstall_ttf_fonts()
print('MANUAL_PINYIN_PREVIEW_OK')
