#!/usr/bin/env python3
"""Host tests for backlight levels, PWM driver, page and persistence."""
import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(HERE))

import native_host  # noqa: E402
from app import EspCalcApp  # noqa: E402
from backlight import (BACKLIGHT_DEFAULT, BACKLIGHT_DUTY,  # noqa: E402
                       BACKLIGHT_DUTY_MAX, BACKLIGHT_KEY, BACKLIGHT_LEVELS,
                       BACKLIGHT_MAX, BACKLIGHT_MIN, BACKLIGHT_PWM_HZ,
                       backlight_duty, normalize_backlight_level,
                       read_backlight_level)
from firefly import KeyKind, themes  # noqa: E402
from firefly.controls import ContentView, FocusWrapper, NavigationView  # noqa: E402
from firefly.core import FocusManager, KeyEvent  # noqa: E402
from firefly.core.input import KeyEventKind  # noqa: E402
from firefly.native import NativeRenderer  # noqa: E402
from settings import MENU_FIELD_KEY, THEME_KEY, SettingsStore  # noqa: E402
from startup import DeviceShell  # noqa: E402
from views.settings_views.backlight import (BACKLIGHT_NOTICE,  # noqa: E402
                                             BACKLIGHT_PAGE_NAME,
                                             BACKLIGHT_TITLE,
                                             BacklightView)
from views.settings_views.home import (BACKLIGHT_ROW_LABEL,  # noqa: E402
                                       SettingsHomeView)


@contextlib.contextmanager
def machine_env(use_pwm=True, legacy=False, pwm_fails=False):
    """Replace machine/time only while ST7789 is constructed and driven."""
    machine = types.ModuleType("machine")
    pins = []
    instances = []

    class FakePin:
        OUT = 0
        IN = 1

        def __init__(self, number, mode=None, value=None):
            self.number = number
            self._value = value
            self.writes = []
            pins.append(self)

        def value(self, new_value=None):
            if new_value is not None:
                self.writes.append(new_value)
                self._value = new_value
            return self._value

    class FakeSPI:
        MSB = 1

        def __init__(self, *args, **kwargs):
            pass

        def write(self, data):
            pass

    class FakePWM:
        def __init__(self, pin):
            if pwm_fails:
                raise RuntimeError("pwm unavailable")
            self.pin = pin
            self.freqs = []
            self.duties = []
            instances.append(self)

        def freq(self, hz):
            self.freqs.append(hz)

        def duty_u16(self, duty):
            self.duties.append(duty)

        def duty(self, duty):
            self.duties.append(duty)

    if legacy:
        del FakePWM.duty_u16
    else:
        del FakePWM.duty

    machine.Pin = FakePin
    machine.SPI = FakeSPI
    if use_pwm:
        machine.PWM = FakePWM
    time_mod = types.ModuleType("time")
    time_mod.sleep_ms = lambda ms: None
    saved = {name: sys.modules.get(name)
             for name in ("machine", "time", "core.st7789")}
    sys.modules["machine"] = machine
    sys.modules["time"] = time_mod
    sys.modules.pop("core.st7789", None)
    try:
        from core.st7789 import ST7789
        yield types.SimpleNamespace(ST7789=ST7789, bus=FakeSPI(), pins=pins,
                                    instances=instances)
    finally:
        for name, module in saved.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module


def pin8(pins):
    for pin in pins:
        if pin.number == 8:
            return pin
    raise AssertionError("pin 8 was not created")


class MemorySettings:
    def __init__(self, data=None, source="sd"):
        self.data = dict(data or {})
        self.source = source
        self.saved = []

    def load(self):
        return dict(self.data)

    def save(self, data):
        self.saved.append(dict(data))
        self.data = dict(data)
        return self.source, None


class RecordingDisplay:
    def __init__(self):
        self.calls = []

    def show(self, surface):
        self.calls.append(("show", 0, 0, surface.width, surface.height,
                           bytes(surface.pixels)))

    def show_region(self, surface, x, y):
        self.calls.append(("region", x, y, surface.width, surface.height,
                           bytes(surface.pixels)))


class ScriptedKeyboard:
    def __init__(self):
        self.polls = []

    def poll(self, now_ms=None):
        return self.polls.pop(0) if self.polls else []

    def close(self):
        pass


