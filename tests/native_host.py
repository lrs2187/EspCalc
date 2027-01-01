"""ctypes host harness for the Firefly native engine.

Builds firefly_engine.c as a desktop shared library and exposes the same
minimal API as the MicroPython firefly_native module (plus legacy primitives).
Host tests pass HostNativeModule() to NativeRenderer and call its real C layout
and clipped rasterizer to verify pixels, bounds, dirty regions and goldens.
"""
import ctypes
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
NATIVE_DIR = ROOT / "src" / "firefly_native"

c_int32 = ctypes.c_int32
c_uint8 = ctypes.c_uint8
c_uint32 = ctypes.c_uint32
c_void_p = ctypes.c_void_p


class Theme(ctypes.Structure):
    _fields_ = [(name, c_int32) for name in (
        "background", "on_surface", "on_primary", "primary", "outline",
        "outline_variant", "focus", "button_width", "button_height", "focus_outset",
        "control_container", "field_label")]


class Glyph(ctypes.Structure):
    _fields_ = [("width", c_int32), ("height", c_int32), ("xoff", c_int32),
                ("yoff", c_int32), ("advance", c_int32), ("mask", c_void_p)]


class ImageData(ctypes.Structure):
    _fields_ = [("width", c_int32), ("height", c_int32),
                ("rgb", c_void_p), ("alpha", c_void_p)]


_NODE_FIELDS = (
    "kind", "x", "y", "width", "height", "has_width", "has_height",
    "first_child", "next_sibling", "background", "direction", "gap", "padding",
    "align", "justify", "color", "text_align", "glyph_start", "glyph_count",
    "glyph_index", "font_height", "font_bias", "image_index", "flex", "style",
    "icon", "state", "default_label", "radius", "outline_color", "outline_width",
    "label_glyph_start", "label_glyph_count", "label_font_height", "label_font_bias", "label_color",
    "right_glyph_index", "trailing_label_start", "trailing_label_count",
    "trailing_label_font_height", "trailing_label_font_bias", "trailing_label_color")


class Node(ctypes.Structure):
    _fields_ = [(name, c_int32) for name in _NODE_FIELDS]


class Scene(ctypes.Structure):
    _fields_ = [("node_count", c_int32), ("glyph_count", c_int32),
                ("image_count", c_int32), ("nodes", ctypes.POINTER(Node)),
                ("glyphs", ctypes.POINTER(Glyph)),
                ("images", ctypes.POINTER(ImageData)), ("theme", Theme)]


class Box(ctypes.Structure):
    _fields_ = [("x", c_int32), ("y", c_int32), ("width", c_int32), ("height", c_int32)]


class TTFInfo(ctypes.Structure):
    _fields_ = [(name, c_int32) for name in (
        "units_per_em", "ascender", "descender", "line_gap",
        "num_glyphs", "index_to_loc_format")]


class TTFStats(ctypes.Structure):
    _fields_ = [(name, c_uint32) for name in (
        "glyph_calls", "glyph_missing", "cache_hits", "glyph_misses",
        "rasterized", "glyph_errors", "cache_entries", "cache_bytes",
        "read_calls", "read_bytes")]


TTFReadCallback = ctypes.CFUNCTYPE(ctypes.c_int, c_void_p, c_uint32, c_void_p, c_uint32)


LIBRARY = None


def _find_compiler():
    for name in ("FIREFLY_CC", "CC"):
        candidate = os.environ.get(name)
        if candidate:
            return candidate
    for name in ("gcc", "cc", "clang"):
        candidate = shutil.which(name)
        if candidate:
            return candidate
    return None


def _library_path():
    suffix = ".dll" if sys.platform == "win32" else (".dylib" if sys.platform == "darwin" else ".so")
    return ROOT / "build" / "native-host" / ("firefly_engine" + suffix)


