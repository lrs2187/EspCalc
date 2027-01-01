#!/usr/bin/env python3
"""Host tests for the RGB666 (ST7789 18-bit) experiment."""
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import native_host  # noqa: E402
from firefly import Dispatcher, themes  # noqa: E402
from firefly.controls import Border, TextBlock  # noqa: E402
from firefly.core import RGB565Surface, RGB666Surface  # noqa: E402
from firefly.native import NativeRenderer  # noqa: E402
from firefly.rendering import RetainedHost  # noqa: E402
from views.home import build_home  # noqa: E402
from views.settings_views.home import SettingsHomeView  # noqa: E402
from views.settings_views.theme import ThemeView  # noqa: E402
from views.splash import build_splash  # noqa: E402


class RecordingDisplay:
    def __init__(self):
        self.calls = []

    def show(self, surface):
        self.calls.append(("show", surface.width, surface.height, bytes(surface.pixels), surface))

    def show_region(self, surface, x, y):
        self.calls.append(("region", x, y, bytes(surface.pixels), surface))


def top6(value):
    return bytes((value >> 16 & 0xfc, value >> 8 & 0xfc, value & 0xfc))


class ThemeFormatMixin:
    def setUp(self):
        self._theme_name = themes.get_theme().name
        self._pixel_format = themes.pixel_format()
        self.addCleanup(themes.set_pixel_format, self._pixel_format)
        self.addCleanup(themes.set_theme, self._theme_name)


class RGB666SurfaceTests(unittest.TestCase):
    def test_layout_fill_and_crop_use_three_bytes_per_pixel(self):
        surface = RGB666Surface(3, 2)
        self.assertEqual(len(surface.pixels), 18)
        surface.fill(0x7b2c4d)
        self.assertEqual(bytes(surface.pixels[:3]), bytes((0x78, 0x2c, 0x4c)))
        self.assertEqual(bytes(surface.pixels[15:]), bytes((0x78, 0x2c, 0x4c)))
        surface.pixels[0:18] = bytes(range(18))
        crop = surface.crop(1, 0, 2, 2)
        self.assertIsInstance(crop, RGB666Surface)
        self.assertEqual((crop.width, crop.height), (2, 2))
        self.assertEqual(bytes(crop.pixels), bytes((3, 4, 5, 6, 7, 8, 12, 13, 14, 15, 16, 17)))

    def test_crop_rejects_rectangles_outside_surface(self):
        with self.assertRaises(ValueError):
            RGB666Surface(2, 2).crop(1, 1, 2, 1)
        with self.assertRaises(ValueError):
            RGB666Surface(0, 2)


