#!/usr/bin/env python3
"""Pure-host tests for the debounced matrix state machine and partial LCD updates.

Standard library only.  No board, serial port or MicroPython module is imported;
the hardware drivers are loaded from their files with a minimal machine stub.
"""
from pathlib import Path
import importlib.util
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
if "machine" not in sys.modules:
    sys.modules["machine"] = types.ModuleType("machine")


def _load(name, relative):
    spec = importlib.util.spec_from_file_location(name, str(ROOT / relative))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


keyboard = _load("espcalc_keyboard_under_test", "src/core/keyboard.py")
lcd = _load("espcalc_st7789_under_test", "src/core/st7789.py")
from firefly.core.surface import RGB565Surface as Surface  # noqa: E402
from firefly import themes as theme  # noqa: E402


class MatrixMappingTests(unittest.TestCase):
    def test_schematic_mapping_covers_only_the_50_fitted_keys(self):
        mapped = [(i, keyboard.matrix_key(i)) for i in range(54)]
        keys = [key for _, key in mapped if key is not None]
        self.assertEqual(keys, list(range(3, 53)))  # KEY1/2 are RESET/BOOT
        self.assertEqual([i for i, key in mapped if key is None], [35, 41, 47, 53])
        for cell, key in mapped:
            row, col = divmod(cell, 6)
            if key is not None:
                self.assertEqual((row, col), divmod(cell, 6))
        self.assertEqual(keyboard.matrix_key(0), 3)
        self.assertEqual(keyboard.matrix_key(30), 33)
        self.assertEqual(keyboard.matrix_key(34), 37)
        self.assertEqual(keyboard.matrix_key(36), 38)
        self.assertEqual(keyboard.matrix_key(52), 52)
        for bad in (-1, 54, 100):
            with self.assertRaises(ValueError):
                keyboard.matrix_key(bad)

    def test_all_50_keys_have_unique_documented_roles(self):
        self.assertEqual(keyboard.KEY_ROLES, {
            3: "shift", 4: "alpha", 5: "up", 6: "right", 7: "settings",
            8: "page_up", 9: "menu", 10: "back", 11: "left", 12: "down",
            13: "ok", 14: "page_down",
            15: "ans", 16: "var", 17: "func", 18: "catalog", 19: "tools",
            20: "integral",
            21: "x", 22: "frac", 23: "sqrt", 24: "pow", 25: "square",
            26: "log",
            27: "neg", 28: "sin", 29: "cos", 30: "tan", 31: "lparen",
            32: "rparen",
            33: "digit7", 34: "digit8", 35: "digit9", 36: "del", 37: "ac",
            38: "digit4", 39: "digit5", 40: "digit6", 41: "mul", 42: "div",
            43: "digit1", 44: "digit2", 45: "digit3", 46: "add", 47: "sub",
            48: "digit0", 49: "dot", 50: "exp10", 51: "format", 52: "exe",
        })
        self.assertEqual(sorted(keyboard.KEY_ROLES), list(range(3, 53)))
        self.assertEqual(len(set(keyboard.KEY_ROLES.values())), 50)
        self.assertEqual(keyboard.ROWS, (10, 11, 12, 13, 14, 21, 47, 1, 41))
        self.assertEqual(keyboard.COLS, (38, 39, 40, 42, 15, 46))
        for role in keyboard.KEY_ROLES.values():
            self.assertEqual(keyboard.home_logical_key(role), role)
        self.assertIsNone(keyboard.home_logical_key("unknown"))
        self.assertIsNone(keyboard.home_logical_key(None))


