"""Transparent input adapter for focus navigation defaults."""
from ..constants import KeyKind
from ..core.focus import FocusManager
from ..core.input import KeyEvent, KeyEventKind
from .basic import Border


class FocusWrapper(Border):
    """Transparent root container that turns direction/confirm keys into focus actions.

    It handles only events that bubble through its handle_key; it never
    registers global input hooks.  Bind InputService.set_key_handler to
    wrapper.focus_manager.handle_key so child controls get events first.
    """
    __slots__ = ("focus_manager",)

    def __init__(self, focus_manager=None, children=None, width=320, height=240,
                 margin=0, horizontal_alignment='stretch',
                 vertical_alignment='stretch'):
        if focus_manager is None:
            focus_manager = FocusManager()
        Border.__init__(self, children=children, width=width, height=height,
                         margin=margin, horizontal_alignment=horizontal_alignment,
                         vertical_alignment=vertical_alignment, background=None)
        self.focus_manager = focus_manager

    def handle_key(self, event, now_ms):
        if event.kind != KeyEventKind.DOWN:
            return False
        manager = self.focus_manager
        key = str(event.key).lower()
        if key in (KeyKind.DOWN, KeyKind.RIGHT, "tab", "next"):
            return manager.focus_next(1)
        if key in (KeyKind.UP, KeyKind.LEFT, "shift_tab", "backtab", "prev"):
            return manager.focus_next(-1)
        if key in (KeyKind.OK, "enter", "space", "return"):
            return manager.activate(now_ms)
        return False
