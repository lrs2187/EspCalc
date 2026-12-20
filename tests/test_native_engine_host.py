#!/usr/bin/env python3
"""Host contract tests for the real C Firefly engine, through the public UI API.

Uses tests/native_host.py to compile native/firefly_native/firefly_engine.c as a
desktop shared library.  These are not hardware measurements: the on-board test
in tests/test_native_render.py separately exercises the MicroPython binding.
"""
import contextlib
import gc
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import native_host
from test_ui_host import GOLDEN, build_button_test_grid, digest, pack
from firefly_ui import (Box, Button, Icon, Image, Spacer, Surface, Text, Runtime, Navigator,
                        TextField, InputSelect, layout_tree, render_tree, theme, StatusBar,
                        build_input_method, build_message_box,
                        STATUS_CLOCK_REGION_WIDTH)
from firefly_ui import surface as surface_backend
from firefly_ui.native_scene import compile_scene
from mini_apps.home import build_home
from mini_apps.menu import build_menu
from mini_apps.splash import build_splash

GOLDEN_TIME = "19:42"


@contextlib.contextmanager
def pure_backend():
    """Temporarily select the unchanged pure-Python reference renderer."""
    saved = surface_backend._native
    surface_backend._native = None
    try:
        yield
    finally:
        surface_backend._native = saved


def rect_tree(box):
    """Public LayoutBox tree as comparable rectangles, in document order."""
    return (box.x, box.y, box.width, box.height,
            [rect_tree(child) for child in box.children])


