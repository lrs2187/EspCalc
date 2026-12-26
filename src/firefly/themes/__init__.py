"""Firefly themes: class-based schemes plus the active-theme convenience API."""
from .palette import PALETTE
from .theme import ThemeBase, LightTheme, rgb565

LIGHT_SCHEME = LightTheme.DEFAULT_SCHEME
LIGHT_THEME = LightTheme()
THEMES = {LIGHT_THEME.name: LIGHT_THEME}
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


# Default-light compatibility constants; live UI code calls color(role).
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

LOGICAL_WIDTH = 320
LOGICAL_HEIGHT = 240
BUTTON_WIDTH = 180
BUTTON_HEIGHT = 28
FOCUS_OUTSET = 3

__all__ = [
    "ThemeBase", "LightTheme", "PALETTE", "LIGHT_SCHEME", "LIGHT_THEME", "THEMES",
    "rgb565", "register_theme", "get_theme", "set_theme", "color",
    "LOGICAL_WIDTH", "LOGICAL_HEIGHT", "BUTTON_WIDTH", "BUTTON_HEIGHT", "FOCUS_OUTSET",
]