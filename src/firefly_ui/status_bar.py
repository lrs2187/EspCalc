"""Reusable Firefly status bar, mapped to Figma StatusBar (34:218).

The product Home instance is the default presentation: a 24 px
Surface Container Highest band, the small grey page name at the left and a
tight regular14 clock at the right.  The same component can also present the
generic navigation / InputMethod instances (optional back group and status
indicators) without depending on any hardware or on a particular screen.
"""
from .nodes import Box, Icon, Text
from .renderer import measure_text
from . import theme as _theme
from .theme import LOGICAL_WIDTH

STATUS_HEIGHT = 24
STATUS_PADDING = 4          # Figma paddingLeft/paddingRight only
STATUS_GAP = 4              # outer horizontal auto-layout gap
STATUS_ICON_GAP = 2         # gap inside the right-hand status slot
STATUS_LINE_GAP = 6         # room between the Ln label and language icons
CLOCK_FALLBACK = "--:--"
_BLINK_BLANK = "\u2060"  # baked zero-ink glyph, same advance as ':'
# The new Figma HH:MM sample keeps the colon tight.  There is deliberately no
# inserted space: each clock size gets a fixed right-aligned frame instead.
CLOCK_COLON_GAP = ""
CLOCK_TEXT_WIDTH = 36        # Home: regular14 clock frame (Figma 30:170 is 14/16)
CLOCK_LARGE_TEXT_WIDTH = 41  # master / InputMethod: regular16 clock frame
CLOCK_FONTS = ("regular14", "regular16")
# Fixed Home clock refresh window, anchored at the right edge.  It contains
# only the clock (no page name) and leaves safety columns around the ink.
STATUS_CLOCK_REGION_WIDTH = 48
STATUS_CLOCK_REGION_X = LOGICAL_WIDTH - STATUS_CLOCK_REGION_WIDTH

# Names accepted by StatusBar(indicators=...).  The visible children follow
# Figma InputMethod I34:354;34:219 (Bold14 language labels, Fluent16 icons).
_INDICATORS = (
    ("chinese", "中"), ("english", "英"), ("shift", "shift"), ("alpha", "alpha"),
)
_TEXT_INDICATORS = {"chinese": "中", "english": "英"}
_ICON_INDICATORS = {"shift": "shift", "alpha": "alpha"}
INDICATOR_NAMES = tuple(name for name, unused in _INDICATORS)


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


