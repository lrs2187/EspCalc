#!/usr/bin/env python3
"""Host tests for the generic controls, Figma pages and page navigation.

Run with the bundled Pillow Python: python tests/test_ui_pages_host.py
Only the pure reference renderer is exercised here; the C engine parity
suite uses the same cases through tests/native_host.py.  No serial port.
"""
from pathlib import Path
import importlib.util
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from test_ui_host import digest, pack, SAMPLE_TIME
from firefly_ui import (Button, Box, InputSelect, Navigator, Runtime, Surface,
                        Text, TextField, StatusBar, render_tree, layout_tree, wrap_text,
                        theme, build_input_method, build_message_box, MESSAGE_PAGE_NAME,
                        CLOCK_FALLBACK)
from firefly_ui.input_method import (INPUT_DEFAULT_CANDIDATES, INPUT_DEFAULT_COMPOSITION,
                                     INPUT_DEFAULT_SELECTED, INPUT_DEFAULT_TEXT,
                                     INPUT_INDICATORS, INPUT_MAX_LINES, INPUT_MAX_TEXT_LINES, candidate_positions,
                                     candidate_width, candidate_window)
from firefly_ui.text_layout import caret_position, move_cursor_vertical
from firefly_ui.message_box import (MESSAGE_CANCEL_KEY, MESSAGE_CONFIRM_KEY)
from firefly_ui.native_scene import compile_scene
from firefly_ui.renderer import measure_text
from firefly_ui.text_value import single_line
from mini_apps.home import build_home
from mini_apps.menu import (build_menu, MenuApp, MENU_FIELD_KEY, MENU_FIELD_LABEL,
                            MENU_FIELD_VALUE, MENU_MESSAGE_KEY, MENU_MESSAGE_LABEL,
                            MENU_PAGE_NAME)
from mini_apps.navigation import (HomePage, InputMethodApp, MessageBoxApp, SAVE_EXIT_CONFIRM_LABEL,
                                  SAVE_EXIT_HEADER, SAVE_EXIT_KEEP_LABEL, SAVE_EXIT_MESSAGE)
# core/__init__.py imports the LCD driver; load the pure mapping file directly.
_keyboard_spec = importlib.util.spec_from_file_location("pages_keyboard_under_test", str(ROOT / "src/core/keyboard.py"))
_keyboard = importlib.util.module_from_spec(_keyboard_spec)
_keyboard_spec.loader.exec_module(_keyboard)
KEY_ROLES, home_logical_key = _keyboard.KEY_ROLES, _keyboard.home_logical_key


def find(root, key):
    if root.key == key:
        return root
    for child in getattr(root, "children", ()):
        found = find(child, key)
        if found is not None:
            return found
    return None


def visible_keys(root):
    return [child.key for child in root.children]


class TextLayoutTests(unittest.TestCase):
    def test_figma_sample_breaks_on_words_and_cjk_at_304_px(self):
        lines = wrap_text(INPUT_DEFAULT_TEXT, "regular16", 304)
        self.assertEqual(lines, ("The Quick Brown Fox Jumps Over The", "Lazy Dog",
                                 "龙跳天门 虎卧凤阁"))
        self.assertEqual(tuple(len(line) for line in lines), (34, 8, 9))
        self.assertEqual(tuple(sum(len(ch.encode("utf-8")) for ch in line) for line in lines),
                         (34, 8, 25))  # the last line is eight 3-byte Han glyphs and a space
        from firefly_ui.renderer import measure_text
        self.assertEqual(tuple(measure_text(line, "regular16") for line in lines),
                         (284, 68, 132))

    def test_explicit_paragraphs_blank_lines_and_trailing_newline_are_kept(self):
        self.assertEqual(wrap_text("one\n\ntwo\n", "regular16", 304),
                         ("one", "", "two", ""))

    def test_soft_wrap_is_greedy_and_never_starts_or_ends_with_a_space(self):
        lines = wrap_text("alpha beta gamma delta epsilon", "regular16", 75)
        self.assertEqual(lines, ("alpha", "beta", "gamma", "delta", "epsilon"))
        self.assertEqual(wrap_text("a  b", "regular16", 20), ("a", "b"))
        self.assertEqual(wrap_text("   ", "regular16", 50), ("",))
        self.assertEqual(wrap_text("", "regular16", 50), ("",))

    def test_overlong_word_is_hard_split_and_cjk_breaks_per_character(self):
        from firefly_ui.renderer import measure_text
        lines = wrap_text("WWWWWWWWWW", "regular16", 40)
        self.assertEqual(lines, ("WW", "WW", "WW", "WW", "WW"))
        self.assertEqual("".join(lines), "WWWWWWWWWW")
        self.assertTrue(all(measure_text(line, "regular16") <= 40 for line in lines))
        self.assertEqual(wrap_text("你好你好你好", "regular16", 48), ("你好你", "好你好"))

    def test_invalid_text_or_width_is_rejected(self):
        with self.assertRaises(TypeError):
            wrap_text(None, "regular16", 304)
        for bad in (0, -1, True, False, 12.0, "304", None):
            with self.subTest(max_width=bad), self.assertRaises(ValueError):
                wrap_text("hello", "regular16", bad)


    def test_caret_position_tracks_explicit_blank_lines_and_soft_wraps(self):
        self.assertEqual(caret_position("", "regular16", 304), (0, 0))
        self.assertEqual(caret_position(INPUT_DEFAULT_TEXT, "regular16", 304), (2, 132))
        self.assertEqual([caret_position("a\n\nb", "regular16", 304, i) for i in range(5)],
                         [(0, 0), (0, 9), (1, 0), (2, 0), (2, 10)])
        phrase = "alpha beta gamma delta epsilon"
        self.assertEqual(tuple(chat for chat in wrap_text(phrase, "regular16", 75)),
                         ("alpha", "beta", "gamma", "delta", "epsilon"))
        self.assertEqual(caret_position(phrase, "regular16", 75, 5), (0, 43))
        self.assertEqual(caret_position(phrase, "regular16", 75, 6), (1, 0))
        self.assertEqual(caret_position(phrase, "regular16", 75, 16), (2, 55))
        self.assertEqual(caret_position(phrase, "regular16", 75), (4, 55))
        for bad in (-1, len(phrase) + 1, True, False, 1.0, "1"):
            with self.subTest(cursor=bad), self.assertRaises(ValueError):
                caret_position(phrase, "regular16", 75, bad)

    def test_vertical_movement_keeps_the_column_and_stops_at_first_or_last_row(self):
        text = "ii\niiii\nii"
        self.assertEqual([move_cursor_vertical(text, "regular16", 304, 2, d) for d in (-1, 1)], [2, 5])
        self.assertEqual([move_cursor_vertical(text, "regular16", 304, 5, d) for d in (-1, 1)], [2, 10])
        self.assertEqual([move_cursor_vertical(text, "regular16", 304, 10, d) for d in (-1, 1)], [5, 10])
        self.assertEqual([move_cursor_vertical(text, "regular16", 304, 0, d) for d in (-1, 1)], [0, 3])
        longer = "ii\niiiiii\nii"  # the middle row is wider on both sides: pick the closest column
        self.assertEqual([move_cursor_vertical(longer, "regular16", 304, 5, d) for d in (-1, 1)], [2, 12])
        self.assertEqual([move_cursor_vertical(longer, "regular16", 304, 12, d) for d in (-1, 1)], [5, 12])
        self.assertEqual([move_cursor_vertical("", "regular16", 304, 0, d) for d in (-1, 1)], [0, 0])
        for bad in (0, 2, -2, True, "up", None):
            with self.subTest(direction=bad), self.assertRaises(ValueError):
                move_cursor_vertical(text, "regular16", 304, 2, bad)
        for bad in (-1, 11, True, None):
            with self.subTest(cursor=bad), self.assertRaises(ValueError):
                move_cursor_vertical(text, "regular16", 304, bad, 1)

