"""Small retained controls with automatic parent-owned layout."""
from ..core.control import Control
from ..core.property import Invalidation, Property
from ..core import assets as _assets
from ..core import font as _fonts
from ..core.font import measure_text
from ..core.layout import validate_thickness
from .. import themes as _theme


# Single source for the finite Figma variant axes.  Their tuple order is also
# the numeric code order consumed by the native scene, so callers cannot
# invent one-off Button styles/icons or toggle states.
BUTTON_STYLES = ('default', 'primary')
BUTTON_ICONS = ('none', 'left', 'right', 'both', 'both_label')
SWITCH_ICONS = ('none', 'left')
CONTROL_STATES = ('rest', 'focused', 'disabled')


class Border(Control):
    """Background/padding box. Direct children share the padded content slot."""
    __slots__ = ("background", "padding")

    def __init__(self, children=None, width=None, height=None, background=None,
                 padding=0, min_width=0, min_height=0, max_width=None,
                 max_height=None, margin=0, horizontal_alignment='stretch',
                 vertical_alignment='stretch'):
        Control.__init__(self, width=width, height=height, min_width=min_width,
                         min_height=min_height, max_width=max_width,
                         max_height=max_height, margin=margin,
                         horizontal_alignment=horizontal_alignment,
                         vertical_alignment=vertical_alignment)
        self.background = Property(background, Invalidation.AFFECTS_RENDER)
        self.padding = Property(padding, Invalidation.AFFECTS_MEASURE, validate_thickness)
        self._watch(self.background)
        self._watch(self.padding)
        if children:
            for child in children:
                self.add(child)

    def _content_box(self, x, y, width, height):
        padding = self.padding.value
        inner_width = width - padding.horizontal
        inner_height = height - padding.vertical
        return (x + padding.left, y + padding.top,
                inner_width if inner_width > 0 else 0,
                inner_height if inner_height > 0 else 0)

    def _measure(self, available_width, available_height):
        padding = self.padding.value
        inner_available_width = (None if available_width is None else
                                 Control._subtract(available_width, padding.horizontal, 'width'))
        inner_available_height = (None if available_height is None else
                                  Control._subtract(available_height, padding.vertical, 'height'))
        child_width = 0
        child_height = 0
        for child in self.children:
            width, height = child.measure(inner_available_width, inner_available_height)
            if width > child_width:
                child_width = width
            if height > child_height:
                child_height = height
        return child_width + padding.horizontal, child_height + padding.vertical

    def _arrange_children(self):
        x, y, width, height = self.bounds
        inner_x, inner_y, inner_width, inner_height = self._content_box(x, y, width, height)
        for child in self.children:
            child.arrange(inner_x, inner_y, inner_width, inner_height)


class TextBlock(Control):
    """A single run of text; text changes invalidate measure, colour draw only."""
    __slots__ = ("text", "color", "font", "align")

    def __init__(self, text, font='regular14', color=None, width=None, height=None,
                 align='left', min_width=0, min_height=0, max_width=None,
                 max_height=None, margin=0, horizontal_alignment='stretch',
                 vertical_alignment='stretch'):
        Control.__init__(self, width=width, height=height, min_width=min_width,
                         min_height=min_height, max_width=max_width,
                         max_height=max_height, margin=margin,
                         horizontal_alignment=horizontal_alignment,
                         vertical_alignment=vertical_alignment)
        if align not in ('left', 'center', 'right'):
            raise ValueError("text align must be left, center, or right")
        self.font = font
        self.align = align
        self.text = Property(text, Invalidation.AFFECTS_MEASURE)
        self.color = Property(color, Invalidation.AFFECTS_RENDER)
        self._watch(self.text)
        self._watch(self.color)

    def _measure(self, available_width, available_height):
        return (measure_text(self.text.value, self.font),
                _assets.FONT_METRICS[self.font][0])


class Image(Control):
    """A named pre-rendered asset, such as the Splash brand logo."""
    __slots__ = ("source",)

    def __init__(self, source='logo', width=None, height=None, min_width=0,
                 min_height=0, max_width=None, max_height=None, margin=0,
                 horizontal_alignment='stretch', vertical_alignment='stretch'):
        if not isinstance(source, str) or not source:
            raise ValueError("image source must be a non-empty string")
        Control.__init__(self, width=width, height=height, min_width=min_width,
                         min_height=min_height, max_width=max_width,
                         max_height=max_height, margin=margin,
                         horizontal_alignment=horizontal_alignment,
                         vertical_alignment=vertical_alignment)
        self.source = Property(source, Invalidation.AFFECTS_RENDER)
        self._watch(self.source)

    def _measure(self, available_width, available_height):
        return 0, 0


