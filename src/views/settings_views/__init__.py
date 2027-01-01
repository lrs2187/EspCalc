"""Pages opened from the Settings list: the theme chooser and About."""
from .home import SettingsHomeView
from .theme import ThemeView
from .about import AboutView

__all__ = ["SettingsHomeView", "ThemeView", "AboutView"]
