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
sys.path.insert(0, str(ROOT / 'src'))

from firefly.core import font as fonts  # noqa: E402
from firefly.core.prebaked import HEADER_FORMAT, RECORD_FORMAT, HEADER_SIZE, RECORD_SIZE, PrebakedFont  # noqa: E402

ASSET = ROOT / 'src' / 'firefly' / 'core' / 'regular16.bin'


def gb2312_level1():
    chars = []
    for row in range(0xB0, 0xD8):
        for cell in range(0xA1, 0xFF):
            try:
                chars.append(bytes((row, cell)).decode('gb2312'))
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


if __name__ == '__main__':
    unittest.main(verbosity=2)