class BacklightModelTests(unittest.TestCase):
    def test_constants_and_cie_lightness_duty_table(self):
        self.assertEqual(BACKLIGHT_LEVELS, 16)
        self.assertEqual(BACKLIGHT_MIN, 1)
        self.assertEqual(BACKLIGHT_MAX, 16)
        self.assertEqual(BACKLIGHT_DEFAULT, 16)
        self.assertEqual(BACKLIGHT_PWM_HZ, 20000)
        self.assertEqual(BACKLIGHT_DUTY_MAX, 65535)
        self.assertEqual(BACKLIGHT_KEY, "backlight")
        self.assertEqual(len(BACKLIGHT_DUTY), 16)
        self.assertEqual(BACKLIGHT_DUTY[0], 1959)
        self.assertEqual(BACKLIGHT_DUTY[-1], BACKLIGHT_DUTY_MAX)
        self.assertTrue(all(a < b for a, b in zip(
            BACKLIGHT_DUTY, BACKLIGHT_DUTY[1:])))
        expected = []
        for index in range(16):
            lightness = 20 + 80 * index / 15
            luminance = ((lightness + 16) / 116) ** 3
            expected.append(round(65535 * luminance))
        self.assertEqual(list(BACKLIGHT_DUTY), expected)

    def test_normalize_backlight_level(self):
        for level in range(1, 17):
            self.assertEqual(normalize_backlight_level(level), level)
        for bad in (None, "7", "16", 0, -1, 17, 16.0, True, False, [], {}):
            self.assertEqual(normalize_backlight_level(bad), 16)

    def test_read_backlight_level_with_valid_invalid_and_broken_stores(self):
        class Store:
            def __init__(self, data):
                self.data = data

            def load(self):
                return self.data

        class Broken:
            def load(self):
                raise OSError("unreadable")

        class NotDict:
            def load(self):
                return []

        self.assertEqual(read_backlight_level(None), 16)
        self.assertEqual(read_backlight_level(Store({BACKLIGHT_KEY: 9})), 9)
        self.assertEqual(read_backlight_level(Store({})), 16)
        self.assertEqual(read_backlight_level(Broken()), 16)
        self.assertEqual(read_backlight_level(NotDict()), 16)
        for bad in (0, 17, True, False, "8", None, 8.0, []):
            self.assertEqual(
                read_backlight_level(Store({BACKLIGHT_KEY: bad})), 16)
        data = {"backlight": 5, "other": 1}
        store = Store(data)
        self.assertEqual(read_backlight_level(store), 5)
        self.assertEqual(data, {"backlight": 5, "other": 1})

    def test_backlight_duty_maps_levels_booleans_and_invalid_values(self):
        for level in range(1, 17):
            self.assertEqual(backlight_duty(level), BACKLIGHT_DUTY[level - 1])
        self.assertEqual(backlight_duty(True), 65535)
        self.assertEqual(backlight_duty(False), 0)
        self.assertEqual(backlight_duty(0), 0)
        for bad in (17, -1, None, "x", 16.0, [], {}):
            self.assertEqual(backlight_duty(bad), 65535)