class Button(Control):
    """Pill button. Its invalidation area always includes the focus-ring outset."""
    __slots__ = ("label", "state", "style", "icon", "glyph", "trailing_glyph",
                 "trailing_label", "action", "_focus_outset")

    def __init__(self, label='Button', style='default', icon='none', glyph=None,
                 state='rest', action=None, width=None, height=None,
                 min_width=0, min_height=0, max_width=None, max_height=None,
                 margin=0, horizontal_alignment='stretch', vertical_alignment='stretch',
                 trailing_glyph='arrow_right', trailing_label=None):
        Control.__init__(self, width=width, height=height, min_width=min_width,
                         min_height=min_height, max_width=max_width,
                         max_height=max_height, margin=margin,
                         horizontal_alignment=horizontal_alignment,
                         vertical_alignment=vertical_alignment)
        if style not in BUTTON_STYLES:
            raise ValueError("unknown button style: %s" % style)
        if icon not in BUTTON_ICONS:
            raise ValueError("unknown button icon: %s" % icon)
        if state not in CONTROL_STATES:
            raise ValueError("unknown button state: %s" % state)
        if icon != 'none' and glyph is None:
            raise ValueError('button with an icon requires a glyph')
        if icon in ('both', 'both_label') and trailing_glyph is None:
            raise ValueError('button with two icons requires a trailing glyph')
        if icon == 'both_label' and not isinstance(trailing_label, str):
            raise ValueError('button with two labels requires a trailing label')
        if action is not None and not callable(action):
            raise TypeError("button action must be callable or None")
        self.style = style
        self.icon = icon
        self.glyph = glyph
        # For icon='both', glyph is the leading icon and this is the trailing
        # one.  The Figma pair is settings + arrow_right, matching the default.
        self.trailing_glyph = trailing_glyph
        # BothLabel adds a Regular14 trailing label after the Regular16 label.
        self.trailing_label = Property(
            trailing_label if trailing_label is not None else '',
            Invalidation.AFFECTS_MEASURE)
        self.action = action
        self.label = Property(label, Invalidation.AFFECTS_MEASURE)
        self.state = Property(state, Invalidation.AFFECTS_RENDER)
        self._focus_outset = _theme.FOCUS_OUTSET
        self._watch(self.label)
        self._watch(self.trailing_label)
        self._watch(self.state)

    def is_focusable(self):
        return self.state.value != 'disabled'

    def on_focused_changed(self, focused):
        if focused:
            if self.state.value == 'disabled':
                return
            self.state.set('focused')
        elif self.state.value == 'focused':
            self.state.set('rest')

    def activate(self, now_ms):
        if self.state.value == 'disabled' or self.action is None:
            return False
        self.action(now_ms)
        return True

    def activates_on_exe(self):
        return self.state.value != 'disabled'

    def _measure(self, available_width, available_height):
        if self.icon == 'both_label':
            leading = measure_text(self.label.value, 'regular16')
            trailing = measure_text(self.trailing_label.value, 'regular14')
            width = 2 * (leading if leading > trailing else trailing) + 68
        else:
            label_width = measure_text(self.label.value, 'regular16')
            padding = 64 if self.icon != 'none' else 32
            width = label_width + padding
        if width < _theme.BUTTON_WIDTH:
            width = _theme.BUTTON_WIDTH
        return width, _theme.BUTTON_HEIGHT

    def _visual_bounds(self):
        bounds = Control._visual_bounds(self)
        if bounds is None:
            return None
        outset = self._focus_outset
        x, y, width, height = bounds
        return (x - outset, y - outset, width + 2 * outset, height + 2 * outset)