def load_library():
    """Return the shared engine library, compiling it on demand when stale."""
    global LIBRARY
    if LIBRARY is not None:
        return LIBRARY
    output = _library_path()
    sources = [NATIVE_DIR / "firefly_engine.c", NATIVE_DIR / "firefly_engine.h",
               NATIVE_DIR / "firefly_ttf.c", NATIVE_DIR / "firefly_ttf.h",
               NATIVE_DIR / "firefly_engine_rgb666.c"]
    stale = (not output.exists() or Path(__file__).stat().st_mtime > output.stat().st_mtime or
             any(p.stat().st_mtime > output.stat().st_mtime for p in sources))
    if stale:
        compiler = _find_compiler()
        if compiler is None:
            raise RuntimeError("native host tests need gcc/cc on PATH or FIREFLY_CC set")
        output.parent.mkdir(parents=True, exist_ok=True)
        command = [compiler, "-std=c11", "-O2", "-shared"]
        if sys.platform != "win32":
            command.append("-fPIC")
        command += ["-o", str(output), str(NATIVE_DIR / "firefly_engine.c"),
                    str(NATIVE_DIR / "firefly_engine_rgb666.c"),
                    str(NATIVE_DIR / "firefly_ttf.c"), "-lm"]
        completed = subprocess.run(command, capture_output=True, text=True)
        if completed.returncode != 0:
            raise RuntimeError("native engine build failed:\n" + completed.stdout + completed.stderr)
    lib = ctypes.CDLL(str(output))
    lib.ff_render.argtypes = [ctypes.POINTER(Scene), c_int32, c_int32, c_void_p, c_int32, c_int32]
    lib.ff_render.restype = ctypes.c_int
    lib.ff_render_clip.argtypes = [ctypes.POINTER(Scene), c_int32, c_int32, c_void_p,
                                    c_int32, c_int32, ctypes.POINTER(Box)]
    lib.ff_render_clip.restype = ctypes.c_int
    lib.ff_render_nodes_clip.argtypes = [ctypes.POINTER(Scene), c_int32, c_int32, c_void_p,
                                         c_int32, c_int32, ctypes.POINTER(Box), ctypes.POINTER(Box)]
    lib.ff_render_nodes_clip.restype = ctypes.c_int
    lib.ff666_render_nodes_clip.argtypes = [ctypes.POINTER(Scene), c_int32, c_int32, c_void_p,
                                            c_int32, c_int32, ctypes.POINTER(Box), ctypes.POINTER(Box)]
    lib.ff666_render_nodes_clip.restype = ctypes.c_int
    lib.ff666_render_clip.argtypes = [ctypes.POINTER(Scene), c_int32, c_int32, c_void_p,
                                      c_int32, c_int32, ctypes.POINTER(Box)]
    lib.ff666_render_clip.restype = ctypes.c_int
    lib.ff_layout.argtypes = [ctypes.POINTER(Scene), c_int32, c_int32, ctypes.POINTER(Box)]
    lib.ff_layout.restype = ctypes.c_int
    lib.ff_clear_rgb565.argtypes = [c_void_p, c_int32, c_int32, c_uint32]
    lib.ff_fill_rect_rgb565.argtypes = [c_void_p, c_int32, c_int32, c_int32, c_int32, c_int32, c_int32, c_uint32]
    lib.ff_draw_mask_rgb565.argtypes = [c_void_p, c_int32, c_int32, c_int32, c_int32,
                                          c_int32, c_int32, c_void_p, ctypes.c_size_t, c_uint32, ctypes.c_int]
    lib.ff_fill_pill_rgb565.argtypes = [c_void_p, c_int32, c_int32, c_int32, c_int32, c_int32, c_int32, c_uint32, ctypes.c_int]
    lib.ff_pill_ring_rgb565.argtypes = [c_void_p, c_int32, c_int32, c_int32, c_int32, c_int32, c_int32, ctypes.c_double, c_uint32, ctypes.c_int]
    lib.ff_fill_round_rect_rgb565.argtypes = [c_void_p, c_int32, c_int32, c_int32, c_int32, c_int32, c_int32, ctypes.c_double, c_uint32, ctypes.c_int]
    lib.ff_round_rect_ring_rgb565.argtypes = [c_void_p, c_int32, c_int32, c_int32, c_int32, c_int32, c_int32, ctypes.c_double, ctypes.c_double, c_uint32, ctypes.c_int]
    lib.ff_ttf_open.argtypes = [ctypes.POINTER(c_void_p), TTFReadCallback, c_void_p,
                               c_uint32, ctypes.c_char_p, ctypes.c_size_t]
    lib.ff_ttf_open.restype = ctypes.c_int
    lib.ff_ttf_close.argtypes = [c_void_p]
    lib.ff_ttf_info_get.argtypes = [c_void_p, ctypes.POINTER(TTFInfo)]
    lib.ff_ttf_info_get.restype = ctypes.c_int
    lib.ff_ttf_get_glyph.argtypes = [c_void_p, c_uint32, c_int32, ctypes.POINTER(Glyph)]
    lib.ff_ttf_get_glyph.restype = ctypes.c_int
    lib.ff_ttf_glyph_gid.argtypes = [c_void_p, c_uint32, c_int32, ctypes.POINTER(Glyph)]
    lib.ff_ttf_glyph_gid.restype = ctypes.c_int
    lib.ff_ttf_lookup.argtypes = [c_void_p, c_uint32]
    lib.ff_ttf_lookup.restype = ctypes.c_int
    lib.ff_ttf_get_stats.argtypes = [c_void_p, ctypes.POINTER(TTFStats)]
    lib.ff_ttf_clear_cache.argtypes = [c_void_p]
    lib.ff_ttf_validate_all.argtypes = [c_void_p, ctypes.POINTER(c_uint32),
                                         ctypes.POINTER(c_uint32), ctypes.POINTER(c_uint32)]
    lib.ff_ttf_validate_all.restype = ctypes.c_int
    LIBRARY = lib
    return lib


