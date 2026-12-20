"""Small screen stack for Firefly views with a shell-owned clock.

Pages are plain objects with ``title`` and
``build(time_text, colon_visible, parent_title=None) -> Node``.  The navigator
keeps live page state in the stack, injects the previous page title into the
next view and forwards logical keys: Runtime owns focus/activation for auto
Button/TextField nodes, a page may handle other keys (for example cycling
InputMethod candidates), and Back pops the stack.  Nothing polls or sleeps.
"""


class Navigator:
    def __init__(self, runtime, time_text, colon_visible=True, root=None, adopt=False):
        if not isinstance(time_text, str):
            raise TypeError("time_text must be a string")
        if not isinstance(colon_visible, bool):
            raise TypeError("colon_visible must be a bool")
        self.runtime = runtime
        self.time_text = time_text
        self.colon_visible = colon_visible
        self._entries = []  # [page, focus_when_left]
        if root is not None:
            self._attach(root)
            self._entries.append([root, None])
            if not adopt:
                self._show(root, entering=True)

    def _attach(self, page):
        if not isinstance(getattr(page, "title", None), str) or not callable(getattr(page, "build", None)):
            raise TypeError("a page needs a string title and a build() view method")
        page.navigator = self

    @property
    def current(self):
        return self._entries[-1][0] if self._entries else None

    @property
    def depth(self):
        return len(self._entries)

    @property
    def titles(self):
        return tuple(entry[0].title for entry in self._entries)

    def _parent_title(self):
        return self._entries[-2][0].title if len(self._entries) > 1 else None

    def _show(self, page, entering=False, focus=None, redraw=True):
        view = page.build(self.time_text, self.colon_visible, self._parent_title())
        if entering and focus is None:
            focus = getattr(page, "initial_focus", None)
        self.runtime.set_view(view, redraw=redraw, focus=focus)

    def push(self, page):
        if self._entries:
            self._entries[-1][1] = self.runtime.focused_key
        self._attach(page)
        self._entries.append([page, None])
        self._show(page, entering=True)
        return page

    def back(self):
        if len(self._entries) <= 1:
            return False
        self._entries.pop()
        page, saved_focus = self._entries[-1]
        self._show(page, focus=saved_focus)
        return True

    def refresh(self, redraw=True):
        page = self.current
        if page is None:
            return self.runtime.surface
        return self.runtime.set_view(page.build(self.time_text, self.colon_visible, self._parent_title()), redraw=redraw)

    def update_clock(self, time_text, colon_visible, redraw=False):
        """Replace the clock on the live page without losing its state/focus."""
        if not isinstance(time_text, str) or not isinstance(colon_visible, bool):
            raise TypeError("clock text must be a string and colon_visible a bool")
        if time_text == self.time_text and colon_visible == self.colon_visible:
            return False
        self.time_text = time_text
        self.colon_visible = colon_visible
        page = self.current
        if page is not None:
            view = page.build(time_text, colon_visible, self._parent_title())
            self.runtime.set_view(view, redraw=redraw)
        return True

    def tick(self, now_ms=None):
        """Let the active page expire timed input state without redrawing."""
        tick = getattr(self.current, "tick", None) if self.current is not None else None
        if tick is None:
            return False
        return bool(tick(now_ms))

    def handle_key(self, key):
        """Deliver one logical key; return True when the UI consumed it."""
        if not isinstance(key, str):
            return False
        logical = key.lower()
        if logical == "back":
            page = self.current
            handler = getattr(page, "handle_back", None) if page is not None else None
            if handler is not None:
                handled = bool(handler())
                # Back may edit the current page in place (for example
                # clearing an InputMethod composition) instead of popping it.
                if handled and self.current is page:
                    self.refresh()
                return handled
            return self.back()
        page = self.current
        if page is None:
            return False
        handler = getattr(page, "handle_key", None)
        if handler is not None and handler(logical):
            if self.current is page:
                self.refresh()
            return True
        return self.runtime.handle_key(logical)