class TextFieldHostTests(unittest.TestCase):
    def test_single_line_normalizes_breaks_and_tabs(self):
        self.assertEqual(single_line("A\r\nB\rC\nD\tE"), "A B C D E")
        self.assertEqual(single_line("plain"), "plain")
        for bad in (None, 7, b"bytes"):
            with self.subTest(text=bad), self.assertRaisesRegex(TypeError, "text must be a string"):
                single_line(bad)

    def test_text_field_displays_newlines_as_spaces_but_keeps_the_real_value(self):
        raw = TextField("A\r\nB\nC\tD", "Label", state="rest", x=8, y=8, key="field")
        flat = TextField("A B C D", "Label", state="rest", x=8, y=8, key="field")
        self.assertEqual(raw.value, "A\r\nB\nC\tD", "the field's model value is not rewritten for display")
        self.assertEqual(bytes(render_tree(raw, 220, 50).pixels), bytes(render_tree(flat, 220, 50).pixels))
        rows = compile_scene(raw)[0]
        self.assertEqual((rows[0][0], rows[0][11]), (7, len("A B C D")))
        self.assertEqual(compile_scene(raw), compile_scene(flat), "both compilers see normalized glyphs and advances")

    def render(self, state="rest", **overrides):
        kwargs = dict(value="Text", label="Label", state=state, x=8, y=8, key="field")
        kwargs.update(overrides)
        return render_tree(TextField(**kwargs), 220, 50)

    def test_default_and_explicit_geometry(self):
        box = layout_tree(TextField(), 320, 40)
        self.assertEqual((box.width, box.height), (198, 32))
        box = layout_tree(TextField(width=304), 320, 40)
        self.assertEqual((box.width, box.height), (304, 32))
        screen = layout_tree(build_menu(SAMPLE_TIME), 320, 240)
        field = find(screen.node, MENU_FIELD_KEY)
        self.assertEqual((field.x, field.y, field.width, field.height), (8, 32, 304, 32))

    def test_rest_focused_and_disabled_painter_goldens_and_colours(self):
        rest, focused, disabled = (self.render(s) for s in ("rest", "focused", "disabled"))
        self.assertEqual(digest(rest), "dc639e4907987e21c0fb6d16fc58043fb6385cee2ec3c62ee7315a4b3f65df82")
        self.assertEqual(digest(focused), "c85d7cb2db538ce9a046f4c97ca57baab8099847966e3bad28337541b6798b9e")
        self.assertEqual(digest(disabled), "198a4977b59edec067111f70de100623aaf082cc4227b25ce8413f640e61a885")
        # The quiet right side of the well is the container fill, not text ink.
        self.assertEqual(pack(rest, 180, 24), theme.FIELD_CONTAINER)
        self.assertEqual(pack(focused, 180, 24), theme.FIELD_CONTAINER)
        self.assertEqual(pack(rest, 108, 5), theme.BACKGROUND)
        self.assertEqual((pack(focused, 108, 5), pack(focused, 108, 6)), (theme.FOCUS, theme.FOCUS))
        self.assertEqual(pack(focused, 108, 7), theme.BACKGROUND)
        expected_disabled = Surface(2, 2, theme.BACKGROUND)
        expected_disabled._blend_pixel(0, theme.ON_SURFACE, 26)
        self.assertEqual(pack(disabled, 180, 24), (expected_disabled.pixels[0] << 8) | expected_disabled.pixels[1])
        self.assertEqual(pack(disabled, 108, 5), theme.BACKGROUND)

    def test_auto_text_fields_use_runtime_focus_and_accept_actions(self):
        root = Box(width=220, height=80, background=theme.BACKGROUND, children=[
            TextField("First", "Label", state="auto", key="tf-1", x=8, y=8),
            TextField("Second", "Label", state="auto", key="tf-2", x=8, y=44),
        ])
        runtime = Runtime(root, 220, 80)
        self.assertEqual((runtime.focused_key, runtime._focus_order), ("tf-1", ["tf-1", "tf-2"]))
        self.assertEqual(pack(runtime.surface, 108, 5), theme.FOCUS)
        self.assertEqual(pack(runtime.surface, 108, 77), theme.BACKGROUND)
        self.assertEqual(pack(runtime.surface, 180, 60), theme.FIELD_CONTAINER)
        self.assertTrue(runtime.handle_key("down"))
        self.assertEqual(runtime.focused_key, "tf-2")
        self.assertEqual(pack(runtime.surface, 108, 5), theme.BACKGROUND)
        self.assertEqual(pack(runtime.surface, 108, 77), theme.FOCUS)
        self.assertEqual(pack(runtime.surface, 180, 60), theme.FIELD_CONTAINER)

    def test_optional_icon_and_label_compile_to_absent_runs(self):
        bare = compile_scene(TextField("42", label="", icon=None))[0][0]
        full = compile_scene(TextField("42"))[0][0]
        self.assertEqual((bare[0], bare[12], bare[18], bare[19]), (7, -1, -1, 0))
        self.assertNotEqual(full[12], -1)
        self.assertNotEqual(full[18], -1)
        rendered = render_tree(TextField("42", label="", icon=None, x=8, y=8, key="bare"), 220, 50)
        self.assertEqual(pack(rendered, 180, 24), theme.FIELD_CONTAINER)

    def test_invalid_state_fails_the_same_way_in_both_compilers(self):
        with self.assertRaisesRegex(ValueError, "unknown text field state: bad"):
            self.render("bad")
        with self.assertRaisesRegex(ValueError, "unknown text field state: bad"):
            compile_scene(TextField(state="bad"))


class InputSelectHostTests(unittest.TestCase):
    def render(self, selected, **overrides):
        kwargs = dict(label="你好", selected=selected, x=8, y=8, width=50, height=33, key="chip")
        kwargs.update(overrides)
        return render_tree(InputSelect(**kwargs), 80, 50)

    def test_default_and_selected_goldens_and_distinct_paint(self):
        default = self.render(False)
        selected = self.render(True)
        self.assertEqual(digest(default), "56aad58b7c6ec3a49ef4be57e454e76e25e9636031f3896d24b7b198cc130a59")
        self.assertEqual(digest(selected), "a3246be06765f18ca129cfd3dbe01c3bf6de6431c9769ce2db2915d980cc1d2c")
        self.assertEqual(pack(default, 12, 9), theme.CONTROL_CONTAINER)
        self.assertEqual(pack(selected, 12, 9), theme.BACKGROUND)  # pill corner is outside
        self.assertEqual(pack(selected, 32, 15), theme.PRIMARY)
        self.assertEqual(pack(default, 32, 15), theme.CONTROL_CONTAINER)
        default_colours = {pack(default, x, y) for y in range(50) for x in range(80)}
        selected_colours = {pack(selected, x, y) for y in range(50) for x in range(80)}
        self.assertIn(theme.FIELD_OUTLINE, default_colours)
        self.assertIn(theme.SELECT_DEFAULT_FOREGROUND, default_colours)
        self.assertIn(theme.SELECT_OUTLINE, selected_colours)
        self.assertIn(theme.ON_PRIMARY, selected_colours)

    def test_hug_width_and_figma_candidate_row_geometry(self):
        box = layout_tree(Box(direction="horizontal", gap=0, children=[InputSelect("nih"), InputSelect("你好")], width=300, height=40), 300, 40)
        self.assertEqual([(c.x, c.width, c.height) for c in box.children], [(0, 42, 33), (42, 50, 33)])
        self.assertEqual(candidate_width("nih"), 42)
        self.assertEqual(candidate_width("你好"), 50)
        self.assertEqual(candidate_positions(INPUT_DEFAULT_CANDIDATES), (
            ("nih", 8, 42), ("你好", 54, 50), ("你会", 108, 50), ("你还", 162, 50),
            ("你和", 216, 50), ("你很", 270, 50), ("拟合", 324, 50), ("霓虹", 378, 50)))

    def test_invalid_selection_or_label_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "input select selected must be a bool"):
            self.render(1)
        with self.assertRaisesRegex(ValueError, "input select selected must be a bool"):
            compile_scene(InputSelect("你好", selected=1))
        for bad in ("", None, 7):
            with self.subTest(label=bad):
                with self.assertRaisesRegex(ValueError, "input select label must be a non-empty string"):
                    self.render(False, label=bad)
                with self.assertRaisesRegex(ValueError, "input select label must be a non-empty string"):
                    compile_scene(InputSelect(bad))