def _bytes_buffer(value):
    data = bytes(value)
    return ctypes.create_string_buffer(data, len(data)) if data else ctypes.create_string_buffer(1)


def _marshal(scene):
    rows, glyphs, images, theme = scene
    keep = []
    glyph_array = (Glyph * len(glyphs))()
    for i, g in enumerate(glyphs):
        w, h, xoff, yoff, advance, mask = g
        buf = _bytes_buffer(mask)
        keep.append(buf)
        glyph_array[i] = Glyph(w, h, xoff, yoff, advance, ctypes.cast(buf, c_void_p))
    image_array = (ImageData * len(images))()
    for i, im in enumerate(images):
        w, h, rgb, alpha = im
        rgb_buf, alpha_buf = _bytes_buffer(rgb), _bytes_buffer(alpha)
        keep.extend((rgb_buf, alpha_buf))
        image_array[i] = ImageData(w, h, ctypes.cast(rgb_buf, c_void_p), ctypes.cast(alpha_buf, c_void_p))
    node_array = (Node * len(rows))()
    for i, row in enumerate(rows):
        n = node_array[i]
        n.kind, n.x, n.y = row[0], row[1], row[2]
        n.has_width = int(row[3] is not None)
        n.width = 0 if row[3] is None else row[3]
        n.has_height = int(row[4] is not None)
        n.height = 0 if row[4] is None else row[4]
        n.first_child, n.next_sibling = row[5], row[6]
        n.background = n.color = n.glyph_index = n.image_index = -1
        n.outline_color = n.label_color = -1
        n.label_glyph_start = -1
        n.right_glyph_index = -1
        n.trailing_label_start = -1
        n.trailing_label_count = n.trailing_label_font_height = n.trailing_label_font_bias = 0
        n.trailing_label_color = -1
        n.radius = n.outline_width = 0
        n.label_glyph_count = n.label_font_height = n.label_font_bias = 0
        kind = row[0]
        if kind == 0:  # BOX
            n.background = -1 if row[7] is None else row[7]
            n.direction, n.gap, n.padding = row[8], row[9], row[10]
            n.align, n.justify = row[11], row[12]
        elif kind in (1, 4, 9, 10):  # TEXT, BUTTON, CHECKBOX, SWITCH
            if kind == 1:
                n.color = -1 if row[7] is None else row[7]
                n.text_align, n.glyph_start, n.glyph_count = row[8], row[9], row[10]
                n.font_height, n.font_bias = row[11], row[12]
            else:
                n.style, n.icon, n.state = row[7], row[8], row[9]
                n.glyph_start, n.glyph_count, n.glyph_index = row[10], row[11], row[12]
                n.font_height, n.font_bias, n.default_label = row[13], row[14], row[15]
                if len(row) > 16:
                    n.right_glyph_index = row[16]
                if len(row) > 17:
                    (n.trailing_label_start, n.trailing_label_count,
                     n.trailing_label_font_height, n.trailing_label_font_bias,
                     n.trailing_label_color) = row[17:22]
        elif kind == 2:  # ICON
            n.color = -1 if row[7] is None else row[7]
            n.glyph_index = row[8]
        elif kind == 3:  # IMAGE
            n.image_index = row[7]
        elif kind == 5:  # SPACER
            n.flex = row[7]
        elif kind in (7, 8):  # TEXTFIELD, INPUTSELECT
            n.background, n.color, n.state = row[7], row[8], row[9]
            n.glyph_start, n.glyph_count, n.glyph_index = row[10], row[11], row[12]
            n.font_height, n.font_bias, n.radius = row[13], row[14], row[15]
            n.outline_color, n.outline_width = row[16], row[17]
            n.label_glyph_start, n.label_glyph_count = row[18], row[19]
            n.label_font_height, n.label_font_bias = row[20], row[21]
            n.label_color = row[22]
    # Assignment into a ctypes Structure field made a copy?  node_array is the
    # backing store, so the final scene sees in-place mutations above.
    keep.extend((glyph_array, image_array, node_array))
    struct = Scene()
    struct.node_count, struct.glyph_count, struct.image_count = len(rows), len(glyphs), len(images)
    if len(rows):
        struct.nodes = ctypes.cast(node_array, ctypes.POINTER(Node))
    if len(glyphs):
        struct.glyphs = ctypes.cast(glyph_array, ctypes.POINTER(Glyph))
    if len(images):
        struct.images = ctypes.cast(image_array, ctypes.POINTER(ImageData))
    for field, value in zip(("background", "on_surface", "on_primary", "primary", "outline",
                            "outline_variant", "focus", "button_width", "button_height", "focus_outset",
                            "control_container", "field_label"), theme):
        setattr(struct.theme, field, value)
    return struct, keep


