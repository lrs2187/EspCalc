#!/usr/bin/env python3
"""Host tests for Material 3 color snapshots and their built-in Firefly themes."""
import hashlib
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from firefly.themes import (  # noqa: E402
    BLUE_DT_SCHEME, BLUE_DT_THEME, BLUE_LT_SCHEME, BLUE_LT_THEME,
    DARK_HC_SCHEME, DARK_HC_THEME, DARK_SCHEME, DARK_THEME,
    LIGHT_SCHEME, LIGHT_THEME, THEMES,
    BlueDTTheme, BlueLTTheme, DarkHCTheme, DarkTheme, LightTheme,
    ThemeBase, get_theme, rgb565,
)

SCHEMA_DIR = ROOT / 'docs' / 'design' / 'schemas' / 'material3'
CAPTURED_AT = '2026-12-27T13:11:09.593Z'
EXPECTED_MODES = {
    'light': ('Light', True),
    'dark': ('Dark', False),
    'dark-hc': ('Dark High Contrast', False),
    'blue-lt': ('Blue LT', False),
    'blue-dt': ('Blue DT', False),
}
EXPECTED_ADDONS = {
    'light': '#F5F5F5',
    'dark': '#000000',
    'dark-hc': '#000000',
    'blue-lt': '#F5F5F5',
    'blue-dt': '#000000',
}
EXPECTED_ROLES = (
    'primary', 'surface-tint', 'on-primary', 'primary-container',
    'on-primary-container', 'secondary', 'on-secondary',
    'secondary-container', 'on-secondary-container', 'tertiary',
    'on-tertiary', 'tertiary-container', 'on-tertiary-container',
    'error', 'on-error', 'error-container', 'on-error-container',
    'background', 'on-background', 'surface', 'on-surface',
    'surface-variant', 'on-surface-variant', 'outline', 'outline-variant',
    'shadow', 'scrim', 'inverse-surface', 'inverse-on-surface',
    'inverse-primary', 'primary-fixed', 'on-primary-fixed',
    'primary-fixed-dim', 'on-primary-fixed-variant', 'secondary-fixed',
    'on-secondary-fixed', 'secondary-fixed-dim',
    'on-secondary-fixed-variant', 'tertiary-fixed', 'on-tertiary-fixed',
    'tertiary-fixed-dim', 'on-tertiary-fixed-variant', 'surface-dim',
    'surface-bright', 'surface-container-lowest', 'surface-container-low',
    'surface-container', 'surface-container-high', 'surface-container-highest',
)
EXPECTED_COLOR_SHA256 = {
    'light': '3b5364cd6b56f22d5bfdd896edfa98b588f78f2a4d6aea07be4f6406a5120754',
    'dark': '8deca5ee117a5b4d835ea131388545f36da90840ce3c445bb753440013701e4c',
    'dark-hc': '57960a62e8e4e26aea73a97b1597a63fd7b074f2e6ad79cf24317aeb4dd6e00c',
    'blue-lt': '5f305b48062e89bb6543b49e09d58f130c7338559828154c0552473d79015375',
    'blue-dt': '55a85cb9d0d9dcfcdebc83720072dfecfb559e0e0a445e2129fdbd4ae25697db',
}
EXPECTED_ANCHORS = {
    'light': {
        'primary': '#6750A4', 'background': '#FEF7FF',
        'surface-container-highest': '#E6E0E9', 'on-primary': '#FFFFFF',
    },
    'dark': {
        'primary': '#D0BCFF', 'background': '#141218',
        'on-primary': '#381E72', 'on-surface': '#E6E0E9',
    },
    'dark-hc': {
        'primary': '#FFF9FF', 'on-primary': '#000000',
        'primary-container': '#D3C1FF', 'background': '#141218',
        'on-background': '#E6E0E9', 'on-surface': '#FFFFFF',
        'outline': '#CEC8D4', 'outline-variant': '#CEC8D4',
        'surface-container-highest': '#36343A',
    },
    'blue-lt': {
        'primary': '#485E92', 'background': '#FDF7FF',
        'surface': '#FAF8FF', 'on-surface': '#1A1B21',
        'secondary': '#585F72', 'primary-container': '#ADC3FE',
        'on-primary-container': '#324574',
    },
    'blue-dt': {
        'primary': '#B0C6FF', 'background': '#141218',
        'surface': '#121318', 'on-surface': '#E2E2E9',
        'secondary': '#C0C6DC',
    },
}
HEX_COLOR = re.compile(r'#[0-9A-F]{6}')
ROLE_KEY = re.compile(r'[a-z][a-z0-9]*(?:-[a-z0-9]+)*')


