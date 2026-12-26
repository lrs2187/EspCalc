"""Bounded fuzzy search over manually chosen ALPHA pinyin letters.

T9FuzzySearch is deliberately downstream of the manual letter chooser: it
only receives the concrete letters the user selected (for example "huanying"),
re-encodes them with the ALPHA key groups, and never turns a single digit
into every pinyin sharing that code.  Search results are layered:

  1. exact pinyin: joined pinyin syllables equal the typed letters;
  2. forward completion: the typed letters (at least 2) are a strict prefix
     of the pinyin;
  3. one-edit near spelling: the pinyin is exactly one insertion, deletion or
     substitution away from the typed letters (at least 3 letters typed).

Exact matches always come first in lexicon frequency order.  Later layers
only fill the remaining result slots; the final renderable filter (font
coverage lives in the UI layer) runs after deduplication and before the
20-candidate cap.  This is spelling correction / forward completion only:
there is no semantic/pinyin-without-letters prediction and no learning of
user text.  Raw result counts and decoded typo candidates are explicitly capped;
raw results are cached separately from the renderable view.  Exact buckets and
posting scans are bounded by the on-disk index, not constant-time; see
docs/design/t9-fuzzy.md for the measured costs and limits.
"""
from collections import OrderedDict

MAX_RESULTS = 20
DEFAULT_CACHE_ENTRIES = 32
RAW_CAP = 200
PREFIX_MIN_LETTERS = 2
PREFIX_SCAN_CAP = 96
PREFIX_KEEP = 32
TYPO_MIN_LETTERS = 3
TYPO_BUCKET_CAP = 6
TYPO_DECODE_BUDGET = 120
TYPO_KEEP = 64
ALLOWED_DIGITS = "12345689"

# Same ALPHA groups as src/core/t9.py / tools/build_t9_lexicons.py.
_LETTER_DIGITS = {}
for _digit, _letters in (("1", "pqrs"), ("2", "tuv"), ("3", "wxyz"),
                         ("4", "ghi"), ("5", "jkl"), ("6", "mno"),
                         ("8", "abc"), ("9", "def")):
    for _letter in _letters:
        _LETTER_DIGITS[_letter] = _digit


def _pinyin_letters(pinyin):
    return pinyin.replace(" ", "")


def _is_one_edit(typed, target):
    """True when target is a Levenshtein distance exactly one from typed."""
    a = len(typed)
    b = len(target)
    if a == b:
        differences = 0
        for i in range(a):
            if typed[i] != target[i]:
                differences += 1
                if differences > 1:
                    return False
        return differences == 1
    if b == a + 1:
        # One letter missing from typed: skip one character of target.
        i = 0
        while i < a and typed[i] == target[i]:
            i += 1
        return typed[i:] == target[i + 1:]
    if b == a - 1:
        # One extra letter typed: skip one character of typed.
        i = 0
        while i < b and typed[i] == target[i]:
            i += 1
        return typed[i + 1:] == target[i:]
    return False


def _edit_variant_codes(digits, cancel=None):
    """T9 codes one insertion/deletion/substitution from the typed code."""
    variants = set()
    n = len(digits)
    for i in range(n):
        if cancel is not None:
            cancel()
        variants.add(digits[:i] + digits[i + 1:])
    for i in range(n):
        if cancel is not None:
            cancel()
        for digit in ALLOWED_DIGITS:
            if digit != digits[i]:
                variants.add(digits[:i] + digit + digits[i + 1:])
    # The on-disk index code is at most 32 digits; do not ask for longer
    # insertion variants (a 32-letter typed string already has no room for
    # a missing-letter target in this format).
    if n < 32:
        for i in range(n + 1):
            if cancel is not None:
                cancel()
            for digit in ALLOWED_DIGITS:
                variants.add(digits[:i] + digit + digits[i:])
    variants.discard("")
    return variants


