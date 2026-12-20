#!/usr/bin/env python3
"""Host previews: EXE accepts highlighted candidates; paging carries the caret and Ln."""
from pathlib import Path
import importlib.util, sys, time
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src')); sys.path.insert(0, str(ROOT / 'tests')); sys.path.insert(0, str(ROOT / 'tools'))
import native_host, preview
from firefly_ui import Runtime, Navigator, render_tree, fonts
from mini_apps.navigation import HomePage, InputMethodApp
_spec = importlib.util.spec_from_file_location('flow_keyboard', str(ROOT / 'src/core/keyboard.py'))
kb = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(kb)
backend = native_host.HostNativeModule()
fonts.install_ttf_fonts(str(ROOT / 'design/fonts/EspCalcSans'), backend=backend)
OUT = ROOT / 'build/ui-pages-work'

class Flow:
    def __init__(self, text=None):
        self.page = HomePage(); self.rt = Runtime(self.page.build('19:42'), 320, 240)
        self.nav = Navigator(self.rt, '19:42', root=self.page, adopt=True)
        if text is not None:
            self.editor = InputMethodApp(text=text, composition='', candidates=())
            self.editor.cursor = 3; self.editor._follow_cursor(reset=True)
            self.nav.push(self.editor)
    def shot(self, name):
        surface = render_tree(self.nav.runtime.view, 320, 240)
        preview.save_preview(surface, OUT / ('editor-feature-' + name + '.png'))
        print('SHOT', name, self.nav.runtime.revision, self.nav.titles, self.nav.runtime.focused_key)
    def key(self, n):
        return self.nav.handle_key(kb.home_logical_key(kb.KEY_ROLES[n]))

# EXE accepts whichever homophone is highlighted, without leaving the editor.
f = Flow()
for k in (12, 10, 10, 4, 33): assert f.key(k)
m = f.nav.current
for k in (40, 40, 38, 38, 38): assert f.key(k)  # n; g -> h -> i
assert m.pinyin.letters == 'ni' and m.candidates[:3] == ('你', '泥', '尼')
assert f.key(6); assert f.key(6); assert m.candidates[m.selected_index] == '尼'
print('EXE_BEFORE', m.text, m.cursor, m.composition, m.candidates, m.selected_index); f.shot('exe-ni-selected')
assert f.key(52); print('EXE_ACCEPTED', m.text, m.cursor, m.composition, m.candidates, m.dirty, m.current_line)
assert m.text == 'Text尼' and m.cursor == 5 and not m.pinyin.active and m.dirty
f.shot('exe-ni-accepted')
assert f.key(52); assert m.text == 'Text尼\n' and m.cursor == 6 and not m.pinyin.active
print('EXE_NEWLINE', repr(m.text), m.cursor, m.current_line); f.shot('exe-newline-fallback')

# A twenty-line draft: each Key14/Key8 moves a full page, taking the caret with it.
body = '\n'.join('第%02d行 欢迎使用手写输入' % i for i in range(1, 21))
s = Flow(body)
assert s.editor.current_line == 1 and s.editor.scroll_top == 0
assert s.key(4) and s.key(33)
assert s.editor.indicators == ('chinese', 'alpha')
s.shot('page-top-ln1')
assert s.key(14); assert (s.editor.scroll_top, s.editor.current_line) == (6, 7); s.shot('page-two-ln7')
assert s.key(14); assert (s.editor.scroll_top, s.editor.current_line) == (12, 13); s.shot('page-three-ln13')
assert s.key(14); assert (s.editor.scroll_top, s.editor.current_line) == (14, 15); s.shot('page-tail-ln15')
assert s.key(8); assert (s.editor.scroll_top, s.editor.current_line) == (8, 9); s.shot('page-up-ln9')
fonts.uninstall_ttf_fonts()
print('EDITOR_FEATURE_PREVIEW_OK')