class Material3SchemaTests(unittest.TestCase):
    def load(self, name):
        path = SCHEMA_DIR / (name + '.json')
        return json.loads(path.read_text(encoding='utf-8'))

    def test_archive_contains_only_the_five_requested_schemes(self):
        self.assertEqual(
            {path.name for path in SCHEMA_DIR.glob('*.json')},
            {name + '.json' for name in EXPECTED_MODES},
        )

    def test_each_snapshot_has_the_complete_opaque_scheme_and_provenance(self):
        for name, (mode, is_default) in EXPECTED_MODES.items():
            with self.subTest(theme=name):
                doc = self.load(name)
                self.assertEqual(set(doc), {
                    'schemaVersion', 'theme', 'source', 'colors', 'add-ons',
                })
                self.assertEqual(doc['schemaVersion'], 1)
                self.assertEqual(doc['theme'], name)
                self.assertEqual(doc['source'], {
                    'file': 'Material 3 Design Kit (Community)',
                    'collection': 'M3', 'mode': mode,
                    'defaultMode': is_default, 'capturedAt': CAPTURED_AT,
                })
                colors = doc['colors']
                self.assertEqual(list(colors), list(EXPECTED_ROLES))
                self.assertEqual(len(colors), 49)
                for role, value in colors.items():
                    self.assertRegex(role, ROLE_KEY)
                    self.assertNotIn('opacity', role)
                    self.assertIsInstance(value, str)
                    self.assertTrue(HEX_COLOR.fullmatch(value),
                                    '%s:%s=%r' % (name, role, value))
                self.assertEqual(doc['add-ons'], {
                    'section-background': EXPECTED_ADDONS[name],
                })

    def test_snapshot_values_match_the_captured_figma_data(self):
        for name, doc in ((name, self.load(name)) for name in EXPECTED_MODES):
            with self.subTest(theme=name):
                colors = doc['colors']
                for role, value in EXPECTED_ANCHORS[name].items():
                    self.assertEqual(colors[role], value, role)
                canonical = json.dumps(colors, sort_keys=True, separators=(',', ':'),
                                       ensure_ascii=True).encode('ascii')
                self.assertEqual(hashlib.sha256(canonical).hexdigest(),
                                 EXPECTED_COLOR_SHA256[name])

    def test_builtin_runtime_themes_cover_all_five_requested_schemes(self):
        self.assertEqual(set(THEMES), set(EXPECTED_MODES))
        self.assertIs(get_theme(), LIGHT_THEME)
        for name, cls, theme_obj, scheme in (
            ('light', LightTheme, LIGHT_THEME, LIGHT_SCHEME),
            ('dark', DarkTheme, DARK_THEME, DARK_SCHEME),
            ('dark-hc', DarkHCTheme, DARK_HC_THEME, DARK_HC_SCHEME),
            ('blue-lt', BlueLTTheme, BLUE_LT_THEME, BLUE_LT_SCHEME),
            ('blue-dt', BlueDTTheme, BLUE_DT_THEME, BLUE_DT_SCHEME),
        ):
            with self.subTest(theme=name):
                self.assertIs(THEMES[name], theme_obj)
                self.assertIs(get_theme(name), theme_obj)
                self.assertIsInstance(theme_obj, cls)
                self.assertIsInstance(theme_obj, ThemeBase)
                self.assertEqual(theme_obj.name, name)
                self.assertIs(cls.DEFAULT_SCHEME, scheme)
                self.assertEqual(len(scheme), 49)

    def test_each_runtime_theme_contains_its_complete_archived_schema(self):
        for name, cls, theme_obj, scheme in (
            ('light', LightTheme, LIGHT_THEME, LIGHT_SCHEME),
            ('dark', DarkTheme, DARK_THEME, DARK_SCHEME),
            ('dark-hc', DarkHCTheme, DARK_HC_THEME, DARK_HC_SCHEME),
            ('blue-lt', BlueLTTheme, BLUE_LT_THEME, BLUE_LT_SCHEME),
            ('blue-dt', BlueDTTheme, BLUE_DT_THEME, BLUE_DT_SCHEME),
        ):
            doc = self.load(name)
            colors = doc['colors']
            with self.subTest(theme=name):
                self.assertEqual(list(scheme), list(EXPECTED_ROLES))
                self.assertEqual(theme_obj.scheme, colors)
                self.assertEqual(theme_obj.ADD_ONS, doc['add-ons'])
                self.assertEqual(cls.ADD_ONS, doc['add-ons'])
                self.assertEqual(cls.SCHEMA_VERSION, doc['schemaVersion'])
                self.assertEqual(cls.FIGMA_FILE, doc['source']['file'])
                self.assertEqual(cls.FIGMA_COLLECTION, doc['source']['collection'])
                self.assertEqual(cls.FIGMA_MODE, doc['source']['mode'])
                self.assertEqual(cls.IS_DEFAULT_MODE, doc['source']['defaultMode'])
                self.assertEqual(cls.CAPTURED_AT, doc['source']['capturedAt'])
                self.assertEqual(set(theme_obj._rgb), set(colors))
                self.assertEqual(set(theme_obj._rgb565), set(colors))
                for role, hex_color in colors.items():
                    rgb = tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
                    self.assertEqual(theme_obj.rgb(role), rgb, name + ':' + role)
                    self.assertEqual(theme_obj.color(role), rgb565(*rgb), name + ':' + role)


if __name__ == '__main__':
    unittest.main()
