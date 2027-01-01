#!/usr/bin/env python3
"""Host tests for Firefly ThemeBase, built-in M3 themes and active-theme rendering."""
import hashlib
import importlib
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import native_host  # noqa: E402
from firefly import themes as theme  # noqa: E402
from firefly.themes import (LIGHT_SCHEME, DARK_SCHEME, LIGHT_THEME,  # noqa: E402
    DARK_THEME, BLUE_LT_SCHEME, BLUE_DT_SCHEME, BLUE_LT_THEME, BLUE_DT_THEME,
    DARK_HC_SCHEME, DARK_HC_THEME,
    ThemeBase, LightTheme, DarkTheme, DarkHCTheme, BlueLTTheme, BlueDTTheme,
    THEMES, get_theme,
    register_theme, set_theme, rgb565)
from views.common.status_bar import StatusBar  # noqa: E402
from views.home import build_home  # noqa: E402
from views.splash import build_splash  # noqa: E402
from firefly.core import RGB565Surface  # noqa: E402
from firefly.native import NativeRenderer  # noqa: E402
from firefly.native.scene import compile_controls  # noqa: E402


BUILTIN_THEMES = (
    ('light', LightTheme, LIGHT_THEME, LIGHT_SCHEME),
    ('dark', DarkTheme, DARK_THEME, DARK_SCHEME),
    ('dark-hc', DarkHCTheme, DARK_HC_THEME, DARK_HC_SCHEME),
    ('blue-lt', BlueLTTheme, BLUE_LT_THEME, BLUE_LT_SCHEME),
    ('blue-dt', BlueDTTheme, BLUE_DT_THEME, BLUE_DT_SCHEME),
)
EXPECTED_LIGHT_RGB = {
    'background': (254, 247, 255), 'on-background': (29, 27, 32),
    'surface': (254, 247, 255), 'on-surface': (29, 27, 32),
    'surface-variant': (231, 224, 236), 'on-surface-variant': (73, 69, 79),
    'outline': (121, 116, 126), 'outline-variant': (202, 196, 208),
    'primary': (103, 80, 164), 'secondary': (98, 91, 113),
    'on-primary': (255, 255, 255),
}
EXPECTED_DARK_RGB = {
    'background': (20, 18, 24), 'on-background': (230, 224, 233),
    'surface': (20, 18, 24), 'on-surface': (230, 224, 233),
    'surface-variant': (73, 69, 79), 'on-surface-variant': (202, 196, 208),
    'outline': (147, 143, 153), 'outline-variant': (73, 69, 79),
    'primary': (208, 188, 255), 'secondary': (204, 194, 220),
    'on-primary': (56, 30, 114),
}
LEGACY_ROLE_KEYS = (
    'on_surface', 'on_surface_variant', 'outline_variant', 'on_primary',
    'surface_container_highest', 'status_bar', 'status_foreground',
    'status_back_foreground', 'control_container', 'field_container',
    'field_label', 'field_outline', 'select_outline',
    'select_default_foreground', 'focus', 'black')
REMOVED_CONSTANTS = (
    'BACKGROUND', 'ON_SURFACE', 'ON_SURFACE_VARIANT', 'OUTLINE',
    'OUTLINE_VARIANT', 'PRIMARY', 'ON_PRIMARY', 'FOCUS',
    'SURFACE_CONTAINER_HIGHEST', 'STATUS_BAR', 'STATUS_FOREGROUND',
    'STATUS_BACK_FOREGROUND', 'CONTROL_CONTAINER', 'FIELD_CONTAINER',
    'FIELD_LABEL', 'FIELD_OUTLINE', 'SELECT_OUTLINE',
    'SELECT_DEFAULT_FOREGROUND', 'BLACK')


def pack(surface, x, y):
    i = (y * surface.width + x) * 2
    return (surface.pixels[i] << 8) | surface.pixels[i + 1]


def render(root, width=320, height=240):
    if root.bounds is None:
        root.measure(width, height)
        root.arrange(0, 0, width, height)
    surface = RGB565Surface(width, height)
    NativeRenderer(native_host.HostNativeModule()).render(root, surface)
    frame = bytes(surface.pixels)
    root.dispose()
    return frame


