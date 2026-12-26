"""Retained field and icon controls used by the editable menu pages."""
from ..core.control import Control
from ..core.property import Invalidation, Property
from .basic import measure_text

TEXT_FIELD_HEIGHT = 28
FIELD_NATURAL_WIDTH = 198
INPUT_SELECT_NATURAL_HEIGHT = 33
ICON_SIZE = 16

class Icon(Control):
    """A small monochrome glyph from the bundled icon font."""
    __slots__ = ("glyph", "color")

    def __init__(self, glyph="arrow_right", color=None, width=ICON_SIZE,
                 height=ICON_SIZE, min_width=0, min_height=0, max_width=None,
                 max_height=None, margin=0, horizontal_alignment="stretch",
                 vertical_alignment="stretch"):
        Control.__init__(self, width=width, height=height, min_width=min_width,
                         min_height=min_height, max_width=max_width, max_height=max_height,
                         margin=margin, horizontal_alignment=horizontal_alignment,
                         vertical_alignment=vertical_alignment)
        self.glyph = glyph
        self.color = Property(color, Invalidation.AFFECTS_RENDER)
        self._watch(self.color)

    def _measure(self, available_width, available_height):
        return ICON_SIZE, ICON_SIZE


class TextField(Control):
    """A 28 px editable field with a value, label and leading icon; the parent sizes it."""
    __slots__ = ("value", "label", "state", "action", "icon", "_focus_outset")

    def __init__(self, value="Text", label="Label", state="rest", action=None,
                 icon="settings", width=None, height=None, min_width=0, min_height=0,
                 max_width=None, max_height=None, margin=0,
                 horizontal_alignment="stretch", vertical_alignment="stretch"):
        Control.__init__(self, width=width, height=height, min_width=min_width,
                         min_height=min_height, max_width=max_width, max_height=max_height,
                         margin=margin, horizontal_alignment=horizontal_alignment,
                         vertical_alignment=vertical_alignment)
        if action is not None and not callable(action):
            raise TypeError("field action must be callable or None")
        if state not in ("rest", "focused", "disabled"):
            raise ValueError("unknown text field state: %s" % state)
        self.state = state
        self.action = action
        self.icon = icon
        from .. import themes as _theme
        self._focus_outset = _theme.FOCUS_OUTSET
        self.value = Property(value, Invalidation.AFFECTS_RENDER)
        self.label = Property(label, Invalidation.AFFECTS_RENDER)
        self._watch(self.value)
        self._watch(self.label)

    def _measure(self, available_width, available_height):
        return FIELD_NATURAL_WIDTH, TEXT_FIELD_HEIGHT

    def is_focusable(self):
        return self.state != "disabled"

    def on_focused_changed(self, focused):
        if focused:
            if self.state != "disabled":
                self.state = "focused"
        elif self.state == "focused":
            self.state = "rest"
        if self._host is not None:
            self._invalidate(Invalidation.AFFECTS_RENDER)

    def _visual_bounds(self):
        bounds = Control._visual_bounds(self)
        if bounds is None:
            return None
        outset = self._focus_outset
        x, y, width, height = bounds
        return (x - outset, y - outset, width + 2 * outset, height + 2 * outset)

    def activate(self, now_ms):
        if self.state == "disabled" or self.action is None:
            return False
        self.action(now_ms)
        return True

    def activates_on_exe(self):
        return self.state != "disabled"


class InputSelect(Control):
    """One non-focusable candidate chip."""
    __slots__ = ("label", "selected")

    def __init__(self, label="你好", selected=False, width=None, height=None,
                 min_width=0, min_height=0, max_width=None, max_height=None,
                 margin=0, horizontal_alignment="stretch", vertical_alignment="stretch"):
        Control.__init__(self, width=width, height=height, min_width=min_width,
                         min_height=min_height, max_width=max_width, max_height=max_height,
                         margin=margin, horizontal_alignment=horizontal_alignment,
                         vertical_alignment=vertical_alignment)
        if not isinstance(label, str) or not label:
            raise ValueError("input select label must be a non-empty string")
        if not isinstance(selected, bool):
            raise ValueError("input select selected must be a bool")
        self.label = Property(label, Invalidation.AFFECTS_MEASURE)
        self.selected = Property(selected, Invalidation.AFFECTS_RENDER)
        self._watch(self.label)
        self._watch(self.selected)

    def _measure(self, available_width, available_height):
        return 18 + measure_text(self.label.value, "regular16"), INPUT_SELECT_NATURAL_HEIGHT
