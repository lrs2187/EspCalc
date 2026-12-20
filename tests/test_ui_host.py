#!/usr/bin/env python3
"""Host regression tests for Firefly UI and its two screens, Splash and Home.

Run with Pillow installed:  python tests/test_ui_host.py
No serial port is touched.  Figma export comparisons are skipped when the
local (git-ignored) reference exports are absent; rendered golden hashes need
only the repository's source and baked assets.
"""
from pathlib import Path
import hashlib
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from firefly_ui import (Surface, Box, Text, Button, Runtime, render_tree, layout_tree,
                        rgb565, theme, StatusBar, CLOCK_FALLBACK,
                        STATUS_CLOCK_REGION_WIDTH, STATUS_CLOCK_REGION_X,
                        STATUS_HEIGHT, CLOCK_TEXT_WIDTH, CLOCK_COLON_GAP,
                        CLOCK_LARGE_TEXT_WIDTH, CLOCK_FONTS, STATUS_PADDING, STATUS_GAP,
                        STATUS_ICON_GAP, INDICATOR_NAMES)
from firefly_ui.renderer import measure_text, _fill_pill, _ring_pill
from firefly_ui import _assets
from mini_apps.splash import build_splash, SplashApp, MIN_VISIBLE_MS
from mini_apps.home import (build_home, HomeApp, HOME_ENTRIES, HOME_BUTTON_WIDTH,
                            WELCOME)

# The test injects this Figma reference time.  Product code has no literal
# clock value: the board supplies the RTC reading and the preview supplies its
# --time argument (or host local time).
SAMPLE_TIME = '19:42'
GOLDEN_TIME = '19:42'

GOLDEN = {
    'splash': (320, 240, 153600, '3b1c7736686d77aff13d8d3c0c97beaf5eb99067933fc7ee146ac77d446279f8'),
    'home': (320, 240, 153600, '70d37e6021e93211aefa1df058f51b17ba3ee63fdd36c9757eab6b6c6e20634b'),
    'button_grid': (574, 230, 264040, 'e3dd91221fda8f4c96fd721cc769df807b7f8bb367a48062354c408689798d1f'),
}


def digest(surface):
    return hashlib.sha256(surface.pixels).hexdigest()


def pack(surface, x, y):
    i = (y * surface.width + x) * 2
    return (surface.pixels[i] << 8) | surface.pixels[i + 1]


def decode565(color):
    r, g, b = (color >> 11) & 31, (color >> 5) & 63, color & 31
    return (r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)


def region(surface, x, y, w, h):
    out = bytearray()
    for row in range(y, y + h):
        at = (row * surface.width + x) * 2
        out.extend(surface.pixels[at:at + w * 2])
    return bytes(out)


def button_variants():
    """The 18 Button variants, as a test-only fixture (not an app/screen)."""
    out = []
    for style in ('default', 'primary'):
        for icon in ('none', 'left', 'right'):
            for state in ('rest', 'focused', 'disabled'):
                row = {'default': 0, 'primary': 3}[style] + {'none': 0, 'left': 1, 'right': 2}[icon]
                col = {'rest': 0, 'focused': 1, 'disabled': 2}[state]
                out.append((style, icon, state, [9, 197, 385][col], [9, 49, 85, 121, 157, 193][row]))
    return out


def build_button_test_grid():
    buttons = [Button('Button', style=style, icon=icon, state=state, x=x, y=y)
               for style, icon, state, x, y in button_variants()]
    return Box(children=buttons, width=574, height=230, background=theme.BACKGROUND)


def build_runtime_fixture():
    """Three wide, focusable buttons using Home's real Button specifications."""
    buttons = []
    for key, label, glyph, style, action, y in HOME_ENTRIES[1:]:
        buttons.append(Button(label, style=style, icon='left', glyph=glyph,
                              state='auto', action=action, x=8, y=y,
                              width=HOME_BUTTON_WIDTH, height=28, key=key))
    return Box(width=320, height=240, background=theme.BACKGROUND, children=buttons)


class SurfaceTests(unittest.TestCase):
    def test_rgb565_rounding_and_tokens(self):
        self.assertEqual(rgb565(0, 0, 0), 0)
        self.assertEqual(rgb565(255, 255, 255), 0xFFFF)
        self.assertEqual(rgb565(255, 0, 0), 0xF800)
        self.assertEqual(rgb565(0, 255, 0), 0x07E0)
        self.assertEqual(rgb565(0, 0, 255), 0x001F)
        self.assertEqual((theme.BACKGROUND, theme.PRIMARY, theme.ON_SURFACE), (0xFFBF, 0x6A94, 0x20E4))
        self.assertEqual((theme.STATUS_BAR, theme.BLACK, theme.FOCUS), (0xE6FD, 0, 0x62CE))

    def test_surface_clear_fill_rect_and_clip(self):
        s = Surface(4, 3, 0x1234)
        self.assertEqual(len(s.pixels), 24)
        self.assertEqual((pack(s, 0, 0), pack(s, 3, 2)), (0x1234, 0x1234))
        s.fill_rect(-1, -1, 3, 3, 0xABCD)
        self.assertEqual((pack(s, 0, 0), pack(s, 1, 1), pack(s, 2, 2)), (0xABCD, 0xABCD, 0x1234))
        s.fill_rect(10, 10, 1, 1, 0xFFFF)  # fully clipped, no exception
        s.clear(0x07E0)
        self.assertEqual(bytes(s.pixels), bytes((0x07, 0xE0)) * 12)

    def test_draw_mask_keeps_transparent_columns_in_place(self):
        s = Surface(6, 2, 0x0000)
        mask = bytes((255, 0, 0, 128, 0, 0, 0, 0, 255, 0, 0, 0))
        s.draw_mask(0, 0, 6, 2, mask, 0, 0xFFFF)
        self.assertEqual([pack(s, x, 0) for x in range(6)], [0xFFFF, 0, 0, 0x8410, 0, 0])
        self.assertEqual([pack(s, x, 1) for x in range(6)], [0, 0, 0xFFFF, 0, 0, 0])

    def test_generic_rounded_primitives_antialias(self):
        s = Surface(40, 20, 0x0000)
        s.fill_pill(2, 2, 34, 14, 0xF800)
        self.assertEqual((pack(s, 18, 9), pack(s, 3, 9), pack(s, 3, 2)), (0xF800, 0xF800, 0))
        self.assertNotIn(pack(s, 5, 2), (0, 0xF800))
        s.pill_ring(2, 2, 34, 14, 2, 0x07E0)
        self.assertNotEqual(pack(s, 2, 9), 0xF800)