class ST7789BacklightTests(unittest.TestCase):
    def test_pwm_initialized_at_20khz_and_lamp_starts_off(self):
        with machine_env() as env:
            panel = env.ST7789(bus=env.bus)
            pwm = env.instances[0]
            self.assertIs(panel._bl_pwm, pwm)
            self.assertEqual(pwm.pin.number, 8)
            self.assertEqual(pwm.freqs, [20000])
            self.assertEqual(pwm.duties, [0])
            self.assertEqual(pin8(env.pins).writes, [])
            self.assertFalse(panel.backlight_on)
            self.assertEqual(panel.backlight_level, 0)

    def test_set_backlight_uses_table_and_tracks_level(self):
        with machine_env() as env:
            panel = env.ST7789(bus=env.bus)
            pwm = env.instances[0]
            for level in (1, 2, 7, 15, 16):
                panel.set_backlight(level)
                self.assertEqual(pwm.duties[-1], BACKLIGHT_DUTY[level - 1])
                self.assertTrue(panel.backlight_on)
                self.assertEqual(panel.backlight_level, level)
            self.assertEqual(pwm.freqs, [20000])
            self.assertEqual(pin8(env.pins).writes, [])

    def test_boolean_zero_and_invalid_inputs(self):
        with machine_env() as env:
            panel = env.ST7789(bus=env.bus)
            pwm = env.instances[0]
            cases = (
                (True, BACKLIGHT_DUTY_MAX, 16, True),
                (False, 0, 0, False),
                (0, 0, 0, False),
                (17, BACKLIGHT_DUTY_MAX, 16, True),
                (None, BACKLIGHT_DUTY_MAX, 16, True),
                ("x", BACKLIGHT_DUTY_MAX, 16, True),
            )
            for value, duty, level, lit in cases:
                panel.set_backlight(value)
                self.assertEqual(pwm.duties[-1], duty)
                self.assertEqual(panel.backlight_level, level)
                self.assertEqual(panel.backlight_on, lit)

    def test_legacy_ten_bit_duty_rounds_and_clamps(self):
        with machine_env(legacy=True) as env:
            panel = env.ST7789(bus=env.bus)
            pwm = env.instances[0]
            self.assertEqual(pwm.duties, [0])
            panel.set_backlight(1)
            self.assertEqual(pwm.duties[-1], (BACKLIGHT_DUTY[0] + 32) >> 6)
            panel.set_backlight(8)
            self.assertEqual(pwm.duties[-1], (BACKLIGHT_DUTY[7] + 32) >> 6)
            panel.set_backlight(16)
            self.assertEqual(pwm.duties[-1], 1023)
            panel.set_backlight(0)
            self.assertEqual(pwm.duties[-1], 0)

    def test_pin_fallback_without_pwm_and_when_pwm_creation_fails(self):
        for kwargs in ({"use_pwm": False}, {"pwm_fails": True}):
            with self.subTest(**kwargs), machine_env(**kwargs) as env:
                panel = env.ST7789(bus=env.bus)
                pin = pin8(env.pins)
                self.assertIsNone(panel._bl_pwm)
                self.assertEqual(env.instances, [])
                self.assertEqual(pin.writes, [0])
                panel.set_backlight(9)
                self.assertEqual(pin.writes[-1], 1)
                self.assertTrue(panel.backlight_on)
                self.assertEqual(panel.backlight_level, 9)
                panel.set_backlight(0)
                self.assertEqual(pin.writes[-1], 0)
                self.assertFalse(panel.backlight_on)
                self.assertEqual(panel.backlight_level, 0)
                panel.set_backlight(True)
                self.assertEqual(pin.writes[-1], 1)
                self.assertTrue(panel.backlight_on)
                self.assertEqual(panel.backlight_level, 16)


