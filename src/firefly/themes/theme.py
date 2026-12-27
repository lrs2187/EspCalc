"""Firefly semantic themes resolved from Figma sRGB colour values."""


def rgb565(r, g, b):
    """Pack 8-bit sRGB into RGB565 with nearest-level rounding."""
    return (((r * 31 + 127) // 255) << 11) | (((g * 63 + 127) // 255) << 5) | ((b * 31 + 127) // 255)


def _over(source, backdrop, alpha):
    """Composite two 8-bit sRGB colours with an alpha byte and rounding."""
    return tuple((source[i] * alpha + backdrop[i] * (255 - alpha) + 127) // 255 for i in range(3))


class ThemeBase:
    """Base for immutable semantic colour schemes.

    A scheme maps roles such as ``primary`` to an uppercase 8-bit sRGB colour
    string such as ``"#6750A4"``. Subclasses supply DEFAULT_SCHEME/THEME_NAME;
    callers can also construct ThemeBase("name", roles) for a custom scheme.
    """
    __slots__ = ("name", "scheme", "_rgb", "_rgb565")
    THEME_NAME = "base"
    DEFAULT_SCHEME = {}

    def __init__(self, name=None, scheme=None):
        name = self.THEME_NAME if name is None else name
        scheme = self.DEFAULT_SCHEME if scheme is None else scheme
        if not isinstance(name, str) or not name:
            raise ValueError("theme name must be a non-empty string")
        resolved_rgb = {}
        resolved_565 = {}
        for role, spec in scheme.items():
            rgb = ThemeBase._resolve(role, spec)
            resolved_rgb[role] = rgb
            resolved_565[role] = rgb565(rgb[0], rgb[1], rgb[2])
        self.name = name
        self.scheme = dict(scheme)
        self._rgb = resolved_rgb
        self._rgb565 = resolved_565

    @staticmethod
    def _resolve(role, spec):
        if isinstance(spec, str):
            if spec.startswith("#"):
                if len(spec) != 7 or any(c not in "0123456789ABCDEF" for c in spec[1:]):
                    raise ValueError("colour role %r must use uppercase #RRGGBB: %r" % (role, spec))
                return (int(spec[1:3], 16), int(spec[3:5], 16), int(spec[5:7], 16))
        raise ValueError("colour role %r must be an uppercase #RRGGBB string" % (role,))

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

    def blend(self, foreground, backdrop, alpha):
        """Return foreground over backdrop at alpha as RGB565, without storing a role.

        Component-local overlays use this instead of adding non-Figma keys to a scheme.
        """
        if not isinstance(alpha, int) or isinstance(alpha, bool) or not 0 <= alpha <= 255:
            raise ValueError("alpha must be an integer 0..255")
        return rgb565(*_over(self.rgb(foreground), self.rgb(backdrop), alpha))