class LayoutAndScreenTests(unittest.TestCase):
    def test_splash_layout_matches_figma(self):
        view = SplashApp().view()
        self.assertIsInstance(view, Box)
        self.assertEqual((view.width, view.height, view.background), (320, 240, theme.BACKGROUND))
        boxes = layout_tree(view, 320, 240)
        self.assertEqual(len(boxes.children), 4)
        by_key = {b.node.key: b for b in boxes.children}
        expected = {'title': (16, 16, 208, 46), 'status': (16, 189, 92, 35),
                    'brand-logo': (230, 192, 32, 32), 'brand-name': (266, 198, 38, 20)}
        for key, rect in expected.items():
            b = by_key[key]
            self.assertEqual((b.x, b.y, b.width, b.height), rect, key)
        self.assertEqual(MIN_VISIBLE_MS, 1000)
        self.assertEqual(measure_text('ESP32-S3 Calc', 'regular32'), 209)
        self.assertEqual(measure_text('Button', 'regular14'), 47)

    def test_splash_render_golden_and_ink_bounds(self):
        s = render_tree(build_splash(), 320, 240)
        self.assertEqual((s.width, s.height, len(s.pixels), digest(s)), GOLDEN['splash'])
        self.assertEqual(pack(s, 0, 0), theme.BACKGROUND)
        bg = bytes(s.pixels[:2])
        for name, x0, x1, y0, y1, expected in [
            ('title', 0, 320, 0, 70, (19, 28, 223, 52)),
            ('status', 0, 120, 170, 235, (16, 196, 106, 219)),
        ]:
            pts = [(xx, yy) for yy in range(y0, y1) for xx in range(x0, x1)
                   if s.pixels[(yy * s.width + xx) * 2:(yy * s.width + xx) * 2 + 2] != bg]
            xs, ys = zip(*pts)
            self.assertEqual((min(xs), min(ys), max(xs), max(ys)), expected, name)
        self.assertGreater(len(set(region(s, 230, 192, 32, 32))), 30)
        brand = region(s, 266, 198, 38, 20)
        self.assertNotEqual(set(brand[i:i + 2] for i in range(0, len(brand), 2)), {bytes(s.pixels[:2])})
        with self.assertRaises(ValueError):
            render_tree(Text('\U0001f98a', font='regular14'), 100, 40)

    def test_home_declaration_and_positions_match_figma(self):
        view = HomeApp(SAMPLE_TIME).view()
        self.assertIsInstance(view, Box)
        self.assertEqual((view.width, view.height, view.background, view.key), (320, 240, theme.BACKGROUND, 'home'))
        boxes = layout_tree(view, 320, 240)
        self.assertEqual(len(boxes.children), 6)
        by_key = {b.node.key: b for b in boxes.children}
        self.assertEqual(set(by_key), {'status-bar', 'welcome'} | {row[0] for row in HOME_ENTRIES})
        for key, rect in {'status-bar': (0, 0, 320, 24), 'welcome': (8, 32, 304, 23)}.items():
            b = by_key[key]
            self.assertEqual((b.x, b.y, b.width, b.height), rect, key)
        status = by_key['status-bar']
        self.assertIsInstance(status.node, StatusBar)
        self.assertEqual(status.node.background, theme.STATUS_BAR)
        self.assertEqual([child.node.key for child in status.children], ['page-name', 'clock'])
        page, clock = status.children
        self.assertEqual((page.node.content, page.node.font, page.node.color, page.x, page.y,
                          page.width, page.height), ('主页', 'regular14', theme.STATUS_FOREGROUND, 4, 2, 28, 20))
        self.assertEqual((clock.node.content, clock.node.font, clock.node.color, clock.x, clock.y,
                          clock.width, clock.height, clock.node.align),
                         ('19:42', 'regular14', theme.STATUS_FOREGROUND, 280, 2, CLOCK_TEXT_WIDTH, 20, 'left'))
        welcome = by_key['welcome'].node
        self.assertEqual((welcome.content, welcome.font, welcome.color, welcome.align), (WELCOME, 'regular16', theme.ON_SURFACE, 'center'))
        for key, label, glyph, style, action, y in HOME_ENTRIES:
            b = by_key[key]
            self.assertIsInstance(b.node, Button)
            self.assertEqual((b.x, b.y, b.width, b.height), (8, y, 304, 28))
            self.assertEqual((b.node.label, b.node.icon, b.node.glyph, b.node.style, b.node.state, b.node.action),
                             (label, 'left', glyph, style, 'rest', action))
        self.assertEqual(by_key['home-calculator'].node.style, 'primary')

    def test_home_render_golden_flat_colors_and_icons(self):
        s = render_tree(build_home(GOLDEN_TIME), 320, 240)
        self.assertEqual((s.width, s.height, len(s.pixels), digest(s)), GOLDEN['home'])
        samples = {(100, 0): theme.STATUS_BAR, (100, 20): theme.STATUS_BAR,
                   (100, 23): theme.STATUS_BAR, (100, 24): theme.BACKGROUND,
                   (100, 63): theme.PRIMARY, (100, 95): theme.BACKGROUND,
                   (100, 99): theme.CONTROL_CONTAINER, (100, 100): theme.CONTROL_CONTAINER,
                   (100, 126): theme.CONTROL_CONTAINER, (100, 135): theme.CONTROL_CONTAINER,
                   (100, 171): theme.CONTROL_CONTAINER, (100, 198): theme.CONTROL_CONTAINER,
                   (100, 199): theme.BACKGROUND}
        for point, expected in samples.items():
            self.assertEqual(pack(s, *point), expected, point)
        # Every wide row contains its own vector icon, not the old shared arrow.
        icon_regions = [region(s, 16, y + 4, 20, 20) for _, _, _, _, _, y in HOME_ENTRIES]
        self.assertEqual(len(set(icon_regions)), 4)
        for glyph, data in zip(('calculator', 'apps_list', 'apps', 'settings'), icon_regions):
            self.assertNotEqual(data, bytes(len(data)), glyph)
            self.assertNotIn(glyph, ('arrow_right',))


