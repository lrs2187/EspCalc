"""Retained theme chooser page: one full-width pill button per configured theme."""
from firefly.controls.basic import Button, TextBlock
from firefly.controls import ContentView, StackPanel
from firefly import themes as _theme
from ..common.status_bar import CLOCK_FALLBACK, StatusBar
from settings import (THEME_KEY, THEME_LABELS, THEME_ORDER, normalize_theme,
                      read_theme_name)

THEME_PAGE_NAME = "主题"
THEME_NOTE = "由于屏幕色准原因，不保证显示理想"


def _theme_action(view, name):
    def action(now_ms):
        return view.select_theme(name)
    return action


class ThemeView(ContentView):
    """Theme chooser: primary marks the configured theme; OK saves and closes.

    Moving focus only moves the focus ring.  The primary row stays on the
    configured theme until the focused row is confirmed (OK); BACK pops the
    page without touching the active theme or the saved configuration.
    """

    __slots__ = (
        "status", "layout", "body", "note", "buttons", "theme_names",
        "selected_theme", "_selected", "_settings", "save_result",
    )

    def __init__(self, parent_page_name="设置", time_text=CLOCK_FALLBACK,
                 colon_visible=True, settings=None):
        if settings is not None and (
                not callable(getattr(settings, "load", None)) or
                not callable(getattr(settings, "save", None))):
            raise TypeError("settings must provide load and save")
        self._settings = settings
        self.save_result = None
        if settings is not None:
            configured = read_theme_name(settings)
        else:
            configured = normalize_theme(_theme.get_theme().name)
        self.selected_theme = configured
        self._selected = configured
        ContentView.__init__(self, THEME_PAGE_NAME)
        self.layout = self.add(StackPanel(spacing=8))
        self.status = self.layout.add(StatusBar(
            time_text, colon_visible=colon_visible, page_name=self.title,
            show_back=True, parent_page_name=parent_page_name))
        self.body = self.layout.add(StackPanel(spacing=8, margin=(8, 0, 8, 0)))
        self.note = self.body.add(TextBlock(
            THEME_NOTE, font="regular14", color=_theme.color("on-background"),
            height=20))
        self.note.bind_theme(self.note.color, "on-background")
        self.theme_names = THEME_ORDER
        buttons = []
        for name in THEME_ORDER:
            button = self.body.add(Button(
                THEME_LABELS[name],
                style="primary" if name == self._selected else "default",
                icon="none", state="rest", action=_theme_action(self, name)))
            buttons.append(button)
        self.buttons = tuple(buttons)

    @property
    def selected_button(self):
        return self.buttons[self.theme_names.index(self._selected)]

    def select_theme(self, name):
        """OK on ``name``: apply it, persist it, then close the chooser.

        Without a navigator the page simply stays open on the new primary
        row (useful for standalone previews/tests).
        """
        if self._disposed:
            return False
        if name not in THEME_ORDER:
            raise ValueError("unknown theme: %s" % (name,))
        try:
            _theme.set_theme(name)
        except KeyError:
            return False
        self._selected = name
        self.selected_theme = name
        for theme_name, button in zip(self.theme_names, self.buttons):
            button.style = "primary" if theme_name == name else "default"
        host = self._host
        if host is not None:
            host.invalidate(None)
        settings = self._settings
        if settings is not None:
            data = dict(settings.load())
            data[THEME_KEY] = name
            source, error = settings.save(data)
            self.save_result = (source, error)
            if source is not None:
                print("SETTINGS_SAVED source=%s key=%s" % (source, THEME_KEY))
            else:
                print("SETTINGS_SAVE_FAILED key=%s error=%s" % (THEME_KEY, error))
        navigator = self.navigator
        if navigator is not None:
            navigator.pop()
        return True

    def set_clock(self, time_text, colon_visible=True):
        if self._disposed:
            return None
        return self.status.set_clock(time_text, colon_visible)

    def dispose(self):
        if self._disposed:
            return
        self._settings = None
        ContentView.dispose(self)
        self.status = None
        self.layout = None
        self.body = None
        self.note = None
        self.buttons = ()


__all__ = ["ThemeView", "THEME_PAGE_NAME", "THEME_NOTE"]