def _pixel_array(pixels, width, height, bytes_per_pixel=2):
    if width <= 0 or height <= 0:
        raise ValueError("surface dimensions must be positive")
    need = width * height * bytes_per_pixel
    if len(pixels) < need:
        raise ValueError("buffer too small for pixel surface")
    array = (c_uint8 * need).from_buffer(pixels)
    return array, ctypes.cast(array, c_void_p)


class TTFFont:
    """ctypes twin of the streaming native font type on the board.

    The MicroPython binding adds four 2 KiB stream-cache blocks. This desktop
    facade calls the offset reader directly so format tests observe the core's
    logical reads without that firmware-only transport cache."""
    def __init__(self, stream, size_bytes):
        if not isinstance(size_bytes, int) or not 0 < size_bytes <= 0x7fffffff:
            raise ValueError("invalid font size")
        self._lib = load_library()
        self._stream = stream
        self._handle = c_void_p()
        self._physical_reads = 0
        self._physical_bytes = 0

        def read_at(ctx, offset, destination, length):
            try:
                stream.seek(offset)
                data = stream.read(length)
                if data is None or len(data) != length:
                    return 1
                ctypes.memmove(destination, data, length)
                self._physical_reads += 1
                self._physical_bytes += length
                return 0
            except Exception:
                return 1

        self._callback = TTFReadCallback(read_at)
        error = ctypes.create_string_buffer(128)
        rc = self._lib.ff_ttf_open(ctypes.byref(self._handle), self._callback, None,
                                   size_bytes, error, len(error))
        if rc != 0:
            self._handle = None
            self._stream = None
            self._callback = None
            raise ValueError("TrueType open failed: " + error.value.decode("utf-8", "replace"))

    def _need(self):
        if not self._handle:
            raise ValueError("font is closed")
        return self._handle

    def info(self):
        value = TTFInfo()
        if self._lib.ff_ttf_info_get(self._need(), ctypes.byref(value)) != 0:
            raise ValueError("TrueType metrics unavailable")
        return tuple(getattr(value, name) for name, _ in TTFInfo._fields_)

    def _glyph_result(self, rc):
        if rc == 0:
            return None
        if rc < 0:
            raise ValueError("TrueType glyph raster failed")
        glyph = self._last_glyph
        count = glyph.width * glyph.height
        if count and not glyph.mask:
            raise ValueError("TrueType glyph mask missing")
        mask = ctypes.string_at(glyph.mask, count) if count else b""
        return (glyph.width, glyph.height, glyph.xoff, glyph.yoff, glyph.advance, mask)

    def glyph(self, codepoint, px):
        self._need()
        if not 0 <= codepoint <= 0x10ffff:
            raise ValueError("invalid Unicode codepoint")
        if not 1 <= px <= 128:
            raise ValueError("pixel size outside 1..128")
        self._last_glyph = Glyph()
        rc = self._lib.ff_ttf_get_glyph(self._need(), codepoint, px, ctypes.byref(self._last_glyph))
        return self._glyph_result(rc)

    def glyph_gid(self, gid, px):
        self._need()
        if not 0 <= gid <= 65535:
            raise ValueError("invalid glyph index")
        if not 1 <= px <= 128:
            raise ValueError("pixel size outside 1..128")
        self._last_glyph = Glyph()
        rc = self._lib.ff_ttf_glyph_gid(self._need(), gid, px, ctypes.byref(self._last_glyph))
        return self._glyph_result(rc)

    def stats(self):
        self._need()
        value = TTFStats()
        self._lib.ff_ttf_get_stats(self._need(), ctypes.byref(value))
        return tuple(getattr(value, name) for name, _ in TTFStats._fields_)

    def io_stats(self):
        self._need()
        return (self._physical_reads, self._physical_bytes)

    def clear_cache(self):
        self._lib.ff_ttf_clear_cache(self._need())

    def validate_all(self):
        points, contours, failed = c_uint32(), c_uint32(), c_uint32(0xffffffff)
        ok = self._lib.ff_ttf_validate_all(self._need(), ctypes.byref(points),
                                           ctypes.byref(contours), ctypes.byref(failed))
        return (bool(ok), points.value, contours.value, failed.value)

    def close(self):
        if getattr(self, "_handle", None):
            self._lib.ff_ttf_close(self._handle)
            self._handle = None
            self._stream = None
            self._callback = None

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


