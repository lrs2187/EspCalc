"""Retained status bar shared by the editable pages and dialogs."""
from firefly.controls.basic import Border, TextBlock, measure_text
from firefly.controls.grid import Grid, GridLength
from firefly.controls.stack import StackPanel
from firefly.controls.fields import Icon
from firefly import themes as _theme

_BLINK_BLANK = "\u2060"
STATUS_HEIGHT = 24
STATUS_PADDING = 4
STATUS_GAP = 4
STATUS_ICON_GAP = 2
# Figma gives the line-number text a 25 px hug box at 1x.  The embedded
# Regular14 face advances Ln1 by 24 px, so keep the designed minimum width to
# preserve the 2 px gap before the language indicator.
STATUS_LINE_MIN_WIDTH = 25
CLOCK_FALLBACK = "--:--"
CLOCK_FONT = "regular16"
CLOCK_FRAME_WIDTH = 41
CLOCK_FRAME_Y = 0
CLOCK_FRAME_HEIGHT = 23
STATUS_CLOCK_REGION_WIDTH = 48
_TEXT_INDICATORS = {"chinese": "中", "english": "英"}
_ICON_INDICATORS = {"has_up": "has_up", "has_down": "has_down",
                    "shift": "shift", "alpha": "alpha"}
INDICATOR_NAMES = ("chinese", "english", "has_up", "has_down",
                   "shift", "alpha")
# Figma dims unavailable history indicators to 38% over the status bar.
INDICATOR_DIM_ALPHA = 97


def _validate_clock(time_text):
    if not isinstance(time_text, str) or len(time_text) != 5 or time_text[2] != ":":
        raise ValueError("status clock must be formatted as HH:MM or --:--")
    if not all(("0" <= ch <= "9") or (ch == "-" and i in (0, 1, 3, 4))
               for i, ch in enumerate(time_text) if i != 2):
        raise ValueError("status clock must be formatted as HH:MM or --:--")
    if time_text != CLOCK_FALLBACK:
        hours = int(time_text[:2])
        minutes = int(time_text[3:])
        if hours > 23 or minutes > 59:
            raise ValueError("status clock is outside 00:00..23:59")