class T9FuzzySearch:
    """Ranked exact / forward-completion / one-edit search over a zh lexicon.

    The caller keeps ownership of the T9Lexicon and closes it.  The optional
    renderable(word) predicate is supplied by the UI font layer.  Results are
    returned as (word, spaced pinyin) tuples in ranked order.
    """
    __slots__ = ("lexicon", "max_cache_entries", "cache", "queries", "hits",
                 "misses", "evictions")
    # RankedPinyinSearch can forward cancellation probes to this provider.
    accepts_cancel = True

    def __init__(self, lexicon, max_cache_entries=DEFAULT_CACHE_ENTRIES):
        if getattr(lexicon, "language", None) != "zh" or getattr(lexicon, "mode", None) != "full":
            raise ValueError("T9FuzzySearch requires a full-code Chinese T9Lexicon")
        if type(max_cache_entries) is not int or max_cache_entries < 1:
            raise ValueError("T9 fuzzy cache entries must be a positive integer")
        self.lexicon = lexicon
        self.max_cache_entries = max_cache_entries
        self.cache = OrderedDict()
        self.queries = 0
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def _digits(self, letters):
        if type(letters) is not str or not letters or len(letters) > 32:
            raise ValueError("T9 letters must be a string of 1 to 32 lowercase a-z letters")
        digits = []
        for letter in letters:
            digit = _LETTER_DIGITS.get(letter)
            if digit is None:
                raise ValueError("T9 letters must be lowercase a-z only")
            digits.append(digit)
        return "".join(digits)

    def _raw_candidates(self, letters, digits, allow_fuzzy, cancel=None):
        lex = self.lexicon
        raw = []
        seen = set()
        if cancel is not None:
            cancel()
        exact = lex.entries_with_rank(digits, cancel=cancel)
        for rid, word, pinyin in exact:
            if cancel is not None:
                cancel()
            if _pinyin_letters(pinyin) != letters:
                continue
            if word in seen:
                continue
            seen.add(word)
            raw.append((word, pinyin))
            if len(raw) >= RAW_CAP:
                return tuple(raw)
        if not allow_fuzzy:
            return tuple(raw)

        # Forward completion: only the already-selected letters may be
        # extended.  The numeric prefix is just an index coarse filter; the
        # actual letter string must genuinely start with what was typed.
        if len(letters) >= PREFIX_MIN_LETTERS and len(raw) < RAW_CAP:
            prefix_added = 0
            for rid, word, pinyin in lex.prefix_entries(digits, PREFIX_SCAN_CAP, cancel=cancel):
                if cancel is not None:
                    cancel()
                if word in seen:
                    continue
                actual = _pinyin_letters(pinyin)
                if actual == letters or not actual.startswith(letters):
                    continue
                seen.add(word)
                raw.append((word, pinyin))
                prefix_added += 1
                if prefix_added >= PREFIX_KEEP or len(raw) >= RAW_CAP:
                    break
        if len(letters) < TYPO_MIN_LETTERS or len(raw) >= RAW_CAP:
            return tuple(raw)

        # One-edit near spelling.  Same-code homophones and different-code
        # edits are pooled, then decoded in global rid (frequency) order so a
        # bounded decode budget still considers the most frequent lookalikes.
        typo_rids = set()
        for rid, word, pinyin in exact:
            if cancel is not None:
                cancel()
            if _pinyin_letters(pinyin) != letters and _is_one_edit(letters, _pinyin_letters(pinyin)):
                typo_rids.add(rid)
        for code in _edit_variant_codes(digits, cancel):
            if cancel is not None:
                cancel()
            for rid in lex.posting_ids(code, TYPO_BUCKET_CAP, cancel=cancel):
                typo_rids.add(rid)
        typo_added = 0
        decoded = 0
        for rid in sorted(typo_rids):
            if cancel is not None:
                cancel()
            if decoded >= TYPO_DECODE_BUDGET or typo_added >= TYPO_KEEP or len(raw) >= RAW_CAP:
                break
            word, pinyin = lex.decode_entry(rid)
            decoded += 1
            if word in seen:
                continue
            actual = _pinyin_letters(pinyin)
            if actual == letters or not _is_one_edit(letters, actual):
                continue
            seen.add(word)
            raw.append((word, pinyin))
            typo_added += 1
        return tuple(raw)

    def _remember(self, cache_key, value):
        self.cache[cache_key] = value
        while len(self.cache) > self.max_cache_entries:
            oldest = next(iter(self.cache))
            self.cache.pop(oldest)
            self.evictions += 1

    def search(self, letters, limit=MAX_RESULTS, renderable=None, allow_fuzzy=True, cancel=None):
        """Return up to limit (word, pinyin) pairs ranked for the typed letters.

        letters: concrete lowercase a-z pinyin letters chosen by the user.
        limit: integer 1..20, applied after the renderable filter.
        renderable: optional predicate for glyph availability; never cached.
        allow_fuzzy: False restricts results to exact full pinyin.
        cancel: optional callable polled in the bounded scans; it may raise to
            abandon a superseded query before results are published.
        """
        digits = self._digits(letters)
        if type(limit) is not int or limit < 1 or limit > MAX_RESULTS:
            raise ValueError("T9 fuzzy limit must be between 1 and %d" % MAX_RESULTS)
        if renderable is not None and not callable(renderable):
            raise ValueError("T9 fuzzy renderable must be callable or None")
        if type(allow_fuzzy) is not bool:
            raise ValueError("T9 fuzzy allow_fuzzy must be a bool")
        if cancel is not None and not callable(cancel):
            raise ValueError("T9 fuzzy cancel must be callable or None")
        if cancel is not None:
            cancel()
        self.queries += 1
        cache_key = (letters, allow_fuzzy)
        raw = self.cache.get(cache_key)
        if raw is not None:
            self.hits += 1
            self.cache[cache_key] = self.cache.pop(cache_key)
        else:
            self.misses += 1
            raw = self._raw_candidates(letters, digits, allow_fuzzy, cancel)
            self._remember(cache_key, raw)
        result = []
        for word, pinyin in raw:
            if cancel is not None:
                cancel()
            if renderable is not None and not renderable(word):
                continue
            result.append((word, pinyin))
            if len(result) >= limit:
                break
        return tuple(result)

    def clear_cache(self):
        self.cache.clear()

    def stats(self):
        """(queries, hits, misses, evictions, cache_entries) for this view."""
        return (self.queries, self.hits, self.misses, self.evictions, len(self.cache))
