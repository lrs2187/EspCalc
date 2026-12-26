"""Compact on-board Flash masks for regular16 common Han text.

The table is read into one bytes object once; it is not a font parser and it
does not touch SD.  Its packed 4-bit masks are expanded lazily, cached as
ordinary engine glyph tuples, and superseded by the small old baked subset.
Any character outside this table goes through the ordinary fallback chain
(old baked masks, then the full streaming TTF on SD).
"""
import binascii
import struct

MAGIC = b"FFP1"
VERSION = 1
PIXEL_SIZE = 16
FLAGS = 1
# MicroPython exposes struct format functions, not CPython's Struct class.
HEADER_FORMAT = "<4sHHHHIIIII"
RECORD_FORMAT = "<IIHBBbb"
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)
RECORD_SIZE = struct.calcsize(RECORD_FORMAT)

# One byte holds two coverage values in storage; the engine expects one byte
# per pixel.  Precomputing all 256 pairs keeps that expansion out of the hot
# layout path.  The decoded masks are cached by glyph tuple below.
_EXPAND = tuple(bytes(((value >> 4) * 17, (value & 15) * 17)) for value in range(256))


class PrebakedFont:
    """Read-only packed font plus a lazily decoded positive/negative glyph cache."""
    __slots__ = ("path", "data", "px", "glyph_count", "index_offset", "data_offset",
                 "data_bytes", "crc32", "size", "cache", "hits", "misses", "closed")

    def __init__(self, path):
        self.path = path
        with open(path, "rb") as stream:
            data = stream.read()
        if len(data) < HEADER_SIZE:
            raise ValueError("prebaked font header is truncated")
        (magic, version, header_size, px, flags, count, index_offset, data_offset,
         data_bytes, crc) = struct.unpack_from(HEADER_FORMAT, data, 0)
        if magic != MAGIC or version != VERSION:
            raise ValueError("prebaked font magic/version is not FFP1 v1")
        if header_size != HEADER_SIZE or px != PIXEL_SIZE or flags != FLAGS:
            raise ValueError("prebaked font layout is not regular16 packed4")
        if count <= 0 or index_offset != HEADER_SIZE or data_offset != index_offset + count * RECORD_SIZE:
            raise ValueError("prebaked font index bounds are invalid")
        if data_bytes <= 0 or len(data) != data_offset + data_bytes:
            raise ValueError("prebaked font length does not match its header")
        if (binascii.crc32(memoryview(data)[data_offset:]) & 0xffffffff) != crc:
            raise ValueError("prebaked font mask checksum does not match")
        self.data = data
        self.px = px
        self.glyph_count = count
        self.index_offset = index_offset
        self.data_offset = data_offset
        self.data_bytes = data_bytes
        self.crc32 = crc
        self.size = len(data)
        self.cache = {}
        self.hits = 0
        self.misses = 0
        self.closed = False

    def _find(self, codepoint):
        "Binary-search the sorted fixed records; return None when not covered."
        low = 0
        high = self.glyph_count - 1
        data = self.data
        while low <= high:
            mid = (low + high) >> 1
            record = struct.unpack_from(RECORD_FORMAT, data, self.index_offset + mid * RECORD_SIZE)
            cp = record[0]
            if cp == codepoint:
                return record
            if cp < codepoint:
                low = mid + 1
            else:
                high = mid - 1
        return None

    def lookup(self, codepoint):
        """Return an engine glyph tuple, or None if not covered / unavailable."""
        if self.closed:
            return None
        cache = self.cache
        if codepoint in cache:
            self.hits += 1
            return cache[codepoint]
        record = self._find(codepoint)
        if record is None:
            self.misses += 1
            cache[codepoint] = None
            return None
        _cp, offset, advance, width, height, xoff, yoff = record
        pixels = width * height
        packed_bytes = (pixels + 1) >> 1
        if offset < self.data_offset or offset + packed_bytes > self.size:
            raise ValueError("prebaked glyph mask is outside the data section")
        packed = self.data[offset:offset + packed_bytes]
        expanded = b"".join([_EXPAND[value] for value in packed])
        glyph = (width, height, xoff, yoff, advance, expanded[:pixels])
        self.misses += 1
        cache[codepoint] = glyph
        return glyph

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.cache.clear()
        self.data = b""
