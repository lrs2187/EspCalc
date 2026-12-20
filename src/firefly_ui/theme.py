"""Firefly UI colour system and geometry tokens sampled from Figma.

Three layers keep colour decisions reusable and switchable:
  * palette.PALETTE holds raw sRGB atoms (neutral-90, purple-40, ...);
  * a Theme maps semantic roles (background, primary, status_bar, ...) to
    atoms, optionally shading an atom with alpha over another atom;
  * components ask theme.color(role) for the active RGB565 value at build time.

LIGHT_THEME is the Figma light scheme.  set_theme(name) selects another
registered Theme; the shell then rebuilds the current view so its nodes pick
up the new values.  The native scene compiler and renderer also read the
active Theme on every frame, so both backends follow the same switch.
"""
from .palette import PALETTE


def rgb565(r, g, b):
    """Pack 8-bit sRGB channels into RGB565 using nearest-level rounding."""
    return (((r * 31 + 127) // 255) << 11) | (((g * 63 + 127) // 255) << 5) | ((b * 31 + 127) // 255)


class Theme:
    """A named collection of semantic colour roles resolved to RGB565.

    A role value is either an atom name (for example ``"neutral-98"``) or
    ``("over", source_atom, backdrop_atom, alpha_byte)``.  The latter is
    source-over-alpha compositing in 8-bit sRGB, rounded once to nearest; it
    lets translucent component roles follow palette changes without baking a
    blended colour into the palette.
    """
    __slots__ = ("name", "scheme", "palette", "_rgb", "_rgb565")

    def __init__(self, name, scheme, palette=None):
        if not isinstance(name, str) or not name:
            raise ValueError("theme name must be a non-empty string")
        palette = PALETTE if palette is None else palette
        resolved_rgb = {}
        resolved_565 = {}
        for role, spec in scheme.items():
            rgb = Theme._resolve(role, spec, palette)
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
        """Return the role's 8-bit (r, g, b) value for the active Theme."""
        if role not in self._rgb:
            raise KeyError("unknown colour role: %s" % role)
        return self._rgb[role]

    def color(self, role):
        """Return the role's RGB565 value for the active Theme."""
        if role not in self._rgb565:
            raise KeyError("unknown colour role: %s" % role)
        return self._rgb565[role]


# Semantic roles for the Figma light scheme.  Only this table names colours by
# purpose; all actual hues live in palette.PALETTE.  Component roles come last.
LIGHT_SCHEME = {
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
    # StatusBar component roles.  The back group is On Surface Variant at 80%
    # over the bar: alpha204 is Figma opacity 0.8 rounded to an 8-bit byte.
    "status_bar": "neutral-90",
    "status_foreground": "neutral-30",
    "status_back_foreground": ("over", "neutral-30", "neutral-90", 204),
    # Button / TextField / InputSelect component roles.  Rest+focus content
    # containers use neutral-90; TextField uses the lighter neutral-96 well.
    # Disabled fills/text are drawn with opacity so they follow the active
    # surface instead of baking an opaque approximation here.
    "control_container": "neutral-90",
    "field_container": "neutral-96",
    "field_label": "neutral-30",
    "field_outline": "neutral-80",
    "select_outline": "neutral-50",
    "select_default_foreground": "neutral-30",
}

LIGHT_THEME = Theme("light", LIGHT_SCHEME)
THEMES = {LIGHT_THEME.name: LIGHT_THEME}
_active_theme = LIGHT_THEME


def register_theme(theme):
    """Make a Theme selectable by name; returns it for convenient setup."""
    if not isinstance(theme, Theme):
        raise TypeError("register_theme expects a Theme")
    if theme.name in THEMES and THEMES[theme.name] is not theme:
        raise ValueError("theme already registered: %s" % theme.name)
    THEMES[theme.name] = theme
    return theme


def get_theme(name=None):
    """Return the active Theme, or a registered Theme by name."""
    if name is None:
        return _active_theme
    if name not in THEMES:
        raise KeyError("unknown theme: %s" % name)
    return THEMES[name]


def set_theme(name):
    """Select a registered Theme and return the previous name.

    Node colours are captured when views are built, so a shell switches theme
    by selecting it here and then rebuilding/setting the current view.
    """
    global _active_theme
    if name not in THEMES:
        raise KeyError("unknown theme: %s" % name)
    previous = _active_theme.name
    _active_theme = THEMES[name]
    return previous


def color(role):
    """Resolve a semantic colour role through the currently active Theme."""
    return _active_theme.color(role)


# Compatibility names: RGB565 values of the default light Theme.  Internal UI
# code resolves roles through color(...) so it follows set_theme; callers can
# keep importing these constants for the Figma light values.
BACKGROUND = LIGHT_THEME.color("background")
ON_SURFACE = LIGHT_THEME.color("on_surface")
ON_SURFACE_VARIANT = LIGHT_THEME.color("on_surface_variant")
OUTLINE = LIGHT_THEME.color("outline")
OUTLINE_VARIANT = LIGHT_THEME.color("outline_variant")
PRIMARY = LIGHT_THEME.color("primary")
ON_PRIMARY = LIGHT_THEME.color("on_primary")
FOCUS = LIGHT_THEME.color("focus")
SURFACE_CONTAINER_HIGHEST = LIGHT_THEME.color("surface_container_highest")
STATUS_BAR = LIGHT_THEME.color("status_bar")
STATUS_FOREGROUND = LIGHT_THEME.color("status_foreground")
STATUS_BACK_FOREGROUND = LIGHT_THEME.color("status_back_foreground")
CONTROL_CONTAINER = LIGHT_THEME.color("control_container")
FIELD_CONTAINER = LIGHT_THEME.color("field_container")
FIELD_LABEL = LIGHT_THEME.color("field_label")
FIELD_OUTLINE = LIGHT_THEME.color("field_outline")
SELECT_OUTLINE = LIGHT_THEME.color("select_outline")
SELECT_DEFAULT_FOREGROUND = LIGHT_THEME.color("select_default_foreground")
BLACK = LIGHT_THEME.color("black")

# Layout constants are independent of the colour scheme.
LOGICAL_WIDTH = 320
LOGICAL_HEIGHT = 240
BUTTON_WIDTH = 180
BUTTON_HEIGHT = 28
FOCUS_OUTSET = 3
