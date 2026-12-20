"""RGB565 software framebuffer shared by the board and the desktop preview.

Pixels are stored big-endian so Surface.pixels can be streamed to the ST7789
unchanged.  Only bytearray, math.sqrt and integer arithmetic are used: this
module runs under both MicroPython and CPython.
"""
from math import sqrt

try:
    # Optional board acceleration; CPython preview uses the pure-Python path.
    import firefly_native as _native
except ImportError:
    _native = None


def _rgb_parts(color):
    return (color >> 11) & 31, (color >> 5) & 63, color & 31


class Surface:
    def __init__(self, width, height, background=None):
        self.width = width
        self.height = height
        self.pixels = bytearray(width * height * 2)
        if background is not None:
            self.clear(background)

    def clear(self, color):
        if _native is not None:
            _native.clear(self.pixels, self.width, self.height, color)
            return
        row = bytes(((color >> 8) & 255, color & 255)) * self.width
        self.pixels[:] = row * self.height

    def fill_rect(self, x, y, w, h, color):
        """Opaque axis-aligned fill, clipped to the surface."""
        if _native is not None:
            _native.fill_rect(self.pixels, self.width, self.height, x, y, w, h, color)
            return
        x0 = max(0, x)
        y0 = max(0, y)
        x1 = min(self.width, x + w)
        y1 = min(self.height, y + h)
        if x1 <= x0 or y1 <= y0:
            return
        row = bytes(((color >> 8) & 255, color & 255)) * (x1 - x0)
        pixels = self.pixels
        span = (x1 - x0) * 2
        for yy in range(y0, y1):
            at = (yy * self.width + x0) * 2
            pixels[at:at + span] = row

    def _blend_pixel(self, at, color, alpha):
        """Source-over blend one packed big-endian RGB565 pixel."""
        if alpha <= 0:
            return
        pixels = self.pixels
        if alpha >= 255:
            pixels[at] = color >> 8
            pixels[at + 1] = color & 255
            return
        bg = (pixels[at] << 8) | pixels[at + 1]
        fr, fg, fb = _rgb_parts(color)
        br, bgc, bb = _rgb_parts(bg)
        inv = 255 - alpha
        r = (fr * alpha + br * inv + 127) // 255
        g = (fg * alpha + bgc * inv + 127) // 255
        b = (fb * alpha + bb * inv + 127) // 255
        out = (r << 11) | (g << 5) | b
        pixels[at] = out >> 8
        pixels[at + 1] = out & 255

    def draw_mask(self, x, y, w, h, mask, offset, color, opacity=255):
        """Alpha-blend an 8-bit coverage mask (row-major) at x,y."""
        if w <= 0 or h <= 0 or opacity <= 0:
            return
        if _native is not None:
            # The C loop clips every pixel; do not form pointers before x=0.
            _native.draw_mask(self.pixels, self.width, self.height, x, y, w, h,
                              mask, offset, color, opacity)
            return
        pixels = self.pixels
        for row in range(h):
            yy = y + row
            if yy < 0 or yy >= self.height:
                continue
            src = offset + row * w
            dst = (yy * self.width + x) * 2
            for col in range(w):
                p = mask[src + col]
                if p != 0:
                    xx = x + col
                    if 0 <= xx < self.width:
                        if opacity != 255:
                            p = (p * opacity + 127) // 255
                        if p == 255:
                            pixels[dst] = color >> 8
                            pixels[dst + 1] = color & 255
                        else:
                            self._blend_pixel(dst, color, p)
                dst += 2

    @staticmethod
    def _round_coverage(px, py, cx, cy, half_w, half_h, radius):
        dx = abs(px + 0.5 - cx) - (half_w - radius)
        dy = abs(py + 0.5 - cy) - (half_h - radius)
        if dx > 0.0 and dy > 0.0:
            dist = sqrt(dx * dx + dy * dy) - radius
        else:
            dist = max(dx, dy) - radius
        coverage = 0.5 - dist
        if coverage <= 0.0:
            return 0.0
        if coverage >= 1.0:
            return 1.0
        return coverage

    def fill_round_rect(self, x, y, w, h, radius, color, opacity=255):
        """Anti-aliased rounded rectangle using a pixel-centre distance field."""
        cx = x + w / 2.0
        cy = y + h / 2.0
        half_w = w / 2.0
        half_h = h / 2.0
        radius = min(radius, half_w, half_h)
        for py in range(max(0, y), min(self.height, y + h)):
            for px in range(max(0, x), min(self.width, x + w)):
                cov = self._round_coverage(px, py, cx, cy, half_w, half_h, radius)
                if cov <= 0.0:
                    continue
                if cov >= 1.0:
                    alpha = opacity
                else:
                    alpha = int(opacity * cov + 0.5)
                self._blend_pixel((py * self.width + px) * 2, color, alpha)

    def fill_pill(self, x, y, w, h, color, opacity=255):
        if _native is not None:
            _native.fill_pill(self.pixels, self.width, self.height, x, y, w, h,
                              color, opacity)
            return
        self.fill_round_rect(x, y, w, h, h / 2.0, color, opacity)

    def pill_ring(self, x, y, w, h, thickness, color, opacity=255):
        """Anti-aliased pill outline drawn inside the given outer bounds."""
        if _native is not None:
            _native.pill_ring(self.pixels, self.width, self.height, x, y, w, h,
                              thickness, color, opacity)
            return
        cx = x + w / 2.0
        cy = y + h / 2.0
        half_w = w / 2.0
        half_h = h / 2.0
        outer_radius = min(half_w, half_h)
        iw = half_w - thickness
        ih = half_h - thickness
        inner_radius = max(0.0, outer_radius - thickness)
        for py in range(max(0, y), min(self.height, y + h)):
            for px in range(max(0, x), min(self.width, x + w)):
                outer = self._round_coverage(px, py, cx, cy, half_w, half_h, outer_radius)
                inner = self._round_coverage(px, py, cx, cy, iw, ih, inner_radius)
                cov = outer - inner
                if cov <= 0.0:
                    continue
                alpha = int(opacity * cov + 0.5)
                self._blend_pixel((py * self.width + px) * 2, color, alpha)
