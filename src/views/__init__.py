"""Concrete EspCalc pages built with the reusable Firefly controls."""
from .splash import MIN_VISIBLE_MS, SplashView, build_splash
from .home import HOME_ENTRIES, HomeView, WELCOME, build_home
from .menu import MenuView
from .quickapps import QuickAppView, QuickAppsView
from .settings_views import SettingsHomeView, AboutView, ThemeView
from .common.input_method import InputMethodView
from .common.message_box import MessageBoxView
from .common.status_bar import CLOCK_FALLBACK, StatusBar

__all__ = [
    "HomeView", "HOME_ENTRIES", "WELCOME", "build_home",
    "InputMethodView", "MenuView", "MessageBoxView",
    "QuickAppView", "QuickAppsView",
    "MIN_VISIBLE_MS", "SplashView", "build_splash",
    "CLOCK_FALLBACK", "StatusBar", "SettingsHomeView", "ThemeView",
    "AboutView",
]
