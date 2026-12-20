#!/usr/bin/env python3
"""Host integration tests: baked masks + on-demand full TTF through native layout/render."""
import hashlib
import shutil
import sys
import tempfile
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import native_host
from test_ui_host import digest
from firefly_ui import Box, Text, layout_tree, render_tree, theme
from firefly_ui import _assets, fonts
from firefly_ui.renderer import measure_text
from firefly_ui import surface as surface_backend

FONT_DIR = ROOT / "design" / "fonts" / "EspCalcSans"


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
        self.saved_backend = surface_backend._native
        self.runtime = None

    def tearDown(self):
        fonts.uninstall_ttf_fonts()
        surface_backend._native = self.saved_backend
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


class ChineseNativeRenderHostTests(unittest.TestCase):
    def setUp(self):
        self.saved_backend = surface_backend._native
        self.native = native_host.HostNativeModule()
        surface_backend._native = self.native
        self.runtime = fonts.install_ttf_fonts(str(FONT_DIR), backend=self.native)

    def tearDown(self):
        fonts.uninstall_ttf_fonts()
        surface_backend._native = self.saved_backend

    def tree(self):
        return Box(width=300, height=160, padding=8, gap=2, direction="vertical",
                   background=theme.BACKGROUND, children=[
                       Text("\u6c38\u5b57\u7b97\u6cd5\u4f60\u597d\u4e16\u754c", font="regular24", color=theme.ON_SURFACE),
                       Text("\u5b8c\u6574\u5b57\u5e93ABC\u6c38", font="regular32", color=theme.PRIMARY),
                       Text("\u4e16\u754c\uff0cEspCalc\u3002", font="regular14", color=theme.ON_SURFACE),
                   ])

    def test_ttf_native_layout_uses_real_advances_and_clips_to_tree(self):
        root = self.tree()
        native = layout_tree(root, 300, 160)
        self.assertEqual((native.x, native.y, native.width, native.height), (0, 0, 300, 160))
        first, second, third = native.children
        self.assertEqual((first.x, first.y, first.width, first.height), (8, 8, 192, 33))
        self.assertEqual((second.x, second.y, second.width, second.height),
                         (8, 43, measure_text(second.node.content, "regular32"), 42))
        self.assertEqual((third.x, third.y), (8, 87))
        self.assertEqual((third.width, third.height),
                         (measure_text(third.node.content, "regular14"), 20))
        self.assertEqual(measure_text("\u6c38\u5b57\u7b97\u6cd5\u4f60\u597d\u4e16\u754c", "regular24"), 192)
        self.assertEqual(measure_text("\u4e16\u754c\uff0cEspCalc\u3002", "regular14"), third.width)

    def test_native_and_pure_render_match_warm_frames_and_zero_io(self):
        root = self.tree()
        native = render_tree(root, 320, 240)
        face = self.runtime.faces["regular"]
        after_cold = face.font.stats()
        after_cold_io = face.font.io_stats()
        self.assertGreater(after_cold[4], 0)
        self.assertGreater(after_cold_io[1], 0)
        self.assertEqual((self.native.render_calls, self.native.layout_calls), (1, 0))
        cold_hits, cold_misses = self.runtime.hits, self.runtime.misses
        self.assertEqual(cold_hits, 0)
        self.assertEqual(cold_misses, after_cold[0])
        self.assertEqual(self.runtime.io_errors, 0)
        self.assertEqual(len(bytes(native.pixels)), 320 * 240 * 2)
        surface_backend._native = None
        pure = render_tree(root, 320, 240)
        self.assertEqual(bytes(native.pixels), bytes(pure.pixels))
        surface_backend._native = self.native
        warm = render_tree(root, 320, 240)
        self.assertEqual(bytes(native.pixels), bytes(warm.pixels))
        self.assertEqual(face.font.stats(), after_cold, "whole second frame hits Python cache, no raster or C font read")
        self.assertEqual(face.font.io_stats(), after_cold_io)
        self.assertEqual(self.runtime.misses, cold_misses)
        self.assertGreater(self.runtime.hits, cold_hits)
        self.assertEqual(self.runtime.io_errors, 0)
        self.assertEqual((self.native.render_calls, self.native.layout_calls), (2, 0))
        self.assertGreater(len(set(bytes(native.pixels))), 2)
        ink = bytes(native.pixels).count((theme.PRIMARY & 0xffff).to_bytes(2, "big"))
        self.assertGreater(ink, 0)
        self.assertEqual(digest(native),
                         "97e82a949448e63aadeab298c048fbf5779726ce665136373b0218d4c51f41c7")
        self.assertEqual(len(bytes(native.pixels)), 153600)

    def test_missing_ttf_rejects_only_unbaked_text_without_breaking_old_ui(self):
        fonts.uninstall_ttf_fonts()
        with self.assertRaisesRegex(ValueError, "baked subset only"):
            render_tree(self.tree(), 320, 240)
        fallback = render_tree(Box(width=40, height=30, background=theme.BACKGROUND,
                                   children=[Text("OK", font="regular14", color=theme.ON_SURFACE)]), 40, 30)
        self.assertEqual(len(bytes(fallback.pixels)), 40 * 30 * 2)


if __name__ == "__main__":
    unittest.main()