class StatusBar(Box):
    """A 24 px status band with caller-supplied clock text and presentation.

    ``StatusBar(time_text)`` is Figma's Home instance.  ``page_name`` sets
    the Figma PageName text property (``None`` hides it for a clock-only
    partial refresh).  ``show_back`` adds the 80%-opacity Back group with
    ``parent_page_name`` (ParentPageName); ``indicators`` selects status-slot
    items in order from ``INDICATOR_NAMES``; ``clock_font`` selects regular14
    (Home) or regular16 (master / InputMethod).  ``line_number`` (one-based)
    optionally adds a regular14 ``LnN`` label to the left of the status slot.
    No clock is read here.
    """

    def __init__(self, time_text, width=LOGICAL_WIDTH, x=0, y=0,
                 key="status-bar", colon_visible=True, page_name="主页",
                 show_back=False, parent_page_name="Parent", indicators=(),
                 clock_font="regular14", line_number=None):
        _validate_clock(time_text)
        if not isinstance(colon_visible, bool):
            raise TypeError("colon_visible must be True or False")
        if clock_font not in CLOCK_FONTS:
            raise ValueError("clock_font must be regular14 or regular16")
        if page_name is not None and not isinstance(page_name, str):
            raise TypeError("page_name must be a string or None")
        if not isinstance(show_back, bool):
            raise TypeError("show_back must be True or False")
        if not isinstance(parent_page_name, str):
            raise TypeError("parent_page_name must be a string")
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
        if line_number is not None and (not isinstance(line_number, int)
                                        or isinstance(line_number, bool)
                                        or line_number < 1):
            raise ValueError("line_number must be a positive integer or None")

        self.time_text = time_text
        self.colon_visible = colon_visible
        self.page_name = page_name
        self.show_back = show_back
        self.parent_page_name = parent_page_name
        self.indicators = indicators
        self.clock_font = clock_font
        self.line_number = line_number
        # A private zero-ink glyph has the colon's exact advance.  Replacing
        # only the colon keeps both digit pairs fixed on odd-second blinks;
        # the unknown-time placeholder never blinks.
        separator = ":" if colon_visible or time_text == CLOCK_FALLBACK else _BLINK_BLANK
        self.display_text = time_text[:2] + separator + time_text[3:]

        children = []
        foreground = _theme.color("status_foreground")
        back_foreground = _theme.color("status_back_foreground")
        page_x = STATUS_PADDING
        if show_back:
            parent_w = measure_text(parent_page_name, "regular14")
            back_w = 16 + parent_w  # HUG: arrow + ParentPageName, x16
            children.append(Box(
                x=STATUS_PADDING, y=0, width=back_w, height=STATUS_HEIGHT,
                key="back", children=[
                    Icon("arrow_left", color=back_foreground, x=0, y=4,
                         width=16, height=16, key="back-icon"),
                    Text(parent_page_name, font="regular14",
                         color=back_foreground, x=16, y=2, width=parent_w,
                         height=20, key="parent-page-name"),
                ]))
            page_x = STATUS_PADDING + back_w + STATUS_GAP
        if page_name:
            children.append(Text(
                page_name, font="regular14", color=foreground, x=page_x,
                y=2, width=measure_text(page_name, "regular14"), height=20,
                key="page-name"))

        if clock_font == "regular16":
            clock_w, clock_y, clock_h = CLOCK_LARGE_TEXT_WIDTH, 0, 23
        else:
            clock_w, clock_y, clock_h = CLOCK_TEXT_WIDTH, 2, 20
        clock_x = width - STATUS_PADDING - clock_w

        slot_x = None
        if indicators:
            slot_w = len(indicators) * 16 + (len(indicators) - 1) * STATUS_ICON_GAP
            slot_x = clock_x - STATUS_GAP - slot_w
        if line_number is not None:
            # Keep the editor's current-line label immediately to the left of
            # the language/shift/alpha group, right-anchored to the clock when
            # no latches are visible.  regular14 has the complete ASCII set.
            line_label = "Ln%d" % line_number
            line_w = measure_text(line_label, "regular14")
            line_right = (slot_x - STATUS_LINE_GAP if indicators
                          else clock_x - STATUS_GAP)
            children.append(Text(
                line_label, font="regular14", color=foreground,
                x=line_right - line_w, y=2, width=line_w, height=20,
                key="status-line"))
        if indicators:
            for i, indicator in enumerate(indicators):
                ix = slot_x + i * (16 + STATUS_ICON_GAP)
                if indicator in _TEXT_INDICATORS:
                    children.append(Text(
                        _TEXT_INDICATORS[indicator], font="bold14",
                        color=foreground, x=ix, y=4, width=16, height=16,
                        align="center", key="status-" + indicator))
                else:
                    children.append(Icon(
                        _ICON_INDICATORS[indicator], color=foreground,
                        x=ix, y=4, width=16, height=16, key="status-" + indicator))

        # Right-anchor the clock using the baked integer advances.  Figma's
        # regular14 frame is 36 px wide but its glyph advances sum to 35, so
        # leaving the frame left-aligned at x280 would overshoot the reference
        # ink by one pixel.  Computing the origin instead keeps HH:MM and the
        # narrower fallback '--:--' on the same right edge in both renderers.
        clock_origin = clock_x + clock_w - 1 - measure_text(self.display_text, clock_font)
        children.append(Text(
            self.display_text, font=clock_font, color=foreground,
            x=clock_origin, y=clock_y, width=clock_w, height=clock_h, align="left",
            key="clock"))

        Box.__init__(self, x=x, y=y, width=width, height=STATUS_HEIGHT,
                     background=_theme.color("status_bar"), key=key, children=children)