class StatusBar(Grid):
    """24 px auto-laid-out band with clock and optional line/IME indicators."""
    __slots__ = ("time_text", "colon_visible", "clock",
                 "page_name", "show_back", "parent_page_name",
                 "_clock_x", "_clock_frame_width", "_clock_y", "_clock_height",
                 "_indicators", "_line_number", "_aux", "_left", "_right",
                 "_status_slot", "_dimmed")

    def __init__(self, time_text=CLOCK_FALLBACK, colon_visible=True,
                 page_name="主页", show_back=False, parent_page_name="Parent",
                 indicators=(), dimmed=(), line_number=None, width=None,
                 height=STATUS_HEIGHT,
                 margin=0, horizontal_alignment="stretch",
                 vertical_alignment="stretch"):
        _validate_clock(time_text)
        if not isinstance(colon_visible, bool):
            raise TypeError("colon_visible must be True or False")
        if page_name is not None and not isinstance(page_name, str):
            raise TypeError("page_name must be a string or None")
        if not isinstance(show_back, bool):
            raise TypeError("show_back must be True or False")
        if not isinstance(parent_page_name, str):
            raise TypeError("parent_page_name must be a string")
        indicators = self._normalise_indicators(indicators)
        dimmed = self._normalise_dimmed(dimmed, indicators)
        self._check_line_number(line_number)
        self.time_text = time_text
        self.colon_visible = colon_visible
        self.page_name = page_name
        self.show_back = show_back
        self.parent_page_name = parent_page_name
        self._indicators = indicators
        self._dimmed = dimmed
        self._line_number = line_number
        self._aux = []
        Grid.__init__(self, rows=(GridLength.star(),), columns=(GridLength.auto(),
                            GridLength.star(), GridLength.auto()), width=width,
                          height=height, margin=margin,
                          horizontal_alignment=horizontal_alignment,
                          vertical_alignment=vertical_alignment,
                          background=_theme.color("surface-variant"))
        self.bind_theme(self.background, "surface-variant")
        foreground = _theme.color("on-surface-variant")
        # Figma's back group uses 80% On Surface Variant over the bar.
        back_foreground = _theme.blend("on-surface-variant", "surface-variant", 204)
        self._left = StackPanel(orientation="horizontal", spacing=0)
        if show_back:
            back_icon = self._left.add(Icon("arrow_left", color=back_foreground, width=16, height=16,
                                margin=(STATUS_PADDING, 0, 0, 0),
                                vertical_alignment="center"))
            back_icon.bind_theme(back_icon.color, "on-surface-variant",
                                 "surface-variant", 204)
            parent_text = self._left.add(TextBlock(parent_page_name, font="regular14",
                                     color=back_foreground, width=measure_text(parent_page_name, "regular14"),
                                     height=20, vertical_alignment="center"))
            parent_text.bind_theme(parent_text.color, "on-surface-variant",
                                   "surface-variant", 204)
        if page_name:
            page_text = self._left.add(TextBlock(page_name, font="regular14", color=foreground,
                                     width=measure_text(page_name, "regular14"), height=20,
                                     margin=(STATUS_GAP, 0, 0, 0),
                                     vertical_alignment="center"))
            page_text.bind_theme(page_text.color, "on-surface-variant")
        self.add(self._left, column=0)
        effective_width = width if width is not None else _theme.LOGICAL_WIDTH
        self._clock_x = effective_width - STATUS_PADDING - CLOCK_FRAME_WIDTH
        self._clock_frame_width = CLOCK_FRAME_WIDTH
        self._clock_y = CLOCK_FRAME_Y
        self._clock_height = CLOCK_FRAME_HEIGHT
        display = self._display_text(time_text, colon_visible)
        self.clock = TextBlock(display, font=CLOCK_FONT, color=foreground,
                               width=CLOCK_FRAME_WIDTH, height=CLOCK_FRAME_HEIGHT,
                               align="right", vertical_alignment="center")
        self.clock.set_invalidation_bounds((effective_width - STATUS_CLOCK_REGION_WIDTH,
                                            0, STATUS_CLOCK_REGION_WIDTH, STATUS_HEIGHT))
        self.clock.bind_theme(self.clock.color, "on-surface-variant")
        # Figma right side: [line/IME status slot, 2 px gaps] 4 px [clock],
        # with 4 px right padding.  Keeping the (possibly empty) slot in flow
        # fixes the clock frame at x=275 even when no indicators are active.
        self._status_slot = StackPanel(orientation="horizontal", spacing=STATUS_ICON_GAP)
        self._right = StackPanel(orientation="horizontal", spacing=STATUS_GAP,
                                 margin=(0, 0, STATUS_PADDING, 0))
        self._right.add(self._status_slot)
        self._right.add(self.clock)
        self.add(self._right, column=2)
        self._rebuild_aux()

    @staticmethod
    def _normalise_indicators(indicators):
        if isinstance(indicators, (str, bytes)):
            raise TypeError("indicators must be an iterable of indicator names")
        try:
            indicators = tuple(indicators)
        except TypeError:
            raise TypeError("indicators must be an iterable of indicator names")
        if len(set(indicators)) != len(indicators):
            raise ValueError("status indicators must not repeat")
        for indicator in indicators:
            if indicator not in INDICATOR_NAMES:
                raise ValueError("unknown status indicator: %r" % (indicator,))
        return indicators

    @staticmethod
    def _normalise_dimmed(dimmed, indicators):
        if isinstance(dimmed, (str, bytes)):
            raise TypeError("dimmed must be an iterable of indicator names")
        try:
            dimmed = tuple(dimmed)
        except TypeError:
            raise TypeError("dimmed must be an iterable of indicator names")
        if len(set(dimmed)) != len(dimmed):
            raise ValueError("dimmed status indicators must not repeat")
        for indicator in dimmed:
            if indicator not in indicators:
                raise ValueError("dimmed status indicator is not shown: %r"
                                 % (indicator,))
        return dimmed

    @staticmethod
    def _check_line_number(line_number):
        if line_number is not None and (not isinstance(line_number, int)
                                        or isinstance(line_number, bool)
                                        or line_number < 1):
            raise ValueError("line_number must be a positive integer or None")

    @staticmethod
    def _display_text(time_text, colon_visible):
        separator = ":" if colon_visible or time_text == CLOCK_FALLBACK else _BLINK_BLANK
        return time_text[:2] + separator + time_text[3:]

    def _clock_origin(self, display):
        # Native right alignment anchors to the end of the fixed 41 px frame.
        return self._clock_x + self._clock_frame_width - 1 - measure_text(display, CLOCK_FONT)

    def _rebuild_aux(self):
        slot = self._status_slot
        for control in self._aux:
            if control.parent is slot:
                slot.remove(control)
            control.dispose()
        self._aux = []
        foreground = _theme.color("on-surface-variant")
        if self._line_number is not None:
            label = "Ln%d" % self._line_number
            line = TextBlock(label, font="regular14", color=foreground,
                             width=max(STATUS_LINE_MIN_WIDTH,
                                       measure_text(label, "regular14")), height=20,
                             vertical_alignment="center")
            line.bind_theme(line.color, "on-surface-variant")
            slot.add(line)
            self._aux.append(line)
        for indicator in self._indicators:
            if indicator in _TEXT_INDICATORS:
                # Bold14 has a 3 px top bearing in the baked bitmap.  Center
                # the 16 px glyph box in the 24 px bar, then compensate by 1 px
                # so 中/英 sit optically and physically centered in their slot
                # (matching Figma inset y=6..19) rather than overflowing below.
                control = TextBlock(_TEXT_INDICATORS[indicator], font="bold14",
                                    color=foreground, width=16, height=16,
                                    align="center", vertical_alignment="start",
                                    margin=(0, 3, 0, 0))
            else:
                control = Icon(_ICON_INDICATORS[indicator], color=foreground,
                               width=16, height=16, vertical_alignment="center")
            if indicator in self._dimmed:
                control.bind_theme(control.color, "on-surface-variant",
                                   "surface-variant", INDICATOR_DIM_ALPHA)
            else:
                control.bind_theme(control.color, "on-surface-variant")
            slot.add(control)
            self._aux.append(control)

    def _arrange_children(self):
        Grid._arrange_children(self)
        if self.bounds is not None:
            x, y, width, unused_height = self.bounds
            self._clock_x = x + width - STATUS_PADDING - CLOCK_FRAME_WIDTH
            self.clock.set_invalidation_bounds((x + width - STATUS_CLOCK_REGION_WIDTH,
                                                y, STATUS_CLOCK_REGION_WIDTH, STATUS_HEIGHT))

    def set_clock(self, time_text, colon_visible=True):
        _validate_clock(time_text)
        if not isinstance(colon_visible, bool):
            raise TypeError("colon_visible must be True or False")
        self.time_text = time_text
        self.colon_visible = colon_visible
        display = self._display_text(time_text, colon_visible)
        if self.bounds is not None:
            x, y, width, unused_height = self.bounds
            self.clock.set_invalidation_bounds((x + width - STATUS_CLOCK_REGION_WIDTH,
                                                y, STATUS_CLOCK_REGION_WIDTH, STATUS_HEIGHT))
        else:
            width = self.width.value if self.width.value is not None else _theme.LOGICAL_WIDTH
            self.clock.set_invalidation_bounds((width - STATUS_CLOCK_REGION_WIDTH,
                                                0, STATUS_CLOCK_REGION_WIDTH, STATUS_HEIGHT))
        return self.clock.text.set(display)

    def set_indicators(self, indicators):
        indicators = self._normalise_indicators(indicators)
        if indicators == self._indicators:
            return
        self._indicators = indicators
        self._dimmed = tuple(name for name in self._dimmed if name in indicators)
        self._rebuild_aux()

    def set_dimmed(self, dimmed):
        dimmed = self._normalise_dimmed(dimmed, self._indicators)
        if dimmed == self._dimmed:
            return
        self._dimmed = dimmed
        self._rebuild_aux()

    def set_line_number(self, line_number):
        self._check_line_number(line_number)
        if line_number == self._line_number:
            return
        self._line_number = line_number
        self._rebuild_aux()
