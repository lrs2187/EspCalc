#!/usr/bin/env python3
"""Host tests for the onboard-Flash regular16 common-Han mask table and resolver priority."""
import binascii
import hashlib
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import native_host
from test_ui_host import digest
from firefly_ui import Box, Text, layout_tree, render_tree, theme
from firefly_ui import _assets, fonts
from firefly_ui import surface as surface_backend
from firefly_ui.prebaked import HEADER_FORMAT, RECORD_FORMAT, HEADER_SIZE, RECORD_SIZE, PrebakedFont
from firefly_ui.renderer import measure_text

FONT_DIR = ROOT / "design" / "fonts" / "EspCalcSans"
ASSET = ROOT / "src" / "firefly_ui" / "regular16.bin"


def gb2312_level1():
    chars = []
    for row in range(0xB0, 0xD8):
        for cell in range(0xA1, 0xFF):
            try:
                chars.append(bytes((row, cell)).decode("gb2312"))
            except UnicodeDecodeError:
                pass
    return chars


class PrebakedAssetHostTests(unittest.TestCase):
    def setUp(self):
        self.pb = None

    def tearDown(self):
        if self.pb is not None:
            self.pb.close()

    def test_packed_regular16_flash_asset_is_small_deterministic_and_complete(self):
        blob = ASSET.read_bytes()
        self.assertEqual(len(blob), 512353, "0.49 MiB on internal Flash, not SD or TTF bytes")
        self.assertEqual(hashlib.sha256(blob).hexdigest(),
                         "cb01867020664bd0d729d0e1aa5daea89cbe18281b0448343311063426c19112")
        expected = gb2312_level1()
        self.assertEqual(len(expected), 3755)
        self.assertEqual(len(set(expected)), 3755)
        magic, version, header_size, px, flags, count, index_offset, data_offset, data_bytes, crc = struct.unpack_from(HEADER_FORMAT, blob, 0)
        self.assertEqual((HEADER_SIZE, RECORD_SIZE), (32, 14))
        self.assertEqual((magic, version, header_size, px, flags), (b"FFP1", 1, 32, 16, 1))
        self.assertEqual((count, index_offset, data_offset, data_bytes), (3755, 32, 52602, 459751))
        self.assertEqual((binascii.crc32(blob[data_offset:]) & 0xffffffff), crc)
        self.assertEqual(crc, 4169603352)
        self.assertEqual(data_offset + data_bytes, len(blob))
        cover = sorted(ord(ch) for ch in expected)
        self.assertEqual([struct.unpack_from(RECORD_FORMAT, blob, index_offset + i * RECORD_SIZE)[0]
                          for i in range(count)], cover)
        self.pb = PrebakedFont(str(ASSET))
        pb = self.pb
        self.assertEqual((pb.px, pb.glyph_count, pb.size, pb.data_bytes), (16, 3755, 512353, 459751))
        self.assertEqual((pb.hits, pb.misses, len(pb.cache)), (0, 0, 0))
        for cp in cover:
            glyph = pb.lookup(cp)
            self.assertIsNotNone(glyph, hex(cp))
            width, height, xoff, yoff, advance, mask = glyph
            self.assertEqual(len(mask), width * height, hex(cp))
            self.assertTrue(16 <= width <= 17, (hex(cp), width))
            self.assertTrue(7 <= height <= 17, (hex(cp), height))
            self.assertEqual(advance, 16, hex(cp))
            self.assertTrue(-1 <= xoff <= 0 and 3 <= yoff <= 11, (hex(cp), xoff, yoff))
            self.assertTrue(all(value % 17 == 0 for value in mask), hex(cp))
            self.assertGreater(max(mask), 0, hex(cp))
        self.assertEqual((pb.hits, pb.misses, len(pb.cache)), (0, 3755, 3755))
        zhong = pb.lookup(ord("中"))
        self.assertEqual(pb.lookup(ord("中")), zhong)
        self.assertEqual((pb.hits, pb.misses), (2, 3755))
        self.assertIsNone(pb.lookup(ord("A")))
        self.assertIsNone(pb.lookup(ord("A")))
        self.assertEqual((pb.hits, pb.misses, pb.cache[ord("A")]), (3, 3756, None))
        pb.close()
        pb.close()
        self.assertTrue(pb.closed)
        self.assertIsNone(pb.lookup(ord("中")))
        self.assertEqual((pb.data, len(pb.cache)), (b"", 0))
        self.pb = None

    def test_corrupt_wrong_size_or_missing_asset_is_rejected_without_installing(self):
        fonts.uninstall_prebaked_fonts()
        original = ASSET.read_bytes()
        with tempfile.TemporaryDirectory(prefix="firefly-bad-baked-") as temporary:
            corrupt = Path(temporary) / "regular16.bin"
            blob = bytearray(original)
            blob[-1] ^= 1
            corrupt.write_bytes(blob)
            with self.assertRaisesRegex(ValueError, "checksum"):
                fonts.install_prebaked_fonts(str(corrupt))
            self.assertIsNone(fonts.get_prebaked_font())
            blob = bytearray(original)
            struct.pack_into("<H", blob, 8, 14)
            corrupt.write_bytes(blob)
            with self.assertRaisesRegex(ValueError, "layout is not regular16 packed4"):
                fonts.install_prebaked_fonts(str(corrupt))
            self.assertIsNone(fonts.get_prebaked_font())
            with self.assertRaises(OSError):
                fonts.install_prebaked_fonts(str(Path(temporary) / "absent.bin"))
            self.assertIsNone(fonts.get_prebaked_font())
        self.assertEqual(fonts.install_prebaked_fonts(str(ASSET)).glyph_count, 3755)
        self.assertIsNotNone(fonts.get_prebaked_font())
        fonts.uninstall_prebaked_fonts()
        self.assertIsNone(fonts.get_prebaked_font())


class PrebakedNativeRenderHostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = native_host.HostNativeModule()

    def setUp(self):
        fonts.uninstall_prebaked_fonts()
        fonts.uninstall_ttf_fonts()
        self.saved_backend = surface_backend._native
        surface_backend._native = self.native
        self.runtime = fonts.install_ttf_fonts(str(FONT_DIR), backend=self.native)
        self.pb = fonts.install_prebaked_fonts(str(ASSET))
        self.face = self.runtime.faces["regular"]
        self.nativefont = self.face.font

    def tearDown(self):
        fonts.uninstall_prebaked_fonts()
        fonts.uninstall_ttf_fonts()
        surface_backend._native = self.saved_backend

    def test_prebaked_only_regular16_frame_never_enters_ttf_even_when_cold(self):
        text = "汉语言地理"
        for char in text:
            self.assertNotIn(char, _assets.FONTS["regular16"], "use glyphs outside the old baked subset")
            self.assertIsNotNone(self.pb.lookup(ord(char)))
        self.pb.close()
        self.pb = fonts.install_prebaked_fonts(str(ASSET))
        root = Box(width=300, height=40, padding=4, background=theme.BACKGROUND,
                   children=[Text(text, font="regular16", color=theme.ON_SURFACE)])
        before_c = self.nativefont.stats()
        before_io = self.nativefont.io_stats()
        before_rt = (self.runtime.hits, self.runtime.misses)
        before_render = self.native.render_calls
        cold = render_tree(root, 320, 240)
        self.assertEqual(digest(cold), "27149cc08278c2bede56e6c1609b7724940af5cd18b966bab695897760b2ca86")
        self.assertEqual(len(bytes(cold.pixels)), 320 * 240 * 2)
        self.assertEqual((self.pb.hits, self.pb.misses, len(self.pb.cache)), (0, 5, 5))
        self.assertEqual(self.nativefont.stats(), before_c, "cold 16px Han frame did not call C TTF")
        self.assertEqual(self.nativefont.io_stats(), before_io)
        self.assertEqual((self.runtime.hits, self.runtime.misses), before_rt)
        self.assertEqual(self.native.render_calls, before_render + 1)
        self.assertEqual(measure_text(text, "regular16"), 80)
        warm = render_tree(root, 320, 240)
        self.assertEqual(bytes(warm.pixels), bytes(cold.pixels))
        self.assertEqual((self.pb.hits, self.pb.misses), (10, 5), "five measure_text hits plus five warm render hits")
        self.assertEqual(self.nativefont.stats(), before_c)
        self.assertEqual(self.nativefont.io_stats(), before_io)
        self.assertEqual((self.runtime.hits, self.runtime.misses), before_rt)

    def test_baked_then_flash_then_ttf_resolution_and_bounded_scope(self):
        before = self.nativefont.stats()
        # Old baked masks still win and do not even consult the Flash cache.
        before_pb = (self.pb.hits, self.pb.misses)
        self.assertIs(fonts.resolve_glyph("regular16", "A"), _assets.FONTS["regular16"]["A"])
        self.assertEqual((self.pb.hits, self.pb.misses), before_pb)
        # Common regular16 Han comes from Flash with the same engine tuple shape.
        raw = self.pb.lookup(ord("永"))
        self.assertEqual(fonts.resolve_glyph("regular16", "永"), raw)
        self.assertEqual(self.nativefont.stats(), before)
        # The single prebake is deliberately regular16 only: other sizes use TTF.
        misses_before = self.runtime.misses
        for other_font in ("regular14", "regular24", "regular32"):
            fonts.resolve_glyph(other_font, "永")
        misses_after_sizes = self.runtime.misses
        self.assertGreater(misses_after_sizes, misses_before)
        self.assertEqual(self.pb.misses, 1, "other sizes never consult the regular16 table")
        # A Han outside GB2312 level 1, or punctuation absent from the table,
        # falls through to the trimmed TTF at the same size.
        self.assertIsNone(self.pb.lookup(ord("渲")))
        self.assertEqual(self.pb.misses, 2)
        missing_from_table = fonts.resolve_glyph("regular16", "渲")
        self.assertEqual(missing_from_table, self.runtime.glyph("regular16", "渲"))
        self.assertEqual(missing_from_table[4], 16)
        self.assertEqual(self.runtime.misses, misses_after_sizes + 1)
        self.assertEqual(self.pb.misses, 2, "TTF fallback did not re-enter the prebake")
        # Removing just the Flash layer falls back to TTF for 永 at 16px.
        fonts.uninstall_prebaked_fonts()
        before = self.nativefont.stats()
        fallback = fonts.resolve_glyph("regular16", "永")
        self.assertEqual(self.nativefont.stats()[0], before[0] + 1)
        self.assertEqual(fallback[:2], (16, 16))
        self.assertEqual(fallback[4], 16)
        self.assertGreater(max(fallback[5]), 0)
        self.assertEqual(measure_text("A中", "regular16"), measure_text("A", "regular16") + 16)

    def test_mixed_chinese_frame_preserves_native_pixels_layout_and_cache_behavior(self):
        text = "汉语言地理"
        root = Box(width=300, height=160, padding=8, gap=2, direction="vertical",
                   background=theme.BACKGROUND, children=[
                       Text(text, font="regular16", color=theme.ON_SURFACE),
                       Text("永字算法", font="regular24", color=theme.ON_SURFACE),
                       Text("完整字库ABC永", font="regular32", color=theme.PRIMARY),
                   ])
        pure_root = Box(width=300, height=40, padding=4, background=theme.BACKGROUND,
                        children=[Text(text, font="regular16", color=theme.ON_SURFACE)])
        render_tree(pure_root, 320, 240)
        render_tree(pure_root, 320, 240)
        self.assertEqual((self.runtime.hits, self.runtime.misses), (0, 0))
        self.assertEqual((self.pb.hits, self.pb.misses), (5, 5), "second pure-frame hit each of the five Flash glyphs")
        before_native_render = self.native.render_calls
        before_rt = (self.runtime.hits, self.runtime.misses)
        before_pb = (self.pb.hits, self.pb.misses)
        cold = render_tree(root, 320, 240)
        after_cold = self.nativefont.stats()
        after_cold_io = self.nativefont.io_stats()
        self.assertEqual(digest(cold), "a1e0c7313802af694de2d5d37949e90d6591f4fff313aa91f9475f270f03d753")
        self.assertEqual(after_cold[:7], (11, 0, 0, 11, 11, 0, 11))
        self.assertEqual((after_cold_io[0] > 0, after_cold_io[1] > 0), (True, True))
        # The 16px line uses the five prebaked glyphs; the two larger lines use TTF.
        self.assertEqual((self.runtime.hits - before_rt[0], self.runtime.misses - before_rt[1]), (0, 11))
        self.assertEqual(self.pb.misses - before_pb[1], 0, "all mixed-frame regular16 Han were prebaked")
        self.assertGreater(self.pb.hits - before_pb[0], 0)
        self.assertEqual(self.native.render_calls, before_native_render + 1)
        self.assertEqual(len(bytes(cold.pixels)), 153600)
        self.assertEqual(self.native.layout_calls, 0)
        # The pure Python renderer consumes the exact same Flash/TTF tuples.
        surface_backend._native = None
        pure = render_tree(root, 320, 240)
        surface_backend._native = self.native
        self.assertEqual(bytes(pure.pixels), bytes(cold.pixels))
        self.assertEqual(self.nativefont.stats(), after_cold)
        self.assertEqual(self.nativefont.io_stats(), after_cold_io)
        before_warm_rt = (self.runtime.hits, self.runtime.misses)
        before_warm_pb = (self.pb.hits, self.pb.misses)
        warm = render_tree(root, 320, 240)
        self.assertEqual(bytes(warm.pixels), bytes(cold.pixels))
        self.assertEqual(digest(warm), digest(cold))
        self.assertEqual(self.nativefont.stats(), after_cold, "warm frame makes zero native TTF calls")
        self.assertEqual(self.nativefont.io_stats(), after_cold_io)
        self.assertEqual(self.runtime.misses, before_warm_rt[1])
        self.assertGreater(self.runtime.hits, before_warm_rt[0])
        self.assertEqual(self.pb.misses, before_warm_pb[1])
        self.assertGreater(self.pb.hits, before_warm_pb[0])
        native_tree = layout_tree(root, 300, 160)
        self.assertEqual([(c.x, c.y, c.width, c.height) for c in native_tree.children],
                         [(8, 8, 80, 23), (8, 33, 96, 33), (8, 68, 221, 42)])
        self.assertEqual(self.nativefont.stats(), after_cold)
        self.assertEqual(self.nativefont.io_stats(), after_cold_io)
        self.assertEqual(measure_text("永", "regular16"), 16)
        self.assertEqual(self.nativefont.stats(), after_cold)
        # Missing/removal of the Flash layer never affects the old baked UI.
        fonts.uninstall_prebaked_fonts()
        fallback = render_tree(Box(width=40, height=30, background=theme.BACKGROUND,
                                   children=[Text("OK", font="regular14", color=theme.ON_SURFACE)]), 40, 30)
        self.assertEqual(len(bytes(fallback.pixels)), 2400)
        self.assertGreater(len(set(bytes(fallback.pixels))), 2)


if __name__ == "__main__":
    unittest.main()