class ThemePixelFormatTests(ThemeFormatMixin, unittest.TestCase):
    def test_switch_is_reported_and_invalid_names_are_rejected(self):
        self.assertEqual(themes.pixel_format(), "rgb565")
        self.assertEqual(themes.set_pixel_format("rgb666"), "rgb565")
        self.assertEqual(themes.pixel_format(), "rgb666")
        self.assertEqual(themes.set_pixel_format("rgb565"), "rgb666")
        with self.assertRaises(ValueError):
            themes.set_pixel_format("rgb888")

    def test_tokens_are_24_bit_and_blend_rounds_like_rgb565(self):
        themes.set_pixel_format("rgb565")
        rgb565_primary = themes.color("primary")
        themes.set_pixel_format("rgb666")
        rgb = themes.get_theme().rgb("primary")
        self.assertEqual(themes.color("primary"), (rgb[0] << 16) | (rgb[1] << 8) | rgb[2])
        self.assertNotEqual(themes.color("primary") & 0xff, rgb565_primary & 0x1f)
        fg = themes.get_theme().rgb("on-surface-variant")
        bg = themes.get_theme().rgb("surface-variant")
        expected = tuple((fg[i] * 204 + bg[i] * 51 + 127) // 255 for i in range(3))
        self.assertEqual(themes.blend("on-surface-variant", "surface-variant", 204),
                         (expected[0] << 16) | (expected[1] << 8) | expected[2])
        with self.assertRaises(ValueError):
            themes.blend("on-surface-variant", "surface-variant", 256)
        with self.assertRaises(ValueError):
            themes.blend("on-surface-variant", "surface-variant", True)


class RGB666RenderTests(ThemeFormatMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        themes.set_pixel_format("rgb666")
        themes.set_theme("light")
        self.backend = native_host.HostNativeModule()
        self.display = RecordingDisplay()

    def mount(self, root):
        dispatcher = Dispatcher(clock=lambda: 0)
        host = RetainedHost(root, NativeRenderer(self.backend), self.display,
                            dispatcher=dispatcher)
        self.addCleanup(host.dispose)
        return host

    def test_host_defaults_to_rgb666_surface_and_exact_theme_colours(self):
        view = SettingsHomeView(time_text="19:42")
        host = self.mount(view)
        host.flush(0)
        kind, width, height, frame, surface = self.display.calls[-1]
        self.assertEqual(kind, "show")
        self.assertIsInstance(surface, RGB666Surface)
        self.assertEqual((width, height, len(frame)), (320, 240, 320 * 240 * 3))
        self.assertEqual(frame[:3], top6(themes.color("surface-variant")))
        self.assertEqual(frame[100 * 320 * 3 + 10 * 3:100 * 320 * 3 + 10 * 3 + 3],
                         top6(themes.color("background")))
        self.assertTrue(all((b & 0x03) == 0 for b in frame))

    def test_theme_view_primary_fill_uses_six_bit_channel_precision(self):
        view = ThemeView(time_text="19:42")
        host = self.mount(view)
        host.flush(0)
        frame = self.display.calls[-1][3]
        # Interior of the selected first pill (below the colour-accuracy
        # note), clear of its centred label.
        offset = (74 * 320 + 40) * 3
        self.assertEqual(frame[offset:offset + 3], top6(themes.color("primary")))
        rgb = themes.get_theme().rgb("primary")
        self.assertEqual(frame[offset:offset + 3], bytes((rgb[0] >> 2 << 2, rgb[1] >> 2 << 2, rgb[2] >> 2 << 2)))

    def test_partial_region_updates_stay_rgb666(self):
        view = SettingsHomeView(time_text="19:42")
        host = self.mount(view)
        host.flush(0)
        full = self.display.calls[-1][3]
        view.status.set_clock("19:43", False)
        host.flush(10)
        kind, x, y, frame, surface = self.display.calls[-1]
        self.assertEqual(kind, "region")
        self.assertIsInstance(surface, RGB666Surface)
        self.assertEqual(len(frame), surface.width * surface.height * 3)
        self.assertEqual(frame[:3], full[(y * 320 + x) * 3:(y * 320 + x) * 3 + 3])

    def test_home_settings_and_splash_render_in_rgb666(self):
        for build in (build_home, build_splash):
            root = build("19:42") if build is build_home else build()
            self.addCleanup(root.dispose)
            self.mount(root).flush(0)
            self.assertIsInstance(self.display.calls[-1][4], RGB666Surface)
            self.assertTrue(all((b & 0x03) == 0 for b in self.display.calls[-1][3]))

    def test_renderer_requires_backend_rgb666_entry_point(self):
        renderer = NativeRenderer(backend=types.SimpleNamespace())
        with self.assertRaises(RuntimeError):
            renderer.render(Border(width=16, height=16), RGB666Surface(16, 16))

    def test_explicit_rgb565_surface_still_renders_with_default_backend(self):
        themes.set_pixel_format("rgb565")
        root = Border(width=16, height=16)
        root.measure(16, 16)
        root.arrange(0, 0, 16, 16)
        surface = RGB565Surface(16, 16)
        NativeRenderer(self.backend).render(root, surface)
        self.assertEqual(len(surface.pixels), 512)


class FakeSPI:
    def __init__(self):
        self.writes = []

    def write(self, data):
        self.writes.append(bytes(data))


class FakePin:
    OUT = 0
    IN = 1
    def __init__(self, number, mode=None, value=None):
        self.number = number
        self._value = value

    def value(self, new_value=None):
        if new_value is not None:
            self._value = new_value
        return self._value


class ST7789PixelFormatTests(unittest.TestCase):
    def test_colmod_uses_rgb666_or_defaults_to_rgb565(self):
        machine = types.ModuleType("machine")
        machine.Pin = FakePin
        class FakeMachineSPI:
            MSB = 1
            def __init__(self, *args, **kwargs):
                self.writes = []
            def write(self, data):
                self.writes.append(bytes(data))
        machine.SPI = FakeMachineSPI
        time_mod = types.ModuleType("time")
        time_mod.sleep_ms = lambda ms: None
        saved = {name: sys.modules.get(name) for name in ("machine", "time", "core.st7789")}
        sys.modules["machine"], sys.modules["time"] = machine, time_mod
        sys.modules.pop("core.st7789", None)
        try:
            from core.st7789 import ST7789
            fmt = ST7789.PIXEL_FORMATS
            self.assertEqual(fmt, {"rgb565": b"\x55", "rgb666": b"\x66"})
            for name, expected in (("rgb666", b"\x66"), ("rgb565", b"\x55")):
                bus = FakeSPI()
                panel = ST7789(bus=bus, pixel_format=name)
                index = bus.writes.index(bytes((0x3a,)))
                self.assertEqual(bus.writes[index + 1], expected)
                surface = RGB666Surface(4, 2) if name == "rgb666" else RGB565Surface(4, 2)
                bus.writes[:] = []
                panel.show_region(surface, 1, 2)
                self.assertEqual(bus.writes[-1], bytes(surface.pixels))
            self.assertEqual(ST7789(bus=FakeSPI()).pixel_format, "rgb565")
            with self.assertRaises(ValueError):
                ST7789(bus=FakeSPI(), pixel_format="rgb888")
        finally:
            for name, module in saved.items():
                if module is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = module


if __name__ == "__main__":
    unittest.main()