class ThemeDefinitionTests(unittest.TestCase):
    def test_named_atom_palette_is_removed(self):
        self.assertFalse(hasattr(theme, 'PALETTE'))
        self.assertNotIn('PALETTE', theme.__all__)
        self.assertFalse(hasattr(LIGHT_THEME, 'palette'))
        with self.assertRaises(ModuleNotFoundError):
            importlib.import_module('firefly.themes.palette')
        with self.assertRaises(TypeError):
            ThemeBase('test-palette-argument', {'x': '#FFFFFF'}, {'x': (255, 255, 255)})
        with self.assertRaises(TypeError):
            LightTheme(palette={'x': (255, 255, 255)})

    def test_schemes_use_exactly_the_figma_schemes_variable_keys(self):
        for name, unused_cls, obj, scheme in BUILTIN_THEMES:
            self.assertEqual(len(scheme), 49, name)
            self.assertEqual(obj.scheme, scheme, name)
            for role, value in scheme.items():
                self.assertIsInstance(role, str)
                self.assertEqual(role, role.lower().replace(' ', '-'))
                self.assertNotIn('_', role)
                self.assertNotIn('opacity', role)
                self.assertEqual(value, value.upper(), name + ':' + role)
                self.assertEqual(len(value), 7, name + ':' + role)
                self.assertEqual(value[0], '#', name + ':' + role)
                int(value[1:], 16)
        self.assertEqual(set(LIGHT_SCHEME), set(DARK_SCHEME))
        self.assertEqual(set(LIGHT_SCHEME), set(BLUE_LT_SCHEME))
        self.assertEqual(set(LIGHT_SCHEME), set(BLUE_DT_SCHEME))
        self.assertEqual(set(LIGHT_SCHEME), set(DARK_HC_SCHEME))
        for legacy in LEGACY_ROLE_KEYS:
            for name, unused_cls, obj, scheme in BUILTIN_THEMES:
                self.assertNotIn(legacy, scheme, name + ':' + legacy)
        for name in REMOVED_CONSTANTS:
            self.assertFalse(hasattr(theme, name), name)

    def test_light_theme_is_registered_with_figma_light_values(self):
        self.assertIsInstance(LIGHT_THEME, ThemeBase)
        self.assertIsInstance(LIGHT_THEME, LightTheme)
        self.assertIs(get_theme(), LIGHT_THEME)
        self.assertEqual(LIGHT_THEME.name, 'light')
        self.assertIs(THEMES['light'], LIGHT_THEME)
        self.assertIs(LightTheme.DEFAULT_SCHEME, LIGHT_SCHEME)
        self.assertTrue(set(EXPECTED_LIGHT_RGB).issubset(LIGHT_SCHEME))
        for role, rgb in EXPECTED_LIGHT_RGB.items():
            self.assertEqual(LIGHT_THEME.rgb(role), rgb, role)
            self.assertEqual(LIGHT_THEME.color(role), rgb565(*rgb), role)

    def test_dark_theme_is_registered_with_figma_dark_values(self):
        self.assertIsInstance(DARK_THEME, ThemeBase)
        self.assertIsInstance(DARK_THEME, DarkTheme)
        self.assertNotIsInstance(DARK_THEME, LightTheme)
        self.assertEqual(DARK_THEME.name, 'dark')
        self.assertIs(THEMES['dark'], DARK_THEME)
        self.assertIs(get_theme('dark'), DARK_THEME)
        self.assertIs(get_theme(), LIGHT_THEME)
        self.assertIs(DarkTheme.DEFAULT_SCHEME, DARK_SCHEME)
        self.assertTrue(set(EXPECTED_DARK_RGB).issubset(DARK_SCHEME))
        for role, rgb in EXPECTED_DARK_RGB.items():
            self.assertEqual(DARK_THEME.rgb(role), rgb, role)
            self.assertEqual(DARK_THEME.color(role), rgb565(*rgb), role)

    def test_blue_themes_are_registered_without_changing_the_light_default(self):
        self.assertEqual(set(THEMES), {
            'light', 'dark', 'dark-hc', 'blue-lt', 'blue-dt'})
        for name, cls, obj, scheme in BUILTIN_THEMES[2:]:
            self.assertIsInstance(obj, ThemeBase)
            self.assertIsInstance(obj, cls)
            self.assertNotIsInstance(obj, LightTheme)
            self.assertNotIsInstance(obj, DarkTheme)
            self.assertEqual(obj.name, name)
            self.assertIs(THEMES[name], obj)
            self.assertIs(get_theme(name), obj)
            self.assertIs(cls.DEFAULT_SCHEME, scheme)
            self.assertEqual(len(obj.scheme), 49)
            self.assertEqual(len(obj._rgb), 49)
            self.assertEqual(len(obj._rgb565), 49)
        self.assertIs(get_theme(), LIGHT_THEME)
        self.assertIsNot(BLUE_LT_THEME, BLUE_DT_THEME)
        self.assertNotEqual(BLUE_LT_THEME.scheme, BLUE_DT_THEME.scheme)
        self.assertNotEqual(DARK_HC_THEME.scheme, DARK_THEME.scheme)

    def test_dark_high_contrast_is_registered_with_figma_values(self):
        self.assertIsInstance(DARK_HC_THEME, ThemeBase)
        self.assertIsInstance(DARK_HC_THEME, DarkHCTheme)
        self.assertNotIsInstance(DARK_HC_THEME, DarkTheme)
        self.assertEqual(DARK_HC_THEME.name, 'dark-hc')
        self.assertEqual(DarkHCTheme.FIGMA_MODE, 'Dark High Contrast')
        self.assertFalse(DarkHCTheme.IS_DEFAULT_MODE)
        self.assertEqual(DarkHCTheme.ADD_ONS,
                         {'section-background': '#000000'})
        self.assertIs(THEMES['dark-hc'], DARK_HC_THEME)
        self.assertIs(get_theme('dark-hc'), DARK_HC_THEME)
        self.assertIs(DarkHCTheme.DEFAULT_SCHEME, DARK_HC_SCHEME)
        self.assertEqual(len(DARK_HC_SCHEME), 49)
        self.assertTrue(set(EXPECTED_DARK_RGB).issubset(DARK_HC_SCHEME))
        for role, rgb in {
                'primary': (255, 249, 255), 'on-primary': (0, 0, 0),
                'primary-container': (211, 193, 255),
                'background': (20, 18, 24), 'on-background': (230, 224, 233),
                'surface': (20, 18, 24), 'on-surface': (255, 255, 255),
                'surface-variant': (73, 69, 78),
                'outline': (206, 200, 212),
                'surface-container-highest': (54, 52, 58)}.items():
            self.assertEqual(DARK_HC_THEME.rgb(role), rgb, role)
            self.assertEqual(DARK_HC_THEME.color(role), rgb565(*rgb), role)
        self.assertNotEqual(DARK_HC_THEME.rgb('on-surface'),
                            DARK_THEME.rgb('on-surface'))
        self.assertNotEqual(DARK_HC_THEME.rgb('outline'),
                            DARK_THEME.rgb('outline'))

    def test_all_builtin_themes_can_be_activated_with_their_full_schemes(self):
        previous = get_theme().name
        self.addCleanup(set_theme, previous)
        before = previous
        for name, unused_cls, obj, scheme in BUILTIN_THEMES:
            with self.subTest(theme=name):
                self.assertEqual(set_theme(name), before)
                self.assertIs(get_theme(), obj)
                for role in ('primary', 'surface-container-highest', 'on-tertiary-container'):
                    self.assertIn(role, scheme)
                    self.assertEqual(theme.color(role), obj.color(role), role)
                self.assertEqual(theme.blend('on-surface-variant', 'surface-variant', 204),
                                 obj.blend('on-surface-variant', 'surface-variant', 204))
            before = name

    def test_dark_theme_renders_and_switching_back_restores_light_goldens(self):
        previous = get_theme().name
        self.addCleanup(set_theme, previous)
        self.assertIs(get_theme(), LIGHT_THEME)
        light_home = hashlib.sha256(render(build_home('19:42'))).hexdigest()
        light_splash = hashlib.sha256(render(build_splash())).hexdigest()
        self.assertEqual(set_theme('dark'), 'light')
        self.assertIs(get_theme(), DARK_THEME)
        home = build_home('19:42')
        self.assertEqual(home.background.value, DARK_THEME.color('background'))
        self.assertEqual(home.status.background.value, DARK_THEME.color('surface-variant'))
        self.assertEqual(home.status.clock.color.value, DARK_THEME.color('on-surface-variant'))
        welcome = home.body.children[0]
        self.assertEqual(welcome.color.value, DARK_THEME.color('on-background'))
        self.assertNotEqual(welcome.color.value, LIGHT_THEME.color('on-background'))
        self.assertNotEqual(hashlib.sha256(render(home)).hexdigest(), light_home)
        splash = build_splash()
        self.assertEqual(splash.background.value, DARK_THEME.color('background'))
        self.assertEqual(splash.title.color.value, DARK_THEME.color('on-background'))
        self.assertEqual(splash.status.color.value, DARK_THEME.color('secondary'))
        self.assertEqual(splash.brand.color.value, DARK_THEME.color('secondary'))
        self.assertNotEqual(hashlib.sha256(render(splash)).hexdigest(), light_splash)
        self.assertEqual(set_theme('light'), 'dark')
        self.assertIs(get_theme(), LIGHT_THEME)
        self.assertEqual(hashlib.sha256(render(build_home('19:42'))).hexdigest(), light_home)
        self.assertEqual(hashlib.sha256(render(build_splash())).hexdigest(), light_splash)

    def test_dark_high_contrast_renders_and_restores_previous_theme(self):
        previous = get_theme().name
        self.addCleanup(set_theme, previous)
        set_theme('dark-hc')
        home = build_home('19:42')
        self.assertEqual(home.background.value,
                         DARK_HC_THEME.color('background'))
        self.assertEqual(home.status.background.value,
                         DARK_HC_THEME.color('surface-variant'))
        self.assertEqual(home.status.clock.color.value,
                         DARK_HC_THEME.color('on-surface-variant'))
        self.assertEqual(home.body.children[0].color.value,
                         DARK_HC_THEME.color('on-background'))
        hc_frame = render(home)
        set_theme('dark')
        dark_frame = render(build_home('19:42'))
        self.assertNotEqual(hc_frame, dark_frame)
        set_theme('light')
        self.assertIs(get_theme(), LIGHT_THEME)

    def test_blend_composites_runtime_roles_without_storing_a_colour(self):
        blend = lambda channel, backdrop, alpha: (channel * alpha + backdrop * (255 - alpha) + 127) // 255
        scheme = {'source': '#C86432', 'backdrop': '#0A141E', 'opaque': '#C86432'}
        probe = ThemeBase('test-blend', scheme)
        self.assertEqual(set(probe.scheme), {'source', 'backdrop', 'opaque'})
        self.assertEqual(probe.scheme, scheme)
        self.assertEqual(probe.rgb('opaque'), (200, 100, 50))
        self.assertEqual(probe.blend('opaque', 'backdrop', 128), rgb565(105, 60, 40))
        self.assertEqual(tuple(blend(c, b, 128) for c, b in zip((200, 100, 50), (10, 20, 30))),
                         (105, 60, 40))
        self.assertEqual((200 * 128 + 10 * 127 + 127) // 255, 105, 'red rounding')
        self.assertEqual(probe.blend('opaque', 'backdrop', 0), rgb565(10, 20, 30))
        self.assertEqual(probe.blend('opaque', 'backdrop', 255), rgb565(200, 100, 50))
        for alpha in (-1, 256, True, False, 1.5, str(204), None):
            with self.assertRaises(ValueError):
                probe.blend('opaque', 'backdrop', alpha)
        with self.assertRaises(KeyError): probe.blend('missing', 'backdrop', 128)
        for themed, rgb565_back in ((LIGHT_THEME, 27437), (DARK_THEME, 44374)):
            expected = tuple((src * 204 + dst * 51 + 127) // 255 for src, dst in
                             zip(themed.rgb('on-surface-variant'), themed.rgb('surface-variant')))
            self.assertEqual(themed.blend('on-surface-variant', 'surface-variant', 204),
                             rgb565(*expected))
            self.assertEqual(rgb565(*expected), rgb565_back)

    def test_hex_schemes_resolve_exact_srgb_and_rgb565(self):
        probe = ThemeBase('test-hex-scheme', {
            'primary': '#6750A4', 'white': '#FFFFFF', 'zero': '#000000',
        })
        self.assertEqual(probe.rgb('primary'), (103, 80, 164))
        self.assertEqual(probe.rgb('white'), (255, 255, 255))
        self.assertEqual(probe.rgb('zero'), (0, 0, 0))
        self.assertEqual(probe.color('primary'), rgb565(103, 80, 164))
        self.assertEqual(probe.scheme['primary'], '#6750A4')
        self.assertFalse(hasattr(probe, 'palette'))
        for bad in ('#6750A', '#6750A40', '#6750AG', '#6750a4', '#6750A4 ', '#',
                    '6750A4', '#１２３４５６', 'neutral-0', 'over-not-a-tuple'):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                ThemeBase('bad', {'x': bad})

    def test_invalid_theme_definitions_fail_loudly(self):
        self.assertEqual(ThemeBase(None, {'x': '#FFFFFF'}).name, 'base')
        for name in ('', 3, False):
            with self.assertRaises(ValueError): ThemeBase(name, {'x': '#FFFFFF'})
        with self.assertRaises(ValueError): ThemeBase('bad', {'x': 'missing'})
        with self.assertRaises(ValueError): ThemeBase('bad', {'x': 'neutral-0'})
        with self.assertRaises(ValueError): ThemeBase('bad', {'x': 'over-not-a-tuple'})
        with self.assertRaises(ValueError): ThemeBase('bad', {'x': 123})
        for legacy in (('over', 'neutral-30', 'neutral-90'),
                       ('over', '#49454F', '#E7E0EC', 204),
                       ('over', 'neutral-30', 'neutral-90', 204)):
            with self.assertRaises(ValueError): ThemeBase('bad', {'x': legacy})
        self.assertEqual(len(LIGHT_SCHEME), 49)
        with self.assertRaises(KeyError) as ctx: LIGHT_THEME.color('no-such-role')
        self.assertIn('unknown colour role', str(ctx.exception))
        with self.assertRaises(KeyError): LIGHT_THEME.rgb('no-such-role')
        with self.assertRaises(KeyError): theme.color('no-such-role')

    def test_register_and_select_theme_bases_without_corruption(self):
        previous = get_theme().name
        self.addCleanup(set_theme, previous)
        with self.assertRaises(TypeError): register_theme('not-a-theme')
        self.assertIs(register_theme(LIGHT_THEME), LIGHT_THEME)
        with self.assertRaises(ValueError): register_theme(ThemeBase('light', {'x': '#000000'}))
        with self.assertRaises(KeyError): get_theme('test-not-registered')
        with self.assertRaises(KeyError): set_theme('test-not-registered')
        self.assertIs(get_theme(), LIGHT_THEME)
        first = ThemeBase('test-theme-registry-a', {'ink': '#49454F'})
        second = ThemeBase('test-theme-registry-b', {'ink': '#6750A4'})
        register_theme(first)
        self.addCleanup(THEMES.pop, first.name, None)
        self.assertIs(register_theme(first), first)
        self.assertIs(get_theme(first.name), first)
        self.assertEqual(set_theme(first.name), 'light')
        self.assertIs(get_theme(), first)
        self.assertEqual(theme.color('ink'), first.color('ink'))
        self.assertEqual(set_theme(first.name), first.name)
        self.assertEqual(set_theme('light'), first.name)
        register_theme(second)
        self.addCleanup(THEMES.pop, second.name, None)
        self.assertEqual(theme.color('primary'), LIGHT_THEME.color('primary'))
        with self.assertRaises(KeyError): theme.color('ink')
        self.assertEqual(set_theme(first.name), 'light')
        self.assertEqual(theme.color('ink'), first.color('ink'))
        with self.assertRaises(KeyError): first.color('missing')
        self.assertEqual(set_theme('light'), first.name)
        self.assertIs(get_theme(), LIGHT_THEME)


class ThemeRenderTests(unittest.TestCase):
    def setUp(self):
        self.previous = get_theme().name
        roles = {
            'background': '#000000', 'on-background': '#FFFFFF',
            'surface': '#79747E', 'on-surface': '#FFFFFF',
            'surface-variant': '#625B71', 'on-surface-variant': '#FFFFFF',
            'outline': '#49454F', 'outline-variant': '#79747E',
            'primary': '#E7E0EC', 'secondary': '#FFFFFF',
            'on-primary': '#000000'}
        self.probe = ThemeBase('test-theme-render-probe', roles)
        register_theme(self.probe)
        set_theme(self.probe.name)
        self.addCleanup(THEMES.pop, self.probe.name, None)
        self.addCleanup(set_theme, self.previous)

    def test_home_and_status_bar_resolve_roles_from_active_theme(self):
        light = LIGHT_THEME
        home = build_home('19:42')
        self.assertNotEqual(get_theme(), light)
        self.assertEqual(home.background.value, self.probe.color('background'))
        band = home.status
        self.assertEqual((band.height.value, band.background.value), (24, self.probe.color('surface-variant')))
        page = band._left.children[0]
        self.assertEqual(page.text.value, '主页')
        welcome = home.body.children[0]
        self.assertEqual(page.color.value, self.probe.color('on-surface-variant'))
        self.assertEqual(band.clock.color.value, self.probe.color('on-surface-variant'))
        self.assertEqual(welcome.color.value, self.probe.color('on-background'))
        self.assertNotEqual(page.color.value, light.color('on-surface-variant'))
        self.assertNotEqual(band.background.value, light.color('surface-variant'))
        frame = render(home)
        # The byte layout is big-endian RGB565: high byte first.
        self.assertEqual(frame[(0 * 320 + 100) * 2], self.probe.color('surface-variant') >> 8)
        self.assertEqual(frame[(23 * 320 + 100) * 2], self.probe.color('surface-variant') >> 8)
        self.assertEqual(frame[(24 * 320 + 100) * 2], self.probe.color('background') >> 8)
        self.assertEqual(frame[(63 * 320 + 100) * 2], self.probe.color('primary') >> 8)
        self.assertNotEqual(frame[(0 * 320 + 100) * 2], light.color('surface-variant') >> 8)
        self.assertNotEqual(frame[(63 * 320 + 100) * 2], light.color('primary') >> 8)
        back_band = StatusBar('19:42', page_name='Page', show_back=True,
                              parent_page_name='Parent',
                              indicators=('chinese', 'english', 'shift', 'alpha'))
        self.assertEqual(back_band.background.value, self.probe.color('surface-variant'))
        back = back_band._left.children[0]
        back_foreground = self.probe.blend('on-surface-variant', 'surface-variant', 204)
        self.assertEqual(back.color.value, back_foreground)
        self.assertEqual(back_band._left.children[1].color.value, back_foreground)
        for child in tuple(back_band._aux):
            self.assertEqual(child.color.value, self.probe.color('on-surface-variant'))
        self.assertNotEqual(back.color.value, light.blend('on-surface-variant', 'surface-variant', 204))
        band_frame = render(back_band, 320, 24)
        self.assertEqual(band_frame[0], self.probe.color('surface-variant') >> 8)

    def test_splash_and_scene_tokens_follow_the_same_active_theme(self):
        splash = build_splash()
        self.assertEqual(splash.background.value, self.probe.color('background'))
        self.assertEqual(splash.title.color.value, self.probe.color('on-background'))
        self.assertEqual(splash.status.color.value, self.probe.color('secondary'))
        self.assertEqual(splash.brand.color.value, self.probe.color('secondary'))
        frame = render(splash)
        self.assertEqual(frame[0], self.probe.color('background') >> 8)
        self.assertEqual(frame[-2], self.probe.color('background') >> 8)
        home = build_home('19:42')
        home.measure(320, 240)
        home.arrange(0, 0, 320, 240)
        tokens = compile_controls(home)[3]
        home.dispose()
        self.assertEqual(tokens, (self.probe.color('background'), self.probe.color('on-surface'),
                                  self.probe.color('on-primary'), self.probe.color('primary'),
                                  self.probe.color('outline-variant'), self.probe.color('outline'),
                                  self.probe.color('secondary'), theme.BUTTON_WIDTH,
                                  theme.BUTTON_HEIGHT, theme.FOCUS_OUTSET,
                                  self.probe.color('surface-variant'),
                                  self.probe.color('on-surface-variant')))
        with self.assertRaises(KeyError): self.probe.color('not-a-role')

    def test_restoring_light_restores_goldens_and_figma_roles(self):
        themed = hashlib.sha256(render(build_splash())).hexdigest()
        self.assertNotEqual(themed, '3b1c7736686d77aff13d8d3c0c97beaf5eb99067933fc7ee146ac77d446279f8')
        set_theme(self.previous)
        self.assertIs(get_theme(), LIGHT_THEME)
        self.assertEqual(hashlib.sha256(render(build_splash())).hexdigest(),
                         '3b1c7736686d77aff13d8d3c0c97beaf5eb99067933fc7ee146ac77d446279f8')
        self.assertEqual(hashlib.sha256(render(build_home('19:42'))).hexdigest(),
                         '082cc2768fe56f3832238d0688851d00a224f45fc656ed25787e3c5dcd85ccc9')
        home = build_home('19:42')
        self.assertEqual(home.background.value, LIGHT_THEME.color('background'))
        self.assertEqual(home.status.background.value, LIGHT_THEME.color('surface-variant'))
        self.assertEqual(home.status.clock.color.value, LIGHT_THEME.color('on-surface-variant'))
        home.dispose()


if __name__ == '__main__':
    unittest.main(verbosity=2)
