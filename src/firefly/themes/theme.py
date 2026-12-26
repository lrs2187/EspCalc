"""Firefly semantic themes resolved from the shared Figma colour palette."""
from .palette import PALETTE


def rgb565(r, g, b):
    """Pack 8-bit sRGB into RGB565 with nearest-level rounding."""
    return (((r * 31 + 127) // 255) << 11) | (((g * 63 + 127) // 255) << 5) | ((b * 31 + 127) // 255)


class ThemeBase:
    """Base for immutable semantic colour schemes.

    A scheme maps roles such as ``primary`` to a palette atom, or to
    ``("over", source, backdrop, alpha_byte)`` for source-over shading.
    Subclasses supply DEFAULT_SCHEME/THEME_NAME; callers can also construct
    ThemeBase("name", roles) to register a custom scheme.
    """
    __slots__ = ("name", "scheme", "palette", "_rgb", "_rgb565")
    THEME_NAME = "base"
    DEFAULT_SCHEME = {}

    def __init__(self, name=None, scheme=None, palette=None):
        name = self.THEME_NAME if name is None else name
        scheme = self.DEFAULT_SCHEME if scheme is None else scheme
        if not isinstance(name, str) or not name:
            raise ValueError("theme name must be a non-empty string")
        palette = PALETTE if palette is None else palette
        resolved_rgb = {}
        resolved_565 = {}
        for role, spec in scheme.items():
            rgb = ThemeBase._resolve(role, spec, palette)
            resolved_rgb[role] = rgb
            resolved_565[role] = rgb565(rgb[0], rgb[1], rgb[2])
        self.name = name
        self.scheme = dict(scheme)
        self.palette = palette
        self._rgb = resolved_rgb
        self._rgb565 = resolved_565

    @staticmethod
    def _resolve(role, spec, palette):
        if isinstance(spec, str):
            if spec not in palette:
                raise ValueError("unknown colour atom: %r" % (spec,))
            rgb = palette[spec]
            if len(rgb) != 3 or any(not 0 <= channel <= 255 for channel in rgb):
                raise ValueError("colour atom %r must be 8-bit sRGB" % (spec,))
            return tuple(rgb)
        if isinstance(spec, tuple) and len(spec) == 4 and spec[0] == "over":
            unused, source, backdrop, alpha = spec
            if not isinstance(alpha, int) or isinstance(alpha, bool) or not 0 <= alpha <= 255:
                raise ValueError("colour role %r needs an alpha byte 0..255" % (role,))
            for atom in (source, backdrop):
                if atom not in palette:
                    raise ValueError("unknown colour atom: %r" % (atom,))
            src, dst = palette[source], palette[backdrop]
            return tuple((src[i] * alpha + dst[i] * (255 - alpha) + 127) // 255 for i in range(3))
        raise ValueError("colour role %r must name an atom or use (\"over\", source, backdrop, alpha)" % (role,))

    def rgb(self, role):
        """Return the role as an 8-bit (r, g, b) tuple."""
        if role not in self._rgb:
            raise KeyError("unknown colour role: %s" % role)
        return self._rgb[role]

    def color(self, role):
        """Return the role as an RGB565 integer."""
        if role not in self._rgb565:
            raise KeyError("unknown colour role: %s" % role)
        return self._rgb565[role]


class LightTheme(ThemeBase):
    """The light scheme sampled from the Figma components and UI pages."""
    __slots__ = ()
    THEME_NAME = "light"
    DEFAULT_SCHEME = {
        "background": "neutral-98",
        "on_surface": "neutral-10",
        "on_surface_variant": "neutral-40",
        "outline": "neutral-80",
        "outline_variant": "neutral-50",
        "primary": "purple-40",
        "on_primary": "neutral-100",
        "focus": "neutral-40",
        "black": "neutral-0",
        "surface_container_highest": "neutral-90",
        # Status bar: back text is On Surface Variant at 80% over the bar.
        "status_bar": "neutral-90",
        "status_foreground": "neutral-30",
        "status_back_foreground": ("over", "neutral-30", "neutral-90", 204),
        # Button / TextField / InputSelect roles.
        "control_container": "neutral-90",
        "field_container": "neutral-96",
        "field_label": "neutral-30",
        "field_outline": "neutral-80",
        "select_outline": "neutral-50",
        "select_default_foreground": "neutral-30",
    }

    def __init__(self, palette=None):
        ThemeBase.__init__(self, self.THEME_NAME, self.DEFAULT_SCHEME, palette)

