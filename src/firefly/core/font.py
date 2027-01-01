"""TrueType text for Firefly, layered over the baked fallback masks.

The baked tables in _assets remain the first, always-available UI subset.
regular16 common Han is next resolved from a compact prebaked table on board
Flash, avoiding both SD reads and outline rasterization.  Any other missing
character is resolved from a trimmed EspCalc Sans TTF on internal Flash VFS
(English, common symbols and 3755 level-1 Han) through the native offset-
reading TTFFont binding.  Boot falls back to the full SD TTF only when the
trimmed Flash face cannot be opened.  Native layout and painting consume the
returned (width, height, xoff, yoff, advance, mask) tuples exactly like a
baked glyph, so advances come from the real font and no whole font is loaded
into RAM.

This module is deliberately usable from CPython with an injected native
backend (the host tests) and from MicroPython on the board.
"""
from collections import OrderedDict

from . import assets as _assets
from .prebaked import PrebakedFont

# Primary trimmed face lives in internal Flash VFS; the full face on SD is
# only opened by main as a boot-time fallback when this directory is absent.
TTF_DIR = '/resources/fonts'
SD_TTF_DIR = '/sd/fonts'
ICON_TTF_PATH = '/resources/icons/FluentSystemIcons-Regular.ttf'
PREBAKED_PATH = '/firefly/core/regular16.bin'
PREBAKED_FONT = 'regular16'
# The three UI text sizes all use the Regular weight. Smooth Medium/Bold files
# and the Fluent icon font are not silently substituted for text.
FONT_SPECS = {
    'regular14': ('regular', 14, 'EspCalcSans-Regular.ttf'),
    'regular16': ('regular', 16, 'EspCalcSans-Regular.ttf'),
    'regular24': ('regular', 24, 'EspCalcSans-Regular.ttf'),
    'regular32': ('regular', 32, 'EspCalcSans-Regular.ttf'),
    'icon20': ('icons', 20, 'FluentSystemIcons-Regular.ttf'),
}
# Fluent System Icons face used by quick-app manifest icons.  It is installed
# separately (install_icon_font) so text-only runtimes/tests keep one face.
ICON_FONT = 'icon20'
ICON_WEIGHT = 'icons'
ICON_SIZES = (20,)
FACE_SPECS = {
    'regular': ('EspCalcSans-Regular.ttf', (14, 16, 24, 32)),
}
DEFAULT_CACHE_BYTES = 2 * 1024 * 1024
DEFAULT_CACHE_ENTRIES = 4096

_runtime = None
_prebaked = None


def measure_text(text, font):
    """Return the baked integer advance sum for a font run."""
    width = 0
    for ch in text:
        width += resolve_glyph(font, ch)[4]
    return width

