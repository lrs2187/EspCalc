#!/usr/bin/env python3
"""Host integration tests for the user-layer startup shell and default entry path."""
import contextlib
import hashlib
import io
from pathlib import Path
import sys
import time
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(HERE))

import native_host  # noqa: E402
from firefly.application import Application  # noqa: E402
from firefly.controls import Image  # noqa: E402
from views.home import build_home  # noqa: E402
from views.splash import build_splash  # noqa: E402
from firefly.core import RGB565Surface  # noqa: E402
from firefly import themes as firefly_themes  # noqa: E402
from startup import DeviceShell  # noqa: E402
from app import EspCalcApp  # noqa: E402
from firefly.native import NativeRenderer  # noqa: E402
from firefly.platform.espcalc import EspCalcKeyboard  # noqa: E402
from firefly.rendering import RetainedHost  # noqa: E402

# main imports the board-only ST7789 module at top level.  A bare module stub
# is enough for host import: class definitions do not touch machine pins.
if 'machine' not in sys.modules:
    sys.modules['machine'] = types.ModuleType('machine')
import main as device_main  # noqa: E402


def sha(data):
    return hashlib.sha256(data).hexdigest()


def crop(frame, x, y, width, height, stride=320):
    result = bytearray()
    for row in range(y, y + height):
        start = (row * stride + x) * 2
        result.extend(frame[start:start + width * 2])
    return bytes(result)


def fresh_frame(root):
    """Render an independent retained tree with the real C library."""
    backend = native_host.HostNativeModule()
    root.measure(320, 240)
    root.arrange(0, 0, 320, 240)
    surface = RGB565Surface(320, 240)
    NativeRenderer(backend).render(root, surface)
    pixels = bytes(surface.pixels)
    root.dispose()
    return pixels


def reference_splash_frame():
    return fresh_frame(build_splash())


def reference_home_frame(time_text='19:42', colon=True, down=False):
    root = build_home(time_text, colon_visible=colon)
    if down:
        root.buttons[0].state.set('rest')
        root.buttons[1].state.set('focused')
    else:
        root.buttons[0].state.set('focused')
    return fresh_frame(root)

class RecordingDisplay:
    def __init__(self):
        self.calls = []

    def show(self, surface):
        self.calls.append(('show', 0, 0, surface.width, surface.height, bytes(surface.pixels)))

    def show_region(self, surface, x, y):
        self.calls.append(('region', x, y, surface.width, surface.height, bytes(surface.pixels)))


class ScriptedKeyboard:
    def __init__(self):
        self.times = []
        self.closed = 0

    def poll(self, now_ms=None):
        self.times.append(now_ms)
        return ()

    def close(self):
        self.closed += 1


class RawKeyboard:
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


