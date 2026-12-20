"""Small line-breaking helpers for multi-line Firefly text blocks.

Firefly Text nodes are single-line; InputMethod and MessageBox pre-wrap their
copy into explicit lines so both renderers share the same simple Node model.
"""
from .renderer import measure_text


WrapError = ValueError


def _tokens(paragraph):
    """Split into words, single spaces and individual non-ASCII glyphs."""
    tokens = []
    word = ""
    for ch in paragraph:
        if ord(ch) < 128 and ch != " ":
            word += ch
        else:
            if word:
                tokens.append(word)
                word = ""
            tokens.append(ch)
    if word:
        tokens.append(word)
    return tokens


def _hard_split(token, font, max_width):
    pieces = []
    line = ""
    for ch in token:
        if line and measure_text(line + ch, font) > max_width:
            pieces.append(line)
            line = ch
        else:
            line += ch
    if line:
        pieces.append(line)
    return pieces


def wrap_text(text, font, max_width):
    """Greedy word wrapping with explicit newlines and CJK character breaks.

    The regular EspCalc Sans advances are additive, so measuring candidates
    with measure_text is identical to laying them out in a Text node.  Spaces
    are kept between words, dropped at a soft wrap and blank paragraphs kept.
    """
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    if not isinstance(max_width, int) or isinstance(max_width, bool) or max_width <= 0:
        raise WrapError("max_width must be a positive integer")
    lines = []
    for paragraph in text.split("\n"):
        line = ""
        for token in _tokens(paragraph):
            if token == " ":
                if line and measure_text(line + token, font) <= max_width:
                    line += token
                continue
            candidate = line + token
            if measure_text(candidate, font) <= max_width:
                line = candidate
                continue
            if line:
                lines.append(line.rstrip())
                line = ""
            if measure_text(token, font) <= max_width:
                line = token
            else:
                pieces = _hard_split(token, font, max_width)
                lines.extend(pieces[:-1])
                line = pieces[-1] if pieces else ""
        lines.append(line.rstrip())
    return tuple(lines)


def _wrap_annotated(text, font, max_width):
    """Mirror wrap_text while remembering where each visual line came from."""
    paragraphs = text.split("\n")
    lines = []
    base = 0
    for paragraph_index, paragraph in enumerate(paragraphs):
        tokens = []
        word = ""
        word_start = 0
        for offset, ch in enumerate(paragraph):
            raw_index = base + offset
            if ord(ch) < 128 and ch != " ":
                if not word:
                    word_start = raw_index
                word += ch
            else:
                if word:
                    tokens.append((word, word_start))
                    word = ""
                tokens.append((ch, raw_index))
        if word:
            tokens.append((word, word_start))
        line = ""
        entries = []
        line_start = base
        for token, token_start in tokens:
            if token == " ":
                if line and measure_text(line + token, font) <= max_width:
                    line += token
                    entries.append(token_start)
                continue
            candidate = line + token
            if measure_text(candidate, font) <= max_width:
                line = candidate
                entries.extend(range(token_start, token_start + len(token)))
                continue
            if line:
                display = line.rstrip()
                lines.append((display, line_start, token_start, False, tuple(entries[:len(display)])))
                line = ""
                entries = []
                line_start = None
            if measure_text(token, font) <= max_width:
                if line_start is None:
                    line_start = token_start
                line = token
                entries.extend(range(token_start, token_start + len(token)))
            else:
                pieces = _hard_split(token, font, max_width)
                piece_start = token_start
                for piece in pieces[:-1]:
                    piece_end = piece_start + len(piece)
                    lines.append((piece, piece_start, piece_end, False, tuple(range(piece_start, piece_end))))
                    piece_start = piece_end
                line = pieces[-1] if pieces else ""
                line_start = piece_start
                entries.extend(range(piece_start, piece_start + len(line)))
        display = line.rstrip()
        end = base + len(paragraph)
        explicit_newline = paragraph_index < len(paragraphs) - 1
        if line_start is None:
            line_start = base
        lines.append((display, line_start, end, explicit_newline, tuple(entries[:len(display)])))
        base = end + 1
    return tuple(lines)


def caret_position(text, font, max_width, cursor=None):
    """Return (visual line, x offset) for a raw character boundary in text."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    if not isinstance(max_width, int) or isinstance(max_width, bool) or max_width <= 0:
        raise WrapError("max_width must be a positive integer")
    if cursor is None:
        cursor = len(text)
    if not isinstance(cursor, int) or isinstance(cursor, bool) or not 0 <= cursor <= len(text):
        raise ValueError("cursor outside input text")
    lines = _wrap_annotated(text, font, max_width)
    for index, (display, start, end, explicit_newline, entries) in enumerate(lines):
        if start <= cursor < end or (explicit_newline and start <= cursor == end):
            count = 0
            for raw_index in entries:
                if raw_index < cursor:
                    count += 1
                else:
                    break
            return index, measure_text(display[:count], font)
        if index == len(lines) - 1 and cursor == len(text):
            return index, measure_text(display, font)
    last = lines[-1]
    return len(lines) - 1, measure_text(last[0], font)


def move_cursor_vertical(text, font, max_width, cursor, direction):
    """Move across a visible line keeping the closest horizontal pixel column."""
    if isinstance(direction, bool) or not isinstance(direction, int) or direction not in (-1, 1):
        raise ValueError("direction must be -1 or 1")
    if cursor is None or isinstance(cursor, bool) or not isinstance(cursor, int):
        raise ValueError("cursor outside input text")
    lines = _wrap_annotated(text, font, max_width)
    row, goal_x = caret_position(text, font, max_width, cursor)
    target = row + direction
    if not 0 <= target < len(lines):
        return cursor
    display, start, end, explicit_newline, entries = lines[target]
    candidates = []
    for column, raw_index in enumerate(entries):
        candidates.append((raw_index, measure_text(display[:column], font)))
    if entries:
        after_last = entries[-1] + 1
        after_row, after_x = caret_position(text, font, max_width, after_last)
        if after_row == target:
            candidates.append((after_last, after_x))
    else:
        blank_row, blank_x = caret_position(text, font, max_width, start)
        if blank_row == target:
            candidates.append((start, blank_x))
    if not candidates:
        return cursor
    return min(candidates, key=lambda candidate: abs(candidate[1] - goal_x))[0]