class PageBuilderTests(unittest.TestCase):
    def test_menu_figma_spec_and_golden(self):
        root = build_menu(SAMPLE_TIME)
        self.assertEqual((root.key, root.width, root.height, root.background),
                         ("menu", 320, 240, theme.BACKGROUND))
        self.assertEqual(visible_keys(root), ["status-bar", MENU_FIELD_KEY, MENU_MESSAGE_KEY])
        status, field, message = root.children
        self.assertEqual((status.page_name, status.show_back, status.parent_page_name,
                          status.clock_font, status.time_text),
                         ("主菜单", True, "Parent", "regular16", SAMPLE_TIME))
        self.assertEqual((field.value, field.label, field.state, field.icon, field.action),
                         ("Text", "测试", "rest", "settings", None))
        self.assertEqual((field.x, field.y, field.width, field.height), (8, 32, 304, 32))
        self.assertIsInstance(field, TextField)
        self.assertIsInstance(message, Button)
        self.assertEqual((message.label, message.style, message.icon, message.state, message.action),
                         ("测试消息", "default", "none", "rest", None))
        self.assertEqual((message.x, message.y, message.width, message.height), (8, 72, 304, 28))
        self.assertEqual(digest(render_tree(root, 320, 240)),
                         "aa6f883beaca4eff547857578f3e3c45ac06d0c5e6c97501a41e65f9da1f9917")
        missing_clock = build_menu()
        self.assertEqual(missing_clock.children[0].time_text, CLOCK_FALLBACK)
        self.assertEqual(digest(render_tree(missing_clock, 320, 240)),
                         "bd372b477c8009887224f6567a2dd80a93e15922c170a6018d2e720024ba7fd3")

    def test_interactive_menu_starts_on_the_text_field(self):
        runtime = Runtime(build_menu(SAMPLE_TIME, interactive=True), 320, 240)
        self.assertEqual((runtime.focused_key, runtime.revision), (MENU_FIELD_KEY, 1))
        self.assertEqual(digest(runtime.surface),
                         "8b7cce42fbd63797e0e88f573485a6051d11aab0137f1566beeab00cba472cbf")
        runtime.handle_key("down")
        self.assertEqual(runtime.focused_key, MENU_MESSAGE_KEY)

    def test_input_method_default_figma_spec_and_golden(self):
        root = build_input_method(SAMPLE_TIME)
        self.assertEqual((root.key, root.width, root.height, root.background),
                         ("input-method", 320, 240, theme.BACKGROUND))
        status = root.children[0]
        self.assertEqual((status.page_name, status.parent_page_name, status.show_back,
                          status.clock_font, status.indicators),
                         ("输入法", "Parent", True, "regular16", ()))
        self.assertEqual(status.line_number, 3)
        self.assertEqual([c.key for c in status.children],
                         ["back", "page-name", "status-line", "clock"])
        self.assertEqual((find(root, "status-line").content, find(root, "status-line").font,
                          find(root, "status-line").x, find(root, "status-line").y),
                         ("Ln3", "regular14", 247, 2))
        self.assertEqual([(root.children[i].content, root.children[i].font, root.children[i].color,
                           root.children[i].x, root.children[i].y, root.children[i].width,
                           root.children[i].height) for i in (1, 2, 3)],
                         [("The Quick Brown Fox Jumps Over The", "regular16", theme.ON_SURFACE, 8, 32, 304, 23),
                          ("Lazy Dog", "regular16", theme.ON_SURFACE, 8, 54, 304, 23),
                          ("龙跳天门 虎卧凤阁", "regular16", theme.ON_SURFACE, 8, 76, 304, 23)])
        caret = find(root, "input-caret")
        self.assertEqual((caret.x, caret.y, caret.width, caret.height, caret.background),
                         (141, 81, 1, 18, theme.PRIMARY))
        divider = find(root, "input-divider")
        self.assertEqual((divider.x, divider.y, divider.width, divider.height, divider.background),
                         (8, 166, 304, 2, theme.FIELD_OUTLINE))
        composition = find(root, "input-composition")
        self.assertEqual((composition.content, composition.font, composition.color, composition.x, composition.y),
                         ("ni’h", "regular16", theme.ON_SURFACE, 8, 172))
        chips = find(root, "input-candidates")
        self.assertEqual((chips.x, chips.y, chips.width, chips.height), (8, 199, 304, 33))
        window = candidate_window(INPUT_DEFAULT_CANDIDATES, INPUT_DEFAULT_SELECTED)
        self.assertEqual(tuple(c.label for c in chips.children), tuple(p[1] for p in window))
        self.assertEqual(tuple(c.label for c in chips.children), INPUT_DEFAULT_CANDIDATES[:6])
        self.assertEqual(tuple(c.x + chips.x for c in chips.children), tuple(p[2] for p in window))
        self.assertEqual(tuple(c.width for c in chips.children), (42, 50, 50, 50, 50, 50))
        self.assertEqual([i for i, c in enumerate(chips.children) if c.selected], [INPUT_DEFAULT_SELECTED])
        self.assertEqual(digest(render_tree(root, 320, 240)),
                         "efe62ff12b78a85258e1007f38768c494b7a84bf34373d9f35def62cf6a1fd56")
        self.assertEqual(build_input_method().children[0].time_text, CLOCK_FALLBACK)
        self.assertEqual(digest(render_tree(build_input_method(), 320, 240)),
                         "f82895956de594824048cdc5ca410e618c3ac496419351e67f3d65d096cab8bc")
        # The Figma sample with all four indicators is still available explicitly.
        sample = build_input_method(SAMPLE_TIME, indicators=INPUT_INDICATORS)
        self.assertEqual(digest(render_tree(sample, 320, 240)),
                         "64b8963111bbd047fcf39ad82c98183bfe97b31c04e8b2cb5943fa0977da20b9")

    def test_input_method_is_generic_for_other_copy_and_candidates(self):
        root = build_input_method("08:05", colon_visible=False, parent_page_name="主菜单",
                                  text="alpha beta gamma", composition="",
                                  candidates=("你好", "你很"), selected_index=0, caret=False)
        status = root.children[0]
        self.assertEqual((status.page_name, status.parent_page_name, status.time_text, status.colon_visible),
                         ("输入法", "主菜单", "08:05", False))
        self.assertIsNone(find(root, "input-composition"))
        self.assertIsNone(find(root, "input-caret"))
        self.assertEqual(find(root, "input-line-0").content, "alpha beta gamma")
        chips = find(root, "input-candidates")
        self.assertEqual([(c.label, c.selected, c.width) for c in chips.children],
                         [("你好", True, 50), ("你很", False, 50)])
        empty = build_input_method("08:05", text="", composition="", candidates=("你好",), selected_index=0)
        caret = find(empty, "input-caret")
        self.assertEqual((caret.x, caret.y), (9, 37))

    def test_input_method_rejects_bad_custom_arguments(self):
        defaults = dict(text=INPUT_DEFAULT_TEXT, composition=INPUT_DEFAULT_COMPOSITION,
                        candidates=INPUT_DEFAULT_CANDIDATES, selected_index=INPUT_DEFAULT_SELECTED,
                        caret=True)
        for change, error in [({"text": 3}, TypeError), ({"composition": None}, TypeError),
                              ({"candidates": "你好"}, TypeError),
                              ({"candidates": ("你好", "")}, ValueError), ({"candidates": ("你好", 2)}, ValueError),
                              ({"selected_index": 8}, ValueError), ({"selected_index": -1}, ValueError),
                              ({"selected_index": True}, ValueError), ({"caret": 1}, TypeError),
                              ({"page_name": 7}, TypeError),
                              ({"cursor": -1}, ValueError), ({"cursor": len(INPUT_DEFAULT_TEXT) + 1}, ValueError),
                              ({"cursor": True}, ValueError), ({"cursor": "2"}, ValueError)]:
            args = dict(defaults)
            args.update(change)
            with self.subTest(change=change), self.assertRaises(error):
                build_input_method(SAMPLE_TIME, **args)

    def test_input_method_shows_six_lines_at_any_scroll_offset_and_ln_follows_caret_row(self):
        six = "\n".join("line%d" % i for i in range(1, 7))
        self.assertEqual(INPUT_MAX_LINES, 6)
        self.assertEqual(INPUT_MAX_TEXT_LINES, 128)
        root = build_input_method(SAMPLE_TIME, text=six, composition="", candidates=("你好",), selected_index=0)
        lines = [c for c in root.children if c.key.startswith("input-line-")]
        self.assertEqual(len(lines), 6)
        self.assertEqual([c.y for c in lines], [32 + 22 * i for i in range(6)])
        self.assertEqual(find(root, "input-caret").y, 32 + 5 * 22 + 5)
        self.assertEqual(find(root, "status-line").content, "Ln6")
        seventh = six + "\nline7"
        top = build_input_method(SAMPLE_TIME, text=seventh, composition="", candidates=(), selected_index=0)
        self.assertEqual([c.key for c in top.children if c.key.startswith("input-line-")],
                         ["input-line-%d" % i for i in range(6)])
        self.assertIsNone(find(top, "input-caret"), "the caret on hidden row 7 must not be drawn")
        self.assertEqual(find(top, "status-line").content, "Ln7")
        for requested, visible, caret_y in ((1, range(1, 7), 147), (4, range(1, 7), 147), (True, None, None), (-1, None, None)):
            with self.subTest(scroll_top=requested):
                if visible is None:
                    with self.assertRaises(ValueError):
                        build_input_method(SAMPLE_TIME, text=seventh, composition="", candidates=(), scroll_top=requested)
                else:
                    moved = build_input_method(SAMPLE_TIME, text=seventh, composition="", candidates=(), scroll_top=requested)
                    self.assertEqual([c.key for c in moved.children if c.key.startswith("input-line-")],
                                     ["input-line-%d" % i for i in visible])
                    self.assertEqual([c.y for c in moved.children if c.key.startswith("input-line-")],
                                     [32 + 22 * i for i in range(6)])
                    self.assertEqual((find(moved, "input-caret").y, find(moved, "status-line").content), (caret_y, "Ln7"))

    def test_empty_candidates_custom_title_and_selected_caret_positions(self):
        root = build_input_method(SAMPLE_TIME, page_name="Search", text="ab\ncd", composition="",
                                  candidates=(), selected_index=999, cursor=4)
        self.assertEqual(root.children[0].page_name, "Search")
        self.assertIsNone(find(root, "input-candidates"))
        self.assertEqual((find(root, "input-caret").x, find(root, "input-caret").y), (16, 59))
        self.assertEqual(visible_keys(root), ["status-bar", "input-line-0", "input-line-1", "input-caret", "input-divider"])
        for cursor, x, y in ((0, 9, 37), (1, 18, 37), (2, 28, 37), (3, 9, 59), (4, 16, 59), (5, 25, 59)):
            with self.subTest(cursor=cursor):
                one = build_input_method(SAMPLE_TIME, text="ab\ncd", composition="", candidates=(), cursor=cursor)
                at = find(one, "input-caret")
                self.assertEqual((at.x, at.y), (x, y))

    def test_candidate_focus_scrolls_a_six_chip_window_on_screen(self):
        self.assertEqual(candidate_window(INPUT_DEFAULT_CANDIDATES, 6), (
            (2, "你会", 8, 50), (3, "你还", 62, 50), (4, "你和", 116, 50),
            (5, "你很", 170, 50), (6, "拟合", 224, 50)))
        for selected, labels in ((6, INPUT_DEFAULT_CANDIDATES[2:7]), (7, INPUT_DEFAULT_CANDIDATES[3:8])):
            with self.subTest(selected=selected):
                root = build_input_method(SAMPLE_TIME, selected_index=selected)
                chips = find(root, "input-candidates")
                self.assertEqual(tuple(c.label for c in chips.children), labels)
                self.assertEqual(tuple(c.x + chips.x for c in chips.children), (8, 62, 116, 170, 224))
                self.assertTrue(all(c.selected is (i == 4) for i, c in enumerate(chips.children)))
                self.assertEqual(digest(render_tree(root, 320, 240)), {
                    6: "bdf4c5098d6582651ded91a0d0791d1892ffa771219acd2803b29df1210ff66e",
                    7: "2a1fb26ee0b206361fcaa80e745d29dad42202cfdf5c5439a6c248700e563e82",
                }[selected])

    def test_message_box_default_figma_spec_and_golden(self):
        root = build_message_box(SAMPLE_TIME)
        self.assertEqual((root.key, root.width, root.height, root.background),
                         ("message-box", 320, 240, theme.BACKGROUND))
        self.assertEqual(visible_keys(root), ["status-bar", "message-header", "message-line-0",
                                              MESSAGE_CANCEL_KEY, MESSAGE_CONFIRM_KEY])
        status, header, line, cancel, confirm = root.children
        self.assertEqual((status.page_name, status.parent_page_name, status.show_back, status.clock_font),
                         ("消息", "Parent", True, "regular14"))
        self.assertEqual((header.content, header.font, header.color, header.x, header.y,
                          header.width, header.height),
                         ("Header", "regular20", theme.ON_SURFACE, 8, 32, 304, 29))
        self.assertEqual((line.content, line.font, line.color, line.x, line.y, line.width, line.height),
                         ("Message", "regular14", theme.ON_SURFACE, 8, 69, 304, 20))
        self.assertEqual((cancel.label, cancel.style, cancel.icon, cancel.glyph, cancel.state,
                          cancel.x, cancel.y, cancel.width, cancel.height),
                         ("取消", "default", "right", "cancel", "rest", 8, 204, 148, 28))
        self.assertEqual((confirm.label, confirm.style, confirm.icon, confirm.glyph, confirm.state,
                          confirm.x, confirm.y, confirm.width, confirm.height),
                         ("确定", "primary", "right", "check", "focused", 164, 204, 148, 28))
        self.assertEqual(digest(render_tree(root, 320, 240)),
                         "a6fb4cff4215aa6e90b00821cc45540d926dcbe29ddb0a9eb4e065b034190573")
        self.assertEqual(build_message_box().children[0].time_text, CLOCK_FALLBACK)
        self.assertEqual(digest(render_tree(build_message_box(), 320, 240)),
                         "f7464fba50af8e5dde0bad3474dd92337ff6a76094d25e2b657e2e4d1f3c2826")
        runtime = Runtime(build_message_box(SAMPLE_TIME, interactive=True), 320, 240, focused_key=MESSAGE_CONFIRM_KEY)
        self.assertEqual((runtime.focused_key, digest(runtime.surface)),
                         (MESSAGE_CONFIRM_KEY, digest(render_tree(root, 320, 240))))
        runtime.handle_key("down")
        self.assertEqual(runtime.focused_key, MESSAGE_CANCEL_KEY)
        self.assertNotEqual(digest(runtime.surface), digest(render_tree(root, 320, 240)))

    def test_message_box_is_generic_and_preserves_paragraphs(self):
        from firefly_ui.renderer import measure_text
        long_message = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau upsilon phi chi psi omega"
        root = build_message_box("08:05", parent_page_name="主菜单", header="Confirm",
                                 message=long_message, cancel_label="No", confirm_label="Yes")
        status = root.children[0]
        self.assertEqual((status.page_name, status.parent_page_name), ("消息", "主菜单"))
        self.assertEqual(MESSAGE_PAGE_NAME, "消息")
        self.assertEqual(MessageBoxApp.title, MESSAGE_PAGE_NAME)
        # The generic dialog's PageName is fixed, even for a custom discard prompt.
        with self.assertRaisesRegex(TypeError, "unexpected keyword argument 'page_name'"):
            build_message_box(SAMPLE_TIME, page_name="放弃修改")
        with self.assertRaisesRegex(TypeError, "unexpected keyword argument 'page_name'"):
            MessageBoxApp(page_name="放弃修改")
        header, cancel, confirm = find(root, "message-header"), find(root, MESSAGE_CANCEL_KEY), find(root, MESSAGE_CONFIRM_KEY)
        self.assertEqual((header.content, cancel.label, confirm.label), ("Confirm", "No", "Yes"))
        lines = [c for c in root.children if c.key.startswith("message-line-")]
        self.assertGreater(len(lines), 1)
        self.assertEqual(tuple(c.content for c in lines), wrap_text(long_message, "regular14", 304))
        self.assertTrue(all(measure_text(c.content, "regular14") <= 304 for c in lines))
        self.assertEqual([c.y for c in lines], [69 + 20 * i for i in range(len(lines))])
        paragraphs = build_message_box(SAMPLE_TIME, message="hello\n\nworld")
        self.assertEqual([(c.key, c.content, c.y) for c in paragraphs.children if c.key.startswith("message-line-")],
                         [("message-line-0", "hello", 69), ("message-line-2", "world", 109)])
        for name in ("header", "message", "cancel_label", "confirm_label", "parent_page_name"):
            with self.subTest(field=name), self.assertRaises(TypeError):
                build_message_box(SAMPLE_TIME, **{name: None})


