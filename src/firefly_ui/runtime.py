"""Tiny focus/action runtime for Firefly screens; no polling, no timers."""
from .nodes import Box, Button, TextField
from .renderer import render_tree
from .surface import Surface
from . import theme as _theme
from .theme import LOGICAL_WIDTH, LOGICAL_HEIGHT


def _walk(node, out):
    out.append(node)
    if isinstance(node, Box):
        for child in node.children:
            _walk(child, out)


class Runtime:
    """Owns one focused auto button and records its latest action.

    Applications stay in charge of state: handle_key may update their state,
    then the caller supplies a new immutable tree with set_view(view).  UI
    nodes never call drivers, sleep, or schedule continuous frames.
    """

    def __init__(self, view, width=LOGICAL_WIDTH, height=LOGICAL_HEIGHT,
                 surface=None, focused_key=None):
        self.width = width
        self.height = height
        if surface is None:
            surface = Surface(width, height, _theme.color("background"))
        self.surface = surface
        self.view = view
        self.revision = 0
        self.last_action = None
        self._focus_order = []
        self._actions = {}
        self._button_keys = set()
        self._bind(view)
        self.focused_key = focused_key if focused_key in self._focus_order else (self._focus_order[0] if self._focus_order else None)
        self.refresh()

    def _bind(self, view):
        nodes = []
        _walk(view, nodes)
        self._focus_order = []
        self._actions = {}
        self._button_keys = set()
        for node in nodes:
            if isinstance(node, (Button, TextField)) and node.state == 'auto' and node.key is not None:
                if node.key in self._focus_order:
                    raise ValueError('duplicate focus key: %r' % (node.key,))
                self._focus_order.append(node.key)
                self._actions[node.key] = node.action
                if isinstance(node, Button):
                    self._button_keys.add(node.key)
            elif isinstance(node, (Button, TextField)) and node.state == 'auto':
                raise ValueError('an auto button or text field needs a non-None key')

    def set_view(self, view, redraw=True, focus=None):
        """Replace the immutable view, retaining focus where possible.

        A board shell may already have updated a small dirty region itself;
        redraw=False commits the new tree without rendering the whole frame.
        The next focus/refresh operation still paints the current tree.
        """
        self.view = view
        self._bind(view)
        if focus in self._focus_order:
            self.focused_key = focus
        elif self.focused_key not in self._focus_order:
            self.focused_key = self._focus_order[0] if self._focus_order else None
        if not redraw:
            return self.surface
        return self.refresh()

    def refresh(self):
        render_tree(self.view, self.width, self.height, self.surface, self)
        self.revision += 1
        return self.surface

    def focus(self, key):
        if key not in self._focus_order:
            return False
        if key != self.focused_key:
            self.focused_key = key
            self.refresh()
        return True

    def focus_next(self, step=1):
        if not self._focus_order:
            return False
        at = self._focus_order.index(self.focused_key)
        self.focused_key = self._focus_order[(at + step) % len(self._focus_order)]
        self.refresh()
        return True

    def activate(self):
        if self.focused_key is None:
            return None
        action = self._actions[self.focused_key]
        result = action() if callable(action) else action
        self.last_action = result
        return result

    def handle_key(self, key):
        """Handle logical UI keys for focus and activation.

        Down/Tab/Right and Up/Shift+Tab/Left move focus; Enter/Space/OK
        activate the focused control.  EXE/OK also activate focused Buttons,
        while EXE remains available to a page (for example a newline in the
        input editor) and never activates an automatic TextField.  Returns
        True when consumed; this is an input contract, not a key driver.
        """
        k = key.lower()
        if k in ('down', 'tab', 'right', 'next'):
            return self.focus_next(1)
        if k in ('up', 'shift_tab', 'backtab', 'left', 'prev'):
            return self.focus_next(-1)
        if k in ('enter', 'space', 'ok', 'return'):
            if self.focused_key is None:
                return False
            self.activate()
            return True
        if k == 'exe':
            if self.focused_key is None or self.focused_key not in self._button_keys:
                return False
            self.activate()
            return True
        return False