class CheckBox(Control):
    """Figma-aligned checkbox row; activating it toggles ``selected``."""
    __slots__ = ("label", "selected", "state", "action", "_focus_outset")

    def __init__(self, label="Label", selected=False, state="rest", action=None,
                 width=None, height=None, min_width=0, min_height=0,
                 max_width=None, max_height=None, margin=0,
                 horizontal_alignment="stretch", vertical_alignment="stretch"):
        Control.__init__(self, width=width, height=height, min_width=min_width,
                         min_height=min_height, max_width=max_width,
                         max_height=max_height, margin=margin,
                         horizontal_alignment=horizontal_alignment,
                         vertical_alignment=vertical_alignment)
        if not isinstance(label, str):
            raise TypeError("checkbox label must be a string")
        if not isinstance(selected, bool):
            raise ValueError("checkbox selected must be a bool")
        if state not in CONTROL_STATES:
            raise ValueError("unknown checkbox state: %s" % state)
        if action is not None and not callable(action):
            raise TypeError("checkbox action must be callable or None")
        self.action = action
        self.label = Property(label, Invalidation.AFFECTS_MEASURE)
        self.selected = Property(selected, Invalidation.AFFECTS_RENDER)
        self.state = Property(state, Invalidation.AFFECTS_RENDER)
        self._focus_outset = _theme.FOCUS_OUTSET
        self._watch(self.label)
        self._watch(self.selected)
        self._watch(self.state)

    def is_focusable(self):
        return self.state.value != "disabled"

    def on_focused_changed(self, focused):
        if focused:
            if self.state.value != "disabled":
                self.state.set("focused")
        elif self.state.value == "focused":
            self.state.set("rest")

    def activate(self, now_ms):
        if self.state.value == "disabled":
            return False
        self.selected.set(not self.selected.value)
        if self.action is not None:
            self.action(now_ms)
        return True

    def activates_on_exe(self):
        return self.state.value != "disabled"

    def _measure(self, available_width, available_height):
        width = measure_text(self.label.value, "regular16") + 40
        if width < _theme.BUTTON_WIDTH:
            width = _theme.BUTTON_WIDTH
        return width, _theme.BUTTON_HEIGHT

    def _visual_bounds(self):
        bounds = Control._visual_bounds(self)
        if bounds is None:
            return None
        outset = self._focus_outset
        x, y, width, height = bounds
        return (x - outset, y - outset, width + 2 * outset, height + 2 * outset)


class Switch(Control):
    """Toggle row with optional leading glyph; activating it flips ``selected``."""
    __slots__ = ("label", "selected", "state", "icon", "glyph", "action", "_focus_outset")

    def __init__(self, label="Label", selected=False, state="rest", icon="none",
                 glyph=None, action=None, width=None, height=None, min_width=0,
                 min_height=0, max_width=None, max_height=None, margin=0,
                 horizontal_alignment="stretch", vertical_alignment="stretch"):
        Control.__init__(self, width=width, height=height, min_width=min_width,
                         min_height=min_height, max_width=max_width,
                         max_height=max_height, margin=margin,
                         horizontal_alignment=horizontal_alignment,
                         vertical_alignment=vertical_alignment)
        if not isinstance(label, str):
            raise TypeError("switch label must be a string")
        if not isinstance(selected, bool):
            raise ValueError("switch selected must be a bool")
        if state not in CONTROL_STATES:
            raise ValueError("unknown switch state: %s" % state)
        if icon not in SWITCH_ICONS:
            raise ValueError("unknown switch icon: %s" % icon)
        if icon == 'left' and glyph is None:
            raise ValueError('switch with a leading icon requires a glyph')
        if action is not None and not callable(action):
            raise TypeError("switch action must be callable or None")
        self.icon = icon
        self.glyph = glyph
        self.action = action
        self.label = Property(label, Invalidation.AFFECTS_MEASURE)
        self.selected = Property(selected, Invalidation.AFFECTS_RENDER)
        self.state = Property(state, Invalidation.AFFECTS_RENDER)
        self._focus_outset = _theme.FOCUS_OUTSET
        self._watch(self.label)
        self._watch(self.selected)
        self._watch(self.state)

    def is_focusable(self):
        return self.state.value != "disabled"

    def on_focused_changed(self, focused):
        if focused:
            if self.state.value != "disabled":
                self.state.set("focused")
        elif self.state.value == "focused":
            self.state.set("rest")

    def activate(self, now_ms):
        if self.state.value == "disabled":
            return False
        self.selected.set(not self.selected.value)
        if self.action is not None:
            self.action(now_ms)
        return True

    def activates_on_exe(self):
        return self.state.value != "disabled"

    def _measure(self, available_width, available_height):
        width = measure_text(self.label.value, "regular16") + (80 if self.icon == "left" else 56)
        if width < _theme.BUTTON_WIDTH:
            width = _theme.BUTTON_WIDTH
        return width, _theme.BUTTON_HEIGHT

    def _visual_bounds(self):
        bounds = Control._visual_bounds(self)
        if bounds is None:
            return None
        outset = self._focus_outset
        x, y, width, height = bounds
        return (x - outset, y - outset, width + 2 * outset, height + 2 * outset)
