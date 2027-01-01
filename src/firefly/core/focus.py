"""Focus scopes and key routing for the retained Firefly controls."""
from ..constants import KeyKind
from .control import Control, flatten_controls
from .input import KeyEvent, KeyEventKind


class FocusManager:
    """Owns a stack of focus scopes and routes key events by bubbling.

    Each scope keeps its root and current focus.  Pushing a scope blurs the
    previous one but remembers its focus; popping restores that focus when it
    is still usable, otherwise it selects the first usable control.  Keys start
    at the focused control and walk parent links; a truthy handle_key stops
    bubbling.  FocusWrapper, the root ancestor, handles direction and confirm
    defaults; the manager only adds the EXE-on-Button fallback after bubbling.
    """
    __slots__ = ("_scopes",)

    def __init__(self):
        self._scopes = []

    @property
    def focused(self):
        if not self._scopes:
            return None
        return self._scopes[-1][1]

    @property
    def scope_root(self):
        if not self._scopes:
            return None
        return self._scopes[-1][0]

    @property
    def scope_depth(self):
        return len(self._scopes)

    def _active(self):
        if not self._scopes:
            return None
        return self._scopes[-1]

    def _contains(self, root, control):
        cursor = control
        while cursor is not None:
            if cursor is root:
                return True
            cursor = cursor.parent
        return False

    def _focusables(self, root):
        result = []
        for control in flatten_controls(root):
            if control.is_focusable():
                result.append(control)
        return result

    def _ensure_visible(self, control):
        cursor = control
        while cursor is not None:
            method = getattr(cursor, "ensure_visible", None)
            if method is not None:
                method(control)
            cursor = cursor.parent

    def push_scope(self, root, initial_focus=None):
        """Enter a new focus scope; blur the old one and focus its first item."""
        if not isinstance(root, Control):
            raise TypeError("scope root must be a Control")
        if initial_focus is not None:
            if not isinstance(initial_focus, Control):
                raise TypeError("initial_focus must be a Control or None")
            if not self._contains(root, initial_focus) or not initial_focus.is_focusable():
                raise ValueError("initial focus must be focusable and inside the scope")
        if self._scopes:
            previous = self._scopes[-1]
            old = previous[1]
            if old is not None:
                previous[2] = old
                previous[1] = None
                old.on_focused_changed(False)
        candidates = self._focusables(root)
        if initial_focus is not None:
            target = initial_focus
        elif candidates:
            target = candidates[0]
        else:
            target = None
        entry = [root, None, None]
        self._scopes.append(entry)
        if target is not None:
            entry[1] = target
            target.on_focused_changed(True)
            self._ensure_visible(target)
        return target

    def pop_scope(self):
        """Leave the top scope and restore the previous scope's usable focus."""
        if len(self._scopes) <= 1:
            raise RuntimeError("cannot pop the final focus scope")
        leaving = self._scopes.pop()
        old = leaving[1]
        leaving[1] = None
        if old is not None:
            old.on_focused_changed(False)
        entry = self._scopes[-1]
        candidates = self._focusables(entry[0])
        target = entry[2]
        if target is not None:
            usable = target.is_focusable() and self._contains(entry[0], target)
        else:
            usable = False
        if not usable:
            target = candidates[0] if candidates else None
        entry[2] = None
        entry[1] = target
        if target is not None:
            target.on_focused_changed(True)
            self._ensure_visible(target)
        return target

    def clear_scopes(self):
        """Drop all scopes during owner teardown, without focus notifications."""
        self._scopes = []

    def _set_focus(self, entry, control):
        old = entry[1]
        if old is control:
            return True
        if old is not None:
            old.on_focused_changed(False)
        entry[1] = control
        if control is not None:
            control.on_focused_changed(True)
            self._ensure_visible(control)
        return True

    def focus(self, control):
        """Focus an eligible control in the active scope; return success."""
        entry = self._active()
        if entry is None or not isinstance(control, Control):
            return False
        if not self._contains(entry[0], control) or not control.is_focusable():
            return False
        return self._set_focus(entry, control)

    def refresh_focus(self):
        """Repair the active focus after its control tree changed.

        Keep a still-attached, focusable control; otherwise move focus to the
        first usable control in the active scope, or to None when it has no
        focusable controls.  Returns the resulting focused control.
        """
        entry = self._active()
        if entry is None:
            return None
        current = entry[1]
        if (current is not None and current.is_focusable()
                and self._contains(entry[0], current)):
            return current
        candidates = self._focusables(entry[0])
        target = candidates[0] if candidates else None
        self._set_focus(entry, target)
        return target

    def focus_next(self, step=1):
        """Move through focusable controls in preorder, wrapping at the ends."""
        entry = self._active()
        if entry is None:
            return False
        candidates = self._focusables(entry[0])
        if not candidates:
            return False
        current = entry[1]
        try:
            index = candidates.index(current)
        except ValueError:
            index = -1 if step > 0 else 0
        target = candidates[(index + step) % len(candidates)]
        return self._set_focus(entry, target)

    def activate(self, now_ms):
        """Invoke the focused control; consumed only when focus is usable."""
        entry = self._active()
        if entry is None or entry[1] is None:
            return False
        target = entry[1]
        if not target.is_focusable():
            return False
        target.activate(now_ms)
        return True

    def handle_key(self, event, now_ms):
        """Bubble event from focus up through the wrapper; return consumed."""
        entry = self._active()
        if entry is None:
            return False
        focused = entry[1]
        if event.kind == KeyEventKind.DOWN:
            page_key = str(event.key).lower()
            if page_key in (KeyKind.PAGE_DOWN, "pagedown", "next_page",
                            KeyKind.PAGE_UP, "pageup", "previous_page"):
                # A page root may claim PageUp/PageDown explicitly before
                # the generic four-direction scroll-page fallback runs.
                page_hook = getattr(entry[0], "handle_page_key", None)
                if page_hook is not None and page_hook(event, now_ms):
                    return True
                if page_key in (KeyKind.PAGE_DOWN, "pagedown", "next_page"):
                    return self._repeat_direction(KeyKind.DOWN, now_ms)
                return self._repeat_direction(KeyKind.UP, now_ms)
        cursor = focused if focused is not None else entry[0]
        while cursor is not None:
            if cursor.handle_key(event, now_ms):
                return True
            cursor = cursor.parent
        if event.kind == KeyEventKind.DOWN and str(event.key).lower() == KeyKind.EXE:
            if focused is not None and focused.is_focusable():
                accepts = getattr(focused, "activates_on_exe", None)
                if accepts is not None and accepts():
                    return self.activate(now_ms)
        return False

    def _repeat_direction(self, direction, now_ms):
        """Treat PageDown/PageUp as four ordinary routed presses."""
        handled = False
        for unused_index in range(4):
            if self.handle_key(KeyEvent(direction, KeyEventKind.DOWN), now_ms):
                handled = True
        return handled
