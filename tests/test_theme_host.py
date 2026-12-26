#!/usr/bin/env python3
"""Host tests for Firefly ThemeBase/LightTheme and active-theme rendering."""
import hashlib
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import native_host  # noqa: E402
from firefly import themes as theme  # noqa: E402
from firefly.themes import (PALETTE, LIGHT_SCHEME, LIGHT_THEME, ThemeBase,  # noqa: E402
    LightTheme, THEMES, get_theme, register_theme, set_theme, rgb565)
from views import StatusBar, build_home, build_splash  # noqa: E402
from firefly.core import RGB565Surface  # noqa: E402
from firefly.native import NativeRenderer  # noqa: E402
from firefly.native.scene import compile_controls  # noqa: E402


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


class PaletteAndThemeTests(unittest.TestCase):
    def test_palette_is_only_raw_srgb_atoms(self):
        self.assertEqual(set(PALETTE), {
            'neutral-0', 'neutral-10', 'neutral-30', 'neutral-40', 'neutral-50',
            'neutral-80', 'neutral-90', 'neutral-96', 'neutral-98', 'neutral-100', 'purple-40'})
        for name, rgb in PALETTE.items():
            self.assertIsInstance(name, str)
            self.assertIsInstance(rgb, tuple, name)
            self.assertEqual(len(rgb), 3, name)
            self.assertTrue(all(type(c) is int and 0 <= c <= 255 for c in rgb), name)
        for semantic in ('background', 'primary', 'status_bar', 'status_foreground'):
            self.assertNotIn(semantic, PALETTE)
        for role, spec in LIGHT_SCHEME.items():
            self.assertIsInstance(role, str)
            if isinstance(spec, str):
                self.assertIn(spec, PALETTE, role)
            else:
                self.assertEqual(spec[:3], ('over', spec[1], spec[2]), role)
                self.assertIn(spec[1], PALETTE, role)
                self.assertIn(spec[2], PALETTE, role)
                self.assertTrue(type(spec[3]) is int and 0 <= spec[3] <= 255, role)

    def test_light_theme_is_a_theme_base_with_all_roles_and_constants(self):
        self.assertIsInstance(LIGHT_THEME, ThemeBase)
        self.assertIsInstance(LIGHT_THEME, LightTheme)
        self.assertIs(get_theme(), LIGHT_THEME)
        self.assertEqual(LIGHT_THEME.name, 'light')
        self.assertIs(THEMES['light'], LIGHT_THEME)
        legacy = {
            'background': theme.BACKGROUND, 'on_surface': theme.ON_SURFACE,
            'on_surface_variant': theme.ON_SURFACE_VARIANT,
            'outline': theme.OUTLINE, 'outline_variant': theme.OUTLINE_VARIANT,
            'primary': theme.PRIMARY, 'on_primary': theme.ON_PRIMARY,
            'focus': theme.FOCUS, 'black': theme.BLACK,
            'surface_container_highest': theme.SURFACE_CONTAINER_HIGHEST,
            'status_bar': theme.STATUS_BAR, 'status_foreground': theme.STATUS_FOREGROUND,
            'status_back_foreground': theme.STATUS_BACK_FOREGROUND,
            'control_container': theme.CONTROL_CONTAINER,
            'field_container': theme.FIELD_CONTAINER,
            'field_label': theme.FIELD_LABEL,
            'field_outline': theme.FIELD_OUTLINE,
            'select_outline': theme.SELECT_OUTLINE,
            'select_default_foreground': theme.SELECT_DEFAULT_FOREGROUND}
        self.assertEqual(set(legacy), set(LIGHT_SCHEME))
        for role, value in legacy.items():
            rgb = LIGHT_THEME.rgb(role)
            self.assertEqual(rgb, PALETTE[LIGHT_SCHEME[role]] if isinstance(LIGHT_SCHEME[role], str) else rgb)
            self.assertEqual(value, rgb565(*rgb), role)
            self.assertEqual(value, LIGHT_THEME.color(role), role)
        self.assertEqual(LIGHT_THEME.rgb('status_bar'), (231, 224, 236))
        self.assertEqual(LIGHT_THEME.rgb('status_foreground'), (73, 69, 79))
        self.assertEqual(theme.STATUS_BAR, theme.SURFACE_CONTAINER_HIGHEST)
        self.assertEqual(LIGHT_THEME.rgb('status_back_foreground'), (105, 100, 110))
        self.assertEqual(theme.STATUS_BACK_FOREGROUND, 27437)

    def test_alpha_roles_composite_over_the_named_backdrop(self):
        palette = {'source': (200, 100, 50), 'backdrop': (10, 20, 30),
                   'max': (255, 255, 255), 'zero': (0, 0, 0)}
        blend = lambda channel, backdrop, alpha: (channel * alpha + backdrop * (255 - alpha) + 127) // 255
        scheme = {'opaque': 'source',
                  'mid': ('over', 'source', 'backdrop', 128),
                  'none': ('over', 'source', 'backdrop', 0),
                  'full': ('over', 'source', 'backdrop', 255)}
        probe = ThemeBase('test-blend', scheme, palette)
        self.assertEqual(probe.rgb('opaque'), (200, 100, 50))
        self.assertEqual(probe.rgb('mid'), (105, 60, 40))
        self.assertEqual(probe.rgb('mid'), tuple(blend(c, b, 128) for c, b in zip((200, 100, 50), (10, 20, 30))))
        self.assertEqual(probe.rgb('mid')[0], (200 * 128 + 10 * 127 + 127) // 255, 'red rounding')
        self.assertEqual(probe.rgb('none'), (10, 20, 30))
        self.assertEqual(probe.rgb('full'), (200, 100, 50))
        self.assertEqual(probe.color('mid'), rgb565(105, 60, 40))
        self.assertEqual(PALETTE['neutral-90'], (231, 224, 236))
        self.assertEqual(scheme['mid'], ('over', 'source', 'backdrop', 128))
        expected = tuple((c * 204 + b * 51 + 127) // 255 for c, b in
                         zip(LIGHT_THEME.rgb('status_foreground'), LIGHT_THEME.rgb('status_bar')))
        self.assertEqual(LIGHT_THEME.rgb('status_back_foreground'), expected)
        self.assertEqual(probe.palette, palette)
        self.assertEqual(probe.scheme, scheme)

    def test_invalid_theme_definitions_fail_loudly(self):
        self.assertEqual(ThemeBase(None, {'x': 'neutral-0'}).name, 'base')
        for name in ('', 3, False):
            with self.assertRaises(ValueError): ThemeBase(name, {'x': 'neutral-0'})
        with self.assertRaises(ValueError): ThemeBase('bad', {'x': 'missing'})
        with self.assertRaises(ValueError): ThemeBase('bad', {'x': 'over-not-a-tuple'})
        with self.assertRaises(ValueError): ThemeBase('bad', {'x': 123})
        with self.assertRaises(ValueError): ThemeBase('bad', {'x': ('over', 'neutral-30', 'neutral-90')})
        for alpha in (-1, 256, True, False, 1.5, '204', None):
            with self.assertRaises(ValueError):
                ThemeBase('bad', {'x': ('over', 'neutral-30', 'neutral-90', alpha)})
        with self.assertRaises(ValueError):
            ThemeBase('bad', {'x': ('over', 'missing', 'neutral-90', 204)})
        with self.assertRaises(ValueError):
            ThemeBase('bad', {'x': ('over', 'neutral-30', 'missing', 204)})
        bad_palette = {'bad': (300, 0, 0), 'short': (1, 2)}
        with self.assertRaises(ValueError): ThemeBase('bad', {'x': 'bad'}, bad_palette)
        with self.assertRaises(ValueError): ThemeBase('bad', {'x': 'short'}, bad_palette)
        self.assertEqual(len(LIGHT_SCHEME), 19)
        with self.assertRaises(KeyError) as ctx: LIGHT_THEME.color('no-such-role')
        self.assertIn('unknown colour role', str(ctx.exception))
        with self.assertRaises(KeyError): LIGHT_THEME.rgb('no-such-role')
        with self.assertRaises(KeyError): theme.color('no-such-role')

    def test_register_and_select_theme_bases_without_corruption(self):
        previous = get_theme().name
        self.addCleanup(set_theme, previous)
        with self.assertRaises(TypeError): register_theme('not-a-theme')
        self.assertIs(register_theme(LIGHT_THEME), LIGHT_THEME)
        with self.assertRaises(ValueError): register_theme(ThemeBase('light', {'x': 'neutral-0'}))
        with self.assertRaises(KeyError): get_theme('test-not-registered')
        with self.assertRaises(KeyError): set_theme('test-not-registered')
        self.assertIs(get_theme(), LIGHT_THEME)
        first = ThemeBase('test-theme-registry-a', {'ink': 'neutral-30'})
        second = ThemeBase('test-theme-registry-b', {'ink': 'purple-40'})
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
        roles = dict(LIGHT_SCHEME)
        roles.update({'background': 'neutral-0', 'on_surface': 'neutral-100',
            'on_primary': 'neutral-0', 'primary': 'neutral-90', 'outline': 'neutral-30',
            'outline_variant': 'neutral-50', 'focus': 'neutral-100', 'black': 'neutral-100',
            'on_surface_variant': 'neutral-80', 'surface_container_highest': 'neutral-40',
            'status_bar': 'neutral-40', 'status_foreground': 'neutral-100',
            'status_back_foreground': ('over', 'neutral-100', 'neutral-40', 204),
            'control_container': 'neutral-80', 'field_container': 'neutral-80',
            'field_label': 'neutral-100', 'field_outline': 'neutral-30',
            'select_outline': 'neutral-30', 'select_default_foreground': 'neutral-100'})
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
        self.assertEqual((band.height.value, band.background.value), (24, self.probe.color('status_bar')))
        page = band._left.children[0]
        self.assertEqual(page.text.value, '主页')
        welcome = home.body.children[0]
        self.assertEqual(page.color.value, self.probe.color('status_foreground'))
        self.assertEqual(band.clock.color.value, self.probe.color('status_foreground'))
        self.assertEqual(welcome.color.value, self.probe.color('on_surface'))
        self.assertNotEqual(page.color.value, light.color('status_foreground'))
        self.assertNotEqual(band.background.value, light.color('status_bar'))
        frame = render(home)
        # The byte layout is big-endian RGB565: high byte first.
        self.assertEqual(frame[(0 * 320 + 100) * 2], self.probe.color('status_bar') >> 8)
        self.assertEqual(frame[(23 * 320 + 100) * 2], self.probe.color('status_bar') >> 8)
        self.assertEqual(frame[(24 * 320 + 100) * 2], self.probe.color('background') >> 8)
        self.assertEqual(frame[(63 * 320 + 100) * 2], self.probe.color('primary') >> 8)
        self.assertNotEqual(frame[(0 * 320 + 100) * 2], light.color('status_bar') >> 8)
        self.assertNotEqual(frame[(63 * 320 + 100) * 2], light.color('primary') >> 8)
        back_band = StatusBar('19:42', page_name='Page', show_back=True,
                              parent_page_name='Parent',
                              indicators=('chinese', 'english', 'shift', 'alpha'))
        self.assertEqual(back_band.background.value, self.probe.color('status_bar'))
        back = back_band._left.children[0]
        self.assertEqual(back.color.value, self.probe.color('status_back_foreground'))
        self.assertEqual(back_band._left.children[1].color.value, self.probe.color('status_back_foreground'))
        for child in tuple(back_band._aux):
            self.assertEqual(child.color.value, self.probe.color('status_foreground'))
        self.assertNotEqual(back.color.value, light.color('status_back_foreground'))
        band_frame = render(back_band, 320, 24)
        self.assertEqual(band_frame[0], self.probe.color('status_bar') >> 8)

    def test_splash_and_scene_tokens_follow_the_same_active_theme(self):
        splash = build_splash()
        self.assertEqual(splash.background.value, self.probe.color('background'))
        self.assertEqual(splash.title.color.value, self.probe.color('on_surface'))
        self.assertEqual(splash.status.color.value, self.probe.color('on_surface_variant'))
        self.assertEqual(splash.brand.color.value, self.probe.color('on_surface_variant'))
        frame = render(splash)
        self.assertEqual(frame[0], self.probe.color('background') >> 8)
        self.assertEqual(frame[-2], self.probe.color('background') >> 8)
        home = build_home('19:42')
        home.measure(320, 240)
        home.arrange(0, 0, 320, 240)
        tokens = compile_controls(home)[3]
        home.dispose()
        self.assertEqual(tokens, (self.probe.color('background'), self.probe.color('on_surface'),
                                  self.probe.color('on_primary'), self.probe.color('primary'),
                                  self.probe.color('outline'), self.probe.color('outline_variant'),
                                  self.probe.color('focus'), theme.BUTTON_WIDTH,
                                  theme.BUTTON_HEIGHT, theme.FOCUS_OUTSET,
                                  self.probe.color('control_container'),
                                  self.probe.color('field_label')))
        with self.assertRaises(KeyError): self.probe.color('not-a-role')

    def test_restoring_light_restores_goldens_and_theme_constants(self):
        themed = hashlib.sha256(render(build_splash())).hexdigest()
        self.assertNotEqual(themed, '3b1c7736686d77aff13d8d3c0c97beaf5eb99067933fc7ee146ac77d446279f8')
        set_theme(self.previous)
        self.assertIs(get_theme(), LIGHT_THEME)
        self.assertEqual(hashlib.sha256(render(build_splash())).hexdigest(),
                         '3b1c7736686d77aff13d8d3c0c97beaf5eb99067933fc7ee146ac77d446279f8')
        self.assertEqual(hashlib.sha256(render(build_home('19:42'))).hexdigest(),
                         '9911115e9aca3db30bb2ef27bba330229b650adf4d54f3a839564fd7b3e21119')
        home = build_home('19:42')
        self.assertEqual(home.background.value, theme.BACKGROUND)
        self.assertEqual(home.status.background.value, theme.STATUS_BAR)
        self.assertEqual(home.status.clock.color.value, theme.STATUS_FOREGROUND)


if __name__ == '__main__':
    unittest.main(verbosity=2)