"""Pure-host tests for the reference keypad geometry and shortcuts."""
from __future__ import annotations

import unittest

from board_keys import layout
from board_keys.catalog import load_catalog


class GeometryTests(unittest.TestCase):
    def test_exactly_the_fifty_physical_keys_are_drawn(self):
        self.assertEqual(len(layout.TILES), 50)
        self.assertEqual([tile.key for tile in layout.TILES], list(range(3, 53)))
        self.assertEqual(len(layout.TILES_BY_KEY), 50)

    def test_tiles_do_not_overlap_and_fit_inside_reference_canvas(self):
        for i, first in enumerate(layout.TILES):
            self.assertGreater(first.w, 0)
            self.assertGreater(first.h, 0)
            self.assertGreaterEqual(first.x, 0)
            self.assertGreaterEqual(first.y, 0)
            self.assertLessEqual(first.x + first.w, layout.REF_WIDTH)
            self.assertLessEqual(first.y + first.h, layout.REF_HEIGHT)
            for second in layout.TILES[i + 1:]:
                overlap_x = min(first.x + first.w, second.x + second.w) - max(first.x, second.x)
                overlap_y = min(first.y + first.h, second.y + second.h) - max(first.y, second.y)
                self.assertFalse(overlap_x > 0 and overlap_y > 0,
                                 "tiles KEY%d and KEY%d overlap" % (first.key, second.key))

    def test_reference_system_rows_and_tall_scroll_pill_geometry(self):
        self.assertEqual((layout.TILES_BY_KEY[3].x, layout.TILES_BY_KEY[3].y), (68, 40))
        self.assertEqual((layout.TILES_BY_KEY[4].x, layout.TILES_BY_KEY[4].y), (163, 40))
        self.assertEqual((layout.TILES_BY_KEY[5].x, layout.TILES_BY_KEY[5].y), (305, 40))
        self.assertEqual((layout.TILES_BY_KEY[7].x, layout.TILES_BY_KEY[7].y), (447, 40))
        self.assertEqual((layout.TILES_BY_KEY[11].x, layout.TILES_BY_KEY[11].y), (242, 96))
        self.assertEqual((layout.TILES_BY_KEY[6].x, layout.TILES_BY_KEY[6].y), (368, 96))
        self.assertEqual((layout.TILES_BY_KEY[9].x, layout.TILES_BY_KEY[9].y), (68, 151))
        self.assertEqual((layout.TILES_BY_KEY[10].x, layout.TILES_BY_KEY[10].y), (163, 151))
        self.assertEqual((layout.TILES_BY_KEY[12].x, layout.TILES_BY_KEY[12].y), (305, 151))
        self.assertEqual((layout.TILES_BY_KEY[13].x, layout.TILES_BY_KEY[13].y), (447, 151))
        up, down = layout.TILES_BY_KEY[8], layout.TILES_BY_KEY[14]
        self.assertEqual((up.x, up.y, up.w, up.h, up.pill), (542, 40, 64, 80, "top"))
        self.assertEqual((down.x, down.y, down.w, down.h, down.pill), (542, 120, 64, 80, "bottom"))
        self.assertEqual((up.x, down.x), (up.x, up.x))
        self.assertEqual(up.y + up.h, down.y)

    def test_main_keypad_legends_follow_the_reference(self):
        expected = {
            33: ("7", "中英"), 34: ("8", "ABC"), 35: ("9", "DEF"), 36: ("DEL", None), 37: ("AC", None),
            38: ("4", "GHI"), 39: ("5", "JKL"), 40: ("6", "MNO"), 41: ("×", "%"), 42: ("÷", "Abs"),
            43: ("1", "PQRS"), 44: ("2", "TUV"), 45: ("3", "WXYZ"), 46: ("+", None), 47: ("−", None),
            48: ("0", "π  X"), 49: (".", "∠  Y"), 50: (None, "i  Z"), 51: (None, None), 52: ("EXE", "≈"),
        }
        for key, (primary, caption) in expected.items():
            tile = layout.TILES_BY_KEY[key]
            self.assertEqual((tile.primary, tile.caption), (primary, caption), "KEY%d legend" % key)
        for key in range(15, 33):
            tile = layout.TILES_BY_KEY[key]
            self.assertIsNone(tile.primary)
            self.assertIsNone(tile.caption)
            self.assertIsNone(tile.icon)

    def test_system_captions_match_reference(self):
        self.assertEqual(layout.TILES_BY_KEY[3].caption, "SHIFT")
        self.assertEqual(layout.TILES_BY_KEY[4].caption, "ALPHA")
        self.assertEqual(layout.TILES_BY_KEY[7].caption, "设置")
        self.assertEqual(layout.TILES_BY_KEY[9].caption, "菜单")
        self.assertEqual(layout.TILES_BY_KEY[10].caption, "返回")
        self.assertEqual(layout.TILES_BY_KEY[13].caption, "确定")
        for key in (5, 6, 11, 12, 8, 14):
            self.assertIsNone(layout.TILES_BY_KEY[key].caption)
        self.assertEqual(layout.TILES_BY_KEY[3].icon, "shift")
        self.assertEqual(layout.TILES_BY_KEY[4].icon, "alpha")
        for key, icon in ((9, "menu"), (10, "back"), (7, "gear"), (13, "ok"), (8, "double_up"), (14, "double_down"),
                          (5, "up"), (6, "right"), (11, "left"), (12, "down")):
            self.assertEqual(layout.TILES_BY_KEY[key].icon, icon)

    def test_hit_test_uses_reference_coordinates_and_edges(self):
        self.assertEqual(layout.hit_test(100, 60).key, 3)
        self.assertEqual(layout.hit_test(68, 40).key, 3)
        self.assertEqual(layout.hit_test(131.99, 87.99).key, 3)
        self.assertIsNone(layout.hit_test(132, 60))
        self.assertEqual(layout.hit_test(570, 60).key, 8)
        self.assertEqual(layout.hit_test(570, 150).key, 14)
        self.assertIsNone(layout.hit_test(5, 5))
        self.assertIsNone(layout.hit_test(300, 425))
        for tile in layout.TILES:
            self.assertIs(layout.hit_test(tile.x + tile.w / 2.0, tile.y + tile.h / 2.0), tile)

    def test_scale_helpers(self):
        self.assertEqual(layout.scaled_size(0.82), (564, 665))
        self.assertEqual(layout.scaled_size(1.0), (688, 811))


