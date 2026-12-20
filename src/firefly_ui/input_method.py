"""Reusable Figma InputMethod screen (frame 34:367, 320 x 240).

The builder is pure and generic: pass committed text, the composition
preview, any candidate labels and the selected index.  A shell owns editing
state and calls the builder again; the three-rune sample is only the Figma
default used by the device demo.
"""
from . import theme as _theme
from .nodes import Box, InputSelect, Text
from .renderer import measure_text
from .status_bar import CLOCK_FALLBACK, StatusBar
from .text_layout import caret_position, wrap_text

INPUT_SCREEN_WIDTH = 320
INPUT_SCREEN_HEIGHT = 240
INPUT_CONTENT_X = 8
INPUT_CONTENT_WIDTH = 304
INPUT_TEXT_Y = 32
INPUT_LINE_HEIGHT = 22
INPUT_DIVIDER_Y = 166
INPUT_DIVIDER_HEIGHT = 2
INPUT_COMPOSITION_Y = 172
INPUT_CANDIDATE_Y = 199
INPUT_CANDIDATE_GAP = 4
INPUT_CANDIDATE_HEIGHT = 33
INPUT_CANDIDATES_WIDTH = INPUT_SCREEN_WIDTH - INPUT_CONTENT_X
INPUT_CARET_WIDTH = 1
INPUT_CARET_HEIGHT = 18
INPUT_CARET_DROP = 5
INPUT_CARET_GAP = 1
# Six lines fit between the text top and the divider.  The draft may be much
# longer than one visible page; the caller scrolls this viewport.
INPUT_MAX_LINES = (INPUT_DIVIDER_Y - INPUT_TEXT_Y) // INPUT_LINE_HEIGHT
INPUT_MAX_TEXT_LINES = 128
# All names the StatusBar knows how to draw.  The builder shows none by default;
# callers pass only the latches that are active (see key_input.TextKeyboard).
INPUT_INDICATORS = ("chinese", "english", "shift", "alpha")
INPUT_DEFAULT_TEXT = "The Quick Brown Fox Jumps Over The Lazy Dog\n龙跳天门 虎卧凤阁"
INPUT_DEFAULT_COMPOSITION = "ni’h"
INPUT_DEFAULT_CANDIDATES = ("nih", "你好", "你会", "你还", "你和", "你很", "拟合", "霓虹")
INPUT_DEFAULT_SELECTED = 1


def candidate_width(label):
    """Hug width of one chip: 8 px inset each side around regular16 text."""
    return measure_text(label, "regular16") + 18


def candidate_positions(candidates):
    """Return [(label, x, width)] in screen coordinates, left to right."""
    placed = []
    x = INPUT_CONTENT_X
    for label in candidates:
        width = candidate_width(label)
        placed.append((label, x, width))
        x += width + INPUT_CANDIDATE_GAP
    return tuple(placed)


def candidate_window(candidates, selected_index):
    """Return the consecutive (index, label, x, width) chips visible on screen.

    The window expands around the selection within the 312 px from the content
    edge to the right edge of the display.  With no selection movement it is
    the six chips already visible in the Figma reference.
    """
    placed = candidate_positions(candidates)
    if not placed:
        return ()
    start = selected_index
    total = placed[start][2]
    while start > 0:
        wider = total + INPUT_CANDIDATE_GAP + placed[start - 1][2]
        if wider > INPUT_CANDIDATES_WIDTH:
            break
        start -= 1
        total = wider
    end = selected_index + 1
    while end < len(placed):
        wider = total + INPUT_CANDIDATE_GAP + placed[end][2]
        if wider > INPUT_CANDIDATES_WIDTH:
            break
        total = wider
        end += 1
    shift = INPUT_CONTENT_X - placed[start][1]
    return tuple((index, placed[index][0], placed[index][1] + shift, placed[index][2])
                 for index in range(start, end))


