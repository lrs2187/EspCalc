"""Pure text-entry key state for the Firefly InputMethod editor.

Physical keys arrive as logical names from ``core.keyboard``.  This module
owns the Shift/Alpha/language latches and the 500 ms alpha multi-tap cycle.
It neither reads GPIO nor draws.  The language latch is visible in the status
bar (英/中).  English and Chinese + Alpha share the same mode: a digit selects
a concrete letter and repeating it cycles that letter in place.  The editor
routes Chinese alpha letters to the pinyin composer instead of the draft.
"""
import time

MULTI_TAP_TIMEOUT_MS = 500
LANGUAGE_ENGLISH = "en"
LANGUAGE_CHINESE = "zh"
DIGIT_ROLES = tuple("digit%d" % n for n in range(10))
# Figma's ALPHA codebook: 7 switches languages, and 0 is not a letter key.
T9_CODE_DIGITS = "12345689"
# Figma ALPHA groups.  Digit 7 belongs to language switching, not a group.
ALPHA_GROUPS = {
    "1": "pqrs",
    "2": "tuv",
    "3": "wxyz",
    "4": "ghi",
    "5": "jkl",
    "6": "mno",
    "8": "abc",
    "9": "def",
}


def monotonic_ms():
    """Milliseconds for multi-tap timing on CPython hosts and MicroPython."""
    if hasattr(time, "ticks_ms"):
        return time.ticks_ms()
    return int(time.monotonic() * 1000)


def _elapsed(now_ms, since_ms):
    ticks_diff = getattr(time, "ticks_diff", None)
    if ticks_diff is not None:
        return ticks_diff(now_ms, since_ms)
    return now_ms - since_ms


class TextKeyboard:
    """Shift/Alpha/language latches plus 500 ms alpha multi-tap state.

    ``press(role, now_ms)`` returns a small action tuple for the owner of the
    draft text:
      ("insert", char)  append a new character at the caret
      ("replace", char) replace the character inserted by the previous tap
      ("delete",)       remove one character before the caret
      ("clear",)        ask to clear the editor
      ("language",)     Alpha+7 changed 中/英
      Chinese+Alpha: alpha letters use these same insert/replace actions; the
      editor routes them to manual pinyin composition instead of the draft
      ("mode",)         Shift or Alpha changed
      None              not a text key; any previous cycle is ended
    """

    def __init__(self, language=LANGUAGE_ENGLISH):
        if language not in (LANGUAGE_ENGLISH, LANGUAGE_CHINESE):
            raise ValueError("language must be en or zh")
        self.language = language
        self.shift = False
        self.alpha = False
        self.pending_digit = None
        self.pending_index = 0
        self.pending_at = 0

    @property
    def indicators(self):
        """Only active latches: language (when alpha), shift, alpha."""
        out = []
        if self.alpha:
            out.append("chinese" if self.language == LANGUAGE_CHINESE else "english")
        if self.shift:
            out.append("shift")
        if self.alpha:
            out.append("alpha")
        return tuple(out)

    def clear_pending(self):
        had = self.pending_digit is not None
        self.pending_digit = None
        self.pending_index = 0
        self.pending_at = 0
        return had

    def reset(self):
        self.language = LANGUAGE_ENGLISH
        self.shift = False
        self.alpha = False
        self.clear_pending()

    def expire(self, now_ms):
        """Drop the current cycle once its gap is strictly over 500 ms."""
        if self.pending_digit is None:
            return False
        if not isinstance(now_ms, int) or isinstance(now_ms, bool):
            raise TypeError("now_ms must be an integer")
        elapsed = _elapsed(now_ms, self.pending_at)
        if elapsed < 0 or elapsed > MULTI_TAP_TIMEOUT_MS:
            return self.clear_pending()
        return False

    def press(self, role, now_ms):
        if not isinstance(role, str):
            raise TypeError("role must be a string")
        role = role.lower()
        self.expire(now_ms)
        if role == "shift":
            self.clear_pending()
            self.shift = not self.shift
            return ("mode",)
        if role == "alpha":
            self.clear_pending()
            self.alpha = not self.alpha
            return ("mode",)
        if role == "del":
            self.clear_pending()
            return ("delete",)
        if role == "ac":
            self.clear_pending()
            return ("clear",)
        if role not in DIGIT_ROLES:
            self.clear_pending()
            return None
        digit = role[5]
        if self.alpha and digit == "7":
            self.clear_pending()
            self.language = (LANGUAGE_ENGLISH if self.language == LANGUAGE_CHINESE
                             else LANGUAGE_CHINESE)
            return ("language",)
        group = ALPHA_GROUPS.get(digit) if self.alpha else None
        if group is None:
            # Numbers outside alpha (and alpha+0, which has no letter group).
            self.clear_pending()
            return ("insert", digit)
        repeated = self.pending_digit == digit
        index = (self.pending_index + 1) % len(group) if repeated else 0
        self.pending_digit = digit
        self.pending_index = index
        self.pending_at = now_ms
        letter = group[index]
        if self.shift:
            letter = letter.upper()
        return ("replace" if repeated else "insert", letter)