class _Face:
    __slots__ = ('weight', 'path', 'stream', 'font', 'size', 'units', 'ascender',
                 'descender', 'line_gap', 'glyph_count', 'baseline')

    def __init__(self, weight, path, stream, font, size, info, sizes):
        self.weight = weight
        self.path = path
        self.stream = stream
        self.font = font
        self.size = size
        self.units = info[0]
        self.ascender = info[1]
        self.descender = info[2]
        self.line_gap = info[3]
        self.glyph_count = info[4]
        # FreeType/Pillow's integer baseline rounding for the baked assets.
        self.baseline = {}
        for px in sizes:
            self.baseline[px] = (self.ascender * px + self.units // 2) // self.units


class FontRuntime:
    """Streaming faces plus a bounded LRU of already rasterized glyph masks.

    The native cache is intentionally small (fixed RAM budget in C).  This
    second cache lets an entire screen of new text be a pure dictionary lookup
    on the next frame, without entering C or touching the card.  Full masks are
    cached until the byte/entry budget is reached; oldest entries are evicted.
    """
    __slots__ = ('backend', 'base_dir', 'faces', 'diagnostics', 'cache',
                 'cache_bytes', 'max_cache_bytes', 'max_cache_entries', 'hits',
                 'misses', 'missing', 'io_errors', 'evictions', 'last_error', 'closed')

    def __init__(self, backend=None, base_dir=TTF_DIR,
                 max_cache_bytes=DEFAULT_CACHE_BYTES,
                 max_cache_entries=DEFAULT_CACHE_ENTRIES):
        self.backend = backend
        self.base_dir = base_dir
        self.faces = {}
        self.diagnostics = []
        self.cache = OrderedDict()
        self.cache_bytes = 0
        self.max_cache_bytes = max_cache_bytes
        self.max_cache_entries = max_cache_entries
        self.hits = 0
        self.misses = 0
        self.missing = 0
        self.io_errors = 0
        self.evictions = 0
        self.last_error = None
        self.closed = False

    @property
    def available(self):
        return bool(self.faces)

    @property
    def cache_entries(self):
        return len(self.cache)

    def glyph(self, font, ch):
        """Return a native-engine glyph tuple, or None if unavailable/unmapped."""
        spec = FONT_SPECS.get(font)
        if spec is None:
            return None
        weight, px, filename = spec
        face = self.faces.get(weight)
        if face is None or self.closed:
            return None
        cp = ord(ch)
        key = (weight, px, cp)
        cached = self.cache.get(key)
        if cached is not None:
            # OrderedDict has no move_to_end in MicroPython: refresh by moving.
            self.cache[key] = self.cache.pop(key)
            self.hits += 1
            return cached
        try:
            raw = face.font.glyph(cp, px)
        except Exception as exc:
            self.io_errors += 1
            self.last_error = '%s: %s' % (type(exc).__name__, exc)
            return None
        if raw is None:
            self.missing += 1
            return None
        w, h, xoff, yoff, advance, mask = raw
        # TTF yoff is relative to the baseline; the engine's baked glyphs are
        # relative to the node top (engine draws at node_y + font_bias + yoff).
        # Add baseline and remove that bias so the final placement is exact.
        bias = _assets.FONT_METRICS[font][1]
        placed_yoff = yoff + face.baseline[px] - bias
        glyph = (w, h, xoff, placed_yoff, advance, mask)
        self.misses += 1
        size = len(mask)
        if size <= self.max_cache_bytes:
            while self.cache and (len(self.cache) >= self.max_cache_entries or
                                  self.cache_bytes + size > self.max_cache_bytes):
                oldest = next(iter(self.cache))
                old = self.cache.pop(oldest)
                self.cache_bytes -= len(old[5])
                self.evictions += 1
            self.cache[key] = glyph
            self.cache_bytes += size
        return glyph

    def close(self):
        if self.closed:
            return
        self.closed = True
        for face in self.faces.values():
            try:
                face.font.close()
            except Exception:
                pass
            try:
                face.stream.close()
            except Exception:
                pass
        self.faces.clear()
        self.cache.clear()
        self.cache_bytes = 0


def get_runtime():
    return _runtime


def install_ttf_fonts(base_dir=TTF_DIR, backend=None,
                      max_cache_bytes=DEFAULT_CACHE_BYTES,
                      max_cache_entries=DEFAULT_CACHE_ENTRIES):
    """Open TTF faces from Flash VFS or a card; never raise for missing assets.

    Returns a FontRuntime and makes it the resolver.  Diagnostics are plain
    strings for main to print after mounting storage.  If a face cannot be
    opened, the baked subset remains active and no file is left open.
    """
    global _runtime
    if _runtime is not None:
        _runtime.close()
        _runtime = None
    runtime = FontRuntime(backend, base_dir, max_cache_bytes, max_cache_entries)
    if backend is None:
        try:
            import firefly_native as backend
        except ImportError as exc:
            runtime.last_error = str(exc)
            runtime.diagnostics.append('TTF_FONT_UNAVAILABLE native_backend %s' % exc)
            _runtime = runtime
            return runtime
        runtime.backend = backend
    for weight in sorted(FACE_SPECS):
        filename, sizes = FACE_SPECS[weight]
        path = base_dir.rstrip('/') + '/' + filename
        stream = None
        try:
            import os
            size = os.stat(path)[6]
            stream = open(path, 'rb')
            font = backend.TTFFont(stream, size)
            face = _Face(weight, path, stream, font, size, font.info(), sizes)
        except Exception as exc:
            runtime.last_error = '%s: %s' % (type(exc).__name__, exc)
            runtime.diagnostics.append('TTF_FONT_UNAVAILABLE weight=%s file=%s %s' % (
                weight, path, runtime.last_error))
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass
            continue
        runtime.faces[weight] = face
        runtime.diagnostics.append('TTF_FONT_READY weight=%s file=%s bytes=%d glyphs=%d sizes=%s' % (
            weight, path, size, face.glyph_count, ','.join(str(px) for px in sizes)))
    _runtime = runtime
    return runtime


def install_icon_font(runtime=None, path=ICON_TTF_PATH, backend=None,
                      sizes=ICON_SIZES):
    """Open the Fluent icon face into an existing font runtime.

    Never raises for a missing/broken file: returns False and appends a
    TTF_FONT_UNAVAILABLE diagnostic.  Text faces are untouched.
    """
    if runtime is None:
        runtime = _runtime
    if runtime is None:
        raise ValueError('TTF runtime is not installed')
    if runtime.closed:
        return False
    if ICON_WEIGHT in runtime.faces:
        return True
    if backend is None:
        backend = runtime.backend
    if backend is None:
        runtime.last_error = 'native backend is not available'
        runtime.diagnostics.append(
            'TTF_FONT_UNAVAILABLE weight=%s file=%s %s'
            % (ICON_WEIGHT, path, runtime.last_error))
        return False
    stream = None
    try:
        import os
        size = os.stat(path)[6]
        stream = open(path, 'rb')
        font = backend.TTFFont(stream, size)
        face = _Face(ICON_WEIGHT, path, stream, font, size, font.info(), sizes)
    except Exception as exc:
        runtime.last_error = '%s: %s' % (type(exc).__name__, exc)
        runtime.diagnostics.append(
            'TTF_FONT_UNAVAILABLE weight=%s file=%s %s'
            % (ICON_WEIGHT, path, runtime.last_error))
        if stream is not None:
            try:
                stream.close()
            except Exception:
                pass
        return False
    runtime.faces[ICON_WEIGHT] = face
    runtime.diagnostics.append(
        'TTF_FONT_READY weight=%s file=%s bytes=%d glyphs=%d sizes=%s'
        % (ICON_WEIGHT, path, size, face.glyph_count,
           ','.join(str(px) for px in sizes)))
    return True


def uninstall_ttf_fonts():
    """Close all TTF streams and restore baked-only behaviour (tests/tools)."""
    global _runtime
    runtime = _runtime
    _runtime = None
    if runtime is not None:
        runtime.close()
    return runtime


def install_prebaked_fonts(path=PREBAKED_PATH):
    """Load the packed regular16 Flash table; raise if it is unusable.

    main treats failure as non-fatal and keeps the TTF/SD and baked fallbacks.
    The file is read into memory once, not accessed on every frame or glyph.
    """
    global _prebaked
    uninstall_prebaked_fonts()
    table = PrebakedFont(path)
    _prebaked = table
    return table


def uninstall_prebaked_fonts():
    global _prebaked
    table = _prebaked
    _prebaked = None
    if table is not None:
        table.close()
    return table


def get_prebaked_font():
    return _prebaked


def resolve_glyph(font, ch):
    """Resolve from baked masks, onboard regular16 masks, then the TTF runtime."""
    glyph_map = _assets.FONTS.get(font)
    if glyph_map is not None:
        glyph = glyph_map.get(ch)
        if glyph is not None:
            return glyph
    if font == PREBAKED_FONT and _prebaked is not None:
        glyph = _prebaked.lookup(ord(ch))
        if glyph is not None:
            return glyph
    runtime = _runtime
    if runtime is not None:
        glyph = runtime.glyph(font, ch)
        if glyph is not None:
            return glyph
        if runtime.io_errors:
            reason = runtime.last_error
        elif runtime.faces:
            reason = 'not mapped by the TTF or still in the baked subset'
        else:
            reason = 'TTF runtime unavailable; baked subset only'
    else:
        reason = 'TTF runtime is not installed; baked subset only'
    raise ValueError('Firefly font asset is missing %r in %s (%s)' % (ch, font, reason))
