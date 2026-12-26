"""Measurements and candidate placement for the Figma InputMethod screen."""
from ..core.font import measure_text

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
INPUT_MAX_LINES = (INPUT_DIVIDER_Y - INPUT_TEXT_Y) // INPUT_LINE_HEIGHT
INPUT_MAX_TEXT_LINES = 128
INPUT_INDICATORS = ("chinese", "english", "shift", "alpha")
INPUT_DEFAULT_TEXT = "The Quick Brown Fox Jumps Over The Lazy Dog\n龙跳天门 虎卧凤阁"
INPUT_DEFAULT_COMPOSITION = "ni’h"
INPUT_DEFAULT_CANDIDATES = ("nih", "你好", "你会", "你还", "你和", "你很", "拟合", "霓虹")
INPUT_DEFAULT_SELECTED = 1


def candidate_width(label):
    """Width of one chip: 8 px inset each side around regular16 text."""
    return measure_text(label, "regular16") + 18


def candidate_positions(candidates):
    placed = []
    x = INPUT_CONTENT_X
    for label in candidates:
        width = candidate_width(label)
        placed.append((label, x, width))
        x += width + INPUT_CANDIDATE_GAP
    return tuple(placed)


def candidate_window(candidates, selected_index):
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