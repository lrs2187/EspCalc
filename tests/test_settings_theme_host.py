#!/usr/bin/env python3
"""Host tests for the settings page, theme chooser and runtime theme switching."""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(HERE))

import native_host  # noqa: E402
from app import EspCalcApp  # noqa: E402
from firefly import KeyKind, themes  # noqa: E402
from firefly.core import FocusManager, KeyEvent, RGB565Surface  # noqa: E402
from firefly.controls import ContentView, FocusWrapper, NavigationView  # noqa: E402
from firefly.native import NativeRenderer  # noqa: E402
from firefly.rendering import RetainedHost  # noqa: E402
from settings import (DEFAULT_SETTINGS, MENU_FIELD_KEY, THEME_DEFAULT,
                      THEME_KEY, THEME_LABELS, THEME_ORDER, SettingsStore,
                      apply_saved_theme, normalize_theme, read_theme_name)
from startup import DeviceShell  # noqa: E402
from views.home import build_home  # noqa: E402
from views.settings_views.about import AboutView  # noqa: E402
from views.settings_views.home import SettingsHomeView  # noqa: E402
from views.settings_views.theme import ThemeView  # noqa: E402
from views.splash import build_splash  # noqa: E402
from versions import UI_VERSION, read_versions  # noqa: E402


_BACKEND = None


def retained_full_frame(root, width=320, height=240):
    """Render an independent, freshly built retained page with the real engine."""
    global _BACKEND
    if _BACKEND is None:
        _BACKEND = native_host.HostNativeModule()
    try:
        root.measure(width, height)
        root.arrange(0, 0, width, height)
        surface = RGB565Surface(width, height)
        NativeRenderer(_BACKEND).render(root, surface)
        return bytes(surface.pixels)
    finally:
        root.dispose()


def reference_home_frame(focused=0):
    root = build_home('19:42', colon_visible=True)
    for index, button in enumerate(root.buttons):
        button.state.set('focused' if index == focused else 'rest')
    return retained_full_frame(root)


def reference_settings_frame(focused=True):
    root = SettingsHomeView(parent_page_name='主页', time_text='19:42')
    root.theme_button.state.set('focused' if focused else 'rest')
    return retained_full_frame(root)


def reference_theme_frame(focused=0):
    root = ThemeView(parent_page_name='设置', time_text='19:42')
    root.buttons[focused].state.set('focused')
    return retained_full_frame(root)


def reference_settings_about_frame():
    root = SettingsHomeView(parent_page_name='主页', time_text='19:42')
    root.about_button.state.set('focused')
    return retained_full_frame(root)


def reference_about_frame():
    root = AboutView(parent_page_name='设置', time_text='19:42')
    return retained_full_frame(root)


class RecordingDisplay:
    def __init__(self):
        self.calls = []

    def show(self, surface):
        self.calls.append(('show', 0, 0, surface.width, surface.height, bytes(surface.pixels)))

    def show_region(self, surface, x, y):
        self.calls.append(('region', x, y, surface.width, surface.height, bytes(surface.pixels)))


class ScriptedKeyboard:
    def __init__(self):
        self.polls = []
        self.times = []
        self.closed = 0

    def poll(self, now_ms=None):
        self.times.append(now_ms)
        return self.polls.pop(0) if self.polls else []

    def close(self):
        self.closed += 1


class FakeTimeline:
    def __init__(self, start=100):
        self.now = start
        self.sleeps = []

    def __call__(self):
        return self.now

    def sleep(self, ms):
        self.sleeps.append(ms)
        self.now += ms


