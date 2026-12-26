"""Navigation stack with retained pages and per-page focus restoration."""
from ..constants import KeyKind
from ..core.control import Control
from ..core.focus import FocusManager
from ..core.input import KeyEventKind
from .basic import Border
from .content_view import ContentView


class NavigationView(Border):
    """Hosts a page stack.  Dialogs overlay the page that opened them.

    A normal push hides the previous page but keeps its focus in the focus
    manager's scope stack.  A dialog push leaves the background page mounted
    while moving all key routing (and therefore focus) to the dialog.  POP
    restores the previous page's focus if it is still usable.  BACK is offered
    to the top view's handle_back(now) first, then pops if possible.
    """
    __slots__ = ("focus_manager", "_entries")

    def __init__(self, focus_manager=None, children=None, width=320, height=240,
                 margin=0, horizontal_alignment='stretch',
                 vertical_alignment='stretch'):
        Border.__init__(self, children=children, width=width, height=height,
                        margin=margin, horizontal_alignment=horizontal_alignment,
                        vertical_alignment=vertical_alignment, background=None)
        self.focus_manager = focus_manager if focus_manager is not None else FocusManager()
        self._entries = []

    @property
    def current(self):
        if not self._entries:
            return None
        return self._entries[-1][0]

    @property
    def depth(self):
        return len(self._entries)

    @property
    def views(self):
        return tuple(entry[0] for entry in self._entries)

    def _validate_focus(self, view, initial_focus):
        if initial_focus is None:
            return
        if not isinstance(initial_focus, Control):
            raise TypeError("initial_focus must be a Control or None")
        cursor = initial_focus
        while cursor is not None and cursor is not view:
            cursor = cursor.parent
        if cursor is None or not initial_focus.is_focusable():
            raise ValueError("initial focus must be focusable and inside the pushed view")

    def push(self, view, dialog=False, initial_focus=None):
        """Push a view and focus it; dialog=True keeps the previous view painted."""
        if not isinstance(view, Control):
            raise TypeError("navigation views must be Controls")
        if not isinstance(dialog, bool):
            raise TypeError("dialog must be True or False")
        if view.parent is not None:
            raise ValueError("view already has a parent")
        for entry in self._entries:
            if entry[0] is view:
                raise ValueError("view is already in this navigation stack")
        self._validate_focus(view, initial_focus)
        previous = self.current
        content = view if isinstance(view, ContentView) else None
        if content is not None and content.navigator is not None:
            raise ValueError("content view already has a navigator")
        self.add(view)
        bound = False
        try:
            if content is not None:
                content._bind_navigator(self)
                bound = True
            self.focus_manager.push_scope(view, initial_focus)
        except BaseException:
            if bound:
                content._unbind_navigator(self)
            self.remove(view)
            raise
        self._entries.append([view, dialog])
        if previous is not None and not dialog and previous.parent is self:
            self.remove(previous)
        return view

    def pop(self):
        """Pop the top view, restore saved focus, and return that focus."""
        if len(self._entries) <= 1:
            raise RuntimeError("cannot pop the root page")
        top = self._entries[-1][0]
        previous = self._entries[-2][0]
        if previous.parent is not self:
            self.add(previous)
        target = self.focus_manager.pop_scope()
        if top.parent is self:
            self.remove(top)
        self._entries.pop()
        if isinstance(top, ContentView):
            top._unbind_navigator(self)
        top.dispose()
        return target

    def handle_key(self, event, now_ms):
        if event.kind != KeyEventKind.DOWN or str(event.key).lower() != KeyKind.BACK:
            return False
        if not self._entries:
            return False
        top = self._entries[-1][0]
        if top.handle_back(now_ms):
            return True
        if not self._entries or self._entries[-1][0] is not top:
            return True
        if len(self._entries) > 1:
            self.pop()
            return True
        return False

    def dispose(self):
        if self._disposed:
            return
        # Normal pushes detach hidden pages from children, so disposing via the
        # control tree alone would leave their subscriptions and sessions live.
        views = [entry[0] for entry in self._entries]
        self._entries = []
        self.focus_manager.clear_scopes()
        for view in views:
            if isinstance(view, ContentView):
                view._unbind_navigator(self)
        for view in views:
            view.dispose()
        Border.dispose(self)