class HostNativeModule:
    """Desktop twin of the MicroPython firefly_native module (ctypes backed)."""
    VERSION = "0.4.0-rgb666"

    def __init__(self):
        self.lib = load_library()
        self.render_calls = 0
        self.layout_calls = 0

    def version(self):
        return self.VERSION

    def TTFFont(self, stream, size_bytes):
        return TTFFont(stream, size_bytes)

    def stats(self):
        return (self.render_calls, self.layout_calls)

    def render(self, scene, width, height, pixels, surface_width, surface_height):
        struct, keep = _marshal(scene)
        array, pointer = _pixel_array(pixels, surface_width, surface_height)
        self.render_calls += 1
        rc = self.lib.ff_render(ctypes.byref(struct), width, height, pointer, surface_width, surface_height)
        if rc != 0:
            raise ValueError("Firefly native render failed")
        # Keep every marshalled buffer alive until after the C call.
        del struct, keep, array

    def render_clip(self, scene, width, height, pixels, surface_width, surface_height, clip):
        struct, keep = _marshal(scene)
        array, pointer = _pixel_array(pixels, surface_width, surface_height)
        x, y, w, h = clip
        rect = Box(int(x), int(y), int(w), int(h))
        self.render_calls += 1
        rc = self.lib.ff_render_clip(ctypes.byref(struct), width, height, pointer,
                                     surface_width, surface_height, ctypes.byref(rect))
        if rc != 0:
            raise ValueError("Firefly native clipped render failed")
        del struct, keep, array, rect

    def render_nodes_clip(self, scene, width, height, pixels, surface_width, surface_height, clip, node_clips):
        struct, keep = _marshal(scene)
        array, pointer = _pixel_array(pixels, surface_width, surface_height)
        x, y, w, h = clip
        rect = Box(int(x), int(y), int(w), int(h))
        if node_clips is None:
            clips = None
        else:
            clips = (Box * len(node_clips))(*[Box(int(r[0]), int(r[1]), int(r[2]), int(r[3])) for r in node_clips])
        self.render_calls += 1
        rc = self.lib.ff_render_nodes_clip(ctypes.byref(struct), width, height, pointer,
                                           surface_width, surface_height, ctypes.byref(rect), clips)
        if rc != 0:
            raise ValueError("Firefly native per-node clipped render failed")
        del struct, keep, array, rect, clips

    def render_nodes_clip_rgb666(self, scene, width, height, pixels, surface_width, surface_height, clip, node_clips):
        struct, keep = _marshal(scene)
        array, pointer = _pixel_array(pixels, surface_width, surface_height, 3)
        x, y, w, h = clip
        rect = Box(int(x), int(y), int(w), int(h))
        if node_clips is None:
            clips = None
        else:
            clips = (Box * len(node_clips))(*[Box(int(r[0]), int(r[1]), int(r[2]), int(r[3])) for r in node_clips])
        self.render_calls += 1
        rc = self.lib.ff666_render_nodes_clip(ctypes.byref(struct), width, height, pointer,
                                              surface_width, surface_height, ctypes.byref(rect), clips)
        if rc != 0:
            raise ValueError("Firefly native RGB666 per-node clipped render failed")
        del struct, keep, array, rect, clips

    def layout(self, scene, width, height):
        struct, keep = _marshal(scene)
        boxes = (Box * struct.node_count)()
        self.layout_calls += 1
        rc = self.lib.ff_layout(ctypes.byref(struct), width, height, boxes)
        if rc != 0:
            raise ValueError("Firefly native layout failed")
        result = tuple((b.x, b.y, b.width, b.height) for b in boxes)
        del struct, keep, boxes
        return result

    def clear(self, pixels, width, height, color):
        array, pointer = _pixel_array(pixels, width, height)
        self.lib.ff_clear_rgb565(pointer, width, height, color & 0xffff)
        del array

    def fill_rect(self, pixels, sw, sh, x, y, w, h, color):
        array, pointer = _pixel_array(pixels, sw, sh)
        self.lib.ff_fill_rect_rgb565(pointer, sw, sh, x, y, w, h, color & 0xffff)
        del array

    def draw_mask(self, pixels, sw, sh, x, y, mw, mh, mask, offset, color, opacity=255):
        array, pointer = _pixel_array(pixels, sw, sh)
        data = bytes(mask)
        if offset < 0 or offset + mw * mh > len(data):
            raise ValueError("mask out of range")
        buf = _bytes_buffer(data)
        self.lib.ff_draw_mask_rgb565(pointer, sw, sh, x, y, mw, mh, ctypes.cast(buf, c_void_p), offset, color & 0xffff, opacity)
        del array, buf

    def fill_pill(self, pixels, sw, sh, x, y, w, h, color, opacity=255):
        array, pointer = _pixel_array(pixels, sw, sh)
        self.lib.ff_fill_pill_rgb565(pointer, sw, sh, x, y, w, h, color & 0xffff, opacity)
        del array

    def pill_ring(self, pixels, sw, sh, x, y, w, h, thickness, color, opacity=255):
        array, pointer = _pixel_array(pixels, sw, sh)
        self.lib.ff_pill_ring_rgb565(pointer, sw, sh, x, y, w, h, float(thickness), color & 0xffff, opacity)
        del array

    def fill_round_rect(self, pixels, sw, sh, x, y, w, h, radius, color, opacity=255):
        array, pointer = _pixel_array(pixels, sw, sh)
        self.lib.ff_fill_round_rect_rgb565(pointer, sw, sh, x, y, w, h, float(radius), color & 0xffff, opacity)
        del array

    def round_rect_ring(self, pixels, sw, sh, x, y, w, h, radius, thickness, color, opacity=255):
        array, pointer = _pixel_array(pixels, sw, sh)
        self.lib.ff_round_rect_ring_rgb565(pointer, sw, sh, x, y, w, h, float(radius), float(thickness), color & 0xffff, opacity)
        del array
