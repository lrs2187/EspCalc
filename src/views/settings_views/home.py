"""Retained settings page: Theme and About rows matching the Figma design."""
from firefly.controls.basic import Button
from firefly.controls import ContentView, StackPanel
from firefly import themes as _theme
from ..common.status_bar import CLOCK_FALLBACK, StatusBar
from .about import AboutView
from .theme import ThemeView
from settings import (THEME_LABELS, normalize_theme, read_theme_name)
from versions import UI_VERSION

SETTINGS_PAGE_NAME = "设置"
THEME_ROW_LABEL = "主题"
ABOUT_ROW_LABEL = "关于"


class SettingsHomeView(ContentView):
    """Settings list; the theme row pushes the theme chooser page."""

    __slots__ = (
        "status", "layout", "body", "theme_button", "about_button",
        "_settings", "_theme_view", "_about_view", "save_result",
    )

    def __init__(self, parent_page_name="主页", time_text=CLOCK_FALLBACK,
                 colon_visible=True, settings=None):
        if settings is not None and (
                not callable(getattr(settings, "load", None)) or
                not callable(getattr(settings, "save", None))):
            raise TypeError("settings must provide load and save")
        self._settings = settings
        self._theme_view = None
        self._about_view = None
        self.save_result = None
        if settings is not None:
            theme_name = read_theme_name(settings)
        else:
            theme_name = normalize_theme(_theme.get_theme().name)
        ContentView.__init__(self, SETTINGS_PAGE_NAME)
        self.layout = self.add(StackPanel(spacing=8))
        self.status = self.layout.add(StatusBar(
            time_text, colon_visible=colon_visible, page_name=self.title,
            show_back=True, parent_page_name=parent_page_name))
        self.body = self.layout.add(StackPanel(spacing=8, margin=(8, 0, 8, 0)))
        self.theme_button = self.body.add(Button(
            THEME_ROW_LABEL, style="default", icon="both_label",
            glyph="theme", trailing_label=THEME_LABELS[theme_name],
            trailing_glyph="arrow_right", state="rest",
            action=self._open_theme))
        self.about_button = self.body.add(Button(
            ABOUT_ROW_LABEL, style="default", icon="both_label",
            glyph="info", trailing_label=UI_VERSION,
            trailing_glyph="arrow_right", state="rest",
            action=self._open_about))

    def _theme_changed(self):
        ContentView._theme_changed(self)
        if self._disposed:
            return
        button = self.theme_button
        if button is None:
            return
        label = THEME_LABELS.get(
            normalize_theme(_theme.get_theme().name))
        if label is not None and button.trailing_label.value != label:
            button.trailing_label.set(label)

    def _open_theme(self, now_ms):
        navigator = self.navigator
        if navigator is None:
            return False
        old = self._theme_view
        if old is not None:
            if old.parent is not None and not old._disposed:
                return False
            self._theme_view = None
        view = ThemeView(
            parent_page_name=self.title, time_text=self.status.time_text,
            colon_visible=self.status.colon_visible, settings=self._settings)
        self._theme_view = view
        try:
            navigator.push(view, initial_focus=view.selected_button)
        except BaseException:
            self._theme_view = None
            if view.parent is None and not view._disposed:
                view.dispose()
            raise
        return True

    def _open_about(self, now_ms):
        navigator = self.navigator
        if navigator is None:
            return False
        old = self._about_view
        if old is not None:
            if old.parent is not None and not old._disposed:
                return False
            self._about_view = None
        view = AboutView(
            parent_page_name=self.title, time_text=self.status.time_text,
            colon_visible=self.status.colon_visible)
        self._about_view = view
        try:
            navigator.push(view)
        except BaseException:
            self._about_view = None
            if view.parent is None and not view._disposed:
                view.dispose()
            raise
        return True

    def set_clock(self, time_text, colon_visible=True):
        if self._disposed:
            return None
        return self.status.set_clock(time_text, colon_visible)

    def dispose(self):
        if self._disposed:
            return
        self._theme_view = None
        self._about_view = None
        self._settings = None
        ContentView.dispose(self)
        self.status = None
        self.layout = None
        self.body = None
        self.theme_button = None
        self.about_button = None


__all__ = [
    "SettingsHomeView", "SETTINGS_PAGE_NAME", "THEME_ROW_LABEL",
    "ABOUT_ROW_LABEL",
]