class NavigationHostTests(unittest.TestCase):
    def stack(self):
        page = HomePage()
        runtime = Runtime(page.build(SAMPLE_TIME), 320, 240)
        navigator = Navigator(runtime, SAMPLE_TIME, root=page, adopt=True)
        return navigator, runtime

    @staticmethod
    def press(navigator, physical_key):
        """Translate a physical KEY number through the product keyboard map."""
        return navigator.handle_key(home_logical_key(KEY_ROLES[physical_key]))

    def test_physical_keymap_separates_ok_exe_and_arrows(self):
        self.assertEqual({k: KEY_ROLES[k] for k in (6, 9, 10, 52)},
                         {6: "right", 9: "back", 10: "ok", 52: "exe"})
        self.assertEqual([home_logical_key(KEY_ROLES[k]) for k in (6, 9, 10, 52)],
                         ["right", "back", "ok", "exe"])
        self.assertEqual([home_logical_key(KEY_ROLES[k]) for k in (5, 11, 12)],
                         ["up", "left", "down"])

    def open_menu(self, nav, runtime):
        self.assertTrue(self.press(nav, 12))
        self.assertEqual((runtime.focused_key, runtime.revision), ("home-menu", 2))
        self.assertTrue(self.press(nav, 10))
        self.assertEqual((nav.titles, nav.depth, runtime.focused_key, runtime.last_action),
                         (("主页", "主菜单"), 2, MENU_FIELD_KEY, "menu"))
        return nav.current

    def open_editor(self, nav, runtime, *, from_home=False):
        if from_home:
            menu = self.open_menu(nav, runtime)
        else:
            menu = nav.current
        self.assertIsInstance(menu, MenuApp)
        self.assertTrue(self.press(nav, 10))
        method = nav.current
        self.assertIsInstance(method, InputMethodApp)
        self.assertEqual((nav.titles, nav.depth, runtime.focused_key, runtime.last_action),
                         (("主页", "主菜单", menu.field_label), 3, None, "edit-field"))
        return menu, method

    def test_home_menu_field_editor_round_trip_uses_the_field_label_as_title(self):
        nav, runtime = self.stack()
        self.assertEqual((nav.titles, nav.depth, runtime.focused_key, runtime.revision),
                         (("主页",), 1, "home-calculator", 1))
        menu = self.open_menu(nav, runtime)
        self.assertEqual(find(runtime.view, "page-name").content, MENU_PAGE_NAME)
        self.assertEqual(find(runtime.view, "parent-page-name").content, "主页")
        field = find(runtime.view, MENU_FIELD_KEY)
        self.assertEqual((field.value, field.state), (MENU_FIELD_VALUE, "auto"))
        self.assertTrue(nav.handle_key("next"))
        self.assertEqual(runtime.focused_key, MENU_MESSAGE_KEY)
        self.assertTrue(nav.handle_key("prev"))
        self.assertEqual(runtime.focused_key, MENU_FIELD_KEY)
        # OK on the focused TextField opens the generic editor seeded from its value.
        menu, method = self.open_editor(nav, runtime)
        self.assertEqual((method.title, method.text, method.original_text, method.dirty,
                          method.composition, method.candidates, method.selected_index, method.cursor),
                         ("测试", MENU_FIELD_VALUE, MENU_FIELD_VALUE, False, "", (), None, len(MENU_FIELD_VALUE)))
        self.assertEqual(find(runtime.view, "parent-page-name").content, "主菜单")
        self.assertEqual(find(runtime.view, "page-name").content, "测试")
        self.assertEqual(find(runtime.view, "input-line-0").content, MENU_FIELD_VALUE)
        self.assertIsNone(find(runtime.view, "input-composition"))
        self.assertIsNone(find(runtime.view, "input-candidates"))
        # With no composition, left/right move the caret. Vertical keys on one short line keep its column.
        revision = runtime.revision
        for key, expected in (("right", 4), ("left", 3), ("down", 3), ("up", 3), ("right", 4)):
            self.assertTrue(nav.handle_key(key))
            self.assertEqual(method.cursor, expected)
            self.assertIsNone(method.selected_index)
            self.assertFalse(method.dirty)
        self.assertEqual(runtime.revision, revision + 5)
        self.assertEqual(find(runtime.view, "input-caret").x, 8 + measure_text(MENU_FIELD_VALUE, "regular16") + 1)
        # Unchanged back exits without any dialog or commit.
        self.assertTrue(self.press(nav, 9))
        self.assertEqual((nav.current, nav.depth, menu.field_value, runtime.focused_key),
                         (menu, 2, MENU_FIELD_VALUE, MENU_FIELD_KEY))
        # The title follows the configured field label into the editor and its prompts.
        menu.field_label = "设置"
        menu, method = self.open_editor(nav, runtime)
        self.assertEqual((method.title, find(runtime.view, "page-name").content), ("设置", "设置"))
        self.assertEqual(find(runtime.view, "parent-page-name").content, "主菜单")

    def test_input_method_app_validates_custom_title_and_editable_state(self):
        self.assertEqual(InputMethodApp(page_name="自定义").title, "自定义")
        self.assertEqual(InputMethodApp().title, "输入法")
        self.assertIsNone(InputMethodApp(composition="ni", candidates=(), selected_index=999).selected_index)
        for kwargs, error in (({"page_name": 7}, TypeError), ({"text": 3, "composition": ""}, TypeError),
                              ({"composition": None}, TypeError), ({"candidates": "你好"}, TypeError),
                              ({"candidates": ("你好", "")}, ValueError), ({"candidates": ("你好", 2)}, ValueError),
                              ({"selected_index": 8}, ValueError), ({"selected_index": True}, ValueError),
                              ({"cursor": -1}, ValueError),
                              ({"cursor": len(INPUT_DEFAULT_TEXT) + 1}, ValueError),
                              ({"cursor": True}, ValueError), ({"on_commit": "commit"}, TypeError)):
            with self.subTest(kwargs=kwargs), self.assertRaises(error):
                InputMethodApp(**kwargs)

    def test_candidates_cycle_on_left_right_and_scroll_while_up_down_only_move_the_caret(self):
        nav, runtime = self.stack()
        method = InputMethodApp(page_name="输入法")
        nav.push(method)
        self.assertEqual(nav.titles, ("主页", "输入法"))
        self.assertEqual((find(runtime.view, "page-name").content, find(runtime.view, "parent-page-name").content),
                         ("输入法", "主页"))
        original_cursor = len(INPUT_DEFAULT_TEXT)
        self.assertEqual(method.cursor, original_cursor)
        # Left and right cycle the selection across all eight candidates; the on-screen window follows it.
        for key, expected in (("left", 0), ("prev", 7), ("next", 0), ("right", 1), ("right", 2),
                              ("right", 3), ("right", 4), ("right", 5), ("right", 6), ("right", 7)):
            self.assertTrue(nav.handle_key(key))
            self.assertEqual(method.selected_index, expected)
            self.assertEqual(method.cursor, original_cursor)
            self.assertFalse(method.dirty)
            chips = find(runtime.view, "input-candidates")
            visible = candidate_window(method.candidates, expected)
            self.assertEqual(tuple(c.label for c in chips.children), tuple(p[1] for p in visible))
            self.assertEqual(tuple(c.x + chips.x for c in chips.children), tuple(p[2] for p in visible))
            self.assertEqual([c.label for c in chips.children if c.selected], [INPUT_DEFAULT_CANDIDATES[expected]])
        self.assertEqual(tuple(c.label for c in find(runtime.view, "input-candidates").children),
                         INPUT_DEFAULT_CANDIDATES[3:8])
        self.assertEqual([i for i, c in enumerate(find(runtime.view, "input-candidates").children) if c.selected], [4])
        # Up/down never alter the highlight; they move through visual rows at the closest column.
        text = method.text
        for physical, direction in ((5, -1), (5, -1), (12, 1), (12, 1)):
            before = method.cursor
            self.assertTrue(self.press(nav, physical))
            expected = move_cursor_vertical(text, "regular16", 304, before, direction)
            self.assertEqual(method.cursor, expected)
            self.assertEqual(method.selected_index, 7)
            row, offset = caret_position(text, "regular16", 304, expected)
            caret = find(runtime.view, "input-caret")
            self.assertEqual((caret.x, caret.width, caret.y), (8 + offset + 1, 1, 32 + row * 22 + 5))
        self.assertEqual([caret_position(text, "regular16", 304, c) for c in (original_cursor, method.cursor)][0],
                         (2, 132))
        # Clock ticks rebuild around the draft and selected candidate without a redraw or losing state.
        revision = runtime.revision
        cursor, selected = method.cursor, method.selected_index
        self.assertTrue(nav.update_clock("20:15", False, redraw=False))
        self.assertEqual((runtime.revision, nav.current is method, method.text, method.dirty,
                          method.cursor, method.selected_index),
                         (revision, True, text, False, cursor, selected))
        self.assertEqual((runtime.view.children[0].time_text, runtime.view.children[0].colon_visible), ("20:15", False))
        self.assertFalse(nav.update_clock("20:15", False, redraw=False))
        self.assertEqual(runtime.revision, revision)
        # KEY9 clears an active composition first: still in the editor, caret and draft untouched.
        revision = runtime.revision
        self.assertTrue(self.press(nav, 9))
        self.assertEqual((nav.current is method, nav.depth, runtime.focused_key, method.composition,
                          method.candidates, method.selected_index, method.cursor, method.text, method.dirty),
                         (True, 2, None, "", (), None, cursor, text, False))
        self.assertEqual(runtime.revision, revision + 1)
        self.assertIsNone(find(runtime.view, "input-composition"))
        self.assertIsNone(find(runtime.view, "input-candidates"))
        self.assertTrue(self.press(nav, 9))
        self.assertIsInstance(nav.current, HomePage)
        self.assertEqual(nav.depth, 1)

    def test_without_candidates_horizontal_keys_move_the_caret_and_vertical_keys_keep_the_column(self):
        nav, runtime = self.stack()
        text = "ab\ncde"
        method = InputMethodApp(text=text, composition="", candidates=(), cursor=4)
        nav.push(method)
        for key, expected in (("left", 3), ("prev", 2), ("left", 1), ("left", 0), ("left", 0)):
            self.assertTrue(nav.handle_key(key))
            self.assertEqual(method.cursor, expected)
        for key, expected in (("right", 1), ("next", 2), ("right", 3), ("right", 4)):
            self.assertTrue(nav.handle_key(key))
            self.assertEqual(method.cursor, expected)
            row, offset = caret_position(text, "regular16", 304, expected)
            caret = find(runtime.view, "input-caret")
            self.assertEqual((caret.x, caret.width, caret.y), (8 + offset + 1, 1, 32 + row * 22 + 5))
        before = method.cursor
        self.assertTrue(nav.handle_key("up"))
        self.assertEqual(method.cursor, move_cursor_vertical(text, "regular16", 304, before, -1))
        self.assertEqual(caret_position(text, "regular16", 304, method.cursor)[0], 0)
        before = method.cursor
        self.assertTrue(nav.handle_key("down"))
        self.assertEqual(method.cursor, move_cursor_vertical(text, "regular16", 304, before, 1))
        self.assertEqual(caret_position(text, "regular16", 304, method.cursor)[0], 1)
        self.assertIsNone(method.selected_index)
        self.assertFalse(method.dirty)
        self.assertTrue(self.press(nav, 9))
        self.assertEqual((nav.depth, method.text, method.cursor), (1, text, 4))

    def test_ok_inserts_the_selected_candidate_at_the_caret_without_committing(self):
        nav, runtime = self.stack()
        committed = []
        method = InputMethodApp(on_commit=committed.append, page_name="测试", text="ab", cursor=1,
                                composition="ni", candidates=("你", "你好"), selected_index=1)
        nav.push(method)
        self.assertEqual((nav.titles, find(runtime.view, "page-name").content), (("主页", "测试"), "测试"))
        self.assertTrue(method.composing)
        self.assertTrue(nav.handle_key("ok"))
        self.assertEqual((method.text, method.cursor, method.composition, method.candidates,
                          method.selected_index, method.dirty, committed),
                         ("a你好b", 3, "", (), None, True, []))
        self.assertIs(nav.current, method)
        self.assertEqual(runtime.focused_key, None)
        self.assertEqual(find(runtime.view, "input-line-0").content, "a你好b")
        self.assertIsNone(find(runtime.view, "input-composition"))
        self.assertIsNone(find(runtime.view, "input-candidates"))
        expected_x = 8 + measure_text("a你好", "regular16") + 1
        self.assertEqual(find(runtime.view, "input-caret").x, expected_x)
        # A highlight is only a preview: editing never invokes the field commit callback.
        self.assertEqual(committed, [])
        self.assertTrue(nav.handle_key("ok"))  # no candidates now: ask before saving and exiting
        self.assertIsInstance(nav.current, MessageBoxApp)
        self.assertEqual((nav.titles, runtime.focused_key, committed),
                         (("主页", "测试", "消息"), MESSAGE_CONFIRM_KEY, []))
        self.assertEqual(find(runtime.view, "parent-page-name").content, "测试")

    def test_exe_with_candidates_commits_the_selection_and_otherwise_appends_a_newline(self):
        nav, runtime = self.stack()
        method = InputMethodApp(text="abc", composition="ni", candidates=("你", "你好"), selected_index=1)
        nav.push(method)
        self.assertTrue(self.press(nav, 52))
        # EXE is an accept key while a candidate is highlighted: insert that
        # choice (not a newline), clear the composition and keep editing.
        self.assertEqual((nav.current is method, nav.depth, method.text, method.cursor, method.dirty,
                          method.composition, method.candidates, method.selected_index),
                         (True, 2, "abc你好", 5, True, "", (), None))
        self.assertEqual(find(runtime.view, "input-line-0").content, "abc你好")
        self.assertEqual((find(runtime.view, "input-caret").x, find(runtime.view, "input-caret").y), (67, 37))
        self.assertEqual(find(runtime.view, "status-line").content, "Ln1")
        self.assertIsNone(find(runtime.view, "input-composition"))
        self.assertIsNone(find(runtime.view, "input-candidates"))
        # With no candidates left EXE keeps its original newline behavior.
        revision = runtime.revision
        self.assertTrue(self.press(nav, 52))
        self.assertGreater(runtime.revision, revision)
        self.assertEqual((nav.current is method, nav.depth, method.text, method.cursor, method.dirty),
                         (True, 2, "abc你好\n", 6, True))
        self.assertEqual([c.content for c in runtime.view.children if c.key.startswith("input-line-")],
                         ["abc你好"])
        self.assertEqual((find(runtime.view, "input-caret").x, find(runtime.view, "input-caret").y), (9, 59))
        self.assertEqual(find(runtime.view, "status-line").content, "Ln2")
        # Back on a dirty draft still asks before discarding, and cancelling
        # restores the editor with both the inserted candidate and newline.
        self.assertTrue(self.press(nav, 9))
        self.assertIsInstance(nav.current, MessageBoxApp)
        self.assertEqual((nav.current.title, nav.titles, find(runtime.view, "message-header").content),
                         ("消息", ("主页", "输入法", "消息"), "放弃修改？"))
        self.assertEqual(find(runtime.view, "parent-page-name").content, "输入法")
        self.assertTrue(self.press(nav, 9))
        self.assertEqual((nav.current is method, method.text, method.cursor, method.scroll_top),
                         (True, "abc你好\n", 6, 0))
        self.assertEqual(find(runtime.view, "status-line").content, "Ln2")

    def test_ok_without_candidates_asks_to_save_and_exit_and_handles_cancel_and_confirm(self):
        nav, runtime = self.stack()
        menu, method = self.open_editor(nav, runtime, from_home=True)
        self.assertFalse(method.dirty)
        # Even a pristine draft asks before saving and leaving.
        self.assertTrue(self.press(nav, 10))
        self.assertIsInstance(nav.current, MessageBoxApp)
        self.assertEqual((nav.titles, runtime.focused_key), (("主页", "主菜单", "测试", "消息"), MESSAGE_CONFIRM_KEY))
        self.assertEqual((find(runtime.view, "message-header").content, find(runtime.view, "message-line-0").content),
                         (SAVE_EXIT_HEADER, SAVE_EXIT_MESSAGE))
        self.assertEqual((find(runtime.view, MESSAGE_CANCEL_KEY).label, find(runtime.view, MESSAGE_CONFIRM_KEY).label),
                         (SAVE_EXIT_KEEP_LABEL, SAVE_EXIT_CONFIRM_LABEL))
        self.assertEqual(find(runtime.view, "page-name").content, "消息")
        self.assertEqual(find(runtime.view, "parent-page-name").content, "测试")
        self.assertTrue(self.press(nav, 9))
        self.assertEqual((nav.current is method, nav.depth, runtime.focused_key, menu.field_value,
                          method.text, method.dirty, method.cursor), (True, 3, None, "Text", "Text", False, 4))
        # A draft changed with EXE survives a cancelled save prompt.
        self.assertTrue(self.press(nav, 52))
        self.assertTrue(self.press(nav, 10))
        self.assertEqual((nav.current.title, runtime.focused_key), ("消息", MESSAGE_CONFIRM_KEY))
        self.assertTrue(self.press(nav, 12))
        self.assertEqual(runtime.focused_key, MESSAGE_CANCEL_KEY)
        self.assertTrue(self.press(nav, 52))  # EXE also activates the focused Cancel button
        self.assertEqual((nav.current is method, nav.depth, runtime.focused_key, runtime.last_action, menu.field_value,
                          method.text, method.dirty, method.cursor), (True, 3, None, "cancel", "Text", "Text\n", True, 5))
        # Now confirm with EXE: the whole draft goes back to the field and the editor pops itself.
        self.assertTrue(self.press(nav, 10))
        self.assertEqual((nav.current.title, nav.depth, runtime.focused_key, menu.field_value, method.dirty),
                         ("消息", 4, MESSAGE_CONFIRM_KEY, "Text", True))
        self.assertTrue(self.press(nav, 10))  # OK again activates the focused 保存并退出 button
        self.assertEqual((nav.current is menu, nav.depth, runtime.focused_key, runtime.last_action, menu.field_value,
                          method.dirty), (True, 2, MENU_FIELD_KEY, "confirm", "Text\n", True))
        self.assertEqual(find(runtime.view, MENU_FIELD_KEY).value, "Text\n")
        self.assertEqual(find(runtime.view, "parent-page-name").content, "主页")
        # Re-entering preserves committed newlines; an unchanged OK still asks first.
        menu, method = self.open_editor(nav, runtime)
        self.assertEqual((method.original_text, method.text, method.dirty, method.cursor), ("Text\n", "Text\n", False, 5))
        self.assertTrue(self.press(nav, 10))
        self.assertEqual(nav.titles, ("主页", "主菜单", "测试", "消息"))
        self.assertTrue(self.press(nav, 9))
        self.assertEqual((nav.current is method, method.text, method.dirty), (True, "Text\n", False))

    def test_failed_save_keeps_the_dialog_and_dirty_draft_for_retry(self):
        nav, runtime = self.stack()
        calls = []

        def fail(value):
            calls.append(value)
            raise RuntimeError("commit rejected")

        method = InputMethodApp(on_commit=fail, text="Text", composition="", candidates=())
        nav.push(method)
        self.assertTrue(self.press(nav, 52))
        self.assertTrue(self.press(nav, 10))
        dialog = nav.current
        self.assertIsInstance(dialog, MessageBoxApp)
        self.assertEqual((method.text, method.dirty, nav.depth, runtime.focused_key), ("Text\n", True, 3, MESSAGE_CONFIRM_KEY))
        with self.assertRaisesRegex(RuntimeError, "commit rejected"):
            self.press(nav, 10)
        self.assertIs(nav.current, dialog)
        self.assertEqual((nav.depth, calls, method.text, method.dirty, nav.titles),
                         (3, ["Text\n"], "Text\n", True, ("主页", "输入法", "消息")))
        method.on_commit = None
        self.assertTrue(self.press(nav, 10), "after a transient failure the same draft can be retried")
        self.assertIsInstance(nav.current, HomePage)
        self.assertEqual((nav.depth, nav.titles, runtime.last_action, method.text), (1, ("主页",), "confirm", "Text\n"))

    def test_exe_inserts_at_cursor_and_seventh_line_scrolls_viewport_with_new_ln(self):
        nav, runtime = self.stack()
        committed = []
        text = "abcd"
        first = InputMethodApp(on_commit=committed.append, text=text, composition="", candidates=(), cursor=2)
        nav.push(first)
        self.assertTrue(self.press(nav, 52))
        self.assertEqual((first.text, first.cursor, first.dirty), ("ab\ncd", 3, True))
        self.assertEqual([c.content for c in runtime.view.children if c.key.startswith("input-line-")], ["ab", "cd"])
        self.assertEqual((find(runtime.view, "input-caret").x, find(runtime.view, "input-caret").width,
                          find(runtime.view, "input-caret").y), (9, 1, 59))
        self.assertTrue(self.press(nav, 9))
        self.assertIsInstance(nav.current, MessageBoxApp)
        self.assertTrue(self.press(nav, 10))  # discard confirm -> back to Home
        self.assertIsInstance(nav.current, HomePage)
        self.assertEqual((committed, first.text, first.cursor, first.dirty, first.composition, first.candidates),
                         ([], "abcd", 4, False, "", ()))
        lines = "\n".join("line%d" % i for i in range(1, 7))
        method = InputMethodApp(on_commit=committed.append, text=lines, composition="", candidates=())
        nav.push(method)
        self.assertFalse(method.dirty)
        self.assertEqual((method.scroll_top, method.current_line, find(runtime.view, "status-line").content), (0, 6, "Ln6"))
        self.assertEqual((find(runtime.view, "input-caret").x, find(runtime.view, "input-caret").y), (46, 147))
        self.assertTrue(nav.handle_key("exe"))
        full = lines + "\n"
        self.assertEqual((method.text, method.cursor, method.dirty), (full, len(full), True))
        self.assertEqual((len(wrap_text(full, "regular16", 304)), method.scroll_top, method.current_line), (7, 1, 7))
        self.assertEqual([c.key for c in runtime.view.children if c.key.startswith("input-line-")],
                         ["input-line-%d" % i for i in range(1, 6)])
        self.assertEqual([c.content for c in runtime.view.children if c.key.startswith("input-line-")],
                         ["line2", "line3", "line4", "line5", "line6"])
        self.assertEqual((find(runtime.view, "input-caret").x, find(runtime.view, "input-caret").y), (9, 147))
        self.assertEqual(find(runtime.view, "status-line").content, "Ln7")
        self.assertEqual(committed, [])
        self.assertTrue(self.press(nav, 10))
        self.assertIsInstance(nav.current, MessageBoxApp)
        self.assertEqual(committed, [])
        self.assertTrue(self.press(nav, 10))
        self.assertEqual(committed, [full], "confirm commits the complete draft including its EXE newline")
        self.assertIsInstance(nav.current, HomePage)
        self.assertEqual((nav.depth, method.dirty), (1, True), "the popped editor is not silently reset")

    def test_exe_activates_focused_buttons_everywhere_but_never_an_auto_text_field(self):
        nav, runtime = self.stack()
        self.assertEqual((runtime.focused_key, runtime.last_action), ("home-calculator", None))
        self.assertTrue(self.press(nav, 52))  # Home primary button
        self.assertEqual((runtime.last_action, runtime.focused_key, runtime.revision), ("calculator", "home-calculator", 1))
        self.assertTrue(nav.handle_key("down"))
        self.assertTrue(self.press(nav, 52))  # Home "主菜单" button opens the real Menu page
        menu = nav.current
        self.assertIsInstance(menu, MenuApp)
        self.assertEqual((nav.titles, runtime.focused_key, runtime.last_action, runtime.revision),
                         (("主页", "主菜单"), MENU_FIELD_KEY, "menu", 3))
        self.assertTrue(self.press(nav, 10))
        self.assertIsInstance(nav.current, InputMethodApp)
        self.assertEqual((nav.depth, runtime.focused_key), (3, None))
        self.assertTrue(self.press(nav, 9))  # clean editor exits; selection is now on MENU_MESSAGE_KEY
        self.assertTrue(self.press(nav, 12))
        self.assertEqual((nav.depth, runtime.focused_key), (2, MENU_MESSAGE_KEY))
        self.assertTrue(self.press(nav, 52))  # Menu default Button with EXE opens the message dialog
        self.assertIsInstance(nav.current, MessageBoxApp)
        self.assertEqual((nav.titles, runtime.focused_key, runtime.last_action),
                         (("主页", "主菜单", "消息"), MESSAGE_CONFIRM_KEY, "show-message"))
        self.assertTrue(self.press(nav, 52))  # dialog primary confirm with EXE
        self.assertEqual((nav.current is menu, runtime.last_action, menu.message_result, runtime.focused_key),
                         (True, "confirm", "confirm", MENU_MESSAGE_KEY))
        self.assertTrue(self.press(nav, 52))
        self.assertIsInstance(nav.current, MessageBoxApp)
        self.assertTrue(nav.handle_key("next"))
        self.assertEqual(runtime.focused_key, MESSAGE_CANCEL_KEY)
        self.assertTrue(self.press(nav, 52))  # dialog Cancel button with EXE
        self.assertEqual((nav.current is menu, runtime.last_action, menu.message_result, runtime.focused_key),
                         (True, "cancel", "cancel", MENU_MESSAGE_KEY))
        # On a Menu the auto TextField is not a Button: EXE does nothing and never opens a dialog.
        menu = nav.current
        self.assertTrue(nav.handle_key("prev"))
        self.assertEqual(runtime.focused_key, MENU_FIELD_KEY)
        revision = runtime.revision
        self.assertFalse(self.press(nav, 52))
        self.assertEqual((nav.current is menu, nav.depth, runtime.focused_key, runtime.revision, runtime.last_action),
                         (True, 2, MENU_FIELD_KEY, revision, "cancel"))
        self.assertTrue(self.press(nav, 9))
        self.assertEqual((nav.titles, runtime.focused_key), (("主页",), "home-menu"))

    def test_key8_and_key14_page_carry_the_caret_and_ln_across_a_twenty_line_draft(self):
        nav, runtime = self.stack()
        doc = "\n".join("L%02d" % i for i in range(1, 21))
        method = InputMethodApp(text=doc, composition="", candidates=(), cursor=0)
        nav.push(method)

        def snapshot():
            rows = [c.content for c in runtime.view.children if c.key.startswith("input-line-")]
            caret = find(runtime.view, "input-caret")
            label = find(runtime.view, "status-line").content
            self.assertEqual(label, "Ln%d" % method.current_line)
            return rows, (caret.x, caret.y), label

        def page(physical):
            self.assertTrue(self.press(nav, physical))
            self.assertIs(nav.current, method)
            return snapshot()

        self.assertEqual(snapshot(), (["L%02d" % i for i in range(1, 7)], (9, 37), "Ln1"))
        self.assertTrue(self.press(nav, 14))
        self.assertEqual((method.scroll_top, method.current_line, method.cursor), (6, 7, 24))
        self.assertEqual(snapshot(), (["L%02d" % i for i in range(7, 13)], (9, 37), "Ln7"))
        self.assertEqual(page(14), (["L%02d" % i for i in range(13, 19)], (9, 37), "Ln13"))
        self.assertEqual(page(14), (["L%02d" % i for i in range(15, 21)], (9, 37), "Ln15"))
        # Last page: the caret can walk to the final line without scrolling
        # the viewport past its clamp; Ln follows the caret, not the offset.
        self.assertEqual(page(14), (["L%02d" % i for i in range(15, 21)], (9, 147), "Ln20"))
        self.assertEqual((method.scroll_top, method.cursor), (14, 76))
        self.assertEqual(page(14), (["L%02d" % i for i in range(15, 21)], (9, 147), "Ln20"))
        self.assertEqual(page(8), (["L%02d" % i for i in range(9, 15)], (9, 147), "Ln14"))
        self.assertEqual((method.scroll_top, method.current_line), (8, 14))
        self.assertEqual(page(8), (["L%02d" % i for i in range(3, 9)], (9, 147), "Ln8"))
        self.assertEqual((method.scroll_top, method.current_line), (2, 8))
        self.assertEqual(page(8), (["L%02d" % i for i in range(1, 7)], (9, 147), "Ln6"))
        self.assertEqual((method.scroll_top, method.current_line), (0, 6))
        self.assertEqual(page(8), (["L%02d" % i for i in range(1, 7)], (9, 37), "Ln1"))
        self.assertEqual((method.scroll_top, method.cursor), (0, 0))
        self.assertEqual(page(8), (["L%02d" % i for i in range(1, 7)], (9, 37), "Ln1"))
        self.assertEqual((method.text, method.dirty), (doc, False))

    def test_soft_wrapped_rows_drive_ln_and_minimal_auto_follow_without_newlines(self):
        nav, runtime = self.stack()
        text = "The Quick Brown Fox Jumps Over The Lazy Dog. " * 8
        wrapped = wrap_text(text, "regular16", 304)
        self.assertEqual(len(wrapped), 11)
        self.assertNotIn("\n", text)
        method = InputMethodApp(text=text, composition="", candidates=(), cursor=0)
        nav.push(method)
        self.assertTrue(self.press(nav, 4))  # ALPHA: language indicators do not hide Ln
        self.assertTrue(self.press(nav, 33))  # Alpha+7 switches to Chinese
        self.assertIsNotNone(find(runtime.view, "status-chinese"))
        self.assertEqual(find(runtime.view, "status-line").content, "Ln1")

        def state():
            rows = [c.content for c in runtime.view.children if c.key.startswith("input-line-")]
            self.assertEqual(rows, list(wrapped[method.scroll_top:method.scroll_top + 6]))
            self.assertEqual(find(runtime.view, "status-line").content, "Ln%d" % method.current_line)
            self.assertEqual((find(runtime.view, "input-caret").x, find(runtime.view, "input-caret").y),
                             (9, 37 + 22 * (method.current_line - 1 - method.scroll_top)))
            return method.current_line, method.scroll_top

        self.assertEqual(state(), (1, 0))
        observed = []
        for unused in range(6):
            self.assertTrue(self.press(nav, 12))
            observed.append(state())
        self.assertEqual(observed, [(2, 0), (3, 0), (4, 0), (5, 0), (6, 0), (7, 1)])
        self.assertTrue(self.press(nav, 12))
        self.assertEqual(state(), (8, 2))
        observed = []
        for unused in range(7):
            self.assertTrue(self.press(nav, 5))
            observed.append(state())
        self.assertEqual(observed, [(7, 2), (6, 2), (5, 2), (4, 2), (3, 2), (2, 1), (1, 0)])
        self.assertEqual((method.text, method.cursor, method.dirty), (text, 0, False))
        self.assertIsNotNone(find(runtime.view, "status-chinese"))
        # Back is about the draft, not scrolling: clean editor still exits.
        self.assertTrue(self.press(nav, 9))
        self.assertIsInstance(nav.current, HomePage)

    def test_text_cap_counts_visual_lines_and_a_full_editor_keeps_the_last_page(self):
        nav, runtime = self.stack()
        doc = "\n".join("L%03d" % i for i in range(1, 129))
        self.assertEqual((len(wrap_text(doc, "regular16", 304)), INPUT_MAX_TEXT_LINES), (128, 128))
        method = InputMethodApp(text=doc, composition="", candidates=())
        nav.push(method)
        self.assertEqual((method.scroll_top, method.current_line, method.cursor), (122, 128, len(doc)))
        self.assertEqual(find(runtime.view, "status-line").content, "Ln128")
        self.assertEqual((find(runtime.view, "status-line").x, find(runtime.view, "status-line").width), (231, 40))
        self.assertEqual([c.content for c in runtime.view.children if c.key.startswith("input-line-")],
                         ["L%03d" % i for i in range(123, 129)])
        self.assertEqual(find(runtime.view, "input-caret").y, 147)
        revision = runtime.revision
        self.assertTrue(self.press(nav, 52), "EXE is consumed even when the newline would exceed the cap")
        self.assertEqual(runtime.revision, revision + 1)
        self.assertEqual((method.text, method.cursor, method.dirty, method.scroll_top), (doc, len(doc), False, 122))
        self.assertFalse(method._insert("\n"))
        self.assertTrue(self.press(nav, 36))  # DEL still removes the final character
        self.assertEqual((len(method.text), method.cursor, method.dirty), (len(doc) - 1, len(doc) - 1, True))
        self.assertEqual((method.scroll_top, method.current_line), (122, 128))

    def test_status_bar_ln_label_validation_and_spacing_next_to_all_indicators(self):
        for bad in (0, -1, True, 1.0, "1"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                StatusBar(SAMPLE_TIME, line_number=bad)
        bar = StatusBar(SAMPLE_TIME, page_name="输入法", show_back=True, parent_page_name="Parent",
                        indicators=("chinese", "shift", "alpha"), clock_font="regular16", line_number=128)
        by_key = {c.key: c for c in bar.children}
        self.assertEqual([c.key for c in bar.children], ["back", "page-name", "status-line", "status-chinese",
                                                         "status-shift", "status-alpha", "clock"])
        self.assertEqual((by_key["status-line"].content, by_key["status-line"].font), ("Ln128", "regular14"))
        self.assertEqual((by_key["status-line"].x, by_key["status-line"].width), (173, 40))
        self.assertEqual(by_key["status-line"].x + by_key["status-line"].width + 6, by_key["status-chinese"].x)
        self.assertNotIn("status-line", [c.key for c in StatusBar(SAMPLE_TIME).children])

    def test_message_dialog_preferred_focus_survives_clock_tick(self):
        nav, runtime = self.stack()
        self.open_menu(nav, runtime)
        self.assertTrue(nav.handle_key("next"))
        self.assertTrue(nav.handle_key("ok"))
        self.assertIsInstance(nav.current, MessageBoxApp)
        self.assertEqual(runtime.focused_key, MESSAGE_CONFIRM_KEY)
        self.assertTrue(nav.update_clock("20:17", True))
        self.assertEqual((runtime.focused_key, nav.current.title, nav.depth, runtime.view.children[0].time_text),
                         (MESSAGE_CONFIRM_KEY, "消息", 3, "20:17"))

    def test_navigator_rejects_bad_arguments_without_changing_the_stack(self):
        nav, runtime = self.stack()
        with self.assertRaises(TypeError):
            Navigator(runtime, 1942)
        with self.assertRaises(TypeError):
            Navigator(runtime, "19:42", colon_visible=1)
        with self.assertRaises(TypeError):
            nav.push(object())
        self.assertEqual((nav.depth, nav.titles, runtime.focused_key), (1, ("主页",), "home-calculator"))
        self.assertFalse(nav.handle_key(None))
        self.assertFalse(nav.handle_key("not-a-key"))
        self.assertEqual(runtime.revision, 1)


class ThemeSwitchHostTests(unittest.TestCase):
    def test_new_pages_rebuild_with_an_alternate_theme_and_restore_cleanly(self):
        roles = dict(theme.LIGHT_SCHEME)
        roles.update({
            "background": "neutral-0", "on_surface": "neutral-100", "on_primary": "neutral-0",
            "primary": "neutral-90", "focus": "neutral-100", "on_surface_variant": "neutral-80",
            "status_bar": "neutral-30", "status_foreground": "neutral-100",
            "status_back_foreground": ("over", "neutral-100", "neutral-30", 204),
            "control_container": "neutral-80", "field_container": "neutral-100",
            "field_label": "neutral-50", "field_outline": "neutral-30",
            "select_outline": "neutral-100", "select_default_foreground": "purple-40",
        })
        probe = theme.Theme("test-pages-probe", roles)
        theme.register_theme(probe)
        previous = theme.set_theme(probe.name)
        try:
            menu = render_tree(build_menu(SAMPLE_TIME), 320, 240)
            self.assertEqual(pack(menu, 250, 48), probe.color("field_container"))
            self.assertEqual(pack(menu, 20, 80), probe.color("control_container"))
            self.assertEqual(pack(menu, 200, 2), probe.color("status_bar"))
            dialog = render_tree(build_message_box(SAMPLE_TIME), 320, 240)
            self.assertEqual(pack(dialog, 20, 220), probe.color("control_container"))
            self.assertEqual(pack(dialog, 180, 220), probe.color("primary"))
            default_chip = self.chip(False)
            selected_chip = self.chip(True)
            self.assertEqual(pack(default_chip, 12, 9), probe.color("control_container"))
            self.assertEqual(pack(selected_chip, 32, 15), probe.color("primary"))
            self.assertNotEqual(probe.color("field_container"), theme.FIELD_CONTAINER)
            self.assertNotEqual(probe.color("control_container"), theme.CONTROL_CONTAINER)
            self.assertEqual(compile_scene(build_menu(SAMPLE_TIME))[3][-1], probe.color("control_container"))
            nav = Navigator(Runtime(build_home(SAMPLE_TIME, interactive=True), 320, 240), SAMPLE_TIME)
            nav.push(MenuApp())
            self.assertEqual(pack(nav.runtime.surface, 20, 80), probe.color("control_container"))
        finally:
            theme.set_theme(previous)
            theme.THEMES.pop(probe.name, None)
        restored = render_tree(build_menu(SAMPLE_TIME), 320, 240)
        self.assertEqual(digest(restored), "aa6f883beaca4eff547857578f3e3c45ac06d0c5e6c97501a41e65f9da1f9917")
        self.assertEqual(pack(restored, 20, 80), theme.CONTROL_CONTAINER)

    @staticmethod
    def chip(selected):
        return render_tree(InputSelect("你好", selected=selected, x=8, y=8, width=50, height=33, key="chip"), 80, 50)


if __name__ == "__main__":
    unittest.main(verbosity=2)