class ThemeSelectionTests(unittest.TestCase):
    def setUp(self):
        self.previous = themes.set_theme('light')
        self.addCleanup(themes.set_theme, self.previous)

    def test_normalize_and_read_theme_helpers(self):
        self.assertEqual(THEME_DEFAULT, 'light')
        self.assertEqual(THEME_ORDER, ('light', 'dark', 'dark-hc', 'blue-lt', 'blue-dt'))
        self.assertEqual(THEME_LABELS, {
            'light': 'Light', 'dark': 'Dark', 'dark-hc': 'Dark High Contrast',
            'blue-lt': 'Blue LT', 'blue-dt': 'Blue DT'})
        for name in THEME_ORDER:
            self.assertEqual(normalize_theme(name), name)
        for bad in (None, '', 'neon', 'Light', 1, True, [], {}):
            self.assertEqual(normalize_theme(bad), 'light')
        self.assertEqual(read_theme_name(None), 'light')

        class Broken:
            def load(self):
                raise OSError('unreadable')

        class NotDict:
            def load(self):
                return []

        self.assertEqual(read_theme_name(Broken()), 'light')
        self.assertEqual(read_theme_name(NotDict()), 'light')
        self.assertEqual(DEFAULT_SETTINGS, {MENU_FIELD_KEY: 'Text'})

    def test_apply_saved_theme_uses_valid_value_and_falls_back_on_invalid(self):
        class Store:
            def __init__(self, data):
                self.data = data

            def load(self):
                return dict(self.data)

        self.assertEqual(apply_saved_theme(Store({'theme': 'blue-lt'})), 'blue-lt')
        self.assertEqual(themes.get_theme().name, 'blue-lt')
        self.assertEqual(apply_saved_theme(Store({'theme': 'neon'})), 'light')
        self.assertEqual(themes.get_theme().name, 'light')
        themes.set_theme('dark')
        self.assertEqual(apply_saved_theme(Store({})), 'light')
        self.assertEqual(themes.get_theme().name, 'light')
        self.assertEqual(apply_saved_theme(None), 'light')

    def test_settings_view_structure_matches_figma(self):
        view = SettingsHomeView(time_text='19:42')
        self.addCleanup(view.dispose)
        self.assertEqual(view.title, '设置')
        self.assertEqual(view.status.page_name, '设置')
        self.assertTrue(view.status.show_back)
        self.assertEqual(view.status.parent_page_name, '主页')
        button = view.theme_button
        self.assertEqual(button.label.value, '主题')
        self.assertEqual(button.style, 'default')
        self.assertEqual(button.icon, 'both_label')
        self.assertEqual(button.glyph, 'theme')
        self.assertEqual(button.trailing_label.value, 'Light')
        self.assertEqual(button.trailing_glyph, 'arrow_right')
        self.assertEqual(button.state.value, 'rest')
        view.measure(320, 240)
        view.arrange(0, 0, 320, 240)
        self.assertEqual(tuple(view.bounds), (0, 0, 320, 240))
        self.assertEqual(tuple(view.status.bounds), (0, 0, 320, 24))
        self.assertEqual(tuple(button.bounds), (8, 32, 304, 28))
        backlight = view.backlight_button
        self.assertEqual(backlight.label.value, '背光')
        self.assertEqual(backlight.style, 'default')
        self.assertEqual(backlight.icon, 'both_label')
        self.assertEqual(backlight.glyph, 'backlight')
        self.assertEqual(backlight.trailing_label.value, '16')
        self.assertEqual(backlight.trailing_glyph, 'arrow_right')
        self.assertEqual(backlight.state.value, 'rest')
        self.assertEqual(tuple(backlight.bounds), (8, 68, 304, 28))
        separator = view.separator
        self.assertEqual(tuple(separator.bounds), (8, 104, 304, 1))
        self.assertEqual(separator.background.value, themes.color('outline'))
        about = view.about_button
        self.assertEqual(about.label.value, '关于')
        self.assertEqual(about.style, 'default')
        self.assertEqual(about.icon, 'both_label')
        self.assertEqual(about.glyph, 'info')
        self.assertEqual(about.trailing_label.value, '0.4.0')
        self.assertEqual(about.trailing_glyph, 'arrow_right')
        self.assertEqual(about.state.value, 'rest')
        self.assertEqual(tuple(about.bounds), (8, 112, 304, 28))

    def test_theme_view_structure_matches_figma(self):
        view = ThemeView(time_text='19:42')
        self.addCleanup(view.dispose)
        self.assertEqual(view.title, '主题')
        self.assertEqual(view.status.page_name, '主题')
        self.assertTrue(view.status.show_back)
        self.assertEqual(view.status.parent_page_name, '设置')
        self.assertEqual(view.selected_theme, 'light')
        self.assertEqual(view.note.text.value,
                         '由于屏幕色准原因，不保证显示理想')
        self.assertEqual(view.note.font, 'regular14')
        self.assertEqual([b.label.value for b in view.buttons],
                         ['Light', 'Dark', 'Dark High Contrast', 'Blue LT', 'Blue DT'])
        self.assertEqual([b.style for b in view.buttons],
                         ['primary', 'default', 'default', 'default', 'default'])
        self.assertTrue(all(b.icon == 'none' for b in view.buttons))
        self.assertIs(view.selected_button, view.buttons[0])
        view.measure(320, 240)
        view.arrange(0, 0, 320, 240)
        self.assertEqual(tuple(view.note.bounds), (8, 32, 304, 20))
        self.assertEqual([tuple(b.bounds) for b in view.buttons],
                         [(8, 60, 304, 28), (8, 96, 304, 28),
                          (8, 132, 304, 28), (8, 168, 304, 28),
                          (8, 204, 304, 28)])

    def test_theme_view_switches_all_themes_and_rejects_unknown_names(self):
        view = ThemeView(time_text='19:42')
        self.addCleanup(view.dispose)
        for index, name in enumerate(THEME_ORDER):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(view.select_theme(name))
            self.assertEqual(themes.get_theme().name, name)
            self.assertEqual(view.selected_theme, name)
            self.assertIs(view.selected_button, view.buttons[index])
            self.assertEqual([b.style for b in view.buttons],
                             ['primary' if i == index else 'default'
                              for i in range(len(THEME_ORDER))])
            self.assertIsNone(view.save_result)
        before = themes.get_theme()
        with self.assertRaises(ValueError):
            view.select_theme('neon')
        self.assertIs(themes.get_theme(), before)
        with self.assertRaises(TypeError):
            ThemeView(settings=object())
        with self.assertRaises(TypeError):
            SettingsHomeView(settings=object())
        view.dispose()
        self.assertFalse(view.select_theme('dark'))

    def test_primary_marks_configured_theme_ok_saves_and_closes_back_cancels(self):
        class Store:
            def __init__(self, data):
                self.data = dict(data)
                self.saved = []

            def load(self):
                return dict(self.data)

            def save(self, data):
                self.saved.append(dict(data))
                self.data = dict(data)
                return 'flash', None

        store = Store({'theme': 'blue-lt', 'other': 7})
        manager = FocusManager()
        wrapper = FocusWrapper(manager)
        navigation = NavigationView(manager)
        wrapper.add(navigation)
        self.addCleanup(wrapper.dispose)
        base = ContentView('主页')
        navigation.push(base)
        view = ThemeView(time_text='19:42', settings=store)
        navigation.push(view, initial_focus=view.selected_button)
        # The primary row marks the stored configuration (blue-lt), not the
        # active theme, and opening the page alone does not apply it.
        self.assertEqual(themes.get_theme().name, 'light')
        self.assertEqual(view.selected_theme, 'blue-lt')
        self.assertIs(manager.focused, view.buttons[3])
        self.assertEqual([b.style for b in view.buttons],
                         ['default', 'default', 'default', 'primary', 'default'])
        # Moving focus only moves the ring; primary stays on the configuration.
        self.assertTrue(manager.handle_key(KeyEvent(KeyKind.DOWN), 10))
        self.assertIs(manager.focused, view.buttons[4])
        self.assertEqual([b.style for b in view.buttons],
                         ['default', 'default', 'default', 'primary', 'default'])
        # BACK closes without applying, saving or changing the configuration.
        self.assertTrue(manager.handle_key(KeyEvent(KeyKind.BACK), 11))
        self.assertIs(navigation.current, base)
        self.assertTrue(view._disposed)
        self.assertEqual(themes.get_theme().name, 'light')
        self.assertEqual(store.saved, [])
        self.assertEqual(store.data, {'theme': 'blue-lt', 'other': 7})

        # Confirming the configured row applies + saves + closes.
        view = ThemeView(time_text='19:42', settings=store)
        navigation.push(view, initial_focus=view.selected_button)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(manager.handle_key(KeyEvent(KeyKind.OK), 12))
        self.assertIs(navigation.current, base)
        self.assertTrue(view._disposed)
        self.assertEqual(themes.get_theme().name, 'blue-lt')
        self.assertEqual(view.selected_theme, 'blue-lt')
        self.assertEqual(view.save_result, ('flash', None))
        self.assertEqual(store.saved,
                         [{'theme': 'blue-lt', 'other': 7}])

        # Confirming any focused row saves that row and closes; primary only
        # moves once it becomes the configured theme.
        view = ThemeView(time_text='19:42', settings=store)
        navigation.push(view, initial_focus=view.selected_button)
        manager.handle_key(KeyEvent(KeyKind.DOWN), 13)
        self.assertIs(manager.focused, view.buttons[4])
        self.assertEqual([b.style for b in view.buttons],
                         ['default', 'default', 'default', 'primary', 'default'])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(manager.handle_key(KeyEvent(KeyKind.OK), 14))
        self.assertIs(navigation.current, base)
        self.assertEqual(themes.get_theme().name, 'blue-dt')
        self.assertEqual(store.saved[-1],
                         {'theme': 'blue-dt', 'other': 7})

    def test_settings_label_follows_external_theme_changes(self):
        view = SettingsHomeView(time_text='19:42')
        self.addCleanup(view.dispose)
        for name, label in (('dark', 'Dark'), ('dark-hc', 'Dark High Contrast'),
                            ('blue-lt', 'Blue LT'), ('blue-dt', 'Blue DT'),
                            ('light', 'Light')):
            themes.set_theme(name)
            self.assertEqual(view.theme_button.trailing_label.value, label)
        self.assertEqual(SettingsHomeView().theme_button.trailing_label.value, 'Light')

    def test_mounted_settings_page_repaints_full_frame_on_theme_switch(self):
        view = SettingsHomeView(time_text='19:42')
        display = RecordingDisplay()
        host = RetainedHost(view, NativeRenderer(native_host.HostNativeModule()), display)
        self.addCleanup(host.dispose)
        host.flush(0)
        light_frame = reference_settings_frame(focused=False)
        self.assertEqual(display.calls[-1][0], 'show')
        self.assertEqual(display.calls[-1][5], light_frame)
        self.assertEqual(view.background.value, themes.color('background'))
        self.assertEqual(view.status.background.value, themes.color('surface-variant'))

        themes.set_theme('dark')
        self.assertEqual(view.background.value, themes.color('background'))
        self.assertEqual(view.status.background.value, themes.color('surface-variant'))
        self.assertEqual(view.theme_button.trailing_label.value, 'Dark')
        host.flush(1)
        dark_frame = reference_settings_frame(focused=False)
        self.assertNotEqual(dark_frame, light_frame)
        self.assertEqual(display.calls[-1][0], 'show')
        self.assertEqual(display.calls[-1][5], dark_frame)
        self.assertEqual(host.last_present_reason, 'full')
        self.assertEqual(host.render_count, 2)

        themes.set_theme('light')
        host.flush(2)
        self.assertEqual(display.calls[-1][5], light_frame)
        self.assertEqual(host.render_count, 3)