class BacklightViewTests(unittest.TestCase):
    def setUp(self):
        self.previous = themes.set_theme("light")
        self.addCleanup(themes.set_theme, self.previous)

    def make_view(self, settings=None, backlight=None, on_change=None):
        view = BacklightView(parent_page_name="设置", time_text="19:42",
                             settings=settings, backlight=backlight,
                             on_change=on_change)
        self.addCleanup(view.dispose)
        return view

    def test_structure_and_bounds_match_figma(self):
        view = self.make_view()
        self.assertEqual(BACKLIGHT_PAGE_NAME, "背光")
        self.assertEqual(view.title, BACKLIGHT_PAGE_NAME)
        self.assertEqual(view.status.page_name, "背光")
        self.assertTrue(view.status.show_back)
        self.assertEqual(view.status.parent_page_name, "设置")
        specs = ((view.title_block, BACKLIGHT_TITLE, "regular16"),
                 (view.level_block, "16", "regular32"),
                 (view.notice_block, BACKLIGHT_NOTICE, "regular14"))
        for block, text, font in specs:
            self.assertEqual(block.text.value, text)
            self.assertEqual(block.font, font)
            self.assertEqual(block.color.value, themes.color("on-background"))
        self.assertEqual(view.level, 16)
        view.measure(320, 240)
        view.arrange(0, 0, 320, 240)
        self.assertEqual(tuple(view.bounds), (0, 0, 320, 240))
        self.assertEqual(tuple(view.status.bounds), (0, 0, 320, 24))
        self.assertEqual(tuple(view.title_block.bounds), (8, 32, 304, 23))
        self.assertEqual(tuple(view.level_block.bounds), (8, 63, 304, 46))
        self.assertEqual(tuple(view.notice_block.bounds), (8, 117, 304, 20))
        themes.set_theme("dark")
        self.assertEqual(view.background.value, themes.color("background"))
        self.assertEqual(view.title_block.color.value,
                         themes.color("on-background"))
        self.assertEqual(view.notice_block.color.value,
                         themes.color("on-background"))

    def test_right_left_apply_save_keep_other_keys_and_notify(self):
        store = MemorySettings({MENU_FIELD_KEY: "Text", THEME_KEY: "dark",
                                "other": 7, BACKLIGHT_KEY: 5})
        calls = []
        changes = []
        view = self.make_view(settings=store, backlight=calls.append,
                              on_change=changes.append)
        self.assertEqual(view.level, 5)
        self.assertEqual(view.level_block.text.value, "5")
        self.assertEqual(calls, [])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertTrue(view.handle_key(KeyEvent(KeyKind.RIGHT), 10))
        self.assertEqual(view.level, 6)
        self.assertEqual(view.level_block.text.value, "6")
        self.assertEqual(calls, [6])
        self.assertEqual(changes, [6])
        self.assertEqual(store.data, {MENU_FIELD_KEY: "Text",
                                      THEME_KEY: "dark", "other": 7,
                                      BACKLIGHT_KEY: 6})
        self.assertEqual(view.save_result, ("sd", None))
        self.assertIn("SETTINGS_SAVED source=sd key=backlight", out.getvalue())
        self.assertFalse(view.handle_key(
            KeyEvent(KeyKind.RIGHT, KeyEventKind.UP), 11))
        for key in (KeyKind.UP, KeyKind.DOWN, KeyKind.OK):
            self.assertFalse(view.handle_key(KeyEvent(key), 12))
        self.assertEqual(view.level, 6)
        self.assertEqual(calls, [6])
        self.assertEqual(changes, [6])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(view.handle_key(KeyEvent(KeyKind.LEFT), 13))
        self.assertEqual(view.level, 5)
        self.assertEqual(view.level_block.text.value, "5")
        self.assertEqual(calls, [6, 5])
        self.assertEqual(changes, [6, 5])
        self.assertEqual(store.data[BACKLIGHT_KEY], 5)

    def test_clamps_at_both_ends_and_consumes_boundary_presses(self):
        store = MemorySettings({BACKLIGHT_KEY: 1})
        calls = []
        changes = []
        view = self.make_view(settings=store, backlight=calls.append,
                              on_change=changes.append)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(view.handle_key(KeyEvent(KeyKind.LEFT), 10))
        self.assertEqual(view.level, 1)
        self.assertEqual(calls, [])
        self.assertEqual(changes, [])
        self.assertEqual(store.saved, [])
        self.assertEqual(store.data, {BACKLIGHT_KEY: 1})
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(view.adjust_level(100))
        self.assertEqual(view.level, 16)
        self.assertEqual(view.level_block.text.value, "16")
        self.assertEqual(calls, [16])
        self.assertEqual(changes, [16])
        self.assertEqual(store.saved, [{BACKLIGHT_KEY: 16}])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(view.handle_key(KeyEvent(KeyKind.RIGHT), 11))
        self.assertEqual(view.level, 16)
        self.assertEqual(calls, [16])
        self.assertEqual(changes, [16])
        self.assertEqual(len(store.saved), 1)

    def test_invalid_saved_level_falls_back_to_full_without_rewriting(self):
        for bad in (0, 17, True, "16", None, []):
            with self.subTest(value=bad):
                store = MemorySettings({BACKLIGHT_KEY: bad, THEME_KEY: "dark"})
                view = self.make_view(settings=store)
                self.assertEqual(view.level, 16)
                self.assertEqual(view.level_block.text.value, "16")
                self.assertEqual(store.saved, [])
                self.assertEqual(store.data[BACKLIGHT_KEY], bad)

    def test_view_without_services_still_adjusts_and_disposed_ignores_keys(self):
        view = self.make_view()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(view.handle_key(KeyEvent(KeyKind.LEFT), 10))
        self.assertEqual(view.level, 15)
        self.assertEqual(view.level_block.text.value, "15")
        self.assertIsNone(view.save_result)
        view.dispose()
        self.assertFalse(view.handle_key(KeyEvent(KeyKind.LEFT), 11))
        self.assertFalse(view.adjust_level(-1))

    def test_broken_load_and_failed_save_do_not_block_ui_or_backlight(self):
        class BrokenLoad(MemorySettings):
            def load(self):
                raise OSError("unreadable")

        store = BrokenLoad()
        calls = []
        view = self.make_view(settings=store, backlight=calls.append)
        self.assertEqual(view.level, 16)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(view.handle_key(KeyEvent(KeyKind.LEFT), 10))
        self.assertEqual(calls, [15])
        self.assertEqual(view.level, 15)
        self.assertEqual(store.saved, [{BACKLIGHT_KEY: 15}])
        self.assertEqual(view.save_result, ("sd", None))

        class FullSettings:
            def __init__(self):
                self.data = {BACKLIGHT_KEY: 4}

            def load(self):
                return dict(self.data)

            def save(self, data):
                self.data = dict(data)
                return None, "no space"

        store = FullSettings()
        calls = []
        view = self.make_view(settings=store, backlight=calls.append)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertTrue(view.handle_key(KeyEvent(KeyKind.LEFT), 11))
        self.assertEqual(view.level, 3)
        self.assertEqual(view.level_block.text.value, "3")
        self.assertEqual(calls, [3])
        self.assertEqual(view.save_result, (None, "no space"))
        self.assertIn("SETTINGS_SAVE_FAILED key=backlight error=no space",
                      out.getvalue())