class StatusBarAndClockTests(unittest.TestCase):
    def test_status_bar_is_a_reusable_node_outside_home(self):
        band = StatusBar("21:07", width=240, x=12, y=30, key="shared-band")
        self.assertIsInstance(band, Box)
        self.assertEqual((band.time_text, band.x, band.y, band.width, band.height, band.background, band.key),
                         ("21:07", 12, 30, 240, 24, theme.STATUS_BAR, "shared-band"))
        clock = [child for child in band.children if child.key == "clock"][0]
        self.assertEqual((band.time_text, clock.content, clock.font, clock.color),
                         ("21:07", "21:07", "regular14", theme.STATUS_FOREGROUND))
        # Any other screen can compose the node at an arbitrary location/width.
        other_screen = Box(width=300, height=100, background=theme.BACKGROUND, children=[band], key="other-screen")
        boxes = layout_tree(other_screen, 300, 100)
        placed = boxes.children[0]
        self.assertEqual((placed.x, placed.y, placed.width, placed.height), (12, 30, 240, 24))
        placed_by_key = {child.node.key: child for child in placed.children}
        self.assertEqual((placed_by_key["page-name"].x, placed_by_key["page-name"].y), (16, 32))
        self.assertEqual((placed_by_key["clock"].x, placed_by_key["clock"].y), (212, 32))
        rendered = render_tree(other_screen, 300, 100)
        self.assertEqual(pack(rendered, 12, 30), theme.STATUS_BAR)
        self.assertEqual(pack(rendered, 251, 30), theme.STATUS_BAR)
        self.assertEqual(pack(rendered, 252, 30), theme.BACKGROUND)
        self.assertEqual(pack(rendered, 100, 20), theme.BACKGROUND)
        self.assertEqual(pack(rendered, 100, 29), theme.BACKGROUND)
        self.assertEqual(pack(rendered, 100, 53), theme.STATUS_BAR)
        self.assertEqual(pack(rendered, 100, 54), theme.BACKGROUND)
        # The band is a reusable node; a screen decides everything else around it.
        own = render_tree(band, 240, 24)
        self.assertEqual(len(own.pixels), 240 * 24 * 2)

    def test_status_bar_rejects_bad_or_out_of_range_clock_text(self):
        for good in ("00:00", "09:05", "17:28", "23:59", CLOCK_FALLBACK):
            band = StatusBar(good)
            self.assertEqual(band.time_text, good)
            self.assertEqual([child for child in band.children if child.key == "clock"][0].content,
                             band.display_text)
            rendered = render_tree(band, 320, 24)
            self.assertEqual(pack(rendered, 2, 2), theme.STATUS_BAR)
        for bad in ("", "9:00", "24:00", "23:60", "19-42", "abcd", "--:42", "1-:00",
                    "--:--x", None, 1942):
            with self.assertRaises(ValueError, msg=repr(bad)):
                StatusBar(bad)

    def test_home_time_comes_from_argument_not_a_constant(self):
        first = render_tree(HomeApp(SAMPLE_TIME).view(), 320, 240)
        self.assertEqual(digest(first), GOLDEN["home"][3])
        other_text = "23:59"
        other = render_tree(HomeApp(other_text).view(), 320, 240)
        self.assertNotEqual(digest(other), digest(first))
        # Only the status band changes; the rest of Home stays pixel-identical.
        self.assertNotEqual(region(first, 0, 0, 320, 24), region(other, 0, 0, 320, 24))
        self.assertEqual(region(first, 0, 24, 320, 216), region(other, 0, 24, 320, 216))
        # The UI package must not embed the Figma sample time as product data.
        for path in (ROOT / "src").rglob("*.py"):
            self.assertNotIn(SAMPLE_TIME, path.read_text(encoding="utf-8"), str(path))
        with self.assertRaises(TypeError):
            HomeApp().view()  # a clock display must be supplied explicitly

    def test_clock_fallback_renders_explicit_dashes(self):
        self.assertEqual(CLOCK_FALLBACK, "--:--")
        fallback = render_tree(build_home(CLOCK_FALLBACK), 320, 240)
        valid = render_tree(build_home("00:00"), 320, 240)
        self.assertNotEqual(region(fallback, 0, 0, 320, 24), region(valid, 0, 0, 320, 24))
        self.assertEqual(region(fallback, 0, 24, 320, 216), region(valid, 0, 24, 320, 216))
        self.assertEqual(pack(fallback, 2, 2), theme.STATUS_BAR)
        # Render all digit and dash glyphs used by the clock format.
        for text in ("01:23", "04:56", "07:08", "19:42", "23:59", CLOCK_FALLBACK):
            self.assertEqual(render_tree(StatusBar(text), 320, 24).width, 320)


    @staticmethod
    def band_by_key(band):
        return {child.key: child for child in band.children}

    def test_status_bar_geometry_tokens_match_figma(self):
        self.assertEqual((STATUS_HEIGHT, STATUS_PADDING, STATUS_GAP, STATUS_ICON_GAP), (24, 4, 4, 2))
        self.assertEqual((CLOCK_TEXT_WIDTH, CLOCK_LARGE_TEXT_WIDTH), (36, 41))
        self.assertEqual(CLOCK_FONTS, ('regular14', 'regular16'))
        self.assertEqual(INDICATOR_NAMES, ('chinese', 'english', 'shift', 'alpha'))

    def test_master_status_bar_has_back_group_and_large_clock(self):
        band = StatusBar('19:42', page_name='Page', show_back=True,
                         parent_page_name='Parent', clock_font='regular16')
        self.assertEqual((band.width, band.height, band.background), (320, 24, theme.STATUS_BAR))
        by_key = self.band_by_key(band)
        self.assertEqual(list(by_key), ['back', 'page-name', 'clock'])
        back = by_key['back']
        self.assertEqual((back.x, back.y, back.width, back.height), (4, 0, 60, 24))
        self.assertEqual([child.key for child in back.children], ['back-icon', 'parent-page-name'])
        icon, parent = back.children
        self.assertEqual((icon.glyph, icon.color, icon.x, icon.y, icon.width, icon.height),
                         ('arrow_left', theme.STATUS_BACK_FOREGROUND, 0, 4, 16, 16))
        self.assertEqual((parent.content, parent.font, parent.color, parent.x, parent.y,
                          parent.width, parent.height),
                         ('Parent', 'regular14', theme.STATUS_BACK_FOREGROUND, 16, 2, 44, 20))
        page = by_key['page-name']
        self.assertEqual((page.content, page.font, page.color, page.x, page.y, page.width, page.height),
                         ('Page', 'regular14', theme.STATUS_FOREGROUND, 68, 2, 33, 20))
        clock = by_key['clock']
        self.assertEqual((clock.content, clock.font, clock.color, clock.x, clock.y,
                          clock.width, clock.height, clock.align),
                         ('19:42', 'regular16', theme.STATUS_FOREGROUND, 276, 0, 41, 23, 'left'))
        rendered = render_tree(band, 320, 24)
        self.assertEqual((rendered.width, rendered.height), (320, 24))
        self.assertEqual(pack(rendered, 319, 23), theme.STATUS_BAR)

    def test_inputmethod_status_bar_instance_layout(self):
        indicators = ('chinese', 'english', 'shift', 'alpha')
        band = StatusBar('19:42', page_name='输入法', show_back=True,
                         parent_page_name='Parent', indicators=indicators,
                         clock_font='regular16')
        by_key = self.band_by_key(band)
        self.assertEqual(list(by_key), ['back', 'page-name', 'status-chinese',
                                        'status-english', 'status-shift', 'status-alpha', 'clock'])
        self.assertEqual((by_key['back'].x, by_key['back'].width), (4, 60))
        page = by_key['page-name']
        self.assertEqual((page.content, page.font, page.color, page.x, page.y, page.width, page.height),
                         ('输入法', 'regular14', theme.STATUS_FOREGROUND, 68, 2, 42, 20))
        for key, content, x in (('status-chinese', '中', 201), ('status-english', '英', 219)):
            chip = by_key[key]
            self.assertEqual((chip.content, chip.font, chip.color, chip.x, chip.y,
                              chip.width, chip.height, chip.align),
                             (content, 'bold14', theme.STATUS_FOREGROUND, x, 4, 16, 16, 'center'))
        for key, glyph, x in (('status-shift', 'shift', 237), ('status-alpha', 'alpha', 255)):
            icon = by_key[key]
            self.assertEqual((icon.glyph, icon.color, icon.x, icon.y, icon.width, icon.height),
                             (glyph, theme.STATUS_FOREGROUND, x, 4, 16, 16))
        clock = by_key['clock']
        self.assertEqual((clock.content, clock.font, clock.x, clock.y, clock.width, clock.height),
                         ('19:42', 'regular16', 276, 0, 41, 23))
        rendered = render_tree(band, 320, 24)
        self.assertEqual((rendered.width, rendered.height), (320, 24))
        self.assertEqual(pack(rendered, 319, 23), theme.STATUS_BAR)
        # Subsets are anchored right before the clock; hidden indicators are simply omitted.
        subset = StatusBar('19:42', page_name=None, indicators=('shift',))
        self.assertEqual([child.key for child in subset.children], ['status-shift', 'clock'])
        self.assertEqual((subset.children[0].glyph, subset.children[0].x, subset.children[0].y),
                         ('shift', 260, 4))
        generated = StatusBar("19:42", page_name=None, indicators=(name for name in ("alpha",)))
        self.assertEqual(generated.indicators, ('alpha',))
        self.assertEqual(generated.children[0].x, 260)

    def test_status_bar_optional_presentation_is_validated(self):
        with self.assertRaises(ValueError): StatusBar("19:42", clock_font="bold14")
        with self.assertRaises(ValueError): StatusBar("19:42", clock_font=None)
        for page_name in (123, b"Page", ["Page"]):
            with self.assertRaises(TypeError): StatusBar("19:42", page_name=page_name)
        for flag in (1, 0, "yes", None):
            with self.assertRaises(TypeError): StatusBar("19:42", show_back=flag)
        for parent in (None, 42, b"Parent"):
            with self.assertRaises(TypeError): StatusBar("19:42", parent_page_name=parent)
        for indicators in ("shift", b"shift", 42, None):
            with self.assertRaises(TypeError): StatusBar("19:42", indicators=indicators)
        for indicators in (("shift", "shift"), ("shift", "capslock"), ("",)):
            with self.assertRaises(ValueError): StatusBar("19:42", indicators=indicators)
        # page_name=None is the explicit clock-only crop; it never falls back to 主页.
        partial = StatusBar("17:35", width=STATUS_CLOCK_REGION_WIDTH, page_name=None)
        self.assertEqual([child.key for child in partial.children], ['clock'])
        self.assertEqual(partial.page_name, None)
        self.assertEqual((partial.children[0].x, partial.children[0].y,
                          partial.children[0].width, partial.children[0].height), (8, 2, 36, 20))
        for font, width in (("regular14", CLOCK_TEXT_WIDTH), ("regular16", CLOCK_LARGE_TEXT_WIDTH)):
            normal = StatusBar("17:35", page_name=None, clock_font=font).children[-1]
            fallback = StatusBar("--:--", page_name=None, clock_font=font).children[-1]
            self.assertEqual(normal.x + measure_text(normal.content, font),
                             fallback.x + measure_text(fallback.content, font), font)
            self.assertEqual(normal.x + measure_text(normal.content, font), 320 - STATUS_PADDING - 1, font)
            self.assertEqual(normal.x, 320 - STATUS_PADDING - 1 - measure_text(normal.content, font))
            self.assertEqual(fallback.font, font)


class ButtonVariantTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.variants = button_variants()
        cls.s = render_tree(build_button_test_grid(), 574, 230)

    def test_all_18_variants_once_on_original_grid(self):
        expected = {(style, icon, state) for style in ('default', 'primary')
                    for icon in ('none', 'left', 'right')
                    for state in ('rest', 'focused', 'disabled')}
        self.assertEqual(len(self.variants), 18)
        self.assertEqual({v[:3] for v in self.variants}, expected)
        boxes = layout_tree(build_button_test_grid(), 574, 230)
        self.assertEqual(len(boxes.children), 18)
        self.assertEqual(digest(self.s), GOLDEN['button_grid'][3])
        for (style, icon, state, x, y), b in zip(self.variants, boxes.children):
            self.assertEqual((b.node.style, b.node.icon, b.node.state), (style, icon, state))
            self.assertEqual((b.x, b.y, b.width, b.height), (x, y, 180, 28))

    def test_variant_renders_are_distinct(self):
        regions = {}
        for style, icon, state, x, y in self.variants:
            data = region(self.s, x - 3, y - 3, 186, 34)
            regions.setdefault(data, []).append((style, icon, state))
        # Disabled removes the style accent in Figma: primary and default
        # disabled are deliberately the same muted 10% surface + 38% ink.
        # Rest/focused retain a distinct style or focus indicator.
        for group in regions.values():
            states = {variant[2] for variant in group}
            self.assertTrue(states in ({'disabled'}, {'rest'}, {'focused'}), group)
            self.assertEqual(len(group), 2 if states == {'disabled'} else 1, group)
        self.assertEqual(len(regions), 15)

    def test_state_colours_fills_and_focus_ring_geometry(self):
        for style, icon, state, x, y in self.variants:
            if state == 'disabled':
                fg, bg, a = theme.ON_SURFACE, theme.BACKGROUND, 26
                fr, fgc, fb = (fg >> 11) & 31, (fg >> 5) & 63, fg & 31
                br, bgc, bb = (bg >> 11) & 31, (bg >> 5) & 63, bg & 31
                expected_fill = (((fr * a + br * (255 - a) + 127) // 255) << 11) | (((fgc * a + bgc * (255 - a) + 127) // 255) << 5) | ((fb * a + bb * (255 - a) + 127) // 255)
            else:
                expected_fill = theme.PRIMARY if style == 'primary' else theme.CONTROL_CONTAINER
            self.assertEqual(pack(self.s, x + 35, y + 14), expected_fill, (style, icon, state))
            if state == 'focused':
                self.assertEqual(pack(self.s, x - 2, y + 14), theme.FOCUS)
                self.assertEqual(pack(self.s, x - 1, y + 14), theme.BACKGROUND)
            else:
                self.assertEqual(pack(self.s, x - 2, y + 14), theme.BACKGROUND)

    def test_icons_only_on_variants_with_icons(self):
        cells = {(style, icon, state): region(self.s, x + 1, y + 1, 178, 26)
                 for style, icon, state, x, y in self.variants}
        for style in ('default', 'primary'):
            for state in ('rest', 'focused', 'disabled'):
                none = cells[(style, 'none', state)]
                self.assertNotEqual(cells[(style, 'left', state)], none)
                self.assertNotEqual(cells[(style, 'right', state)], none)
                self.assertNotEqual(cells[(style, 'left', state)], cells[(style, 'right', state)])
        for name in ('arrow_right', 'calculator', 'apps', 'apps_list', 'settings', 'cancel', 'check'):
            self.assertIn(name, _assets.ICONS)
        self.assertEqual(_assets.IMAGES['logo'][:2], (32, 32))


class RuntimeTests(unittest.TestCase):
    def test_focus_cycles_refreshes_only_on_focus_change(self):
        r = Runtime(build_runtime_fixture())
        self.assertEqual((r.focused_key, r.revision), ('home-menu', 1))
        before = bytes(r.surface.pixels)
        self.assertEqual(r.handle_key('tab'), True)
        self.assertEqual((r.focused_key, r.revision), ('home-apps', 2))
        self.assertNotEqual(bytes(r.surface.pixels), before)
        after_tab = bytes(r.surface.pixels)
        self.assertEqual(r.handle_key('nonsense'), False)
        self.assertEqual(r.revision, 2)
        self.assertEqual(bytes(r.surface.pixels), after_tab)
        self.assertTrue(r.handle_key('left'))
        self.assertEqual(r.focused_key, 'home-menu')
        self.assertTrue(r.handle_key('backtab'))
        self.assertEqual(r.focused_key, 'home-settings')
        self.assertTrue(r.focus_next(1))
        self.assertEqual(r.focused_key, 'home-menu')

    def test_actions_only_on_activate_and_tree_is_rebuilt_for_focus(self):
        r = Runtime(build_runtime_fixture())
        self.assertIsNone(r.last_action)
        self.assertEqual(r.handle_key('enter'), True)
        self.assertEqual(r.last_action, 'menu')
        self.assertEqual(r.focused_key, 'home-menu')
        r.handle_key('tab')
        self.assertEqual(r.handle_key('space'), True)
        self.assertEqual(r.last_action, 'apps')
        self.assertEqual(r.activate(), 'apps')
        r.focus('home-settings')
        self.assertEqual(r.activate(), 'settings')

    def test_callable_action_and_validation(self):
        calls = []
        view = Box(width=100, height=50, children=[Button('确定', state='auto', action=lambda: calls.append(1) or 'done', key='ok', x=0, y=0)])
        r = Runtime(view, 100, 50)
        self.assertEqual(r.activate(), 'done')
        self.assertEqual(calls, [1])
        with self.assertRaises(ValueError):
            Runtime(Box(width=10, height=10, children=[Button(state='auto')]))
        with self.assertRaises(ValueError):
            Runtime(Box(width=10, height=10, children=[Button(state='auto', key='x'), Button(state='auto', key='x')]))

    def test_set_view_keeps_valid_focus(self):
        r = Runtime(build_runtime_fixture())
        r.handle_key('tab')
        self.assertEqual(r.focused_key, 'home-apps')
        r.set_view(Box(width=320, height=240, children=[Button('Button', state='auto', key='other')]))
        self.assertEqual(r.focused_key, 'other')
        self.assertTrue(r.handle_key('enter'))
        self.assertIsNone(r.last_action)  # a non-callable None action is still recorded as None


class AssetProvenanceTests(unittest.TestCase):
    def test_baked_data_is_present_and_consistent(self):
        for name, count in [('regular14', 206), ('regular16', 207), ('regular20', 139), ('bold14', 2), ('regular24', 4), ('regular32', 11)]:
            self.assertEqual(len(_assets.FONTS[name]), count)
            for ch, g in _assets.FONTS[name].items():
                w, h, xoff, yoff, advance, mask = g
                self.assertEqual(len(mask), w * h)
                self.assertGreaterEqual(advance, 0)
        self.assertEqual(tuple(_assets.FONT_METRICS), ('regular14', 'regular16', 'regular20', 'regular24', 'regular32', 'bold14'))
        self.assertEqual(set(_assets.ICONS), {'arrow_right', 'calculator', 'apps', 'apps_list', 'settings',
                                              'arrow_left', 'shift', 'alpha', 'cancel', 'check'})
        for name, g in _assets.ICONS.items():
            w, h, xoff, yoff, advance, mask = g
            self.assertEqual(len(mask), w * h, name)
            self.assertTrue(any(mask), name)
        self.assertEqual(set(_assets.PILL_ROWS), {(180, 28), (304, 28)})

    def test_baked_icons_keep_20px_geometry_with_solid_strokes(self):
        # Raw 20px FreeType coverage left the settings gear with zero opaque
        # pixels (max 243); the baked alpha must now contain true solid cores.
        geometry = {
            'arrow_right': (20, 18, 0, 2, 20),
            'calculator': (20, 18, 0, 2, 20),
            'apps': (20, 18, 0, 2, 20),
            'apps_list': (20, 18, 0, 2, 20),
            'settings': (20, 19, 0, 1, 20),
            'cancel': (20, 16, 0, 4, 20),
            'check': (20, 16, 0, 4, 20),
            'arrow_left': (16, 14, 0, 2, 16),
            'shift': (16, 15, 0, 1, 16),
            'alpha': (16, 14, 0, 2, 16),
        }
        full_pixels = {'arrow_right': 155, 'calculator': 88, 'apps': 56,
                       'apps_list': 54, 'settings': 36, 'cancel': 24, 'check': 15,
                       'arrow_left': 1, 'shift': 76, 'alpha': 20}
        for name, expected in geometry.items():
            g = _assets.ICONS[name]
            self.assertEqual(g[:5], expected, name)
            self.assertEqual(max(g[5]), 255, name)
            self.assertEqual(sum(v == 255 for v in g[5]), full_pixels[name], name)
            # Keep intermediate coverage: this is sharpening, not a 1-bit mask.
            self.assertTrue(any(0 < v < 255 for v in g[5]), name)
        self.assertEqual(set(_assets.RING_POINTS), {(180, 28, 1), (186, 34, 2), (304, 28, 1), (310, 34, 2)})
        for key, rows in _assets.PILL_ROWS.items():
            self.assertEqual(len(rows), key[1])
        for key in _assets.PILL_MASKS:
            self.assertIn(key, _assets.PILL_ROWS)
        for key in _assets.RING_MASKS:
            self.assertIn(key, _assets.RING_POINTS)

    def test_fast_and_generic_pills_agree_for_component_and_home_widths(self):
        for w, h in [(180, 28), (304, 28)]:
            fast = Surface(330, 50, theme.BACKGROUND)
            slow = Surface(330, 50, theme.BACKGROUND)
            _fill_pill(fast, 5, 5, w, h, theme.PRIMARY)
            slow.fill_pill(5, 5, w, h, theme.PRIMARY)
            self.assertEqual(fast.pixels, slow.pixels, ('fill', w, h))
            _ring_pill(fast, 5, 5, w, h, 1, theme.OUTLINE)
            slow.pill_ring(5, 5, w, h, 1, theme.OUTLINE)
            self.assertEqual(fast.pixels, slow.pixels, ('ring', w, h))
        for w, h, t in [(186, 34, 2), (310, 34, 2)]:
            fast = Surface(330, 50, theme.BACKGROUND)
            slow = Surface(330, 50, theme.BACKGROUND)
            _ring_pill(fast, 5, 5, w, h, t, theme.FOCUS)
            slow.pill_ring(5, 5, w, h, t, theme.FOCUS)
            self.assertEqual(fast.pixels, slow.pixels, ('focus ring', w, h, t))
            self.assertTrue(any(fast.pixels))


try:
    from PIL import Image
except ImportError:  # needed only for previews and optional Figma screenshot comparisons
    Image = None

HOME_REF = ROOT / 'design' / 'ui' / 'references' / 'figma-home-1x.png'
BUTTON_REF = ROOT / 'design' / 'ui' / 'references' / 'figma-buttons.png'


@unittest.skipIf(Image is None or not HOME_REF.is_file() or not BUTTON_REF.is_file(),
                 'Pillow or local Figma reference export is unavailable')
class FigmaParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = render_tree(build_home(GOLDEN_TIME), 320, 240)
        cls.ref = Image.open(HOME_REF).convert('RGBA')
        cls.opaque = Image.alpha_composite(Image.new('RGBA', cls.ref.size, (254, 247, 255, 255)), cls.ref).convert('RGB')
        cls.grid = render_tree(build_button_test_grid(), 574, 230)
        cls.button_ref = Image.open(BUTTON_REF).convert('RGBA')
        cls.button_opaque = Image.alpha_composite(Image.new('RGBA', cls.button_ref.size, (254, 247, 255, 255)), cls.button_ref).convert('RGB')

    def parity(self, ours, ref):
        total = big = 0
        for y in range(ours.height):
            for x in range(ours.width):
                er, eg, eb = decode565(rgb565(*ref.getpixel((x, y))))
                ar, ag, ab = decode565(pack(ours, x, y))
                d = max(abs(er - ar), abs(eg - ag), abs(eb - ab))
                total += abs(er - ar) + abs(eg - ag) + abs(eb - ab)
                if d > 64:
                    big += 1
        return total / (ours.width * ours.height * 3), big / (ours.width * ours.height)

    @unittest.skip("checked-in Figma export predates the 2026-12-20 revisions (28 px buttons/16 px body); refresh the reference before a pixel gate")
    def test_home_flat_colours_match_reference_within_rgb565(self):
        self.assertEqual(self.ref.size, (320, 240))
        self.assertEqual((self.home.width, self.home.height), self.opaque.size)
        for point, expected in {(100, 0): 0x3186, (100, 20): 0xFFBF, (100, 56): 0x6A94,
                                (100, 100): 0xFFBF, (100, 92): 0xCE19, (100, 93): 0xFFBF,
                                (100, 119): 0xCE19, (100, 128): 0xCE19, (100, 164): 0xCE19,
                                (100, 191): 0xCE19, (100, 192): 0xFFBF}.items():
            self.assertEqual(pack(self.home, *point), expected, point)
            self.assertEqual(expected, rgb565(*self.opaque.getpixel(point)), point)

    @unittest.skip("checked-in Figma export predates the 2026-12-20 design revisions; refresh it before using this as a pixel gate")
    def test_home_whole_frame_matches_with_antialias_tolerance(self):
        mae, big = self.parity(self.home, self.opaque)
        self.assertLess(mae, 4.0)
        self.assertLess(big, 0.02)

    @unittest.skip("checked-in Figma export predates the 2026-12-20 design revisions; refresh it before using this as a pixel gate")
    def test_button_grid_colours_and_structure_match_with_tolerance(self):
        self.assertEqual(self.button_ref.size, (574, 230))
        self.assertEqual(self.button_ref.getpixel((0, 0))[3], 0)
        for style, icon, state, x, y in button_variants():
            expected565 = rgb565(*self.button_opaque.getpixel((x + 35, y + 14)))
            self.assertEqual(pack(self.grid, x + 35, y + 14), expected565, (style, icon, state))
        mae, big = self.parity(self.grid, self.button_opaque)
        self.assertLess(mae, 5.0)   # residual is antialias/font hinting, not geometry
        self.assertLess(big, 0.04)

    def test_preview_module_uses_same_surfaces(self):
        sys.path.insert(0, str(ROOT / 'tools'))
        import preview
        expected = {'splash': GOLDEN['splash'][3], 'home': GOLDEN['home'][3],
                    'menu': 'aa6f883beaca4eff547857578f3e3c45ac06d0c5e6c97501a41e65f9da1f9917',
                    'input-method': 'efe62ff12b78a85258e1007f38768c494b7a84bf34373d9f35def62cf6a1fd56',
                    'message-box': 'a6fb4cff4215aa6e90b00821cc45540d926dcbe29ddb0a9eb4e065b034190573'}
        self.assertEqual(set(preview.DEFAULT_OUT), set(expected))
        for scene, sha256 in expected.items():
            s = preview.render_scene(scene, GOLDEN_TIME)
            self.assertEqual(digest(s), sha256)
            im = preview.rgb565_to_image(s)
            self.assertEqual((im.size, im.mode), ((320, 240), 'RGB'))


class ClockBlinkAndStatusRegionTests(unittest.TestCase):
    @staticmethod
    def clock_surface(text, visible=True):
        band = StatusBar(text, width=STATUS_CLOCK_REGION_WIDTH, colon_visible=visible,
                         page_name=None)
        return render_tree(band, STATUS_CLOCK_REGION_WIDTH, STATUS_HEIGHT)

    def test_clock_is_tight_and_right_aligned_like_figma_home(self):
        # Figma Home I30:222;34:219: regular14 with a tight HH:MM colon in a
        # 36 px frame at x280.  No artificial letter spacing is inserted.
        self.assertEqual((CLOCK_COLON_GAP, CLOCK_TEXT_WIDTH, STATUS_CLOCK_REGION_WIDTH,
                          STATUS_CLOCK_REGION_X, 'regular14'), ('', 36, 48, 272, 'regular14'))
        self.assertEqual(STATUS_CLOCK_REGION_X + STATUS_CLOCK_REGION_WIDTH, 320)
        band = StatusBar('17:35')
        self.assertEqual(band.time_text, '17:35')
        self.assertEqual(band.display_text, '17:35')
        self.assertEqual(band.children[-1].x, 280)
        self.assertEqual(measure_text(band.display_text, 'regular14'), 35)
        visible = self.clock_surface('17:35')
        hidden = self.clock_surface('17:35', False)
        cols = lambda surface: sorted({x for y in range(surface.height) for x in range(surface.width)
                                       if pack(surface, x, y) != theme.STATUS_BAR})
        on_cols, off_cols = cols(visible), cols(hidden)
        hour_ink = [x for x in off_cols if x < 24]
        minute_ink = [x for x in off_cols if x > 25]
        colon_ink = [x for x in on_cols if x not in off_cols]
        self.assertEqual(hour_ink, [9, 10, 11, 12, 13, 17, 18, 19, 20, 21, 22, 23])
        self.assertEqual(colon_ink, [24, 25])
        self.assertEqual(minute_ink, [27, 28, 29, 30, 31, 32, 33, 35, 36, 37, 38, 39, 40, 41])
        # The rightmost ink is inside the right-anchored refresh region with a buffer.
        self.assertLess(max(on_cols), STATUS_CLOCK_REGION_WIDTH - 1)
        self.assertGreaterEqual(min(on_cols), 8)

    def test_hidden_colon_changes_only_the_colon_pixels(self):
        visible = self.clock_surface('17:35')
        hidden = self.clock_surface('17:35', False)
        self.assertEqual(digest(visible), '3db3c9af40d53786de02e2197ff89875b3fd393e3b5da0cfec65ca033934facd')
        self.assertEqual(digest(hidden), '05a59d3f03f475eecd039695f2c1648852464db1f1246a0ddda5960c12af523b')
        changed = [(x, y) for y in range(STATUS_HEIGHT) for x in range(STATUS_CLOCK_REGION_WIDTH)
                   if visible.pixels[(y * STATUS_CLOCK_REGION_WIDTH + x) * 2:(y * STATUS_CLOCK_REGION_WIDTH + x) * 2 + 2]
                   != hidden.pixels[(y * STATUS_CLOCK_REGION_WIDTH + x) * 2:(y * STATUS_CLOCK_REGION_WIDTH + x) * 2 + 2]]
        self.assertEqual(len(changed), 8)
        self.assertEqual(changed, [(24, 10), (25, 10), (24, 11), (25, 11),
                                   (24, 16), (25, 16), (24, 17), (25, 17)])
        self.assertEqual(StatusBar('17:35').display_text, '17:35')
        self.assertEqual(StatusBar('17:35', colon_visible=False).display_text, '17\u206035')
        self.assertEqual(StatusBar('17:35', colon_visible=False).time_text, '17:35')
        # The baked zero-ink token must have exactly the colon advance.
        self.assertEqual(_assets.FONTS['regular14']['\u2060'][:5], (0, 0, 0, 0, 3))
        self.assertEqual(_assets.FONTS['regular14'][':'][4], 3)

    def test_unknown_time_never_blinks_and_visibility_is_a_bool(self):
        on = self.clock_surface('--:--')
        off = self.clock_surface('--:--', False)
        self.assertEqual(on.pixels, off.pixels)
        self.assertEqual(digest(on), 'fad9c545f8e33988aabb1b6a1b5d72f190e8a1a07a7afb73937f60c67509326e')
        self.assertEqual(StatusBar('--:--').display_text, '--:--')
        self.assertEqual(StatusBar('--:--', colon_visible=False).display_text, '--:--')
        for bad in (0, 1, None, 'yes', [], object()):
            with self.assertRaises(TypeError, msg=repr(bad)):
                StatusBar('17:35', colon_visible=bad)

    def test_partial_clock_surface_is_pixel_identical_to_home_region(self):
        expected = {
            ('17:35', True): '3db3c9af40d53786de02e2197ff89875b3fd393e3b5da0cfec65ca033934facd',
            ('17:35', False): '05a59d3f03f475eecd039695f2c1648852464db1f1246a0ddda5960c12af523b',
            ('--:--', True): 'fad9c545f8e33988aabb1b6a1b5d72f190e8a1a07a7afb73937f60c67509326e',
        }
        for (text, visible), golden in expected.items():
            full = render_tree(build_home(text, colon_visible=visible), 320, 240)
            clock = self.clock_surface(text, visible)
            self.assertEqual(region(full, STATUS_CLOCK_REGION_X, 0, STATUS_CLOCK_REGION_WIDTH, STATUS_HEIGHT),
                             bytes(clock.pixels), (text, visible))
            self.assertEqual(digest(clock), golden, (text, visible))


class InteractiveHomeTests(unittest.TestCase):
    def test_interactive_home_only_starts_focus_on_the_list(self):
        rest = build_home(GOLDEN_TIME)
        interactive = build_home(GOLDEN_TIME, interactive=True)
        self.assertEqual([b.state for b in rest.children if isinstance(b, Button)], ['rest'] * 4)
        self.assertEqual([b.state for b in interactive.children if isinstance(b, Button)], ['auto'] * 4)
        self.assertEqual([(b.key, b.action, b.x, b.y, b.width, b.height)
                          for b in rest.children if isinstance(b, Button)],
                         [(b.key, b.action, b.x, b.y, b.width, b.height)
                          for b in interactive.children if isinstance(b, Button)])
        r = Runtime(interactive, 320, 240)
        self.assertEqual((r.focused_key, r.revision), ('home-calculator', 1))
        self.assertEqual(digest(r.surface), '363f1febf13a3b9570b5d70348acf01c9ebfe06f9fba544492c4f1fec208c94a')

    def test_focus_order_digests_and_actions(self):
        r = Runtime(build_home(GOLDEN_TIME, interactive=True), 320, 240)
        checks = [
            ('down', 'home-menu', None, 2, 'a5b28147110a5f5329b6e24dc2a6e570fde0fa82c18d901d54ec730e563a241b'),
            ('down', 'home-apps', None, 3, '061216cd5886e1d5f1c97cd7b883848db9d0b29a844814b9b962aab5cbcd4cfb'),
            ('down', 'home-settings', None, 4, '06c6e0d7f9afa37c26dc7922ed0a0fb056eb39cd84a86cc25e4b5fcb65126b4a'),
            ('up', 'home-apps', None, 5, '061216cd5886e1d5f1c97cd7b883848db9d0b29a844814b9b962aab5cbcd4cfb'),
            ('up', 'home-menu', None, 6, 'a5b28147110a5f5329b6e24dc2a6e570fde0fa82c18d901d54ec730e563a241b'),
            ('up', 'home-calculator', None, 7, '363f1febf13a3b9570b5d70348acf01c9ebfe06f9fba544492c4f1fec208c94a'),
            ('left', 'home-settings', None, 8, '06c6e0d7f9afa37c26dc7922ed0a0fb056eb39cd84a86cc25e4b5fcb65126b4a'),
            ('enter', 'home-settings', 'settings', 8, '06c6e0d7f9afa37c26dc7922ed0a0fb056eb39cd84a86cc25e4b5fcb65126b4a'),
        ]
        for key, focus, action, revision, golden in checks:
            self.assertTrue(r.handle_key(key), key)
            self.assertEqual((r.focused_key, r.last_action, r.revision), (focus, action, revision), key)
            self.assertEqual(digest(r.surface), golden, key)
        # Every placeholder records its own action, without pretending a page exists.
        for key, expected in zip(('home-calculator', 'home-menu', 'home-apps', 'home-settings'),
                                 ('calculator', 'menu', 'apps', 'settings')):
            self.assertTrue(r.focus(key))
            self.assertEqual(r.activate(), expected)
        self.assertFalse(r.handle_key('home'))

    def test_redraw_false_retains_focus_and_defers_only_paint(self):
        r = Runtime(build_home(GOLDEN_TIME, interactive=True), 320, 240)
        r.handle_key('down')
        self.assertEqual((r.focused_key, r.revision), ('home-menu', 2))
        old = digest(r.surface)
        view = build_home('19:43', colon_visible=False, interactive=True)
        r.set_view(view, redraw=False)
        self.assertIs(r.view, view)
        self.assertEqual((r.focused_key, r.revision), ('home-menu', 2))
        self.assertEqual(digest(r.surface), old)
        # A later focus repaint must paint the new view and updated minute/colon.
        r.handle_key('down')
        self.assertEqual((r.focused_key, r.revision), ('home-apps', 3))
        expected = Runtime(build_home('19:43', colon_visible=False, interactive=True),
                           320, 240, focused_key='home-apps')
        self.assertEqual(r.surface.pixels, expected.surface.pixels)


if __name__ == '__main__':
    unittest.main(verbosity=2)