class AboutPageTests(unittest.TestCase):
    def setUp(self):
        self.previous = themes.set_theme('light')
        self.addCleanup(themes.set_theme, self.previous)

    def test_about_view_structure_matches_figma(self):
        versions = {
            'ui': '0.4.0', 'firmware': 'fw-test',
            'micropython': 'mp-test', 'firefly': 'fl-test',
        }
        view = AboutView(time_text='19:42', versions=versions)
        self.addCleanup(view.dispose)
        self.assertEqual(view.title, '关于')
        self.assertEqual(view.status.page_name, '关于')
        self.assertTrue(view.status.show_back)
        self.assertEqual(view.status.parent_page_name, '设置')
        title = view.title_block
        self.assertEqual(title.text.value, 'ESP32-S3 Calc')
        self.assertEqual(title.font, 'regular20')
        self.assertEqual(title.align, 'center')
        self.assertEqual(title.color.value, themes.color('on-background'))
        self.assertEqual(view.version_lines, (
            'UI 版本：0.4.0', 'MicroPython 版本：mp-test',
            'Firefly 前端版本：fl-test', 'Firefly 固件版本：fw-test'))
        self.assertTrue(all(block.font == 'regular16' for block in view.version_blocks))
        self.assertTrue(all(block.color.value == themes.color('on-background')
                            for block in view.version_blocks))
        self.assertEqual(view.separator.background.value, themes.color('outline'))
        self.assertEqual([line.text.value for line in view.license_lines], [
            'Copyright © 2026-2027 lrsgzs',
            'Licensed under MIT License'])
        self.assertTrue(all(line.font == 'regular16' for line in view.license_lines))
        self.assertTrue(all(line.color.value == themes.color('on-background')
                            for line in view.license_lines))
        view.measure(320, 240)
        view.arrange(0, 0, 320, 240)
        self.assertEqual(tuple(view.status.bounds), (0, 0, 320, 24))
        self.assertEqual(tuple(title.bounds), (8, 32, 304, 29))
        self.assertEqual([tuple(block.bounds) for block in view.version_blocks],
                         [(8, 69, 304, 23), (8, 100, 304, 23),
                          (8, 131, 304, 23), (8, 162, 304, 23)])
        self.assertEqual(tuple(view.separator.bounds), (8, 193, 304, 1))
        self.assertEqual([tuple(line.bounds) for line in view.license_lines],
                         [(8, 201, 304, 23), (8, 232, 304, 23)])
        self.assertEqual(AboutView.__module__, 'views.settings_views.about')
        self.assertEqual(ThemeView.__module__, 'views.settings_views.theme')
        with self.assertRaises(TypeError):
            AboutView(versions=['bad'])

    def test_versions_and_settings_row_use_ui_version(self):
        self.assertEqual(UI_VERSION, '0.4.0')
        self.assertEqual(read_versions(), {
            'ui': '0.4.0', 'firmware': '0.4.0',
            'micropython': '0.4.0', 'firefly': '0.4.0'})
        view = SettingsHomeView(time_text='19:42')
        self.addCleanup(view.dispose)
        self.assertEqual(view.about_button.trailing_label.value, UI_VERSION)

    def test_about_page_follows_active_theme_and_repaints(self):
        view = AboutView(time_text='19:42')
        display = RecordingDisplay()
        host = RetainedHost(view, NativeRenderer(native_host.HostNativeModule()), display)
        self.addCleanup(host.dispose)
        host.flush(0)
        light_frame = reference_about_frame()
        self.assertEqual(display.calls[-1][0], 'show')
        self.assertEqual(display.calls[-1][5], light_frame)
        self.assertEqual(view.title_block.color.value, themes.color('on-background'))
        self.assertEqual(view.separator.background.value, themes.color('outline'))
        themes.set_theme('dark')
        self.assertEqual(view.background.value, themes.color('background'))
        self.assertEqual(view.title_block.color.value, themes.color('on-background'))
        self.assertEqual(view.separator.background.value, themes.color('outline'))
        host.flush(1)
        dark_frame = reference_about_frame()
        self.assertNotEqual(dark_frame, light_frame)
        self.assertEqual(display.calls[-1][5], dark_frame)
        self.assertEqual(host.last_present_reason, 'full')
        self.assertEqual(host.render_count, 2)
        themes.set_theme('light')
        host.flush(2)
        self.assertEqual(display.calls[-1][5], light_frame)
        self.assertEqual(host.render_count, 3)


