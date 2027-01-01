"""Retained Backlight page: 16 brightness levels, adjusted with LEFT/RIGHT."""
from firefly.controls.basic import TextBlock
from firefly.controls import ContentView, StackPanel
from firefly.constants import KeyKind
from firefly.core.input import KeyEventKind
from firefly import themes as _theme
from ..common.status_bar import CLOCK_FALLBACK, StatusBar
from backlight import (BACKLIGHT_KEY, BACKLIGHT_MAX, BACKLIGHT_MIN,
                       read_backlight_level)

BACKLIGHT_PAGE_NAME = "背光"
BACKLIGHT_TITLE = "背光等级："
BACKLIGHT_NOTICE = "按 ←/→ 调整"


class BacklightView(ContentView):
    """Brightness page from the Figma settings flow.

    LEFT steps one level down, RIGHT one level up.  A change is applied to
    the panel and saved immediately, so BACK simply closes the page without
    needing a confirmation.  Levels are clamped to 1..16; pressing against
    a limit is consumed without changing anything.
    """

    __slots__ = (
        "status", "layout", "body", "title_block", "level_block",
        "notice_block", "level", "_settings", "_backlight", "_on_change",
        "save_result",
    )

    def __init__(self, parent_page_name="设置", time_text=CLOCK_FALLBACK,
                 colon_visible=True, settings=None, backlight=None,
                 on_change=None):
        if settings is not None and (
                not callable(getattr(settings, "load", None)) or
                not callable(getattr(settings, "save", None))):
            raise TypeError("settings must provide load and save")
        if backlight is not None and not callable(backlight):
            raise TypeError("backlight must be callable or None")
        if on_change is not None and not callable(on_change):
            raise TypeError("on_change must be callable or None")
        self._settings = settings
        self._backlight = backlight
        self._on_change = on_change
        self.save_result = None
        self.level = read_backlight_level(settings)
        ContentView.__init__(self, BACKLIGHT_PAGE_NAME)
        self.layout = self.add(StackPanel(spacing=8))
        self.status = self.layout.add(StatusBar(
            time_text, colon_visible=colon_visible, page_name=self.title,
            show_back=True, parent_page_name=parent_page_name))
        self.body = self.layout.add(StackPanel(spacing=8, margin=(8, 0, 8, 0)))
        foreground = _theme.color("on-background")
        self.title_block = self.body.add(TextBlock(
            BACKLIGHT_TITLE, font="regular16", color=foreground, height=23))
        self.title_block.bind_theme(self.title_block.color, "on-background")
        self.level_block = self.body.add(TextBlock(
            str(self.level), font="regular32", color=foreground, height=46))
        self.level_block.bind_theme(self.level_block.color, "on-background")
        self.notice_block = self.body.add(TextBlock(
            BACKLIGHT_NOTICE, font="regular14", color=foreground, height=20))
        self.notice_block.bind_theme(self.notice_block.color, "on-background")

    def handle_key(self, event, now_ms):
        if self._disposed or event.kind != KeyEventKind.DOWN:
            return False
        key = str(event.key).lower()
        if key == KeyKind.LEFT:
            return self.adjust_level(-1)
        if key == KeyKind.RIGHT:
            return self.adjust_level(1)
        return False

    def adjust_level(self, delta):
        """Move by delta levels, clamp to 1..16, apply, save and notify."""
        if self._disposed:
            return False
        target = self.level + delta
        if target < BACKLIGHT_MIN:
            target = BACKLIGHT_MIN
        elif target > BACKLIGHT_MAX:
            target = BACKLIGHT_MAX
        if target == self.level:
            return True
        self.level = target
        self.level_block.text.set(str(target))
        backlight = self._backlight
        if backlight is not None:
            backlight(target)
        self._persist_level(target)
        changed = self._on_change
        if changed is not None:
            changed(target)
        return True

    def _persist_level(self, level):
        settings = self._settings
        if settings is None:
            return
        try:
            data = dict(settings.load())
        except Exception:
            data = {}
        data[BACKLIGHT_KEY] = level
        source, error = settings.save(data)
        self.save_result = (source, error)
        if source is not None:
            print("SETTINGS_SAVED source=%s key=%s" % (source, BACKLIGHT_KEY))
        else:
            print("SETTINGS_SAVE_FAILED key=%s error=%s" % (BACKLIGHT_KEY, error))

    def set_clock(self, time_text, colon_visible=True):
        if self._disposed:
            return None
        return self.status.set_clock(time_text, colon_visible)

    def dispose(self):
        if self._disposed:
            return
        self._settings = None
        self._backlight = None
        self._on_change = None
        ContentView.dispose(self)
        self.status = None
        self.layout = None
        self.body = None
        self.title_block = None
        self.level_block = None
        self.notice_block = None


__all__ = [
    "BacklightView", "BACKLIGHT_PAGE_NAME", "BACKLIGHT_TITLE",
    "BACKLIGHT_NOTICE",
]