def build_input_method(time_text=CLOCK_FALLBACK, colon_visible=True,
                       parent_page_name="Parent", page_name="输入法",
                       text=INPUT_DEFAULT_TEXT, composition=INPUT_DEFAULT_COMPOSITION,
                       candidates=INPUT_DEFAULT_CANDIDATES,
                       selected_index=INPUT_DEFAULT_SELECTED, caret=True, cursor=None,
                       indicators=(), scroll_top=0):
    """Build the InputMethod view with caller-owned text, caret and candidates.

    ``page_name`` is a free label (the field editor passes its field label).
    An empty candidate list is valid and omits the candidate strip entirely.
    ``indicators`` lists only active status items; normal entry starts with none.
    ``scroll_top`` is the zero-based first visual line of the six-line viewport.
    The status bar always reports the caret's one-based visual line as ``LnN``.
    The caret is drawn only while its row is inside the viewport.
    """
    if not isinstance(text, str) or not isinstance(composition, str):
        raise TypeError("input text and composition must be strings")
    if isinstance(candidates, (str, bytes)):
        raise TypeError("candidates must be an iterable of labels")
    candidates = tuple(candidates)
    for label in candidates:
        if not isinstance(label, str) or not label:
            raise ValueError("candidate labels must be non-empty strings")
    if candidates and (not isinstance(selected_index, int) or isinstance(selected_index, bool) or not 0 <= selected_index < len(candidates)):
        raise ValueError("selected_index outside candidates")
    if not isinstance(caret, bool):
        raise TypeError("caret must be a bool")
    if isinstance(indicators, (str, bytes)):
        raise TypeError("indicators must be an iterable of indicator names")
    indicators = tuple(indicators)
    if cursor is None:
        cursor = len(text)
    if not isinstance(cursor, int) or isinstance(cursor, bool) or not 0 <= cursor <= len(text):
        raise ValueError("cursor outside input text")
    if not isinstance(scroll_top, int) or isinstance(scroll_top, bool) or scroll_top < 0:
        raise ValueError("scroll_top must be a non-negative integer")
    lines = wrap_text(text, "regular16", INPUT_CONTENT_WIDTH)
    caret_row, caret_column = caret_position(text, "regular16", INPUT_CONTENT_WIDTH, cursor)
    scroll_top = min(scroll_top, max(0, len(lines) - INPUT_MAX_LINES))
    fg = _theme.color("on_surface")
    children = [
        StatusBar(time_text, colon_visible=colon_visible, page_name=page_name,
                  show_back=True, parent_page_name=parent_page_name,
                  indicators=indicators, clock_font="regular16",
                  line_number=caret_row + 1),
    ]
    visible_end = min(len(lines), scroll_top + INPUT_MAX_LINES)
    for index in range(scroll_top, visible_end):
        line = lines[index]
        if line:
            children.append(Text(line, font="regular16", color=fg,
                                 x=INPUT_CONTENT_X,
                                 y=INPUT_TEXT_Y + (index - scroll_top) * INPUT_LINE_HEIGHT,
                                 width=INPUT_CONTENT_WIDTH, height=23,
                                 key="input-line-%d" % index))
    if caret and scroll_top <= caret_row < visible_end:
        caret_x = INPUT_CONTENT_X + caret_column + INPUT_CARET_GAP
        caret_y = INPUT_TEXT_Y + (caret_row - scroll_top) * INPUT_LINE_HEIGHT + INPUT_CARET_DROP
        children.append(Box(x=caret_x, y=caret_y, width=INPUT_CARET_WIDTH,
                            height=INPUT_CARET_HEIGHT, background=_theme.color("primary"),
                            key="input-caret"))
    children.append(Box(x=INPUT_CONTENT_X, y=INPUT_DIVIDER_Y,
                        width=INPUT_CONTENT_WIDTH, height=INPUT_DIVIDER_HEIGHT,
                        background=_theme.color("field_outline"), key="input-divider"))
    if composition:
        children.append(Text(composition, font="regular16", color=fg,
                             x=INPUT_CONTENT_X, y=INPUT_COMPOSITION_Y,
                             width=INPUT_CONTENT_WIDTH, height=23,
                             key="input-composition"))
    if candidates:
        chips = []
        for index, label, x, width in candidate_window(candidates, selected_index):
            chips.append(InputSelect(label, selected=index == selected_index,
                                     x=x - INPUT_CONTENT_X, y=0, width=width,
                                     height=INPUT_CANDIDATE_HEIGHT,
                                     key="input-candidate-%d" % index))
        children.append(Box(children=chips, x=INPUT_CONTENT_X, y=INPUT_CANDIDATE_Y,
                            width=INPUT_CONTENT_WIDTH, height=INPUT_CANDIDATE_HEIGHT,
                            key="input-candidates"))
    return Box(width=INPUT_SCREEN_WIDTH, height=INPUT_SCREEN_HEIGHT,
               background=_theme.color("background"), key="input-method",
               children=children)
