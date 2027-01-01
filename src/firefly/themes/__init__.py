"""Firefly themes: class-based schemes plus the active-theme convenience API."""
from .theme import ThemeBase, rgb565
from .light import LightTheme
from .dark import DarkTheme
from .blue_lt import BlueLTTheme
from .blue_dt import BlueDTTheme
from .dark_hc import DarkHCTheme

LIGHT_SCHEME = LightTheme.DEFAULT_SCHEME
DARK_SCHEME = DarkTheme.DEFAULT_SCHEME
DARK_HC_SCHEME = DarkHCTheme.DEFAULT_SCHEME
BLUE_LT_SCHEME = BlueLTTheme.DEFAULT_SCHEME
BLUE_DT_SCHEME = BlueDTTheme.DEFAULT_SCHEME
LIGHT_THEME = LightTheme()
DARK_THEME = DarkTheme()
DARK_HC_THEME = DarkHCTheme()
BLUE_LT_THEME = BlueLTTheme()
BLUE_DT_THEME = BlueDTTheme()
THEMES = {
    LIGHT_THEME.name: LIGHT_THEME,
    DARK_THEME.name: DARK_THEME,
    DARK_HC_THEME.name: DARK_HC_THEME,
    BLUE_LT_THEME.name: BLUE_LT_THEME,
    BLUE_DT_THEME.name: BLUE_DT_THEME,
}
_active_theme = LIGHT_THEME
_theme_watchers = []
_pixel_format = "rgb565"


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
    theme = THEMES[name]
    if theme is _active_theme:
        return previous
    _active_theme = theme
    for watcher in tuple(_theme_watchers):
        callback = getattr(watcher, "_theme_changed", None)
        if callback is not None:
            callback()
    return previous


def watch_theme(watcher):
    """Register an object whose _theme_changed() runs after a theme switch."""
    if watcher is None:
        raise TypeError("watch_theme expects a watcher")
    if watcher not in _theme_watchers:
        _theme_watchers.append(watcher)
    return watcher


def unwatch_theme(watcher):
    """Stop notifying a watcher; unknown watchers are ignored."""
    for index, item in enumerate(_theme_watchers):
        if item is watcher:
            del _theme_watchers[index]
            return True
    return False


def set_pixel_format(name):
    """Select the colour format returned by color()/blend(): rgb565 or rgb666."""
    global _pixel_format
    if name not in ("rgb565", "rgb666"):
        raise ValueError("unknown pixel format: %s" % (name,))
    previous = _pixel_format
    _pixel_format = name
    return previous


def pixel_format():
    return _pixel_format


def _pack_rgb(rgb):
    return (rgb[0] << 16) | (rgb[1] << 8) | rgb[2]


def color(role):
    if _pixel_format == "rgb666":
        # 24-bit sRGB token; the RGB666 engine writes the top six bits per channel.
        return _pack_rgb(_active_theme.rgb(role))
    return _active_theme.color(role)


def blend(foreground, backdrop, alpha):
    """Blend two active-theme roles at alpha in the active pixel format."""
    if _pixel_format != "rgb666":
        return _active_theme.blend(foreground, backdrop, alpha)
    if not isinstance(alpha, int) or isinstance(alpha, bool) or not 0 <= alpha <= 255:
        raise ValueError("alpha must be an integer 0..255")
    source = _active_theme.rgb(foreground)
    back = _active_theme.rgb(backdrop)
    inv = 255 - alpha
    return _pack_rgb(tuple((source[i] * alpha + back[i] * inv + 127) // 255 for i in range(3)))


LOGICAL_WIDTH = 320
LOGICAL_HEIGHT = 240
BUTTON_WIDTH = 180
BUTTON_HEIGHT = 28
FOCUS_OUTSET = 3

__all__ = [
    "ThemeBase", "LightTheme", "DarkTheme", "BlueLTTheme", "BlueDTTheme",
    "DarkHCTheme",
    "LIGHT_SCHEME", "DARK_SCHEME", "BLUE_LT_SCHEME", "BLUE_DT_SCHEME",
    "DARK_HC_SCHEME",
    "LIGHT_THEME", "DARK_THEME", "BLUE_LT_THEME", "BLUE_DT_THEME",
    "DARK_HC_THEME", "THEMES",
    "rgb565", "register_theme", "get_theme", "set_theme", "watch_theme",
    "unwatch_theme", "color", "blend", "set_pixel_format", "pixel_format",
    "LOGICAL_WIDTH", "LOGICAL_HEIGHT", "BUTTON_WIDTH", "BUTTON_HEIGHT", "FOCUS_OUTSET",
]