class NativeEngineHostTests(unittest.TestCase):
    def setUp(self):
        self.saved_backend = surface_backend._native
        self.backend = native_host.HostNativeModule()
        surface_backend._native = self.backend

    def tearDown(self):
        surface_backend._native = self.saved_backend

    def assert_same_render(self, root, width=320, height=240):
        """Both layouts and both whole RGB565 frames must be identical."""
        with pure_backend():
            expected_layout = rect_tree(layout_tree(root, width, height))
            expected = render_tree(root, width, height)
        native_layout = layout_tree(root, width, height)
        self.assertEqual(rect_tree(native_layout), expected_layout)
        actual = render_tree(root, width, height)
        self.assertEqual(bytes(actual.pixels), bytes(expected.pixels))
        return actual, expected

    def test_native_module_is_active_and_advertises_whole_frame_api(self):
        self.assertEqual(self.backend.version(), "0.3.1-native-font")
        self.assertIs(surface_backend._native, self.backend)
        self.assertEqual(self.backend.stats(), (0, 0))
        self.assertTrue(callable(self.backend.render))
        self.assertTrue(callable(self.backend.layout))
        for legacy in ("clear", "fill_rect", "draw_mask", "fill_pill", "pill_ring"):
            self.assertTrue(callable(getattr(self.backend, legacy)), legacy)

    def test_documented_golden_frames_match_native_pixels_and_layout(self):
        cases = [
            ("splash", build_splash(), 320, 240),
            ("home", build_home(GOLDEN_TIME), 320, 240),
            ("button_grid", build_button_test_grid(), 574, 230),
        ]
        for name, root, width, height in cases:
            with self.subTest(name=name):
                actual, _ = self.assert_same_render(root, width, height)
                self.assertEqual(digest(actual), GOLDEN[name][3])
                self.assertEqual((actual.width, actual.height, len(actual.pixels)),
                                 (width, height, width * height * 2))

    def test_interactive_home_focus_is_part_of_the_native_scene(self):
        with pure_backend():
            expected = Runtime(build_home(GOLDEN_TIME, interactive=True), 320, 240).surface
        actual = Runtime(build_home(GOLDEN_TIME, interactive=True), 320, 240).surface
        self.assertEqual(bytes(actual.pixels), bytes(expected.pixels))
        self.assertEqual(digest(actual),
                         "363f1febf13a3b9570b5d70348acf01c9ebfe06f9fba544492c4f1fec208c94a")
        self.assertEqual((self.backend.render_calls, self.backend.layout_calls), (1, 0))

    def test_clock_half_surfaces_match_both_reference_goldens(self):
        expected_hashes = {
            True: "3db3c9af40d53786de02e2197ff89875b3fd393e3b5da0cfec65ca033934facd",
            False: "05a59d3f03f475eecd039695f2c1648852464db1f1246a0ddda5960c12af523b",
        }
        for visible in (True, False):
            with self.subTest(colon_visible=visible):
                node = StatusBar("17:35", width=STATUS_CLOCK_REGION_WIDTH,
                                 colon_visible=visible, page_name=None)
                actual, _ = self.assert_same_render(node, STATUS_CLOCK_REGION_WIDTH, 24)
                self.assertEqual(digest(actual), expected_hashes[visible])

    def test_native_engine_follows_the_active_theme(self):
        roles = dict(theme.LIGHT_SCHEME)
        roles.update({
            "background": "neutral-0",
            "on_surface": "neutral-100",
            "on_primary": "neutral-0",
            "primary": "neutral-90",
            "outline": "neutral-30",
            "outline_variant": "neutral-50",
            "focus": "neutral-100",
            "black": "neutral-100",
            "on_surface_variant": "neutral-80",
            "surface_container_highest": "neutral-40",
            "status_bar": "neutral-40",
            "status_foreground": "neutral-100",
            "status_back_foreground": ("over", "neutral-100", "neutral-40", 204),
            "control_container": "neutral-80",
            "field_container": "neutral-80",
            "field_label": "neutral-100",
            "field_outline": "neutral-30",
            "select_outline": "neutral-30",
            "select_default_foreground": "neutral-100",
        })
        probe = theme.Theme("test-native-probe", roles)
        theme.register_theme(probe)
        previous = theme.set_theme(probe.name)
        try:
            view = build_home(GOLDEN_TIME)
            actual, _ = self.assert_same_render(view)
            actual_tokens = compile_scene(view)[3]
            self.assertEqual(actual_tokens, (
                probe.color("background"), probe.color("on_surface"),
                probe.color("on_primary"), probe.color("primary"),
                probe.color("outline"), probe.color("outline_variant"),
                probe.color("focus"), theme.BUTTON_WIDTH, theme.BUTTON_HEIGHT,
                theme.FOCUS_OUTSET, probe.color("control_container")))
            self.assertEqual((pack(actual, 100, 0), pack(actual, 100, 24),
                              pack(actual, 100, 63)),
                             (probe.color("status_bar"), probe.color("background"),
                              probe.color("primary")))
            self.assertEqual(pack(actual, 100, 99), probe.color("control_container"))
            self.assertNotEqual(pack(actual, 100, 0), theme.STATUS_BAR)
        finally:
            theme.set_theme(previous)
            theme.THEMES.pop(probe.name, None)
        restored = render_tree(build_home(GOLDEN_TIME), 320, 240)
        self.assertEqual(digest(restored), GOLDEN["home"][3])

    def test_generic_controls_and_pages_match_reference_pixels_and_layout(self):
        cases = [
            ("menu", build_menu(GOLDEN_TIME), "aa6f883beaca4eff547857578f3e3c45ac06d0c5e6c97501a41e65f9da1f9917"),
            ("input-method", build_input_method(GOLDEN_TIME), "efe62ff12b78a85258e1007f38768c494b7a84bf34373d9f35def62cf6a1fd56"),
            ("message-box", build_message_box(GOLDEN_TIME), "a6fb4cff4215aa6e90b00821cc45540d926dcbe29ddb0a9eb4e065b034190573"),
        ]
        for name, root, expected in cases:
            with self.subTest(name=name):
                actual, _ = self.assert_same_render(root)
                self.assertEqual(digest(actual), expected)
        # Single-line presentation is shared by both compilers; tabs and line breaks become spaces.
        raw = Box(width=220, height=50, background=theme.BACKGROUND, children=[
            TextField("A\r\nB\nC\tD", "Label", state="rest", x=8, y=8, key="field")])
        flat = Box(width=220, height=50, background=theme.BACKGROUND, children=[
            TextField("A B C D", "Label", state="rest", x=8, y=8, key="field")])
        actual, _ = self.assert_same_render(raw, 220, 50)
        with pure_backend():
            expected = render_tree(flat, 220, 50)
        self.assertEqual(bytes(actual.pixels), bytes(expected.pixels))
        rows = compile_scene(raw)[0]
        field = next(row for row in rows if row[0] == 7)
        self.assertEqual(field[11], len("A B C D"))
        # Disabled fields and optional runs are also exercised by the C painter.
        for root in (Box(width=220, height=50, background=theme.BACKGROUND, children=[
                        TextField("Locked", "Label", state="disabled", x=8, y=8, key="locked")]),
                     Box(width=220, height=50, background=theme.BACKGROUND, children=[
                        TextField("42", label="", icon=None, state="focused", x=8, y=8, key="bare")]),
                     Box(width=80, height=50, background=theme.BACKGROUND, children=[
                        InputSelect("你好", selected=True, x=8, y=8, width=50, height=33, key="chip")])):
            self.assert_same_render(root, root.width, root.height)

    def test_interactive_menu_and_dialog_focus_match_reference_renders(self):
        cases = [
            ("menu-text-field-focused", build_menu(GOLDEN_TIME, interactive=True), None,
             "8b7cce42fbd63797e0e88f573485a6051d11aab0137f1566beeab00cba472cbf"),
            ("message-confirm-focused", build_message_box(GOLDEN_TIME, interactive=True), "message-confirm",
             "a6fb4cff4215aa6e90b00821cc45540d926dcbe29ddb0a9eb4e065b034190573"),
        ]
        for name, root, focus, expected in cases:
            with self.subTest(name=name):
                with pure_backend():
                    reference = Runtime(root, 320, 240, focused_key=focus).surface
                actual = Runtime(root, 320, 240, focused_key=focus).surface
                self.assertEqual(bytes(actual.pixels), bytes(reference.pixels))
                self.assertEqual(digest(actual), expected)
        default_dialog = Runtime(build_message_box(GOLDEN_TIME, interactive=True), 320, 240)
        self.assertEqual(default_dialog.focused_key, "message-cancel")
        self.assertNotEqual(digest(default_dialog.surface), cases[1][3])

    def test_dynamic_input_method_states_match_pure_reference(self):
        from mini_apps.navigation import HomePage, InputMethodApp
        page = HomePage()
        runtime = Runtime(page.build(GOLDEN_TIME), 320, 240)
        navigator = Navigator(runtime, GOLDEN_TIME, root=page, adopt=True)

        def press(key):
            navigator.handle_key(key)

        def check(expected):
            with pure_backend():
                reference = Runtime(runtime.view, 320, 240, focused_key=runtime.focused_key).surface
            self.assertEqual(bytes(runtime.surface.pixels), bytes(reference.pixels))
            self.assertEqual(digest(runtime.surface), expected)
            self.assertGreater(self.backend.stats()[0], 0)

        press("down"); press("ok"); press("ok")
        self.assertEqual((navigator.titles, runtime.focused_key), (("主页", "主菜单", "测试"), None))
        check("d89be630a3eaa6574ce9e9b768c59191c8c362e027903330496db9156da73f49")
        press("exe")
        self.assertEqual((navigator.current.text, navigator.current.cursor), ("Text\n", 5))
        check("a8bf31139cbe2406bd84dbcf9a1defd9ef94edd517356b65312052c3577dd355")
        press("exe"); press("ok")
        self.assertEqual((navigator.depth, runtime.focused_key, navigator.current.title), (4, "message-confirm", "消息"))
        check("056e861f8e9251bbc2ebc101ebb8644664f4a21613ff2d82b4f60c19d867afa4")
        press("ok")
        self.assertEqual((navigator.titles, navigator.current.field_value), (("主页", "主菜单"), "Text\n\n"))
        check("64b2e98a0a059f243d44839146b6cd5f6c5560196e2c1b21a52d99b1428f57d6")

        home = HomePage()
        runtime = Runtime(home.build(GOLDEN_TIME), 320, 240)
        navigator = Navigator(runtime, GOLDEN_TIME, root=home, adopt=True)
        editors = InputMethodApp()
        navigator.push(editors)
        check("591454ba0044061ea813a731a4446d93a87b5cfbd8bc60a0e795c4b25f0059dc")
        self.assertEqual(editors.indicators, ())
        press("ok")
        self.assertEqual((editors.cursor, editors.composition, editors.candidates, editors.dirty), (55, "", (), True))
        check("af86869dfc908461cdb6d9b6bb8a53159e5c85109003f7090c7450278723c8cd")
        press("left")
        check("7bde72d626d23422aaba738a79068f4effa3d52c587c8aefd3d2e046921cbc9c")
        press("up")
        self.assertEqual(editors.cursor, 43)
        check("ae089a82cdbffb09aefa106c6c0349778153a166fa7515b9e734b6e1f399aebe")
        press("back")
        self.assertEqual((navigator.titles, runtime.focused_key), (("主页", "输入法", "消息"), "message-confirm"))
        check("74e9e107a33e80f25be8460706fcb0c5ca7bb8c6e55b6a66ac83cdff5352785c")

        # Active-only indicators and real Chinese T9 composition are native too.
        press("ok")  # discard the dirty draft; the guard and editor close together
        self.assertEqual(navigator.depth, 1)
        home = HomePage()
        runtime = Runtime(home.build(GOLDEN_TIME), 320, 240)
        navigator = Navigator(runtime, GOLDEN_TIME, root=home, adopt=True)
        editors = InputMethodApp()
        navigator.push(editors)
        press("shift")
        self.assertEqual(editors.indicators, ("shift",))
        check("596265332d21b3af5f5a87e9d066d41f30e305f2d27ceddfc0b6eeb5cbd69c05")
        press("alpha")
        self.assertEqual(editors.indicators, ("english", "shift", "alpha"))
        check("4f58d98e284700d2c63f34b61a665eb741784be340640af8d57f10abffcc9278")
        press("digit7")
        self.assertEqual(editors.indicators, ("chinese", "shift", "alpha"))
        check("efc9791118b2686fdab68005bcf5a6438b7f5a763c86b3c22a1dce5320edfa1b")
        # Chinese Alpha digits now multi-tap concrete pinyin letters just like English.
        # This class intentionally has no TTF runtime: none of a/b/c candidates are drawable
        # from the small baked subset, so only the raw manual spelling is visible while the
        # draft stays untouched. Full-font native candidate pixels live in test_t9_input_host.
        press("digit8")
        self.assertEqual((editors.text[-1], editors.keyboard.pending_digit, editors.indicators),
                         ("阁", "8", ("chinese", "shift", "alpha")))
        self.assertEqual((editors.pinyin.letters, editors.composition, editors.candidates, editors.selected_index),
                         ("a", "a", (), None))
        check("62cd2348f3b2aa149bdb6c03dbb419fed68cb3614c2d00f39f47e101801f9be2")
        press("digit8")
        self.assertEqual((editors.pinyin.letters, editors.composition), ("b", "b"))
        check("c12c3afb0e20afb35577e96a0e0254e8aae96321fc05c35c1609fbd1684936c9")
        press("digit8")
        self.assertEqual((editors.pinyin.letters, editors.composition), ("c", "c"))
        check("757570040033fc7ebfed1639a18ecf501da004c7f241feed506a64c58ddea4e2")
        press("digit8")
        self.assertEqual((editors.pinyin.letters, editors.composition), ("a", "a"))
        check("62cd2348f3b2aa149bdb6c03dbb419fed68cb3614c2d00f39f47e101801f9be2")
        press("back")
        self.assertEqual((editors.indicators, editors.text[-1], editors.composition, editors.candidates),
                         (("chinese", "shift", "alpha"), "阁", "", ()))
        self.assertFalse(editors.pinyin.active)
        self.assertIsNone(editors.keyboard.pending_digit)
        check("6bdb0420a0a98e458fbc0d9af1f741e6985a9eae7602582721d1f4a604f7fc66")

    def test_new_controls_follow_the_active_theme_and_restore_cleanly(self):
        roles = dict(theme.LIGHT_SCHEME)
        roles.update({"background": "neutral-0", "on_surface": "neutral-100", "on_primary": "neutral-0",
                     "primary": "neutral-90", "focus": "neutral-100", "outline": "neutral-30",
                     "outline_variant": "neutral-50", "on_surface_variant": "neutral-80",
                     "status_bar": "neutral-40", "status_foreground": "neutral-100",
                     "status_back_foreground": ("over", "neutral-100", "neutral-40", 204),
                     "control_container": "neutral-80", "field_container": "neutral-100",
                     "field_label": "neutral-50", "field_outline": "neutral-30",
                     "select_outline": "neutral-100", "select_default_foreground": "purple-40"})
        probe = theme.Theme("test-native-pages-probe", roles)
        theme.register_theme(probe)
        previous = theme.set_theme(probe.name)
        try:
            menu, _ = self.assert_same_render(build_menu(GOLDEN_TIME))
            self.assertEqual(pack(menu, 250, 48), probe.color("field_container"))
            self.assertEqual(pack(menu, 20, 80), probe.color("control_container"))
            dialog, _ = self.assert_same_render(build_message_box(GOLDEN_TIME))
            self.assertEqual(pack(dialog, 20, 220), probe.color("control_container"))
            self.assertEqual(pack(dialog, 180, 220), probe.color("primary"))
            editor, _ = self.assert_same_render(build_input_method(GOLDEN_TIME))
            self.assertEqual(pack(editor, 20, 208), probe.color("control_container"))
            focused, _ = self.assert_same_render(build_menu(GOLDEN_TIME, interactive=True))
            self.assertEqual(pack(focused, 250, 48), probe.color("field_container"))
            chips, _ = self.assert_same_render(InputSelect("你好", selected=True, x=8, y=8, width=50, height=33, key="chip"), 80, 50)
            self.assertEqual(pack(chips, 32, 15), probe.color("primary"))
            self.assertEqual(compile_scene(build_menu(GOLDEN_TIME))[3][-1], probe.color("control_container"))
        finally:
            theme.set_theme(previous)
            theme.THEMES.pop(probe.name, None)
        restored = render_tree(build_menu(GOLDEN_TIME), 320, 240)
        self.assertEqual(digest(restored), "aa6f883beaca4eff547857578f3e3c45ac06d0c5e6c97501a41e65f9da1f9917")
        self.assertEqual(pack(restored, 250, 48), theme.FIELD_CONTAINER)

    def test_small_surface_clips_the_whole_native_frame(self):
        root = build_home(GOLDEN_TIME)
        with pure_backend():
            expected = render_tree(root, surface=Surface(37, 23, theme.BACKGROUND))
        actual = render_tree(root, surface=Surface(37, 23))
        self.assertEqual(bytes(actual.pixels), bytes(expected.pixels))
        self.assertEqual((self.backend.render_calls, self.backend.layout_calls), (1, 0))

    def test_layout_alignment_and_justify_matrix_matches_reference(self):
        for direction in ("horizontal", "vertical"):
            for align in ("start", "center", "end"):
                for justify in ("start", "center", "end", "between"):
                    label = "%s/%s/%s" % (direction, align, justify)
                    with self.subTest(case=label):
                        root = Box(width=201, height=93, padding=4, gap=3,
                                   direction=direction, align=align, justify=justify,
                                   background=theme.PRIMARY, children=[
                                       Text("Hi", font="regular14", color=theme.ON_PRIMARY),
                                       Button("Button", style="default", icon="left",
                                              width=120, height=26),
                                       Image("logo", width=24, height=24),
                                   ])
                        self.assert_same_render(root, 230, 110)
                        gc.collect()

    def test_flex_rows_and_columns_match_reference(self):
        rows = [
            Box(width=298, height=92, padding=5, gap=4, direction="horizontal",
                background=theme.BACKGROUND, children=[
                    Text("Firefly", font="regular14"),
                    Spacer(flex=2),
                    Button("Button", style="primary", icon="none", width=90, height=28),
                    Spacer(flex=0),
                    Icon("settings", color=theme.PRIMARY),
                    Spacer(flex=1),
                ]),
            Box(width=180, height=160, padding=4, gap=2, direction="vertical",
                background=theme.PRIMARY, children=[
                    Text("Firefly", font="regular14", color=theme.ON_PRIMARY),
                    Spacer(flex=1),
                    Button("Button", style="primary", icon="left", width=150, height=28),
                    Spacer(flex=3),
                    Icon("arrow_right", color=theme.ON_PRIMARY),
                ]),
        ]
        for i, root in enumerate(rows):
            with self.subTest(case=i):
                self.assert_same_render(root, 310, 180)

    def test_nested_boxes_use_native_layout_recursively(self):
        inner = Box(width=200, height=50, padding=3, gap=2, direction="horizontal",
                    align="end", justify="between", background=theme.PRIMARY, children=[
                        Text("Firefly", font="regular14", color=theme.ON_PRIMARY),
                        Icon("calculator", color=theme.ON_PRIMARY),
                    ])
        root = Box(width=230, height=128, padding=5, gap=6, direction="vertical",
                   align="center", justify="between", background=theme.BACKGROUND, children=[
                       inner,
                       Button("Button", style="default", icon="right",
                              state="focused", width=180, height=28),
                   ])
        self.assert_same_render(root, 250, 150)

    def test_free_layout_scaled_image_and_screen_edge_clipping_match(self):
        root = Box(width=96, height=56, background=theme.PRIMARY, children=[
            Text("ESP32-S3 Calc", font="regular32", x=-8, y=-7, color=theme.ON_PRIMARY),
            Button("Button", style="default", icon="left", state="focused",
                   x=75, y=37, width=180, height=28),
            Image("logo", x=55, y=24, width=64, height=40),
            Icon("settings", x=-3, y=31, color=theme.ON_SURFACE),
        ])
        self.assert_same_render(root, 96, 56)

    def test_runtime_focus_redraw_and_native_counter(self):
        def exercise():
            r = Runtime(build_home(GOLDEN_TIME, interactive=True), 320, 240)
            snapshots = [(r.focused_key, r.revision, r.last_action, digest(r.surface))]
            for key in ("down", "down", "up", "enter", "down", "down", "up"):
                self.assertTrue(r.handle_key(key), key)
                snapshots.append((r.focused_key, r.revision, r.last_action, digest(r.surface)))
            r.set_view(build_home("19:43", colon_visible=False, interactive=True),
                       redraw=False)
            snapshots.append((r.focused_key, r.revision, r.last_action, digest(r.surface)))
            r.refresh()
            snapshots.append((r.focused_key, r.revision, r.last_action, digest(r.surface)))
            return r, snapshots

        with pure_backend():
            reference, expected = exercise()
        runtime, actual = exercise()
        self.assertEqual(actual, expected)
        self.assertEqual([entry[1] for entry in actual], [1, 2, 3, 4, 4, 5, 6, 7, 7, 8])
        self.assertEqual(runtime.revision, len(actual) - 2)
        self.assertEqual(self.backend.stats(), (runtime.revision, 0))
        # On the unchanged view each focus position has a distinct native frame;
        # deferring a redraw keeps it, and the next refresh paints the new clock.
        self.assertEqual(len({entry[3] for entry in actual[:8]}),
                         len({entry[0] for entry in actual[:8]}))
        self.assertEqual(actual[8][3], actual[7][3])
        self.assertNotEqual(actual[9][3], actual[7][3])
        self.assertIsNot(runtime.surface, reference.surface)

    def test_layout_and_render_counters_prove_single_native_whole_frame_call(self):
        root = build_home(GOLDEN_TIME)
        with pure_backend():
            expected_rects = rect_tree(layout_tree(root, 320, 240))
            expected_pixels = bytes(render_tree(root, 320, 240).pixels)
        native_rects = rect_tree(layout_tree(root, 320, 240))
        self.assertEqual(native_rects, expected_rects)
        self.assertEqual(self.backend.stats(), (0, 1))
        self.assertEqual(self.backend.render_calls, 0)
        surface = render_tree(root, 320, 240)
        self.assertEqual(bytes(surface.pixels), expected_pixels)
        self.assertEqual(self.backend.stats(), (1, 1))
        # A second public render is one more C call, not one layout per node.
        render_tree(root, 320, 240)
        self.assertEqual(self.backend.stats(), (2, 1))

    def test_compiler_emits_forward_preorder_indices_and_resolves_auto_focus(self):
        root = build_home(GOLDEN_TIME, interactive=True)
        rows, glyphs, images, tokens = compile_scene(root, "home-menu")
        self.assertGreater(len(rows), 1)
        self.assertGreater(len(glyphs), 0)
        self.assertEqual(len(images), 0)
        self.assertEqual(tokens, compile_scene(build_splash())[3])
        for i, row in enumerate(rows):
            child, sibling = row[5], row[6]
            self.assertIn(child, (-1,) + tuple(range(i + 1, len(rows))))
            self.assertIn(sibling, (-1,) + tuple(range(i + 1, len(rows))))
            if row[0] in (1, 4):
                self.assertLessEqual(row[9] + row[10], len(glyphs))
        buttons = [row for row in rows if row[0] == 4]
        self.assertEqual(len(buttons), 4)
        self.assertEqual(sum(row[9] == 1 for row in buttons), 1)
        self.assertTrue(all(row[9] in (0, 1) for row in buttons))
        rest = [row for row in compile_scene(root)[0] if row[0] == 4]
        self.assertTrue(all(row[9] == 0 for row in rest))
        for keyword, bad in (("style", "bogus"), ("icon", "bogus"), ("state", "bogus")):
            options = {keyword: bad}
            with self.subTest(keyword=keyword), self.assertRaises(ValueError):
                compile_scene(Button("ok", **options))
        with self.assertRaises(ValueError):
            compile_scene(Text("\U0001f98a", font="regular14"))

    def test_legacy_primitives_still_match_pure_surface(self):
        def paint(surface):
            for args in [(-4, -2, 15, 10, theme.PRIMARY), (30, 15, 20, 20, 0xF800),
                         (-10, -10, 5, 5, 0x07E0), (39, 3, 2, 2, 0x001F),
                         (3, 3, 0, 4, 0xFFFF), (5, 5, 7, -1, 0xFFFF)]:
                surface.fill_rect(*args)
            mask = bytes((((i * 37 + 11) & 255) if i % 5 else 0) for i in range(160))
            surface.draw_mask(-4, -2, 13, 9, mask, 2, theme.PRIMARY, 173)
            for args in [(3, 2, 25, 13, theme.PRIMARY, 255),
                         (-3, 4, 20, 11, theme.ON_SURFACE, 97),
                         (0, 0, 14, 14, theme.FOCUS, 255)]:
                surface.fill_pill(*args)
            for args in [(4, 3, 27, 15, 2, theme.OUTLINE, 255),
                         (5, 4, 22, 12, 1, theme.OUTLINE, 255),
                         (2, 3, 30, 17, 3, theme.FOCUS, 173)]:
                surface.pill_ring(*args)

        with pure_backend():
            expected = Surface(37, 23, theme.BACKGROUND)
            paint(expected)
        actual = Surface(37, 23, theme.BACKGROUND)
        paint(actual)
        self.assertEqual(bytes(actual.pixels), bytes(expected.pixels))


if __name__ == "__main__":
    unittest.main(verbosity=2)
