"""The GUI catalog must come from the firmware's own keyboard mapping."""
from __future__ import annotations

import pathlib
import unittest

from board_keys import catalog
from board_keys.catalog import CatalogError, catalog_from_module, load_catalog


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.catalog = load_catalog()

    def test_twenty_three_real_roles_derived_from_firmware(self):
        self.assertEqual(self.catalog.roles, (
            "shift", "alpha", "up", "right", "page_up", "back", "left", "down", "ok", "page_down",
            "digit7", "digit8", "digit9", "del", "ac", "digit4", "digit5",
            "digit6", "digit1", "digit2", "digit3", "digit0", "exe",
        ))
        self.assertEqual(len(self.catalog.specs), 23)
        self.assertEqual(len(self.catalog.by_key), 23)
        self.assertEqual(self.catalog.by_role["page_up"].key, 8)
        self.assertEqual(self.catalog.by_role["page_up"].cell, 5)
        self.assertEqual(self.catalog.by_role["page_down"].key, 14)
        self.assertEqual(self.catalog.by_role["page_down"].cell, 11)
        self.assertEqual(self.catalog.physical_by_key[8].role, "page_up")
        self.assertEqual(self.catalog.physical_by_key[14].role, "page_down")
        unbound_keys = {entry.key for entry in self.catalog.unbound}
        self.assertEqual(len(unbound_keys), 27)
        self.assertNotIn(8, unbound_keys)
        self.assertNotIn(14, unbound_keys)
        self.assertEqual(self.catalog.by_role["back"].key, 10)
        self.assertEqual(self.catalog.by_role["back"].cell, 7)
        self.assertEqual(self.catalog.by_role["ok"].key, 13)
        self.assertEqual(self.catalog.by_role["ok"].cell, 10)
        self.assertEqual(self.catalog.by_role["exe"].key, 52)
        self.assertEqual(self.catalog.by_role["exe"].cell, 52)
        self.assertEqual(self.catalog.by_key[43].role, "digit1")
        self.assertEqual(self.catalog.by_key[48].role, "digit0")
        self.assertEqual(self.catalog.by_key[52].role, "exe")

    def test_keymap_text_sorted_by_key_number(self):
        self.assertEqual(self.catalog.expected_keymap_text, (
            "KEY3:shift,KEY4:alpha,KEY5:up,KEY6:right,KEY8:page_up,KEY10:back,"
            "KEY11:left,KEY12:down,KEY13:ok,KEY14:page_down,KEY33:digit7,KEY34:digit8,KEY35:digit9,"
            "KEY36:del,KEY37:ac,KEY38:digit4,KEY39:digit5,KEY40:digit6,"
            "KEY43:digit1,KEY44:digit2,KEY45:digit3,KEY48:digit0,KEY52:exe"
        ))
        self.assertEqual(self.catalog.expected_keymap["KEY3"], "shift")
        self.assertEqual(self.catalog.expected_keymap["KEY52"], "exe")

    def test_spec_keys_and_cells_are_unique(self):
        self.assertEqual(len({s.key for s in self.catalog.specs}), 23)
        self.assertEqual(len({s.cell for s in self.catalog.specs}), 23)
        self.assertTrue(all(isinstance(s.key, int) and isinstance(s.cell, int) for s in self.catalog.specs))

    def test_source_is_the_real_firmware_keyboard_module(self):
        self.assertEqual(self.catalog.source.resolve(), catalog.KEYBOARD_SOURCE.resolve())
        self.assertTrue(self.catalog.source.exists())
        self.assertEqual(self.catalog.source.name, "keyboard.py")

    def test_invalid_firmware_modules_are_rejected(self):
        class Missing:
            pass
        with self.assertRaises(CatalogError):
            catalog_from_module(Missing(), pathlib.Path("x.py"))

        class Dup:
            ROWS = (1,)
            COLS = (2,)
            KEY_ROLES = {3: "ok", 4: "ok"}
            @staticmethod
            def matrix_key(cell):
                return 3 + cell
        with self.assertRaises(CatalogError):
            catalog_from_module(Dup(), pathlib.Path("x.py"))

        class BadCell:
            ROWS = (1,)
            COLS = (2,)
            KEY_ROLES = {3: "ok"}
            @staticmethod
            def matrix_key(cell):
                return None
        with self.assertRaises(CatalogError):
            catalog_from_module(BadCell(), pathlib.Path("x.py"))

    def test_missing_file_raises_catalog_error(self):
        with self.assertRaises(CatalogError):
            load_catalog(pathlib.Path("definitely-not-a-keyboard.py"))


if __name__ == "__main__":
    unittest.main()
