"""Generic retained content surface; concrete views compose their own chrome."""
from .basic import Border
from .. import themes as _theme


class ContentView(Border):
    """A generic content surface with an optional read-only title.

    It paints only its own background; concrete pages compose their own layout
    root and status bar. Its size can be driven by its parent like any control.
    """
    __slots__ = ("_title", "_navigator")

    def __init__(self, title="", width=None, height=None, background=None,
                 margin=0, horizontal_alignment="stretch",
                 vertical_alignment="stretch"):
        if not isinstance(title, str):
            raise TypeError("title must be a string")
        self._title = title
        self._navigator = None
        themed = background is None
        if themed:
            background = _theme.color("background")
        Border.__init__(self, width=width, height=height, margin=margin,
                        horizontal_alignment=horizontal_alignment,
                        vertical_alignment=vertical_alignment,
                        background=background)
        if themed:
            self.bind_theme(self.background, "background")

    @property
    def title(self):
        return self._title

    @property
    def navigator(self):
        """The NavigationView that owns this page, assigned by push()."""
        return self._navigator

    def _bind_navigator(self, navigator):
        if self._disposed:
            raise RuntimeError("cannot bind a disposed content view")
        if navigator is None:
            raise ValueError("navigator must not be None")
        if self._navigator is not None:
            raise ValueError("content view already has a navigator")
        self._navigator = navigator

    def _unbind_navigator(self, navigator):
        if self._navigator is navigator:
            self._navigator = None

    def _dispose_contents(self):
        self._navigator = None
        Border._dispose_contents(self)