class CatalogBindingTests(unittest.TestCase):
    def setUp(self):
        self.catalog = load_catalog()
        self.roles = {spec.role for spec in self.catalog.specs}

    def test_every_one_of_50_firmware_keys_has_a_tile_with_23_bound(self):
        enabled = [tile for tile in layout.TILES if tile.key in {spec.key for spec in self.catalog.specs}]
        self.assertEqual(len(enabled), 23)
        self.assertEqual({tile.key for tile in enabled}, {spec.key for spec in self.catalog.specs})
        for spec in self.catalog.specs:
            tile = layout.TILES_BY_KEY[spec.key]
            self.assertTrue(tile.caption or tile.primary or tile.icon, "KEY%d has no visible legend" % spec.key)
        self.assertEqual(len(layout.TILES) - len(enabled), 27)
        self.assertEqual({tile.key for tile in enabled}, {
            3, 4, 5, 6, 8, 10, 11, 12, 13, 14,
            33, 34, 35, 36, 37, 38, 39, 40, 43, 44, 45, 48, 52,
        })

    def test_hotkeys_cover_exactly_all_twenty_three_roles(self):
        self.assertEqual(set(layout.HOTKEYS.values()), self.roles)
        self.assertEqual(set(layout.HOTKEY_BY_ROLE), self.roles)
        self.assertEqual(len(layout.HOTKEYS), 24)  # Return and KP_Enter both send ok
        self.assertEqual(layout.role_for_hotkey("1"), "digit1")
        for key in "0123456789":
            self.assertEqual(layout.role_for_hotkey(key), "digit" + key)
        self.assertEqual(layout.role_for_hotkey("Up"), "up")
        self.assertEqual(layout.role_for_hotkey("Down"), "down")
        self.assertEqual(layout.role_for_hotkey("Left"), "left")
        self.assertEqual(layout.role_for_hotkey("Right"), "right")
        self.assertEqual(layout.role_for_hotkey("PageUp"), "page_up")
        self.assertEqual(layout.role_for_hotkey("PageDown"), "page_down")
        self.assertEqual(layout.HOTKEY_BY_ROLE["page_up"], "PageUp")
        self.assertEqual(layout.HOTKEY_BY_ROLE["page_down"], "PageDown")
        self.assertEqual(layout.role_for_hotkey("Return"), "ok")
        self.assertEqual(layout.role_for_hotkey("KP_Enter"), "ok")
        self.assertEqual(layout.role_for_hotkey("Escape"), "back")
        self.assertEqual(layout.role_for_hotkey("BackSpace"), "del")
        self.assertEqual(layout.role_for_hotkey("S"), "shift")
        self.assertEqual(layout.role_for_hotkey("A"), "alpha")
        self.assertEqual(layout.role_for_hotkey("C"), "ac")
        self.assertEqual(layout.role_for_hotkey("X"), "exe")
        self.assertIsNone(layout.role_for_hotkey("F5"))
        self.assertIsNone(layout.role_for_hotkey("Tab"))

    def test_describe_tile_marks_23_bound_keys_and_27_clickable_unbound_keys(self):
        self.assertIn("page_up", self.roles)
        self.assertIn("page_down", self.roles)
        for spec in self.catalog.specs:
            tile = layout.TILES_BY_KEY[spec.key]
            tap_hint = layout.describe_tile(tile, spec.role)
            self.assertIn(tile.key_name, tap_hint)
            self.assertIn(spec.role, tap_hint)
            self.assertIn("hotkey " + layout.HOTKEY_BY_ROLE[spec.role], tap_hint)
            self.assertIn("tap or press sends D + U %s" % spec.role, tap_hint)
            self.assertIn("bound key", tap_hint)
            hold_hint = layout.describe_tile(tile, spec.role, hold=True)
            self.assertIn("hold sends D %s" % spec.role, hold_hint)
            self.assertIn("release sends U %s" % spec.role, hold_hint)
        bound_keys = {spec.key for spec in self.catalog.specs}
        unbound = [tile for tile in layout.TILES if tile.key not in bound_keys]
        self.assertEqual(len(unbound), 27)
        self.assertNotIn(8, {tile.key for tile in unbound})
        self.assertNotIn(14, {tile.key for tile in unbound})
        for tile in unbound:
            hint = layout.describe_tile(tile, None)
            self.assertIn(tile.key_name, hint)
            self.assertIn("UNBOUND (role=None)", hint)
            self.assertIn("still clickable", hint)
            self.assertIn("K down + up", hint)
            self.assertIn("HOME_KEY_IGNORED", hint)
            self.assertNotIn("not mapped", hint)
            self.assertNotIn("hotkey", hint)
            hold_hint = layout.describe_tile(tile, None, hold=True)
            self.assertIn("hold sends K down, release sends K up", hold_hint)
            self.assertIn("no UI action", hold_hint)

    def test_page_keys_are_bound_in_offline_descriptions(self):
        for key, role, hotkey in ((8, "page_up", "PageUp"), (14, "page_down", "PageDown")):
            with self.subTest(key=key, role=role):
                tile = layout.TILES_BY_KEY[key]
                self.assertEqual(self.catalog.by_key[key].role, role)
                self.assertIsNone(tile.caption)  # reference art uses only the scroll icons
                self.assertEqual(tile.icon, "double_up" if key == 8 else "double_down")
                hint = layout.describe_tile(tile, role)
                self.assertIn("KEY%d" % key, hint)
                self.assertIn(role, hint)
                self.assertIn("hotkey " + hotkey, hint)
                self.assertIn("tap or press sends D + U %s (bound key)" % role, hint)
                self.assertNotIn("UNBOUND", hint)
                self.assertIn("hold sends D %s" % role, layout.describe_tile(tile, role, hold=True))


if __name__ == "__main__":
    unittest.main()