class DeviceShellTests(unittest.TestCase):
    def setUp(self):
        self.backend = native_host.HostNativeModule()
        self.display = RecordingDisplay()
        self.timeline = FakeTimeline()
        self.backlights = []

    def make_shell(self, keyboard, time_reader=None, initial_time='19:42', colon=True):
        def backlight(on):
            self.backlights.append((on, len(self.display.calls)))
        return DeviceShell(
            self.display, lambda: keyboard, time_reader,
            initial_time=initial_time, initial_colon=colon,
            renderer=NativeRenderer(self.backend), clock=self.timeline,
            now_ms=self.timeline, sleep_ms=self.timeline.sleep, backlight=backlight,
            splash_min_visible_ms=1000)

    def test_splash_uses_retained_image_native_node_and_original_golden(self):
        splash = build_splash()
        self.assertIsInstance(splash.image, Image)
        with self.assertRaises(ValueError):
            Image('')
        host = RetainedHost(splash, NativeRenderer(self.backend), self.display)
        self.assertEqual(self.display.calls, [])
        host.flush(0)
        expected = reference_splash_frame()
        self.assertEqual(len(self.display.calls), 1)
        self.assertEqual(self.display.calls[0][:5], ('show', 0, 0, 320, 240))
        self.assertEqual(self.display.calls[0][5], expected)
        self.assertEqual(host.layout_count, 1)
        self.assertEqual(host.render_count, 1)
        host.dispose()

    def test_shell_holds_splash_then_uploads_one_home_and_only_clock_pixels(self):
        kb = ScriptedKeyboard()
        shell = self.make_shell(kb)
        self.addCleanup(shell.dispose)
        with self.assertRaises(RuntimeError):
            shell.start_home()
        shell.show_splash()
        splash_expected = reference_splash_frame()
        self.assertEqual(len(self.display.calls), 1)
        self.assertEqual(self.display.calls[0][5], splash_expected)
        self.assertEqual(self.backlights, [(True, 1)])
        self.assertIsNone(shell.app)
        splash_view = shell._splash_view
        self.assertEqual(shell._splash_host.present_count, 1)
        with self.assertRaises(RuntimeError):
            shell.show_splash()
        held = shell.hold_splash()
        self.assertEqual(held, 1000)
        self.assertEqual(self.timeline.now, 1100)
        self.assertTrue(all(ms == 1 for ms in self.timeline.sleeps))
        self.assertGreaterEqual(len(self.timeline.sleeps), 1000)
        self.assertEqual(len(self.display.calls), 1)
        app = shell.start_home()
        self.assertIsInstance(app, EspCalcApp)
        self.assertIs(shell.app, app)
        self.assertEqual(len(self.display.calls), 1)
        self.assertTrue(splash_view._disposed)
        self.assertIsNone(shell._splash_host)
        self.assertEqual(kb.times, [])
        shell.present_home()
        initial = reference_home_frame('19:42', True)
        self.assertEqual(len(self.display.calls), 2)
        self.assertEqual(self.display.calls[1][:5], ('show', 0, 0, 320, 240))
        self.assertEqual(self.display.calls[1][5], initial)
        self.assertEqual(kb.times, [1100])
        host = app.ui_host
        self.assertEqual(host.layout_count, 2)
        self.assertEqual(shell.timings['visible_lower_bound_ms'], 1000)
        self.assertEqual(shell.timings['total_until_next_frame_ms'], 1000)

        self.assertTrue(app.set_time('19:43', False))
        self.assertEqual(self.display.calls[-1][5], initial)
        self.assertEqual(len(self.display.calls), 2)
        self.timeline.now = 1200
        shell.pump()
        updated = reference_home_frame('19:43', False)
        self.assertEqual(bytes(host.surface.pixels), updated)
        self.assertEqual(len(self.display.calls), 3)
        self.assertEqual(self.display.calls[-1][:5], ('region', 272, 0, 48, 24))
        self.assertEqual(self.display.calls[-1][5], crop(updated, 272, 0, 48, 24))
        self.assertEqual(self.display.calls[1][5], initial)
        self.assertEqual(kb.times, [1100, 1200])
        self.assertEqual(host.layout_count, 3)

        timeline_before = self.timeline.now
        self.timeline.now = 1201
        shell.pump()
        self.assertEqual(len(self.display.calls), 3)
        self.assertEqual(host.layout_count, 3)
        self.assertEqual(self.timeline.now, 1201)
        self.assertGreater(timeline_before, 0)

        shell.dispose()
        self.assertIsNone(shell.app)
        self.assertIsNone(app.ui_host)
        self.assertEqual(app.input_service._ticks, [])
        self.assertEqual(kb.closed, 1)
        shell.dispose()
        self.assertEqual(kb.closed, 1)
        with self.assertRaises(RuntimeError):
            Application.current()
        with self.assertRaises(RuntimeError):
            shell.pump()

    def test_clock_tick_and_raw_matrix_adapter_share_each_pump_now(self):
        raw = RawKeyboard()
        keyboard = EspCalcKeyboard(raw)
        rtc_state = {'text': '19:42', 'colon': True}
        reader_times = []

        def read_time(now):
            reader_times.append(now)
            return rtc_state['text'], rtc_state['colon']

        shell = self.make_shell(keyboard, read_time)
        self.addCleanup(shell.dispose)
        shell.show_splash()
        shell.hold_splash()
        app = shell.start_home()
        shell.present_home()
        self.assertEqual(reader_times, [1100])
        self.assertEqual(raw.times, [1100])
        self.assertEqual(raw.times[0], reader_times[0])
        self.assertEqual(len(self.display.calls), 2)

        self.timeline.now = 1200
        rtc_state['text'] = '19:43'
        rtc_state['colon'] = False
        raw.polls.append([('down', (0, 1), 1, 'down')])
        shell.pump()
        self.assertEqual(raw.times, [1100, 1200])
        self.assertEqual(reader_times, [1100, 1200])
        expected = reference_home_frame('19:43', False, down=True)
        self.assertEqual(bytes(app.ui_host.surface.pixels), expected)
        # The clock region and both old/new focus bands are uploaded separately.
        self.assertEqual(len(self.display.calls), 5)
        regions = [call[:5] for call in self.display.calls[2:]]
        self.assertEqual(regions, [
            ('region', 272, 0, 48, 24),
            ('region', 5, 60, 310, 34),
            ('region', 5, 96, 310, 34),
        ])
        for call in self.display.calls[2:]:
            _, x, y, width, height, data = call
            self.assertEqual(data, crop(expected, x, y, width, height))
        self.assertEqual(sha(expected), '50d3179ff27e5f2e61dfbd3f80a14f8fe17e78f5016e0461a0313dd511b89470')
        self.assertEqual(app.focus_manager.focused.label.value, '主菜单')

        shell.dispose()
        self.assertEqual(raw.closed, 1)


