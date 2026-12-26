from ..core.display import IDisplay


class DisplayST7789(IDisplay):
    """Thin IDisplay wrapper around the existing ST7789 driver instance."""

    __slots__ = ("_panel",)

    def __init__(self, panel):
        if panel is None:
            raise ValueError("panel must not be None")
        self._panel = panel

    def show(self, surface):
        self._panel.show(surface)

    def show_region(self, surface, x, y):
        self._panel.show_region(surface, x, y)
