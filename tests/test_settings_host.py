#!/usr/bin/env python3
"""Host tests for the settings store and main-menu field persistence."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from settings import (DEFAULT_SETTINGS, FLASH_SETTINGS_PATH, MENU_FIELD_KEY,
                      SD_SETTINGS_PATH, SETTINGS_VERSION, SettingsStore)
from views.menu import MenuView


def document(value, version=SETTINGS_VERSION):
    return json.dumps({'version': version, 'data': {MENU_FIELD_KEY: value}})


class SettingsStoreTests(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        self.sd = root / 'sd' / 'settings.json'
        self.flash = root / 'flash' / 'settings.json'
        self.sd.parent.mkdir()
        self.flash.parent.mkdir()
        self.store = self.make_store()

    def make_store(self, sd=None, flash=None):
        return SettingsStore(
            sd_path=str(self.sd if sd is None else sd),
            flash_path=str(self.flash if flash is None else flash))

    def test_defaults_and_paths(self):
        self.assertEqual((SD_SETTINGS_PATH, FLASH_SETTINGS_PATH),
                         ('/sd/settings.json', '/settings.json'))
        self.assertEqual(DEFAULT_SETTINGS, {MENU_FIELD_KEY: 'Text'})
        self.assertEqual(self.store.load(), DEFAULT_SETTINGS)
        self.assertEqual(self.store.source, 'default')
        self.assertIn('sd', self.store.error)
        self.assertIn('flash', self.store.error)

    def test_save_prefers_sd_and_writes_versioned_json(self):
        source, error = self.store.save({MENU_FIELD_KEY: 'hello'})
        self.assertEqual((source, error), ('sd', None))
        raw = self.sd.read_text()
        self.assertEqual(json.loads(raw),
                         {'version': 1, 'data': {MENU_FIELD_KEY: 'hello'}})
        self.assertNotIn('"v"', raw)
        self.assertFalse(self.flash.exists())
        self.assertEqual(sorted(p.name for p in self.sd.parent.iterdir()),
                         ['settings.json'])
        fresh = self.make_store()
        self.assertEqual(fresh.load(), {MENU_FIELD_KEY: 'hello'})
        self.assertEqual(fresh.source, 'sd')

    def test_sd_wins_over_flash_and_external_edits_are_honored(self):
        self.flash.write_text(document('flash'))
        self.sd.write_text(document('sd'))
        loaded = self.store.load()
        self.assertEqual(loaded[MENU_FIELD_KEY], 'sd')
        self.assertEqual(self.store.source, 'sd')
        # Every load reads SD again; an external edit needs no revision bump.
        self.sd.write_text(document('external'))
        loaded = self.store.load()
        self.assertEqual(loaded[MENU_FIELD_KEY], 'external')
        self.assertEqual(self.store.source, 'sd')
        self.assertEqual(json.loads(self.flash.read_text())['data'][MENU_FIELD_KEY],
                         'flash')

    def test_load_falls_back_from_bad_sd_to_flash_then_defaults(self):
        self.flash.write_text(document('from-flash'))
        self.sd.write_text('{not json')
        self.assertEqual(self.store.load()[MENU_FIELD_KEY], 'from-flash')
        self.assertEqual(self.store.source, 'flash')
        self.flash.write_text(json.dumps({'v': 1, 'data': {MENU_FIELD_KEY: 'legacy'}}))
        self.assertEqual(self.store.load(), DEFAULT_SETTINGS)
        self.assertEqual(self.store.source, 'default')
        self.flash.write_text(document('future', version=SETTINGS_VERSION + 1))
        self.assertEqual(self.store.load(), DEFAULT_SETTINGS)
        self.assertEqual(self.store.source, 'default')
        self.flash.write_text(json.dumps({'version': 1, 'data': []}))
        self.assertEqual(self.store.load(), DEFAULT_SETTINGS)
        self.sd.unlink()
        self.flash.write_text(document('flash-ok'))
        self.assertEqual(self.store.load()[MENU_FIELD_KEY], 'flash-ok')
        self.assertEqual(self.store.source, 'flash')

    def test_save_falls_back_to_flash_when_sd_is_unwritable(self):
        missing = self.sd.parent / 'absent' / 'settings.json'
        store = self.make_store(sd=missing)
        source, error = store.save({MENU_FIELD_KEY: 'fallback'})
        self.assertEqual((source, error), ('flash', None))
        self.assertFalse(missing.parent.exists())
        self.assertEqual(json.loads(self.flash.read_text()),
                         {'version': 1, 'data': {MENU_FIELD_KEY: 'fallback'}})
        fresh = self.make_store(sd=missing)
        self.assertEqual(fresh.load()[MENU_FIELD_KEY], 'fallback')
        self.assertEqual(fresh.source, 'flash')

    def test_leftover_tmp_recovers_value_when_live_file_is_missing_or_bad(self):
        tmp = self.sd.parent / (self.sd.name + '.tmp')
        tmp.write_text(document('recovered'))
        fresh = self.make_store()
        self.assertEqual(fresh.load()[MENU_FIELD_KEY], 'recovered')
        self.assertEqual(fresh.source, 'sd')
        self.sd.write_text('{broken')
        fresh = self.make_store()
        self.assertEqual(fresh.load()[MENU_FIELD_KEY], 'recovered')
        self.assertEqual(fresh.source, 'sd')
        self.store.save({MENU_FIELD_KEY: 'committed'})
        self.assertEqual(sorted(p.name for p in self.sd.parent.iterdir()),
                         ['settings.json'])
        self.assertEqual(json.loads(self.sd.read_text())['data'][MENU_FIELD_KEY],
                         'committed')

    def test_save_replaces_atomically_and_leaves_no_tmp(self):
        self.assertEqual(self.store.save({MENU_FIELD_KEY: 'first'}), ('sd', None))
        self.assertEqual(self.store.save({MENU_FIELD_KEY: 'second'}), ('sd', None))
        self.assertEqual(json.loads(self.sd.read_text())['data'][MENU_FIELD_KEY],
                         'second')
        self.assertEqual(sorted(p.name for p in self.sd.parent.iterdir()),
                         ['settings.json'])

    def test_failed_save_keeps_previous_file_and_reports_both_locations(self):
        self.store.save({MENU_FIELD_KEY: 'good'})
        source, error = self.store.save({MENU_FIELD_KEY: object()})
        self.assertIsNone(source)
        self.assertIn('sd', error)
        self.assertIn('flash', error)
        self.assertEqual(json.loads(self.sd.read_text())['data'][MENU_FIELD_KEY],
                         'good')
        self.assertEqual(sorted(p.name for p in self.sd.parent.iterdir()),
                         ['settings.json'])


class MenuFieldSettingsTests(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        self.flash = root / 'flash' / 'settings.json'
        self.flash.parent.mkdir()
        self.missing_sd = root / 'absent' / 'settings.json'

    def make_store(self, sd=None):
        return SettingsStore(
            sd_path=str(self.missing_sd if sd is None else sd),
            flash_path=str(self.flash))

    def test_menu_uses_defaults_without_storage_and_rejects_bad_settings(self):
        menu = MenuView()
        self.addCleanup(menu.dispose)
        self.assertEqual(menu.field.value.value, 'Text')
        menu._commit_field('memory-only')
        self.assertEqual(menu.field_value, 'memory-only')
        self.assertIsNone(menu.save_result)
        with self.assertRaises(TypeError):
            MenuView(settings=object())

    def test_menu_loads_stored_value_on_open_and_saves_on_commit(self):
        menu = MenuView(settings=self.make_store())
        self.addCleanup(menu.dispose)
        self.assertEqual(menu.field_value, 'Text')
        self.assertEqual(menu.field.value.value, 'Text')
        self.assertEqual(menu.settings_source, 'default')
        menu._commit_field('Stored value')
        self.assertEqual(menu.save_result, ('flash', None))
        self.assertEqual(menu.settings_source, 'flash')
        self.assertEqual(menu.field_value, 'Stored value')
        self.assertEqual(menu.field.value.value, 'Stored value')
        self.assertEqual(json.loads(self.flash.read_text()),
                         {'version': 1, 'data': {MENU_FIELD_KEY: 'Stored value'}})
        reopened = MenuView(settings=self.make_store())
        self.addCleanup(reopened.dispose)
        self.assertEqual(reopened.field_value, 'Stored value')
        self.assertEqual(reopened.field.value.value, 'Stored value')
        self.assertEqual(reopened.settings_source, 'flash')

    def test_menu_commit_prefers_sd_and_preserves_other_keys(self):
        sd = self.flash.parent.parent / 'sd' / 'settings.json'
        sd.parent.mkdir()
        sd.write_text(json.dumps({'version': 1, 'data': {
            'other': 42, MENU_FIELD_KEY: 'before'}}))
        menu = MenuView(settings=self.make_store(sd=sd))
        self.addCleanup(menu.dispose)
        self.assertEqual(menu.field_value, 'before')
        self.assertEqual(menu.settings_source, 'sd')
        menu._commit_field('after')
        self.assertEqual(menu.save_result, ('sd', None))
        self.assertEqual(json.loads(sd.read_text())['data'],
                         {'other': 42, MENU_FIELD_KEY: 'after'})
        self.assertFalse(self.flash.exists())


if __name__ == '__main__':
    unittest.main()
