"""Retained About page: title, software versions, separator and licence."""
from firefly.controls.basic import Border, TextBlock
from firefly.controls import ContentView, ScrollViewer, StackPanel
from firefly.constants import KeyKind
from firefly.core.input import KeyEventKind
from firefly import themes as _theme
from ..common.status_bar import CLOCK_FALLBACK, StatusBar
from versions import read_versions

ABOUT_PAGE_NAME = "关于"
ABOUT_TITLE = "ESP32-S3 Calc"
LICENSE_LINES = (
    "Copyright © 2026-2027 lrsgzs",
    "Licensed under MIT License",
)
VERSION_ROWS = (
    ("UI 版本", "ui"),
    ("MicroPython 版本", "micropython"),
    ("Firefly 前端版本", "firefly"),
    ("Firefly 固件版本", "firmware"),
)
ABOUT_SCROLL_STEP = 24
ABOUT_VIEWPORT_HEIGHT = 208


class AboutView(ContentView):
    """Read-only information page pushed from the Settings About row.

    The content is taller than the viewport at the bottom of the screen;
    UP/DOWN scroll the body through the clipped ScrollViewer viewport.
    """

    __slots__ = (
        "status", "layout", "viewport", "body", "title_block", "version_blocks",
        "separator", "license_lines", "versions", "_footer", "_license",
    )

    def __init__(self, parent_page_name="设置", time_text=CLOCK_FALLBACK,
                 colon_visible=True, versions=None):
        if versions is None:
            versions = read_versions()
        if not isinstance(versions, dict):
            raise TypeError("versions must be a mapping")
        self.versions = dict(versions)
        ContentView.__init__(self, ABOUT_PAGE_NAME)
        self.layout = self.add(StackPanel(spacing=8))
        self.status = self.layout.add(StatusBar(
            time_text, colon_visible=colon_visible, page_name=self.title,
            show_back=True, parent_page_name=parent_page_name))
        self.viewport = self.layout.add(ScrollViewer(height=ABOUT_VIEWPORT_HEIGHT))
        self.body = self.viewport.add(StackPanel(spacing=8, margin=(8, 0, 8, 0)))
        foreground = _theme.color("on-background")
        self.title_block = self.body.add(TextBlock(
            ABOUT_TITLE, font="regular20", color=foreground, height=29,
            align="center"))
        self.title_block.bind_theme(self.title_block.color, "on-background")
        blocks = []
        for label, key in VERSION_ROWS:
            value = self.versions.get(key, "")
            block = self.body.add(TextBlock(
                "%s：%s" % (label, value), font="regular16",
                color=foreground, height=23))
            block.bind_theme(block.color, "on-background")
            blocks.append(block)
        self.version_blocks = tuple(blocks)
        self._footer = self.body.add(StackPanel(spacing=7))
        self.separator = self._footer.add(Border(height=1))
        try:
            self.separator.background.set(_theme.color("outline"))
        except KeyError:
            pass
        self.separator.bind_theme(self.separator.background, "outline")
        self._license = self._footer.add(StackPanel(spacing=8))
        lines = []
        for text in LICENSE_LINES:
            line = self._license.add(TextBlock(
                text, font="regular16", color=foreground, height=23))
            line.bind_theme(line.color, "on-background")
            lines.append(line)
        self.license_lines = tuple(lines)

    @property
    def version_lines(self):
        return tuple(block.text.value for block in self.version_blocks)

    def handle_key(self, event, now_ms):
        if event.kind != KeyEventKind.DOWN:
            return False
        key = str(event.key).lower()
        if key == KeyKind.DOWN:
            return self.viewport.scroll_by(ABOUT_SCROLL_STEP)
        if key == KeyKind.UP:
            return self.viewport.scroll_by(-ABOUT_SCROLL_STEP)
        return False

    def set_clock(self, time_text, colon_visible=True):
        if self._disposed:
            return None
        return self.status.set_clock(time_text, colon_visible)

    def dispose(self):
        if self._disposed:
            return
        ContentView.dispose(self)
        self.status = None
        self.layout = None
        self.viewport = None
        self.body = None
        self.title_block = None
        self.version_blocks = ()
        self.separator = None
        self.license_lines = ()
        self._footer = None
        self._license = None


__all__ = [
    "AboutView", "ABOUT_PAGE_NAME", "ABOUT_TITLE", "LICENSE_LINES",
    "VERSION_ROWS", "ABOUT_SCROLL_STEP", "ABOUT_VIEWPORT_HEIGHT",
]
