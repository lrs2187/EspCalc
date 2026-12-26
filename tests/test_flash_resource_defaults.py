"""Host checks for the Flash-first resource locations and fallback policy."""
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from firefly.core import font as fonts

# core/__init__.py touches board-only display code; load this pure module by path.
_spec = importlib.util.spec_from_file_location("flash_defaults_t9", ROOT / "src" / "core" / "t9.py")
t9 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(t9)


class FlashResourceDefaultsTests(unittest.TestCase):
    def test_font_paths_are_flash_first_and_keep_a_separate_sd_fallback(self):
        self.assertEqual(fonts.TTF_DIR, "/resources/fonts")
        self.assertEqual(fonts.SD_TTF_DIR, "/sd/fonts")
        self.assertEqual(fonts.ICON_TTF_PATH,
                         "/resources/icons/FluentSystemIcons-Regular.ttf")
        self.assertNotEqual(fonts.TTF_DIR, fonts.SD_TTF_DIR)
        self.assertEqual(t9.T9_RESOURCE_DIR, "/resources/t9")
        self.assertEqual(t9.T9_SD_RESOURCE_DIR, "/sd/resources/t9")

    def test_t9_default_resource_dir_uses_flash_when_zh_header_exists(self):
        class FlashReady:
            @staticmethod
            def stat(path):
                if path == "/resources/t9/zh.t9":
                    return object()
                raise OSError(2, "ENOENT")

        with mock.patch.object(t9, "os", FlashReady):
            self.assertEqual(t9.default_resource_dir(), "/resources/t9")

    def test_t9_default_resource_dir_falls_back_to_sd_only_when_flash_missing(self):
        class FlashAbsent:
            @staticmethod
            def stat(path):
                raise OSError(2, "ENOENT")

        with mock.patch.object(t9, "os", FlashAbsent):
            self.assertEqual(t9.default_resource_dir(), "/sd/resources/t9")

    def test_load_lexicon_resolves_default_directory_but_explicit_path_wins(self):
        opened = []

        class StubLexicon:
            language = "zh"

            def __init__(self, path, mode, max_cache_entries):
                opened.append((path, mode, max_cache_entries))

        with mock.patch.object(t9, "T9Lexicon", StubLexicon):
            with mock.patch.object(t9, "default_resource_dir", return_value="/resources/t9"):
                t9.load_lexicon("zh", "initial")
            t9.load_lexicon("zh", "full", base_dir="/sd/resources/t9")
        self.assertEqual(opened, [("/resources/t9/zh.t9", "initial", t9.DEFAULT_CACHE_ENTRIES),
                                  ("/sd/resources/t9/zh.t9", "full", t9.DEFAULT_CACHE_ENTRIES)])


if __name__ == "__main__":
    unittest.main()