class TempSettingsMixin:
    def make_root(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root_dir = Path(holder.name)
        self.sd = self.root_dir / 'sd' / 'settings.json'
        self.flash = self.root_dir / 'flash' / 'settings.json'
        self.sd.parent.mkdir()
        self.flash.parent.mkdir()

    def make_store(self, sd=None, flash=None):
        return SettingsStore(
            sd_path=str(self.sd if sd is None else sd),
            flash_path=str(self.flash if flash is None else flash))


class ThemePersistenceTests(TempSettingsMixin, unittest.TestCase):
    def setUp(self):
        self.previous = themes.set_theme('light')
        self.addCleanup(themes.set_theme, self.previous)
        self.make_root()

    def test_selecting_theme_saves_to_flash_and_preserves_other_keys(self):
        missing = self.sd.parent / 'absent' / 'settings.json'
        self.flash.write_text(json.dumps({'version': 1, 'data': {
            'other': 42, MENU_FIELD_KEY: 'before'}}))
        store = self.make_store(sd=missing)
        view = ThemeView(time_text='19:42', settings=store)
        self.addCleanup(view.dispose)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertTrue(view.select_theme('dark'))
        self.assertEqual(view.save_result, ('flash', None))
        self.assertIn('SETTINGS_SAVED source=flash key=theme', output.getvalue())
        self.assertEqual(json.loads(self.flash.read_text()),
                         {'version': 1, 'data': {
                             'other': 42, MENU_FIELD_KEY: 'before',
                             THEME_KEY: 'dark'}})
        self.assertFalse(missing.parent.exists())
        # A fresh store reloads the choice and the startup helper applies it.
        self.assertEqual(apply_saved_theme(self.make_store(sd=missing)), 'dark')
        self.assertEqual(themes.get_theme().name, 'dark')
        reopened = ThemeView(time_text='19:42', settings=store)
        self.addCleanup(reopened.dispose)
        self.assertEqual(reopened.selected_theme, 'dark')
        self.assertEqual(reopened.selected_button.label.value, 'Dark')
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(reopened.select_theme('blue-dt'))
        self.assertEqual(json.loads(self.flash.read_text())['data'], {
            'other': 42, MENU_FIELD_KEY: 'before', THEME_KEY: 'blue-dt'})
        self.assertEqual(reopened.save_result, ('flash', None))

    def test_save_failure_is_reported_and_theme_still_applies(self):
        class Failing:
            def load(self):
                return {'other': 1}

            def save(self, data):
                return None, 'sd boom; flash boom'

        view = ThemeView(time_text='19:42', settings=Failing())
        self.addCleanup(view.dispose)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertTrue(view.select_theme('blue-lt'))
        self.assertEqual(themes.get_theme().name, 'blue-lt')
        self.assertEqual(view.save_result, (None, 'sd boom; flash boom'))
        self.assertIn('SETTINGS_SAVE_FAILED key=theme', output.getvalue())
        self.assertIn('sd boom; flash boom', output.getvalue())

    def test_double_save_rewrites_theme_atomically_and_keeps_menu_value(self):
        store = self.make_store()
        view = ThemeView(time_text='19:42', settings=store)
        self.addCleanup(view.dispose)
        with contextlib.redirect_stdout(io.StringIO()):
            view.select_theme('dark')
            view.select_theme('light')
        self.assertEqual(json.loads(self.sd.read_text()),
                         {'version': 1, 'data': {MENU_FIELD_KEY: 'Text',
                                                  THEME_KEY: 'light'}})
        self.assertEqual(sorted(p.name for p in self.sd.parent.iterdir()),
                         ['settings.json'])
        self.assertFalse(self.flash.exists())


class AppThemeFlowTests(TempSettingsMixin, unittest.TestCase):
    def setUp(self):
        self.previous = themes.set_theme('light')
        self.addCleanup(themes.set_theme, self.previous)
        self.make_root()
        self.backend = native_host.HostNativeModule()
        self.keyboard = ScriptedKeyboard()
        self.display = RecordingDisplay()
        self.app = None

    def tearDown(self):
        if self.app is not None:
            self.app.dispose()
            self.app.stop()
            self.app = None

    def make(self, settings=None):
        self.app = EspCalcApp(
            self.keyboard, self.display, renderer=NativeRenderer(self.backend),
            clock=lambda: 0, time_text='19:42', colon_visible=True,
            settings=settings)
        self.app.start()
        return self.app

    def press(self, key, now):
        self.keyboard.polls.append([KeyEvent(key)])
        return self.app.pump(now)

    def frame(self):
        return bytes(self.app.ui_host.surface.pixels)

    def test_settings_navigation_theme_switch_back_and_persistence(self):
        store = self.make_store()
        app = self.make(settings=store)
        app.pump(1000)
        for now, key in ((1001, KeyKind.DOWN), (1002, KeyKind.DOWN),
                         (1003, KeyKind.DOWN)):
            self.press(key, now)
        self.assertIs(app.focus_manager.focused, app.home.buttons[3])
        self.press(KeyKind.OK, 1004)
        self.assertEqual(app.last_action, ('settings', 1004))
        settings_view = app.navigation.current
        self.assertIsInstance(settings_view, SettingsHomeView)
        self.assertEqual(app.navigation.depth, 2)
        self.assertEqual(settings_view.title, '设置')
        self.assertEqual(settings_view.status.parent_page_name, '主页')
        self.assertIs(app.focus_manager.focused, settings_view.theme_button)
        self.assertEqual(settings_view.theme_button.state.value, 'focused')
        self.assertEqual(self.display.calls[-1][0], 'show')
        self.assertEqual(self.display.calls[-1][5],
                         reference_settings_frame())

        self.press(KeyKind.OK, 1005)
        theme_view = app.navigation.current
        self.assertIsInstance(theme_view, ThemeView)
        self.assertEqual(app.navigation.depth, 3)
        self.assertEqual(theme_view.status.parent_page_name, '设置')
        self.assertIs(app.focus_manager.focused, theme_view.buttons[0])
        self.assertEqual(self.display.calls[-1][5], reference_theme_frame(0))

        # Moving focus only moves the ring; the primary row still shows the
        # configured theme and nothing is applied or saved yet.
        self.press(KeyKind.DOWN, 1006)
        self.assertIs(app.focus_manager.focused, theme_view.buttons[1])
        self.assertEqual(theme_view.selected_theme, 'light')
        self.assertEqual([b.style for b in theme_view.buttons],
                         ['primary', 'default', 'default', 'default', 'default'])
        self.assertEqual(themes.get_theme().name, 'light')

        # BACK closes the chooser without saving or applying the focused row.
        self.press(KeyKind.BACK, 1007)
        self.assertIs(app.navigation.current, settings_view)
        self.assertEqual(app.navigation.depth, 2)
        self.assertIs(app.focus_manager.focused, settings_view.theme_button)
        self.assertTrue(theme_view._disposed)
        self.assertEqual(themes.get_theme().name, 'light')
        self.assertEqual(settings_view.theme_button.trailing_label.value, 'Light')
        self.assertNotIn(THEME_KEY, store.load())
        self.assertEqual(self.display.calls[-1][5], reference_settings_frame())
        self.assertEqual(self.frame(), reference_settings_frame())

        # OK on the focused row applies + saves + closes the chooser.
        self.press(KeyKind.OK, 1008)
        theme_view = app.navigation.current
        self.assertIsInstance(theme_view, ThemeView)
        self.assertIs(app.focus_manager.focused, theme_view.buttons[0])
        self.press(KeyKind.DOWN, 1009)
        self.assertIs(app.focus_manager.focused, theme_view.buttons[1])
        with contextlib.redirect_stdout(io.StringIO()):
            self.press(KeyKind.OK, 1010)
        self.assertIs(app.navigation.current, settings_view)
        self.assertEqual(app.navigation.depth, 2)
        self.assertIs(app.focus_manager.focused, settings_view.theme_button)
        self.assertTrue(theme_view._disposed)
        self.assertEqual(themes.get_theme().name, 'dark')
        self.assertEqual(settings_view.theme_button.trailing_label.value, 'Dark')
        self.assertEqual(json.loads(self.sd.read_text())['data'],
                         {MENU_FIELD_KEY: 'Text', THEME_KEY: 'dark'})
        self.assertEqual(self.display.calls[-1][0], 'show')
        dark_settings_frame = reference_settings_frame()
        self.assertEqual(self.display.calls[-1][5], dark_settings_frame)
        self.assertEqual(self.frame(), dark_settings_frame)
        # Hidden pages still follow the active theme.
        dark_background = themes.color('background')
        self.assertEqual(app.home.background.value, dark_background)
        self.assertEqual(settings_view.background.value, dark_background)
        self.assertEqual(app.home.status.background.value,
                         themes.color('surface-variant'))

        # Reopening marks the saved dark theme as primary and focuses it.
        self.press(KeyKind.OK, 1011)
        theme_view = app.navigation.current
        self.assertIsInstance(theme_view, ThemeView)
        self.assertEqual(app.navigation.depth, 3)
        self.assertEqual(theme_view.selected_theme, 'dark')
        self.assertEqual([b.style for b in theme_view.buttons],
                         ['default', 'primary', 'default', 'default', 'default'])
        self.assertIs(app.focus_manager.focused, theme_view.buttons[1])
        # Focus another row then BACK: still dark and still saved as dark.
        self.press(KeyKind.DOWN, 1012)
        self.assertIs(app.focus_manager.focused, theme_view.buttons[2])
        self.assertEqual([b.style for b in theme_view.buttons],
                         ['default', 'primary', 'default', 'default', 'default'])
        self.press(KeyKind.BACK, 1013)
        self.assertIs(app.navigation.current, settings_view)
        self.assertEqual(app.navigation.depth, 2)
        self.assertEqual(themes.get_theme().name, 'dark')
        self.assertEqual(settings_view.theme_button.trailing_label.value, 'Dark')
        self.assertEqual(json.loads(self.sd.read_text())['data'],
                         {MENU_FIELD_KEY: 'Text', THEME_KEY: 'dark'})

        # Move focus down to the blue-dt row; OK saves that focused row and
        # closes even though it was not primary.
        self.press(KeyKind.OK, 1014)
        theme_view = app.navigation.current
        self.assertIs(app.focus_manager.focused, theme_view.buttons[1])
        self.press(KeyKind.DOWN, 1015)
        self.press(KeyKind.DOWN, 1016)
        self.press(KeyKind.DOWN, 1017)
        self.assertIs(app.focus_manager.focused, theme_view.buttons[4])
        self.assertEqual([b.style for b in theme_view.buttons],
                         ['default', 'primary', 'default', 'default', 'default'])
        with contextlib.redirect_stdout(io.StringIO()):
            self.press(KeyKind.OK, 1018)
        self.assertIs(app.navigation.current, settings_view)
        self.assertEqual(app.navigation.depth, 2)
        self.assertEqual(themes.get_theme().name, 'blue-dt')
        self.assertEqual(settings_view.theme_button.trailing_label.value,
                         'Blue DT')
        self.assertEqual(json.loads(self.sd.read_text())['data'],
                         {MENU_FIELD_KEY: 'Text', THEME_KEY: 'blue-dt'})
        blue_dt_settings_frame = reference_settings_frame()
        self.assertEqual(self.display.calls[-1][5], blue_dt_settings_frame)
        self.assertEqual(self.frame(), blue_dt_settings_frame)

        self.press(KeyKind.BACK, 1019)
        self.assertIs(app.navigation.current, app.home)
        self.assertEqual(app.navigation.depth, 1)
        self.assertIs(app.focus_manager.focused, app.home.buttons[3])
        self.assertEqual(self.display.calls[-1][5], reference_home_frame(3))
        self.assertEqual(self.frame(), reference_home_frame(3))

        # Restart: a new store reads the saved blue-dt theme before building.
        app.dispose()
        app.stop()
        self.app = None
        fresh = self.make(settings=self.make_store())
        self.assertEqual(themes.get_theme().name, 'blue-dt')
        self.assertEqual(fresh.home.background.value, themes.color('background'))
        fresh.pump(2000)
        self.assertEqual(self.display.calls[-1][5], reference_home_frame(0))
        self.assertEqual(self.frame(), reference_home_frame(0))

    def test_settings_about_row_opens_about_and_back_restores_focus(self):
        app = self.make(settings=self.make_store())
        app.pump(1000)
        for now in (1001, 1002, 1003):
            self.press(KeyKind.DOWN, now)
        self.press(KeyKind.OK, 1004)
        settings_view = app.navigation.current
        self.assertIsInstance(settings_view, SettingsHomeView)
        self.assertIs(app.focus_manager.focused, settings_view.theme_button)
        self.press(KeyKind.DOWN, 1005)
        self.assertIs(app.focus_manager.focused, settings_view.backlight_button)
        self.assertEqual(settings_view.backlight_button.state.value, 'focused')
        self.press(KeyKind.DOWN, 1006)
        self.assertIs(app.focus_manager.focused, settings_view.about_button)
        self.assertEqual(settings_view.about_button.state.value, 'focused')
        self.press(KeyKind.OK, 1007)
        about = app.navigation.current
        self.assertIsInstance(about, AboutView)
        self.assertEqual(app.navigation.depth, 3)
        self.assertEqual(about.title, '关于')
        self.assertEqual(about.status.parent_page_name, '设置')
        self.assertEqual(about.version_lines, (
            'UI 版本：0.4.0', 'MicroPython 版本：0.4.0',
            'Firefly 前端版本：0.4.0', 'Firefly 固件版本：0.4.0'))
        self.assertEqual(self.display.calls[-1][0], 'show')
        self.assertEqual(self.display.calls[-1][5], reference_about_frame())
        self.assertEqual(self.frame(), reference_about_frame())
        self.press(KeyKind.BACK, 1008)
        self.assertIs(app.navigation.current, settings_view)
        self.assertEqual(app.navigation.depth, 2)
        self.assertTrue(about._disposed)
        self.assertIs(app.focus_manager.focused, settings_view.about_button)
        self.assertEqual(self.display.calls[-1][5],
                         reference_settings_about_frame())
        self.press(KeyKind.BACK, 1009)
        self.assertIs(app.navigation.current, app.home)
        self.assertEqual(app.navigation.depth, 1)
        self.assertIs(app.focus_manager.focused, app.home.buttons[3])

    def test_settings_dark_high_contrast_select_save_and_restart_restore(self):
        app = self.make(settings=self.make_store())
        app.pump(1000)
        for now in (1001, 1002, 1003):
            self.press(KeyKind.DOWN, now)
        self.press(KeyKind.OK, 1004)
        settings_view = app.navigation.current
        self.assertIsInstance(settings_view, SettingsHomeView)
        self.press(KeyKind.OK, 1005)
        theme_view = app.navigation.current
        self.assertIsInstance(theme_view, ThemeView)
        self.assertEqual([b.label.value for b in theme_view.buttons],
                         ['Light', 'Dark', 'Dark High Contrast',
                          'Blue LT', 'Blue DT'])
        # Dark High Contrast is directly below Dark: two DOWNs from Light.
        self.press(KeyKind.DOWN, 1006)
        self.assertIs(app.focus_manager.focused, theme_view.buttons[1])
        self.press(KeyKind.DOWN, 1007)
        self.assertIs(app.focus_manager.focused, theme_view.buttons[2])
        self.assertEqual(theme_view.buttons[2].label.value,
                         'Dark High Contrast')
        self.assertEqual(theme_view.selected_theme, 'light')
        self.assertEqual(themes.get_theme().name, 'light')
        self.assertEqual(self.frame(), reference_theme_frame(2))
        with contextlib.redirect_stdout(io.StringIO()):
            self.press(KeyKind.OK, 1008)
        self.assertIs(app.navigation.current, settings_view)
        self.assertTrue(theme_view._disposed)
        self.assertEqual(themes.get_theme().name, 'dark-hc')
        self.assertEqual(settings_view.theme_button.trailing_label.value,
                         'Dark High Contrast')
        self.assertEqual(json.loads(self.sd.read_text())['data'],
                         {MENU_FIELD_KEY: 'Text', THEME_KEY: 'dark-hc'})
        dark_hc_settings_frame = reference_settings_frame()
        self.assertEqual(self.display.calls[-1][5], dark_hc_settings_frame)
        self.assertEqual(self.frame(), dark_hc_settings_frame)
        self.assertEqual(app.home.background.value,
                         themes.color('background'))
        # Reopening marks Dark High Contrast as primary and focuses it.
        self.press(KeyKind.OK, 1009)
        theme_view = app.navigation.current
        self.assertIsInstance(theme_view, ThemeView)
        self.assertEqual(theme_view.selected_theme, 'dark-hc')
        self.assertEqual([b.style for b in theme_view.buttons],
                         ['default', 'default', 'primary', 'default', 'default'])
        self.assertIs(app.focus_manager.focused, theme_view.buttons[2])
        self.press(KeyKind.BACK, 1010)
        self.assertIs(app.navigation.current, settings_view)
        self.assertEqual(themes.get_theme().name, 'dark-hc')
        # Restart: a fresh store restores Dark High Contrast before building.
        app.dispose()
        app.stop()
        self.app = None
        fresh = self.make(settings=self.make_store())
        self.assertEqual(themes.get_theme().name, 'dark-hc')
        self.assertEqual(fresh.home.background.value,
                         themes.color('background'))
        fresh.pump(2000)
        self.assertEqual(self.display.calls[-1][5], reference_home_frame(0))
        self.assertEqual(self.frame(), reference_home_frame(0))

class StartupThemeTests(TempSettingsMixin, unittest.TestCase):
    def setUp(self):
        self.previous = themes.set_theme('light')
        self.addCleanup(themes.set_theme, self.previous)
        self.make_root()
        self.backend = native_host.HostNativeModule()
        self.display = RecordingDisplay()
        self.timeline = FakeTimeline()

    def test_show_splash_applies_saved_theme_before_building_splash(self):
        store = self.make_store()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(store.save({MENU_FIELD_KEY: 'Text',
                                         THEME_KEY: 'blue-dt'}), ('sd', None))
        shell = DeviceShell(
            self.display, lambda: ScriptedKeyboard(), None,
            initial_time='19:42', renderer=NativeRenderer(self.backend),
            clock=self.timeline, now_ms=self.timeline,
            sleep_ms=self.timeline.sleep, splash_min_visible_ms=10,
            settings=store)
        self.addCleanup(shell.dispose)
        self.assertEqual(themes.get_theme().name, 'light')
        shell.show_splash()
        self.assertEqual(themes.get_theme().name, 'blue-dt')
        self.assertEqual(len(self.display.calls), 1)
        self.assertEqual(self.display.calls[0][0], 'show')
        self.assertEqual(self.display.calls[0][5], retained_full_frame(build_splash()))


if __name__ == '__main__':
    unittest.main()
