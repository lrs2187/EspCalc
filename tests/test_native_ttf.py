#!/usr/bin/env python3
"""Host contract tests for the real C streaming TrueType reader/rasterizer.

Runs through native_host.TTFFont -> firefly_ttf.c. These tests prove the
format core, coverage/caching and malformed-input behaviour without claiming
on-device SD speed; the board probe separately checks the MicroPython binding.
"""
import hashlib
import io
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import native_host

FONT_DIR = ROOT / "resources" / "fonts" / "EspCalcSans"
FONT_PATHS = {
    "regular": FONT_DIR / "EspCalcSans-Regular.ttf",
    "medium": FONT_DIR / "EspCalcSans-Medium.ttf",
    "bold": FONT_DIR / "EspCalcSans-Bold.ttf",
}


class FailingReader(io.BytesIO):
    def __init__(self, data, fail_on):
        super().__init__(data)
        self.fail_on = fail_on
        self.calls = 0

    def read(self, size=-1):
        self.calls += 1
        if self.calls >= self.fail_on:
            raise OSError("injected storage failure")
        return super().read(size)


class NativeTTFHostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = native_host.HostNativeModule()
        cls.regular = FONT_PATHS["regular"].read_bytes()

    def open_bytes(self, data=None, size=None):
        data = self.regular if data is None else data
        font = self.native.TTFFont(io.BytesIO(data), len(data) if size is None else size)
        self.addCleanup(font.close)
        return font

    def test_metrics_and_representative_glyphs(self):
        font = self.open_bytes()
        self.assertEqual(font.info(), (1000, 1160, -293, 0, 34328, 1))
        expected_advance = {"A": 9, "g": 9, "@": 13, "你": 14, "中": 14, "永": 14}
        for char, advance in expected_advance.items():
            with self.subTest(char=char):
                w, h, xoff, yoff, got_advance, mask = font.glyph(ord(char), 14)
                self.assertTrue(0 < w <= 15 and 0 < h <= 15, (w, h))
                self.assertEqual(len(mask), w * h)
                self.assertEqual(got_advance, advance)
                self.assertLess(yoff, 0)
                self.assertGreaterEqual(xoff, 0)
                self.assertGreater(sum(mask), 0)
                self.assertGreaterEqual(max(mask), 200)
                if char == "A":
                    self.assertEqual(max(mask), 255, "a thick Latin stroke reaches full coverage")
                self.assertTrue(any(0 < value < 255 for value in mask), "anti-aliased edge coverage")

        empty = font.glyph(ord(" "), 14)
        self.assertEqual(empty[:5], (0, 0, 0, 0, 4))
        self.assertEqual(empty[5], b"")

    def test_font_sizes_share_outlines_but_scale_metrics(self):
        font = self.open_bytes()
        advances = []
        heights = []
        for px, expected_space in ((14, 4), (24, 6), (32, 8)):
            self.assertEqual(font.glyph(ord(" "), px)[:5], (0, 0, 0, 0, expected_space))
            glyph = font.glyph(ord("中"), px)
            self.assertTrue(glyph[0] > 0 and glyph[1] > 0)
            self.assertEqual(len(glyph[5]), glyph[0] * glyph[1])
            self.assertGreater(sum(glyph[5]), 0)
            advances.append(glyph[4])
            heights.append(glyph[1])
        self.assertEqual(advances[0] < advances[1] < advances[2], True)
        self.assertEqual(heights[0] < heights[1] < heights[2], True)
        self.assertEqual(advances, [14, 24, 32])
        # Rasterization is deterministic and independent of the font object.
        again = self.open_bytes().glyph(ord("中"), 24)
        self.assertEqual(again, font.glyph(ord("中"), 24))

    def test_trimmed_glyph_mask_is_contiguous_and_preserves_the_outline(self):
        # U+5C3C fits inside a wider raster box.  Returning a pointer into
        # that untrimmed box kept its old row stride while the binding copied
        # width*height bytes, shifting each row and garbling the fifth
        # candidate of the Chinese input for '64' on the board.  The analytic
        # coverage also keeps the faint left anti-aliased column in the tight
        # box instead of dropping it with the 8x8 point sampler.
        font = self.open_bytes()
        glyph = font.glyph(ord("尼"), 16)
        self.assertEqual(glyph[:5], (15, 15, 0, -13, 16))
        self.assertEqual(len(glyph[5]), 15 * 15)
        self.assertEqual(hashlib.sha256(glyph[5]).hexdigest(),
                         "d821c9ae5ee1b95e6f92a9512c0b28e878671facb9e01b7bb4fc251c448227f0")
        # The top loop must retain its hollow center and the lower strokes
        # must stay separated; a stale row stride mixes these bands together.
        rows = [glyph[5][y * 15:(y + 1) * 15] for y in range(15)]
        self.assertTrue(any(rows[0]) and any(rows[-2]))
        self.assertTrue(any(rows[2]) and not any(rows[2][4:10]))
        self.assertNotIn(0, rows[2][2:4] + rows[2][12:14])

    def test_large_digit_edges_use_dense_analytic_coverage(self):
        # The old 8x8 point sampler gave the 32 px counter "0" only 53
        # distinct coverage values (51 partial), which looked stair-stepped.
        # Horizontal overlap on 16 vertical sub-rows must keep many more
        # partial edge values, not merely a different thresholded silhouette.
        font = self.open_bytes()
        w, h, xoff, yoff, advance, mask = font.glyph(ord("0"), 32)
        self.assertEqual((w, h, advance), (16, 25, 18))
        levels = set(mask)
        partial = [value for value in levels if 0 < value < 255]
        self.assertGreaterEqual(len(levels), 70)
        self.assertGreaterEqual(len(partial), 70)
        self.assertGreaterEqual(sum(1 for value in mask if 0 < value < 255), 120)
        self.assertEqual(max(mask), 255)

    def test_cache_hits_clear_and_eviction_keep_masks_valid(self):
        font = self.open_bytes()
        first = font.glyph(ord("中"), 14)
        s1 = font.stats()
        self.assertEqual(s1[0], 1)
        self.assertEqual((s1[1], s1[2], s1[3], s1[4], s1[5]), (0, 0, 1, 1, 0))
        self.assertEqual(s1[6], 1)
        self.assertGreaterEqual(s1[7], len(first[5]))
        self.assertGreater(s1[8], 25, "opening the font already reads its directory")
        self.assertGreater(s1[9], 0)
        self.assertEqual(font.glyph(ord("中"), 14), first)
        s2 = font.stats()
        self.assertEqual(s2[0], 2)
        self.assertEqual(s2[2], 1)
        self.assertEqual(s2[3], 1)
        self.assertEqual((s2[8], s2[9]), (s1[8], s1[9]), "hot glyph does not touch storage")

        self.assertIsNone(font.glyph(0x1f600, 14))
        s3 = font.stats()
        self.assertEqual(s3[1], 1)
        self.assertEqual(s3[2], 1)
        self.assertEqual(s3[4], 1)

        font.clear_cache()
        s4 = font.stats()
        self.assertEqual((s4[6], s4[4]), (0, 1))
        self.assertEqual(font.glyph(ord("中"), 14), first)
        s5 = font.stats()
        self.assertEqual(s5[6], 1)
        self.assertEqual(s5[4], 2)
        self.assertGreater(s5[8], s4[8])

        font.clear_cache()
        for char in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            self.assertIsNotNone(font.glyph(ord(char), 14))
        self.assertEqual(font.stats()[6], 24)
        self.assertEqual(font.stats()[4], 28)
        # 26 distinct entries in a 24-slot cache evict the earliest glyph.
        self.assertEqual(font.glyph(ord("中"), 14), first)
        self.assertEqual(font.stats()[4], 29)

    def test_all_three_weights_open_and_draw(self):
        glyphs = {}
        for key, path in FONT_PATHS.items():
            with self.subTest(weight=key):
                data = path.read_bytes()
                font = self.open_bytes(data)
                info = font.info()
                self.assertEqual(info[:2] + info[3:], (1000, 1160, 0, 34328, 1))
                self.assertLess(info[2], 0)
                glyphs[key] = font.glyph(ord("A"), 14)
                self.assertTrue(sum(glyphs[key][5]) > 0)
                self.assertIsNotNone(font.glyph(ord("永"), 14))
                self.assertEqual(len(glyphs[key][5]), glyphs[key][0] * glyphs[key][1])
        self.assertNotEqual(glyphs["regular"], glyphs["bold"])

    def test_explicit_gid_and_blank_glyphs(self):
        font = self.open_bytes()
        notdef = font.glyph_gid(0, 14)
        self.assertEqual(notdef[:5], (7, 10, 1, -10, 8))
        self.assertEqual(len(notdef[5]), 70)
        self.assertTrue(sum(notdef[5]) > 0)
        # The font's first four glyph indexes include empty glyphs with
        # advances; an empty slice is still a valid glyph, not a failure.
        for gid in (1, 2, 3):
            glyph = font.glyph_gid(gid, 14)
            self.assertEqual((glyph[0], glyph[1]), (0, 0))
            self.assertEqual(glyph[5], b"")
        with self.assertRaises(ValueError):
            font.glyph_gid(65535, 14)

    def test_exhaustive_outline_decode_of_the_regular_font(self):
        font = self.open_bytes()
        self.assertEqual(font.validate_all(), (True, 3349857, 377928, 4294967295))

    def test_fluent_rounded_holes_match_freetype_without_spurious_chords(self):
        # Fluent's near-rectangle holes have several on-curve vertices before
        # a quadratic corner.  Regression for a stale p0 that added a chord
        # from the contour start to the corner (visible slashes in apps).
        icon_font = ROOT / 'resources' / 'fonts' / 'FluentSystemIcons' / 'FluentSystemIcons-Regular.ttf'
        data = icon_font.read_bytes()
        font = self.open_bytes(data)
        self.assertEqual(font.info(), (500, 500, 0, 0, 8800, 1))
        w, h, xoff, yoff, advance, mask = font.glyph(0xF132, 128)
        self.assertEqual((w, h, xoff, yoff, advance), (98, 96, 15, -112, 128))
        try:
            from PIL import Image, ImageDraw, ImageFont
        except ImportError:
            self.skipTest('Pillow is needed for the independent FreeType oracle')
        reference = Image.new('L', (300, 300), 0)
        ImageDraw.Draw(reference).text((80, 40), chr(0xF132),
                                      font=ImageFont.truetype(str(icon_font), 128), fill=255)
        reference = reference.crop(reference.getbbox())
        self.assertEqual(reference.size, (w, h))
        expected = reference.tobytes()
        mae = sum(abs(a - b) for a, b in zip(mask, expected)) / len(expected)
        self.assertLess(mae, 3.0, '8x8 supersampling should closely match FreeType')
        native_ink = {i for i, value in enumerate(mask) if value >= 128}
        ref_ink = {i for i, value in enumerate(expected) if value >= 128}
        iou = len(native_ink & ref_ink) / len(native_ink | ref_ink)
        self.assertGreater(iou, 0.985, 'no extra filled chords inside the holes')

    def test_invalid_fonts_fail_with_value_error_not_crash(self):
        for data, size in ((b"", 1), (b"tiny", 4), (b"OTTO" + bytes(200), 204),
                           (self.regular[:500], 500), (self.regular[:-16], len(self.regular) - 16)):
            with self.subTest(size=size):
                with self.assertRaises(ValueError):
                    self.native.TTFFont(io.BytesIO(data), size)
        for size in (0, -1, 0x80000000, None):
            with self.subTest(argument=size):
                with self.assertRaises(ValueError):
                    self.native.TTFFont(io.BytesIO(self.regular), size)
        reader = FailingReader(self.regular, 3)
        with self.assertRaises(ValueError):
            self.native.TTFFont(reader, len(self.regular))
        self.assertGreaterEqual(reader.calls, 3)

    def test_argument_ranges_and_closed_font_errors(self):
        font = self.open_bytes()
        for char, px in ((-1, 14), (0x110000, 14), (ord("A"), 0), (ord("A"), 129)):
            with self.subTest(char=char, px=px), self.assertRaises(ValueError):
                font.glyph(char, px)
        for gid in (-1, 65536):
            with self.assertRaises(ValueError):
                font.glyph_gid(gid, 14)
        self.assertTrue(callable(font.io_stats))
        font.close()
        font.close()
        for call in (font.info, font.stats, font.io_stats, font.validate_all, font.clear_cache):
            with self.assertRaises(ValueError):
                call()
        with self.assertRaises(ValueError):
            font.glyph(ord("A"), 14)


if __name__ == "__main__":
    unittest.main(verbosity=2)