class StartupSmokeTests(unittest.TestCase):
    def test_run_live_false_uses_device_shell_and_preserves_splash_then_home_frames(self):
        backend = native_host.HostNativeModule()

        class Reading:
            def __init__(self):
                self.seconds = 0

            def hhmm(self):
                return '19:42'

            def __repr__(self):
                return 'host RTC 19:42:00'

        class FakeRTC:
            def read(self):
                return Reading()

        class FakePanel:
            def __init__(self):
                self.width = 320
                self.height = 240
                self.baudrate = 10000000
                self.calls = []
                self.backs = []
                self.backlight_on = False

            def show(self, surface):
                self.calls.append(('show', 0, 0, surface.width, surface.height, bytes(surface.pixels)))

            def show_region(self, surface, x, y):
                self.calls.append(('region', x, y, surface.width, surface.height, bytes(surface.pixels)))

            def set_backlight(self, on):
                self.backlight_on = bool(on)
                self.backs.append(bool(on))

        panel = FakePanel()
        logs = []

        def save_log(lines):
            logs.extend(lines)

        def ttf_missing(base_dir):
            raise OSError('host smoke: no flash font')

        def prebaked_missing():
            raise OSError('host smoke: no prebaked table')

        started = time.monotonic()
        output = io.StringIO()
        with contextlib.ExitStack() as stack:
            enter = stack.enter_context
            # The startup smoke frames are 16-bit reference goldens; keep this
            # host run on RGB565 even though the board default is RGB666.
            real_set_pixel_format = firefly_themes.set_pixel_format
            enter(mock.patch.object(firefly_themes, 'set_pixel_format',
                                    lambda name: real_set_pixel_format('rgb565')))
            enter(mock.patch.object(device_main, 'ST7789', lambda **kwargs: panel))
            enter(mock.patch.object(device_main, 'PCF8563', FakeRTC))
            enter(mock.patch.object(device_main, 'mount_sd', lambda path: (None, 'host smoke')))
            enter(mock.patch.object(device_main, '_confirm_ota_boot', lambda: 'host'))
            enter(mock.patch.object(device_main, '_save_log', save_log))
            enter(mock.patch.object(device_main, 'install_ttf_fonts', ttf_missing))
            enter(mock.patch.object(device_main, 'install_prebaked_fonts', prebaked_missing))
            enter(mock.patch('startup.NativeRenderer', lambda: NativeRenderer(backend)))
            enter(mock.patch.object(device_main, '_now', lambda: int(time.monotonic() * 1000)))
            enter(mock.patch.object(device_main, '_since', lambda t0: int(time.monotonic() * 1000) - t0))
            enter(contextlib.redirect_stdout(output))
            result = device_main.run(live=False)
        elapsed = time.monotonic() - started
        self.assertTrue(result)
        self.assertGreaterEqual(elapsed, 0.9)
        self.assertLess(elapsed, 5.0)
        self.assertEqual(len(panel.calls), 2)
        splash_expected = reference_splash_frame()
        home_expected = reference_home_frame('19:42', True)
        self.assertEqual(panel.calls[0][5], splash_expected)
        self.assertEqual(panel.calls[1][5], home_expected)
        self.assertEqual(panel.calls[0][:5], ('show', 0, 0, 320, 240))
        self.assertEqual(panel.calls[1][:5], ('show', 0, 0, 320, 240))
        self.assertEqual(panel.backs, [True])
        self.assertTrue(panel.backlight_on)
        self.assertIn('FIREFLY_UI retained', logs)
        self.assertIn('RESULT PASS SPLASH_VISIBLE_MS>=1000', logs)
        self.assertIn('HOME_CLOCK_TEXT 19:42', logs)
        self.assertIn('HOME_INTERACTIVE 0', logs)
        self.assertIn('HOME_INITIAL_FOCUS 计算器', logs)
        lower = [line for line in logs if line.startswith('SPLASH_VISIBLE_LOWER_BOUND_MS ')]
        self.assertEqual(len(lower), 1)
        self.assertGreaterEqual(int(lower[0].rsplit(' ', 1)[1]), 1000)
        self.assertTrue(any('TTF_FONT_UNAVAILABLE' in line for line in output.getvalue().splitlines()))
        with self.assertRaises(RuntimeError):
            Application.current()

    def test_default_entry_has_no_legacy_whole_frame_runtime_or_unknown_hardware_calls(self):
        source = (ROOT / 'src' / 'main.py').read_text(encoding='utf-8')
        self.assertIn('from startup import DeviceShell, IdleKeyboard', source)
        self.assertIn('from firefly.platform.st7789 import DisplayST7789', source)
        self.assertIn('from firefly.platform.espcalc import EspCalcKeyboard', source)
        self.assertIn('shell = DeviceShell(', source)
        self.assertIn('shell.pump(pump_started)', source)
        for absent in ('def _run_home_live', 'from mini_apps', 'Runtime(', 'render_tree(',
                       '    navigator = ', '    runtime = ', '    frame = Surface'):
            self.assertFalse(absent in source, absent)
        self.assertNotIn('navigator.handle_key', source)

    def test_device_shell_is_user_layer_code_not_firefly(self):
        self.assertTrue((ROOT / 'src' / 'startup.py').is_file())
        self.assertFalse((ROOT / 'src' / 'firefly' / 'device.py').exists())
        self.assertEqual(DeviceShell.__module__, 'startup')
        for path in (ROOT / 'src' / 'firefly').rglob('*.py'):
            source = path.read_text(encoding='utf-8')
            for forbidden in ('from app import', 'import app', 'from views import', 'import views'):
                self.assertNotIn(forbidden, source, str(path))



