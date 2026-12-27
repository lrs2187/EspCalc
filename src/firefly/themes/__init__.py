"""Firefly themes: class-based schemes plus the active-theme convenience API."""
from .theme import ThemeBase, rgb565
from .light import LightTheme
from .dark import DarkTheme
from .blue_lt import BlueLTTheme
from .blue_dt import BlueDTTheme

LIGHT_SCHEME = LightTheme.DEFAULT_SCHEME
DARK_SCHEME = DarkTheme.DEFAULT_SCHEME
BLUE_LT_SCHEME = BlueLTTheme.DEFAULT_SCHEME
BLUE_DT_SCHEME = BlueDTTheme.DEFAULT_SCHEME
LIGHT_THEME = LightTheme()
DARK_THEME = DarkTheme()
BLUE_LT_THEME = BlueLTTheme()
BLUE_DT_THEME = BlueDTTheme()
THEMES = {
    LIGHT_THEME.name: LIGHT_THEME,
    DARK_THEME.name: DARK_THEME,
    BLUE_LT_THEME.name: BLUE_LT_THEME,
    BLUE_DT_THEME.name: BLUE_DT_THEME,
}
_active_theme = LIGHT_THEME


def register_theme(theme):
    if not isinstance(theme, ThemeBase):
        raise TypeError("register_theme expects a ThemeBase")
    if theme.name in THEMES and THEMES[theme.name] is not theme:
        raise ValueError("theme already registered: %s" % theme.name)
    THEMES[theme.name] = theme
    return theme


def get_theme(name=None):
    if name is None:
        return _active_theme
    if name not in THEMES:
        raise KeyError("unknown theme: %s" % name)
    return THEMES[name]


def set_theme(name):
    global _active_theme
    if name not in THEMES:
        raise KeyError("unknown theme: %s" % name)
    previous = _active_theme.name
    _active_theme = THEMES[name]
    return previous


def color(role):
    return _active_theme.color(role)


def blend(foreground, backdrop, alpha):
    """Blend two active-theme roles at alpha; the result is an RGB565 colour."""
    return _active_theme.blend(foreground, backdrop, alpha)


LOGICAL_WIDTH = 320
LOGICAL_HEIGHT = 240
BUTTON_WIDTH = 180
BUTTON_HEIGHT = 28
FOCUS_OUTSET = 3

__all__ = [
    "ThemeBase", "LightTheme", "DarkTheme", "BlueLTTheme", "BlueDTTheme",
    "LIGHT_SCHEME", "DARK_SCHEME", "BLUE_LT_SCHEME", "BLUE_DT_SCHEME",
    "LIGHT_THEME", "DARK_THEME", "BLUE_LT_THEME", "BLUE_DT_THEME", "THEMES",
    "rgb565", "register_theme", "get_theme", "set_theme", "color", "blend",
    "LOGICAL_WIDTH", "LOGICAL_HEIGHT", "BUTTON_WIDTH", "BUTTON_HEIGHT", "FOCUS_OUTSET",
]
