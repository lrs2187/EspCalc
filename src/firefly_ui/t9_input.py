"""Manually spelled pinyin composition over the on-device Figma-ALPHA lexicon.

In Chinese + Alpha, TextKeyboard multi-taps digits into concrete letters just
like English alpha: the same digit cycles its four letters in place.  This
module owns those chosen letters, the selected candidate, display composition
and the lazy read-only lexicon.  It never expands a digit into several
possible pinyin readings.  The default search gives exact spellings first,
then forward completions and one-letter-away corrections from the same
lexicon.  It is pure UI state: no GPIO, display or file writes.  The default
search opens core.t9.load_lexicon("zh", "full") on first use.
"""
import os

from .key_input import ALPHA_GROUPS

PINYIN_JOIN = "\u2019"
T9_RESULT_LIMIT = 20
PINYIN_MAX_LETTERS = 32
T9_MAX_CODE_DIGITS = PINYIN_MAX_LETTERS

_DEFAULT_LEXICON = None
_DEFAULT_SEARCH = None

# The Figma ALPHA keypad is also the reverse index used to fetch the small set
# of postings sharing the manually chosen spelling's digit code.
LETTER_DIGITS = {letter: digit for digit, letters in ALPHA_GROUPS.items()
                 for letter in letters}


def _pinyin_letters(pinyin):
    """Compare readings without syllable separators (ni hao == nihao)."""
    return "".join(ch for ch in pinyin.lower() if "a" <= ch <= "z")


def _open_default_lexicon():
    """Open the Flash lexicon on device; use repo resources on CPython."""
    try:
        from core.t9 import load_lexicon
    except ImportError:
        # CPython is not a MicroPython board: core/__init__.py imports machine.
        import importlib.util
        core_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "core", "t9.py"))
        spec = importlib.util.spec_from_file_location("firefly_t9_core", core_path)
        core_t9 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(core_t9)
        resources = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "resources", "t9"))
        return core_t9.load_lexicon("zh", "full", base_dir=resources)
    return load_lexicon("zh", "full")