class StartupFontTimingTests(unittest.TestCase):
    """Font setup starts only after the existing baked Splash is lit."""
    def run_with_font_delays(self, ttf_ms, prebaked_ms):
        backend = native_host.HostNativeModule()
        timeline = FakeTimeline(1000)
        events = []
        logs = []

        class Panel:
            width = 320
            height = 240
            baudrate = 10000000

            def __init__(self):
                self.calls = []
                self.backs = []
                self.backlight_on = False

            def show(self, surface):
                events.append(('show', timeline.now))
                self.calls.append(('show', 0, 0, surface.width, surface.height, bytes(surface.pixels)))

            def show_region(self, surface, x, y):
                events.append(('region', timeline.now))
                self.calls.append(('region', x, y, surface.width, surface.height, bytes(surface.pixels)))

            def set_backlight(self, on):
                self.backlight_on = bool(on)
                self.backs.append(bool(on))
                events.append(('backlight', timeline.now))

        panel = Panel()

        class Reading:
            seconds = 0

            def hhmm(self):
                return '19:42'

            def __repr__(self):
                return 'host RTC 19:42:00'

        class FakeRTC:
            def read(self):
                return Reading()

        def load_ttf(base_dir):
            events.append(('ttf', timeline.now, len(panel.calls), panel.backlight_on))
            timeline.now += ttf_ms
            return types.SimpleNamespace(
                faces=('host fake face',), diagnostics=(), max_cache_bytes=1024)

        def load_prebaked():
            events.append(('prebaked', timeline.now, len(panel.calls), panel.backlight_on))
            timeline.now += prebaked_ms
            return types.SimpleNamespace(
                path='/fake/regular16.bin', px=16, glyph_count=1, size=2, data_bytes=1)

        output = io.StringIO()
        with contextlib.ExitStack() as stack:
            enter = stack.enter_context
            real_set_pixel_format = firefly_themes.set_pixel_format
            enter(mock.patch.object(firefly_themes, 'set_pixel_format',
                                    lambda name: real_set_pixel_format('rgb565')))
            enter(mock.patch.object(device_main, 'ST7789', lambda **kwargs: panel))
            enter(mock.patch.object(device_main, 'PCF8563', FakeRTC))
            enter(mock.patch.object(device_main, 'mount_sd', lambda path: (None, 'host test')))
            enter(mock.patch.object(device_main, '_confirm_ota_boot', lambda: 'host'))
            enter(mock.patch.object(device_main, '_save_log', lambda lines: logs.extend(lines)))
            enter(mock.patch.object(device_main, 'install_ttf_fonts', load_ttf))
            enter(mock.patch.object(device_main, 'install_prebaked_fonts', load_prebaked))
            enter(mock.patch('startup.NativeRenderer', lambda: NativeRenderer(backend)))
            enter(mock.patch.object(device_main, '_now', timeline))
            enter(mock.patch.object(device_main, '_since', lambda started: timeline.now - started))
            enter(mock.patch('startup._default_sleep', timeline.sleep))
            enter(contextlib.redirect_stdout(output))
            result = device_main.run(live=False)
        self.assertTrue(result)
        return timeline, panel, events, logs, output.getvalue()

    def test_splash_is_shown_before_fonts_and_load_time_uses_the_same_1000ms_window(self):
        timeline, panel, events, logs, output = self.run_with_font_delays(120, 200)
        self.assertEqual(events[:4], [
            ('show', 1000),
            ('backlight', 1000),
            ('ttf', 1000, 1, True),
            ('prebaked', 1120, 1, True),
        ])
        self.assertEqual(len(panel.calls), 2)
        self.assertEqual(panel.calls[0][5], reference_splash_frame())
        self.assertEqual(panel.calls[1][5], reference_home_frame('19:42', True))
        self.assertEqual(timeline.sleeps, [1] * 680)
        self.assertEqual(timeline.now, 2000)
        self.assertIn('SPLASH_FONT_LOADED ms=320', output.splitlines())
        for line in (
            'SPLASH_RENDER_MS 0',
            'SPLASH_FONT_LOAD_MS 320',
            'SPLASH_HELD_BEFORE_NEXT_RENDER_MS 1000',
            'SPLASH_VISIBLE_LOWER_BOUND_MS 1000',
            'SPLASH_TOTAL_UNTIL_NEXT_FRAME_MS 1000',
            'SPLASH_BOOT_TO_NEXT_FRAME_MS 1000',
            'RESULT PASS SPLASH_VISIBLE_MS>=1000',
        ):
            self.assertIn(line, logs)

    def test_font_loads_over_1000ms_are_counted_and_add_no_second_hold(self):
        timeline, panel, events, logs, output = self.run_with_font_delays(800, 500)
        self.assertEqual(events[:4], [
            ('show', 1000),
            ('backlight', 1000),
            ('ttf', 1000, 1, True),
            ('prebaked', 1800, 1, True),
        ])
        self.assertEqual(timeline.sleeps, [])
        self.assertEqual(timeline.now, 2300)
        self.assertEqual(len(panel.calls), 2)
        self.assertIn('SPLASH_FONT_LOADED ms=1300', output.splitlines())
        for line in (
            'SPLASH_FONT_LOAD_MS 1300',
            'SPLASH_HELD_BEFORE_NEXT_RENDER_MS 1300',
            'SPLASH_VISIBLE_LOWER_BOUND_MS 1300',
            'SPLASH_TOTAL_UNTIL_NEXT_FRAME_MS 1300',
            'RESULT PASS SPLASH_VISIBLE_MS>=1000',
        ):
            self.assertIn(line, logs)

    def test_splash_frame_only_needs_baked_assets_with_no_font_runtime_installed(self):
        from firefly.core import font as font_module
        with mock.patch.object(font_module, '_runtime', None), \
             mock.patch.object(font_module, '_prebaked', None):
            frame = fresh_frame(build_splash())
        self.assertEqual(frame, reference_splash_frame())
        self.assertTrue(any(frame))


if __name__ == '__main__':
    unittest.main()