class MatrixStateTests(unittest.TestCase):
    def test_press_must_hold_for_full_debounce_and_bounces_wait(self):
        state = keyboard.MatrixState(25)
        bit = 1 << 2  # ROW_0/COL_2 = KEY5 (UP)
        self.assertEqual(state.update(bit, 0), [])
        self.assertEqual(state.update(bit, 24), [])
        self.assertEqual(state.update(bit, 25), [("down", 2)])
        self.assertEqual((state.stable, state.latched_cell), (bit, 2))
        for now in (26, 30, 1000):
            self.assertEqual(state.update(bit, now), [])
        self.assertEqual(state.update(0, 1010), [])
        self.assertEqual(state.update(0, 1034), [])
        self.assertEqual(state.update(0, 1035), [("up", 2)])
        self.assertEqual((state.stable, state.latched_cell), (0, None))
        self.assertEqual(state.update(0, 1040), [])

    def test_short_glitch_is_never_emitted(self):
        state = keyboard.MatrixState(25)
        bit = 1 << 3  # KEY6 (RIGHT)
        self.assertEqual(state.update(bit, 0), [])
        self.assertEqual(state.update(0, 10), [])  # released before threshold
        self.assertEqual(state.update(bit, 20), [])  # starts a fresh interval
        self.assertEqual(state.update(bit, 44), [])
        self.assertEqual(state.update(bit, 45), [("down", 3)])

    def test_brief_release_contact_bounce_does_not_report_up(self):
        state = keyboard.MatrixState(25)
        bit = 1 << 2
        self.assertEqual(state.update(bit, 0), [])
        self.assertEqual(state.update(bit, 25), [("down", 2)])
        self.assertEqual(state.update(0, 40), [])
        self.assertEqual(state.update(bit, 50), [])  # bounce back within 25 ms
        self.assertEqual(state.update(bit, 75), [])
        self.assertEqual(state.update(0, 80), [])
        self.assertEqual(state.update(0, 105), [("up", 2)])

    def test_simultaneous_keys_choose_one_lowest_cell_and_ignore_extra_until_zero(self):
        state = keyboard.MatrixState(25)
        accepted = 1 << 2  # KEY5
        extra = (1 << 3) | (1 << 4)
        self.assertEqual(state.update(accepted | extra, 0), [])
        self.assertEqual(state.update(accepted | extra, 25), [("down", 2)])
        self.assertEqual(state.update(accepted | extra | (1 << 8), 50), [])
        self.assertEqual(state.update(accepted | extra | (1 << 8), 80), [])
        self.assertEqual(state.latched_cell, 2)  # no ghost down for added contact
        self.assertEqual(state.update(extra | (1 << 8), 100), [])
        self.assertEqual(state.update(extra | (1 << 8), 130), [("up", 2)])
        # Other contacts still held: accepted key cannot re-arm yet.
        self.assertEqual(state.update(extra, 140), [])
        self.assertEqual(state.update(extra, 170), [])
        self.assertEqual(state.latched_cell, 2)
        self.assertEqual(state.update(0, 180), [])
        self.assertEqual(state.update(0, 205), [])
        self.assertEqual((state.stable, state.latched_cell), (0, None))
        # Only now can another key produce a fresh down event.
        self.assertEqual(state.update(1 << 3, 220), [])
        self.assertEqual(state.update(1 << 3, 245), [("down", 3)])

    def test_changed_candidate_restarts_the_timer(self):
        state = keyboard.MatrixState(25)
        first, second = 1 << 1, 1 << 2
        self.assertEqual(state.update(first, 0), [])
        self.assertEqual(state.update(first | second, 20), [])
        self.assertEqual(state.update(first | second, 44), [])  # only 24 ms stable
        self.assertEqual(state.update(first | second, 45), [("down", 1)])


class _Pin:
    def __init__(self, value=1):
        self._value = value
        self.history = []

    def value(self, new=None):
        if new is not None:
            self._value = new
            self.history.append(new)
        return self._value


class _SPI:
    def __init__(self, dc):
        self.dc = dc
        self.writes = []

    def write(self, data):
        self.writes.append((self.dc.value(), bytes(data)))


class PartialDisplayTests(unittest.TestCase):
    def make_display(self):
        display = lcd.ST7789.__new__(lcd.ST7789)
        display.width, display.height = 320, 240
        display.cs, display.dc = _Pin(1), _Pin(1)
        display.spi = _SPI(display.dc)
        return display

    def test_show_region_sets_exact_inclusive_window_and_sends_only_its_pixels(self):
        display = self.make_display()
        pixels = bytes(range(24))
        region = types.SimpleNamespace(width=4, height=3, pixels=pixels)
        display.show_region(region, 7, 11)
        self.assertEqual(display.spi.writes, [
            (0, b"\x2a"), (1, b"\x00\x07\x00\x0a"),
            (0, b"\x2b"), (1, b"\x00\x0b\x00\x0d"),
            (0, b"\x2c"), (1, pixels),
        ])
        self.assertEqual(display.cs.history[-1], 1)
        self.assertEqual(display.dc.history[-1], 1)
        self.assertEqual(display.cs.history.count(0), 3)  # every transfer is bracketed

    def test_clock_window_on_real_surface_uses_full_panel_origin(self):
        display = self.make_display()
        surface = Surface(44, 20, theme.LIGHT_THEME.color('surface-variant'))
        display.show_region(surface, 0, 0)
        self.assertEqual(display.spi.writes, [
            (0, b"\x2a"), (1, b"\x00\x00\x00\x2b"),
            (0, b"\x2b"), (1, b"\x00\x00\x00\x13"),
            (0, b"\x2c"), (1, bytes(surface.pixels)),
        ])
        self.assertEqual(len(surface.pixels), 44 * 20 * 2)

    def test_out_of_bounds_or_empty_windows_are_rejected_before_any_write(self):
        display = self.make_display()
        empty = types.SimpleNamespace(width=0, height=20, pixels=b"")
        bad = [(Surface(321, 20), 0, 0), (Surface(44, 241), 0, 0),
               (Surface(44, 20), -1, 0), (Surface(44, 20), 0, -1),
               (Surface(44, 20), 277, 0), (Surface(44, 20), 0, 221),
               (Surface(44, 20), 319, 239), (empty, 0, 0)]
        for surface, x, y in bad:
            with self.assertRaises(ValueError, msg=(surface.width, surface.height, x, y)):
                display.show_region(surface, x, y)
            self.assertEqual(display.spi.writes, [])
            self.assertEqual(display.cs.history, [])
            self.assertEqual(display.dc.history, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