def _open_default_fuzzy(lexicon):
    """Load the pure-Python fuzzy view both on device and on CPython hosts."""
    try:
        from core.t9_fuzzy import T9FuzzySearch
    except ImportError:
        import importlib.util
        core_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "core", "t9_fuzzy.py"))
        spec = importlib.util.spec_from_file_location("firefly_t9_fuzzy_core", core_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        T9FuzzySearch = module.T9FuzzySearch
    return T9FuzzySearch(lexicon)


class RankedPinyinSearch:
    """Default ranked provider over the real on-device lexicon.

    Callable as ``provider(letters)`` for simple callers.  PinyinComposer
    passes its own renderable predicate and limit so unavailable glyphs are
    skipped before the 20-result cap.  The provider returns already-ranked
    exact, forward-completion and one-edit entries; callers must not apply
    the old exact-only filter again.
    """
    ranked = True

    def __init__(self, lexicon, searcher=None):
        self.lexicon = lexicon
        self.searcher = _open_default_fuzzy(lexicon) if searcher is None else searcher

    def search(self, letters, limit=T9_RESULT_LIMIT, renderable=None, allow_fuzzy=True):
        return self.searcher.search(letters, limit=min(limit, T9_RESULT_LIMIT),
                                    renderable=renderable, allow_fuzzy=allow_fuzzy)

    def __call__(self, letters, limit=T9_RESULT_LIMIT, renderable=None, allow_fuzzy=True):
        return self.search(letters, limit, renderable, allow_fuzzy)


def default_pinyin_search():
    """Return the lazy ranked lookup for manually chosen pinyin letters.

    Exact readings come first in corpus frequency order; for two or more
    chosen letters forward completions can fill remaining slots, and for
    three or more one-edit spelling corrections can follow.  The chosen
    letters still come only from manual digit multi-taps; this is not a
    digit-to-reading or semantic predictor.  The lexicon is append-expanded
    but preserves original ranks and supports uncapped exact postings.
    """
    global _DEFAULT_LEXICON, _DEFAULT_SEARCH
    if _DEFAULT_SEARCH is None:
        lexicon = _open_default_lexicon()
        _DEFAULT_LEXICON = lexicon

        _DEFAULT_SEARCH = RankedPinyinSearch(lexicon)
    return _DEFAULT_SEARCH


# Compatibility name for callers of the earlier digit-composition module.
default_t9_search = default_pinyin_search


def _glyphs_available(word):
    """Only offer candidates the active font stack can actually draw."""
    from . import fonts
    try:
        for ch in word:
            fonts.resolve_glyph("regular16", ch)
    except Exception:
        return False
    return True


class PinyinComposer:
    """Frequency-ordered candidates for manually multi-tapped pinyin letters.

    A plain search(letters) callable returns raw (word, pinyin) pairs sharing
    those letters' digit code; only readings spelling exactly ``letters`` are
    kept (the strict legacy injection contract).  The default provider and
    any object exposing ``search(letters, limit=..., renderable=...)`` are
    ranked providers: their already-ranked exact/completion/fuzzy order is
    trusted and the glyph predicate is applied before the result cap.
    Tests and previews can inject a search callable; the normal editor uses
    the real on-device dictionary.  A failed lookup is retained in error and
    leaves an empty candidate strip so the uncommitted letters can still be
    cleared with Back.
    """

    def __init__(self, search=None, limit=T9_RESULT_LIMIT, renderable=None):
        if search is not None and not callable(search) and not callable(getattr(search, "search", None)):
            raise TypeError("search must be callable, a ranked searcher or None")
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        if renderable is not None and not callable(renderable):
            raise TypeError("renderable must be callable or None")
        self.search = search
        self.limit = limit
        self.renderable = _glyphs_available if renderable is None else renderable
        self.error = None
        self.clear()

    @property
    def active(self):
        return bool(self.letters)

    @property
    def candidates(self):
        return tuple(entry[0] for entry in self.entries)

    @property
    def composition(self):
        if not self.letters:
            return ""
        if self.entries:
            pinyin = self.entries[self.selected_index][1]
            if pinyin:
                return pinyin.replace(" ", PINYIN_JOIN)
        return self.letters

    def clear(self):
        self.letters = ""
        self.entries = ()
        self.selected_index = None
        self.error = None

    def _refresh(self):
        self.error = None
        if not self.letters:
            self.entries = ()
            self.selected_index = None
            return
        try:
            search = default_pinyin_search() if self.search is None else self.search
            ranked = getattr(search, "ranked", False) or not callable(search)
            if ranked:
                raw = search.search(self.letters, limit=min(self.limit, T9_RESULT_LIMIT),
                                    renderable=self.renderable)
                entries = tuple(raw)[:self.limit]
            else:
                raw = search(self.letters)
                chosen = []
                for word, pinyin in tuple(raw):
                    if not isinstance(pinyin, str) or _pinyin_letters(pinyin) != self.letters:
                        continue
                    if not self.renderable(word):
                        continue
                    chosen.append((word, pinyin))
                    if len(chosen) >= self.limit:
                        break
                entries = tuple(chosen)
        except Exception as exc:
            self.error = exc
            entries = ()
        self.entries = entries
        self.selected_index = 0 if entries else None

    @staticmethod
    def _letter(letter):
        if not isinstance(letter, str) or len(letter) != 1 or letter.lower() not in LETTER_DIGITS:
            raise ValueError("letter must be one ASCII letter a-z")
        return letter.lower()

    def append(self, letter):
        letter = self._letter(letter)
        if len(self.letters) >= PINYIN_MAX_LETTERS:
            return False
        self.letters += letter
        self._refresh()
        return True

    def replace(self, letter):
        """Cycle the last manually chosen letter in place for another tap."""
        letter = self._letter(letter)
        if not self.letters:
            return False
        self.letters = self.letters[:-1] + letter
        self._refresh()
        return True

    def backspace(self):
        if not self.letters:
            return False
        self.letters = self.letters[:-1]
        self._refresh()
        return True

    def select(self, step):
        if not self.entries:
            return False
        self.selected_index = (self.selected_index + step) % len(self.entries)
        return True


# Existing integrations import T9Composer; the public behaviour is now manual
# pinyin selection rather than digit-to-reading expansion.
T9Composer = PinyinComposer