class BacklightSettingsPageTests(unittest.TestCase):
    def test_row_shows_saved_level_and_opens_backlight_view(self):
        store = MemorySettings({BACKLIGHT_KEY: 9, MENU_FIELD_KEY: "Text"})
        calls = []
        view = SettingsHomeView(time_text="19:42", settings=store,
                                backlight=calls.append)
        self.addCleanup(view.dispose)
        self.assertEqual(BACKLIGHT_ROW_LABEL, "背光")
        button = view.backlight_button
        self.assertEqual(button.label.value, "背光")
        self.assertEqual(button.style, "default")
        self.assertEqual(button.icon, "both_label")
        self.assertEqual(button.glyph, "backlight")
        self.assertEqual(button.trailing_label.value, "9")
        self.assertEqual(button.trailing_glyph, "arrow_right")
        self.assertEqual(button.state.value, "rest")
        view.measure(320, 240)
        view.arrange(0, 0, 320, 240)
        self.assertEqual(tuple(view.theme_button.bounds), (8, 32, 304, 28))
        self.assertEqual(tuple(button.bounds), (8, 68, 304, 28))
        self.assertEqual(tuple(view.separator.bounds), (8, 104, 304, 1))
        self.assertEqual(view.separator.background.value,
                         themes.color("outline"))
        self.assertEqual(tuple(view.about_button.bounds), (8, 112, 304, 28))
        manager = FocusManager()
        wrapper = FocusWrapper(manager)
        navigation = NavigationView(manager)
        wrapper.add(navigation)
        self.addCleanup(wrapper.dispose)
        base = ContentView("主页")
        navigation.push(base)
        navigation.push(view)
        self.assertIs(manager.focused, view.theme_button)
        self.assertTrue(manager.handle_key(KeyEvent(KeyKind.DOWN), 10))
        self.assertIs(manager.focused, button)
        self.assertEqual(button.state.value, "focused")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(manager.handle_key(KeyEvent(KeyKind.OK), 11))
        backlight_view = view._backlight_view
        self.assertIsInstance(backlight_view, BacklightView)
        self.assertIs(navigation.current, backlight_view)
        self.assertEqual(navigation.depth, 3)
        self.assertEqual(backlight_view.title, "背光")
        self.assertEqual(backlight_view.status.parent_page_name, "设置")
        self.assertEqual(backlight_view.level, 9)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(manager.handle_key(KeyEvent(KeyKind.LEFT), 12))
        self.assertEqual(backlight_view.level, 8)
        self.assertEqual(calls, [8])
        self.assertEqual(button.trailing_label.value, "8")
        self.assertEqual(store.data[BACKLIGHT_KEY], 8)
        self.assertTrue(manager.handle_key(KeyEvent(KeyKind.BACK), 13))
        self.assertIs(navigation.current, view)
        self.assertEqual(navigation.depth, 2)
        self.assertTrue(backlight_view._disposed)
        self.assertIs(manager.focused, button)
        self.assertEqual(button.state.value, "focused")
        self.assertEqual(button.trailing_label.value, "8")


