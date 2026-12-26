#!/usr/bin/env python3
"""Host tests for baked masks, trimmed TTF loading, glyph fallback, and bounded caches."""
import shutil
import sys
import tempfile
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "src"))
import native_host
from firefly.core import assets as _assets
from firefly.core import font as fonts
from firefly.core.font import measure_text

FONT_DIR = ROOT / "resources" / "fonts" / "EspCalcSans"


def baked_width(text, font):
    return sum(_assets.FONTS[font][ch][4] for ch in text)


class MissingGlyphFont:
    def __init__(self, backend):
        self.backend = backend
        self.closed = False
        self.calls = 0

    def info(self):
        return (1000, 1160, -293, 0, 34328, 1)

    def glyph(self, codepoint, px):
        self.calls += 1
        return (8, 10, 0, -10, 9, bytes([40] * 80))

    def close(self):
        self.closed = True


class FailingGlyphFont(MissingGlyphFont):
    def glyph(self, codepoint, px):
        self.calls += 1
        raise OSError("injected storage failure")


class FakeBackend:
    def __init__(self, font_class):
        self.font_class = font_class
        self.fonts = []

    def TTFFont(self, stream, size):
        font = self.font_class(self)
        self.fonts.append(font)
        return font


class FontRuntimeHostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = native_host.HostNativeModule()

    def setUp(self):
        fonts.uninstall_ttf_fonts()
        self.runtime = None

    def tearDown(self):
        fonts.uninstall_ttf_fonts()
        if self.runtime is not None:
            self.runtime.close()

    def real_runtime(self, **kwargs):
        self.runtime = fonts.install_ttf_fonts(str(FONT_DIR), backend=self.native, **kwargs)
        return self.runtime

    def test_default_and_missing_assets_keep_baked_fallback(self):
        self.assertEqual(measure_text("中", "regular24"), baked_width("中", "regular24"))
        with self.assertRaisesRegex(ValueError, "TTF runtime is not installed"):
            measure_text("\u6c38", "regular14")
        temporary = tempfile.mkdtemp(prefix="firefly-no-font-")
        try:
            runtime = fonts.install_ttf_fonts(temporary, backend=self.native)
            self.runtime = runtime
            self.assertEqual(runtime.faces, {})
            self.assertFalse(runtime.available)
            self.assertEqual(len(runtime.diagnostics), 1)
            self.assertIn("TTF_FONT_UNAVAILABLE weight=regular", runtime.diagnostics[0])
            self.assertEqual(measure_text("中", "regular24"), baked_width("中", "regular24"))
            with self.assertRaisesRegex(ValueError, "TTF runtime unavailable"):
                measure_text("\u6c38", "regular14")
        finally:
            fonts.uninstall_ttf_fonts()
            shutil.rmtree(temporary)

    def test_malformed_font_does_not_break_baked_text(self):
        temporary = tempfile.mkdtemp(prefix="firefly-bad-font-")
        try:
            (Path(temporary) / "EspCalcSans-Regular.ttf").write_bytes(b"not a usable font")
            runtime = fonts.install_ttf_fonts(temporary, backend=self.native)
            self.runtime = runtime
            self.assertFalse(runtime.available)
            self.assertIn("TTF_FONT_UNAVAILABLE weight=regular", runtime.diagnostics[0])
            self.assertIn("TrueType open failed", runtime.diagnostics[0])
            self.assertEqual(measure_text("中", "regular24") > 0, True)
            with self.assertRaisesRegex(ValueError, "TTF runtime unavailable"):
                measure_text("\u6c38", "regular14")
        finally:
            fonts.uninstall_ttf_fonts()
            shutil.rmtree(temporary)

    def test_real_ttf_advances_mixed_text_and_placement(self):
        runtime = self.real_runtime()
        self.assertTrue(runtime.available)
        self.assertEqual(len(runtime.faces), 1)
        self.assertEqual(runtime.diagnostics, [
            "TTF_FONT_READY weight=regular file=%s bytes=10742764 glyphs=34328 sizes=14,16,24,32"
            % (str(FONT_DIR).rstrip("/") + "/EspCalcSans-Regular.ttf"),
        ])
        face = runtime.faces["regular"]
        for font, px in (("regular14", 14), ("regular24", 24), ("regular32", 32)):
            with self.subTest(font=font):
                before = face.font.stats()
                glyph = fonts.resolve_glyph(font, "\u6c38")
                with open(FONT_DIR / "EspCalcSans-Regular.ttf", "rb") as stream:
                    probe = self.native.TTFFont(stream, 10742764)
                    try:
                        raw = probe.glyph(ord("\u6c38"), px)
                    finally:
                        probe.close()
                self.assertEqual(glyph[:3], raw[:3])
                self.assertEqual(glyph[4:], raw[4:])
                self.assertEqual(glyph[3], raw[3] + face.baseline[px] - _assets.FONT_METRICS[font][1])
                self.assertEqual(glyph[4], px)
                self.assertEqual(measure_text("\u6c38" * 3, font), 3 * px)
                self.assertGreater(face.font.stats()[0], before[0])
        # Baked glyph objects win without entering the C font at all.
        before = face.font.stats()
        self.assertIs(fonts.resolve_glyph("regular14", "A"), _assets.FONTS["regular14"]["A"])
        self.assertEqual(face.font.stats(), before)
        self.assertEqual(face.font.info(), (1000, 1160, -293, 0, 34328, 1))

    def test_runtime_python_cache_avoids_native_calls_and_evicts_lru(self):
        runtime = self.real_runtime(max_cache_entries=2, max_cache_bytes=10000000)
        face = runtime.faces["regular"]
        before = face.font.stats()
        first = fonts.resolve_glyph("regular14", "\u6c38")
        after_first = face.font.stats()
        self.assertEqual((after_first[0], after_first[2], after_first[3]), (1, 0, 1))
        again = fonts.resolve_glyph("regular14", "\u6c38")
        self.assertEqual(first, again)
        self.assertEqual(face.font.stats(), after_first)
        self.assertEqual((runtime.hits, runtime.misses), (1, 1))
        fonts.resolve_glyph("regular24", "\u6c38")
        self.assertEqual(face.font.stats()[0], 2, "a new px size reaches C")
        self.assertEqual((face.font.stats()[2], face.font.stats()[3], face.font.stats()[4]), (0, 2, 2))
        # Touch regular14 永 so regular24 永 is now least recently used.
        fonts.resolve_glyph("regular14", "\u6c38")
        fonts.resolve_glyph("regular14", "\u4e16")
        self.assertEqual(runtime.evictions, 1)
        self.assertEqual(runtime.cache_entries, 2)
        self.assertIn(("regular", 14, ord("\u6c38")), runtime.cache)
        self.assertIn(("regular", 14, ord("\u4e16")), runtime.cache)
        self.assertNotIn(("regular", 24, ord("\u6c38")), runtime.cache)
        self.assertEqual(runtime.cache_bytes, len(first[5]) + len(runtime.cache[("regular", 14, ord("\u4e16"))][5]))
        # An unmapped codepoint is rejected without inventing a .notdef glyph.
        before = face.font.stats()
        with self.assertRaisesRegex(ValueError, "not mapped by the TTF"):
            fonts.resolve_glyph("regular14", "\U00020000")
        self.assertEqual(runtime.missing, 1)
        self.assertEqual(runtime.misses, 3)
        self.assertEqual(face.font.stats()[1], before[1] + 1)

    def test_stream_failure_is_diagnostic_and_never_escapes(self):
        temporary = tempfile.mkdtemp(prefix="firefly-io-font-")
        try:
            (Path(temporary) / "EspCalcSans-Regular.ttf").write_bytes(b"fake stream for injected backend")
            backend = FakeBackend(FailingGlyphFont)
            runtime = fonts.install_ttf_fonts(temporary, backend=backend)
            self.runtime = runtime
            self.assertTrue(runtime.available)
            self.assertIn("TTF_FONT_READY weight=regular", runtime.diagnostics[0])
            before = backend.fonts[0].calls
            for attempt in range(2):
                with self.assertRaisesRegex(ValueError, "injected storage failure"):
                    measure_text("\u6c38", "regular14")
                self.assertEqual(runtime.io_errors, attempt + 1)
                self.assertEqual(backend.fonts[0].calls, before + attempt + 1)
            self.assertEqual(measure_text("EspCalc", "regular14") > 0, True)
            self.assertEqual(fonts.uninstall_ttf_fonts(), runtime)
            self.runtime = None
            self.assertTrue(runtime.closed)
            self.assertTrue(backend.fonts[0].closed)
            with self.assertRaisesRegex(ValueError, "TTF runtime is not installed"):
                measure_text("\u6c38", "regular14")
        finally:
            fonts.uninstall_ttf_fonts()
            shutil.rmtree(temporary)



if __name__ == "__main__":
    unittest.main()