class BacklightAppFlowTests(unittest.TestCase):
    def setUp(self):
        self.previous = themes.set_theme("light")
        self.addCleanup(themes.set_theme, self.previous)
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        self.sd = root / "sd" / "settings.json"
        self.flash = root / "flash" / "settings.json"
        self.sd.parent.mkdir()
        self.flash.parent.mkdir()
        self.store = SettingsStore(sd_path=str(self.sd),
                                   flash_path=str(self.flash))
        source, error = self.store.save({MENU_FIELD_KEY: "Text",
                                         THEME_KEY: "dark"})
        self.assertEqual((source, error), ("sd", None))
        self.backend = native_host.HostNativeModule()
        self.keyboard = ScriptedKeyboard()
        self.display = RecordingDisplay()
        self.calls = []
        self.app = None

    def tearDown(self):
        if self.app is not None:
            self.app.dispose()
            self.app.stop()
            self.app = None

    def make_app(self):
        self.app = EspCalcApp(
            self.keyboard, self.display,
            renderer=NativeRenderer(self.backend), clock=lambda: 0,
            time_text="19:42", colon_visible=True, settings=self.store,
            backlight=self.calls.append)
        self.app.start()
        return self.app

    def press(self, key, now):
        self.keyboard.polls.append([KeyEvent(key)])
        return self.app.pump(now)

    def test_settings_backlight_flow_saves_and_boot_restores(self):
        app = self.make_app()
        app.pump(1000)
        for now in (1001, 1002, 1003):
            self.press(KeyKind.DOWN, now)
        self.assertIs(app.focus_manager.focused, app.home.buttons[3])
        self.press(KeyKind.OK, 1004)
        settings_view = app.navigation.current
        self.assertIsInstance(settings_view, SettingsHomeView)
        self.assertEqual(app.navigation.depth, 2)
        self.assertIs(app.focus_manager.focused, settings_view.theme_button)
        self.assertEqual(settings_view.theme_button.trailing_label.value, "Dark")
        self.assertEqual(settings_view.backlight_button.trailing_label.value,
                         "16")
        self.press(KeyKind.DOWN, 1005)
        self.assertIs(app.focus_manager.focused,
                      settings_view.backlight_button)
        self.assertEqual(settings_view.backlight_button.state.value, "focused")
        self.press(KeyKind.OK, 1006)
        backlight_view = app.navigation.current
        self.assertIsInstance(backlight_view, BacklightView)
        self.assertEqual(app.navigation.depth, 3)
        self.assertEqual(backlight_view.title, "背光")
        self.assertEqual(backlight_view.status.parent_page_name, "设置")
        self.assertEqual(backlight_view.level, 16)
        self.assertEqual(self.calls, [])

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.press(KeyKind.LEFT, 1007)
        self.assertEqual(backlight_view.level, 15)
        self.assertEqual(backlight_view.level_block.text.value, "15")
        self.assertEqual(self.calls, [15])
        self.assertEqual(settings_view.backlight_button.trailing_label.value,
                         "15")
        self.assertEqual(json.loads(self.sd.read_text())["data"],
                         {MENU_FIELD_KEY: "Text", THEME_KEY: "dark",
                          BACKLIGHT_KEY: 15})
        self.assertIn("SETTINGS_SAVED source=sd key=backlight",
                      out.getvalue())
        with contextlib.redirect_stdout(io.StringIO()):
            self.press(KeyKind.RIGHT, 1008)
            self.press(KeyKind.LEFT, 1009)
        self.assertEqual(self.calls, [15, 16, 15])
        self.assertEqual(backlight_view.level, 15)
        self.assertEqual(settings_view.backlight_button.trailing_label.value,
                         "15")
        self.assertEqual(json.loads(self.sd.read_text())["data"][BACKLIGHT_KEY],
                         15)
        self.press(KeyKind.BACK, 1010)
        self.assertIs(app.navigation.current, settings_view)
        self.assertEqual(app.navigation.depth, 2)
        self.assertTrue(backlight_view._disposed)
        self.assertIs(app.focus_manager.focused,
                      settings_view.backlight_button)
        self.assertEqual(settings_view.backlight_button.trailing_label.value,
                         "15")
        self.press(KeyKind.BACK, 1011)
        self.assertIs(app.navigation.current, app.home)
        self.assertEqual(app.navigation.depth, 1)
        self.assertIs(app.focus_manager.focused, app.home.buttons[3])

        reloaded = SettingsStore(sd_path=str(self.sd),
                                 flash_path=str(self.flash))
        self.assertEqual(read_backlight_level(reloaded), 15)
        boot_calls = []
        shell = DeviceShell(
            RecordingDisplay(), lambda: ScriptedKeyboard(), None,
            renderer=NativeRenderer(self.backend), clock=lambda: 0,
            now_ms=lambda: 0, sleep_ms=lambda ms: None,
            backlight=boot_calls.append, settings=reloaded,
            splash_min_visible_ms=0)
        self.addCleanup(shell.dispose)
        shell.show_splash()
        self.assertEqual(boot_calls, [15])


if __name__ == "__main__":
    unittest.main()
