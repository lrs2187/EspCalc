"""Manually spelled pinyin composition over the on-device Figma-ALPHA lexicon.

In Chinese + Alpha, TextKeyboard multi-taps digits into concrete letters just
like English alpha: the same digit cycles its four letters in place.  This
module owns those chosen letters, the selected candidate, display composition
and the lazy read-only lexicon.  It never expands a digit into several
possible pinyin readings.  The default search gives exact spellings first,
then forward completions and one-letter-away corrections from the same
lexicon.  Candidate readings never rewrite the manually chosen letters: the
visible composition may only insert syllable-separator apostrophes at the
selected reading's syllable boundaries.  It is pure UI state: no
GPIO, display or file writes.  The default search opens
core.t9.load_lexicon("zh", "full") on first use.
"""
import os
import sys
import time

from .key_input import ALPHA_GROUPS

PINYIN_JOIN = "\u2019"
T9_RESULT_LIMIT = 20
PINYIN_MAX_LETTERS = 32
T9_MAX_CODE_DIGITS = PINYIN_MAX_LETTERS

_DEFAULT_LEXICON = None
_DEFAULT_SEARCH = None
# The app may open a harness-owned composer right after Home is on screen.
# The first editor then adopts it instead of starting a second loader.
_PREWARMED_COMPOSER = None
# The MicroPython worker shares the interpreter lock with the UI.  Long scans
# call a pacer every few records; after a small time slice it yields without
# adding timer delay, releasing the lock so the UI can poll and redraw between slices.
_WORKER_SLICE_MS = 2
_WORKER_PAUSE_MS = 0


def _is_micropython_runtime():
    return getattr(getattr(sys, "implementation", None), "name", "") == "micropython"


def _threads_module():
    try:
        import _thread
    except ImportError:
        return None
    return _thread

def _worker_pacer():
    """Return a time-sliced callback on MicroPython, or None without ticks."""
    ticks_ms = getattr(time, "ticks_ms", None)
    sleep_ms = getattr(time, "sleep_ms", None)
    if ticks_ms is None or sleep_ms is None:
        return None
    ticks_diff = getattr(time, "ticks_diff", None)
    last = [ticks_ms()]

    def pace():
        now = ticks_ms()
        elapsed = (ticks_diff(now, last[0]) if ticks_diff is not None
                   else now - last[0])
        if elapsed >= _WORKER_SLICE_MS:
            # MicroPython's zero delay exits the GIL and calls taskYIELD
            # without adding a timer tick of latency.  Reset the budget after
            # waking so an overrun cannot immediately yield a second time.
            sleep_ms(_WORKER_PAUSE_MS)
            last[0] = ticks_ms()
    return pace

# The Figma ALPHA keypad is also the reverse index used to fetch the small set
# of postings sharing the manually chosen spelling's digit code.
LETTER_DIGITS = {letter: digit for digit, letters in ALPHA_GROUPS.items()
                 for letter in letters}


def _pinyin_letters(pinyin):
    """Compare readings without syllable separators (ni hao == nihao)."""
    return "".join(ch for ch in pinyin.lower() if "a" <= ch <= "z")


def _with_syllable_separators(letters, syllables):
    """Put a reading's syllable breaks into the letters already chosen.

    A reading is only an alignment guide here: every character in
    ``letters`` stays in place and in order.  A normal edit-distance
    alignment maps the reading's syllable boundaries to gaps between
    those original letters.  Trace it from the beginning and prefer the
    nearest next matching letter, so a longer candidate cannot pull
    earlier typed letters into a later syllable.  This handles initials
    and fuzzy hits such as ``nh`` for ni hui -> n'h, without ever
    inserting i or ui.  Boundaries at either end or the same gap are
    omitted.
    """
    reading = "".join(syllables)
    width = len(letters)
    height = len(reading)
    # costs[i][j] is the edit distance from reading[i:] to letters[j:].
    # Following optimal moves from (0, 0) keeps matching letters as early
    # as possible.  In particular, extra reading letters are gaps at the
    # end when the typed spelling is a prefix of a longer candidate.
    costs = [[0] * (width + 1) for _ in range(height + 1)]
    for j in range(width + 1):
        costs[height][j] = width - j
    for i in range(height - 1, -1, -1):
        row = costs[i]
        after = costs[i + 1]
        row[width] = height - i
        reading_ch = reading[i]
        for j in range(width - 1, -1, -1):
            row[j] = min(after[j + 1] + (reading_ch != letters[j]),
                         after[j] + 1, row[j + 1] + 1)
    columns = []
    i = j = 0
    while i < height or j < width:
        current = costs[i][j]
        if (i < height and j < width and reading[i] == letters[j]
                and current == costs[i + 1][j + 1]):
            columns.append((i, j))
            i += 1
            j += 1
            continue
        skip_reading = i < height and current == costs[i + 1][j] + 1
        skip_typed = j < width and current == costs[i][j + 1] + 1
        replace = (i < height and j < width
                   and current == costs[i + 1][j + 1] + 1)
        # On a tie prefer a gap which immediately exposes the next exact
        # match.  Then prefer an aligned replacement.  For example, nh
        # aligns n with ni's n, skips i, then aligns h with hui's h.
        if (skip_reading and i + 1 < height and j < width
                and reading[i + 1] == letters[j]):
            columns.append((i, -1))
            i += 1
        elif (skip_typed and i < height and j + 1 < width
              and reading[i] == letters[j + 1]):
            columns.append((-1, j))
            j += 1
        elif replace:
            columns.append((i, j))
            i += 1
            j += 1
        elif skip_reading:
            columns.append((i, -1))
            i += 1
        elif skip_typed:
            columns.append((-1, j))
            j += 1
        else:  # The edit-distance recurrence always offers one of the above.
            raise AssertionError("missing alignment move")

    boundaries = set()
    position = 0
    for syllable in syllables[:-1]:
        position += len(syllable)
        boundaries.add(position)
    cuts = set()
    typed_done = 0
    reading_done = 0
    for reading_index, typed_index in columns:
        if reading_index >= 0:
            if reading_done in boundaries:
                cuts.add(typed_done)
            reading_done += 1
        if typed_index >= 0:
            typed_done += 1

    pieces = []
    start = 0
    for cut in sorted(cuts):
        if 0 < cut < width:
            pieces.append(letters[start:cut])
            start = cut
    if not pieces:
        return letters
    pieces.append(letters[start:])
    return PINYIN_JOIN.join(pieces)


def _open_default_lexicon(yield_callback=None):
    """Open the Flash lexicon on device; use repo resources on CPython."""
    try:
        from core.t9 import load_lexicon
    except ImportError:
        # CPython is not a MicroPython board: core/__init__.py imports machine.
        import importlib.util
        core_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "core", "t9.py"))
        spec = importlib.util.spec_from_file_location("firefly_t9_core", core_path)
        core_t9 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(core_t9)
        resources = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "resources", "t9"))
        return core_t9.load_lexicon("zh", "full", base_dir=resources,
                                    yield_callback=yield_callback)
    return load_lexicon("zh", "full", yield_callback=yield_callback)


def _open_default_fuzzy(lexicon):
    """Load the pure-Python fuzzy view both on device and on CPython hosts."""
    try:
        from core.t9_fuzzy import T9FuzzySearch
    except ImportError:
        import importlib.util
        core_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "core", "t9_fuzzy.py"))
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
        self.cancellable = bool(getattr(self.searcher, "accepts_cancel", False))

    def search(self, letters, limit=T9_RESULT_LIMIT, renderable=None, allow_fuzzy=True,
               cancel=None):
        if cancel is not None and self.cancellable:
            return self.searcher.search(letters, limit=min(limit, T9_RESULT_LIMIT),
                                        renderable=renderable, allow_fuzzy=allow_fuzzy,
                                        cancel=cancel)
        return self.searcher.search(letters, limit=min(limit, T9_RESULT_LIMIT),
                                    renderable=renderable, allow_fuzzy=allow_fuzzy)

    def __call__(self, letters, limit=T9_RESULT_LIMIT, renderable=None, allow_fuzzy=True,
                 cancel=None):
        return self.search(letters, limit, renderable, allow_fuzzy, cancel)


class _SearchCancelled(Exception):
    """The composer moved on; a worker must not publish this lookup."""


def default_pinyin_search(yield_callback=None):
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
        lexicon = _open_default_lexicon(yield_callback)
        _DEFAULT_LEXICON = lexicon

        _DEFAULT_SEARCH = RankedPinyinSearch(lexicon)
    return _DEFAULT_SEARCH


# Compatibility name for callers of the earlier digit-composition module.
default_t9_search = default_pinyin_search


def start_default_pinyin_prewarm():
    """Start the default lexicon on its worker once Home is interactive.

    Only the device runtime prewarms.  The spare composer is handed to the
    first real editor by ``acquire_default_pinyin_composer``; callers using
    an injected search or an explicit composer are never affected.
    """
    global _PREWARMED_COMPOSER
    if not _is_micropython_runtime():
        return False
    if _PREWARMED_COMPOSER is not None or _DEFAULT_SEARCH is not None:
        return False
    composer = PinyinComposer()
    if (not composer.background or composer.worker_error is not None
            or composer._closed):
        composer.close()
        return False
    _PREWARMED_COMPOSER = composer
    return True


def acquire_default_pinyin_composer(search=None):
    """Return the boot-warmed composer once, or a fresh composer otherwise."""
    global _PREWARMED_COMPOSER
    if search is None and _PREWARMED_COMPOSER is not None:
        composer = _PREWARMED_COMPOSER
        _PREWARMED_COMPOSER = None
        if not composer._closed:
            return composer
        composer.close()
    return PinyinComposer(search)


def stop_default_pinyin_prewarm():
    """Discard an unclaimed warm composer when the live app exits."""
    global _PREWARMED_COMPOSER
    composer = _PREWARMED_COMPOSER
    _PREWARMED_COMPOSER = None
    if composer is None:
        return False
    composer.close()
    return True


def _glyphs_available(word):
    """Only offer candidates the active font stack can actually draw."""
    from ..core import font as fonts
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
    the real on-device dictionary.  Candidate readings may display syllable
    separators; fuzzy candidates only guide where those separators go and
    never change the displayed typed letters.  A failed lookup is retained in error and
    leaves an empty candidate strip so the uncommitted letters can still be
    cleared with Back.
    """

    def __init__(self, search=None, limit=T9_RESULT_LIMIT, renderable=None,
                 background=None):
        if search is not None and not callable(search) and not callable(getattr(search, "search", None)):
            raise TypeError("search must be callable, a ranked searcher or None")
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
            raise ValueError("limit must be between 1 and 100")
        if renderable is not None and not callable(renderable):
            raise TypeError("renderable must be callable or None")
        if background is not None and not isinstance(background, bool):
            raise TypeError("background must be a bool or None")
        self.search = search
        self.limit = limit
        self.renderable = _glyphs_available if renderable is None else renderable
        # Auto only for the real default provider on MicroPython.  Injected
        # providers (unit tests, previews) stay deterministic and synchronous.
        self.background = False
        thread_module = None
        # Auto-default composers are owned by a text editor: warm their
        # heavy one-time setup while the editor opens rather than on the
        # first typed letter.  Explicit/injected providers keep lazy start.
        auto_warm = (background is None and search is None
                     and _is_micropython_runtime())
        if background is None:
            background = (search is None and _is_micropython_runtime()
                          and _threads_module() is not None)
        if background:
            thread_module = _threads_module()
            if thread_module is None:
                raise RuntimeError("background pinyin search requires _thread")
            self.background = True
            self._thread_module = thread_module
            self._lock = thread_module.allocate_lock()
            self._generation = 0
            self._wanted = None
            self._result = None
            self._pending_seq = None
            self._worker_started = False
            self._closed = False
            self.worker_ident = None
            self.worker_error = None
            self._preload_default = False
        self.error = None
        self.clear()
        if auto_warm and self.background:
            self._preload_default = True
            try:
                # Bytecode imports cannot yield their GIL slice.  Do both
                # here, before the first key, and let the idle worker load
                # the lexicon through its cooperative read path.
                import core.t9 as _preload_lexicon_module
                import core.t9_fuzzy as _preload_fuzzy_module
            except Exception:
                pass
            self._start_worker()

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
            syllables = pinyin.split(" ") if isinstance(pinyin, str) else []
            # A fuzzy candidate/reading is a suggestion for the final word,
            # never a rewrite of the letters currently being typed.  Its
            # syllable breaks may place separators between those letters,
            # but never add, remove or substitute a typed letter.
            if (len(syllables) > 1
                    and all(part and all("a" <= ch <= "z" for ch in part)
                            for part in syllables)):
                return _with_syllable_separators(self.letters, syllables)
        return self.letters

    @property
    def pending(self):
        """True after a background request until its matching poll."""
        return bool(self.background and self._pending_seq is not None)

    def clear(self):
        self.letters = ""
        self.entries = ()
        self.selected_index = None
        self.error = None
        if self.background:
            self._generation += 1
            self._lock.acquire()
            try:
                self._wanted = None
                self._result = None
                self._pending_seq = None
            finally:
                self._lock.release()

    def close(self):
        """Cancel a background lookup and let its daemon worker exit."""
        if not self.background or self._closed:
            return
        self._closed = True
        self._generation += 1
        self._lock.acquire()
        try:
            self._wanted = None
            self._result = None
            self._pending_seq = None
        finally:
            self._lock.release()
        self.entries = ()
        self.selected_index = None

    dispose = close

    def _refresh(self):
        self.error = None
        if self.background:
            self._refresh_background()
        else:
            self._refresh_sync()

    def _refresh_sync(self):
        entries = ()
        if self.letters:
            try:
                search = default_pinyin_search() if self.search is None else self.search
                entries = self._lookup(search, self.letters, self.limit,
                                       self.renderable)
            except Exception as exc:
                self.error = exc
        self.entries = entries
        self.selected_index = 0 if entries else None

    def _lookup(self, search, letters, limit, renderable, cancel=None):
        """Run one search on the calling thread; shared by sync and worker."""
        ranked = getattr(search, "ranked", False) or not callable(search)
        if ranked:
            search_fn = search.search
            bounded = min(limit, T9_RESULT_LIMIT)
            if cancel is not None and (getattr(search, "cancellable", False)
                                       or getattr(search, "accepts_cancel", False)):
                raw = search_fn(letters, limit=bounded, renderable=renderable,
                                cancel=cancel)
            else:
                raw = search_fn(letters, limit=bounded, renderable=renderable)
            return tuple(raw)[:limit]
        if cancel is not None:
            cancel()
        raw = search(letters)
        chosen = []
        for word, pinyin in tuple(raw):
            if cancel is not None:
                cancel()
            if not isinstance(pinyin, str) or _pinyin_letters(pinyin) != letters:
                continue
            if not renderable(word):
                continue
            chosen.append((word, pinyin))
            if len(chosen) >= limit:
                break
        return tuple(chosen)

    def _refresh_background(self):
        # Clear displayed results before publishing the request.  A worker
        # never touches entries; only poll() on the UI thread applies a ready
        # result whose generation still matches.
        self._generation += 1
        seq = self._generation
        self._lock.acquire()
        try:
            self._wanted = None
            self._result = None
            self._pending_seq = None
        finally:
            self._lock.release()
        self.entries = ()
        self.selected_index = None
        if not self.letters or self._closed:
            return
        request = (seq, self.letters, min(self.limit, T9_RESULT_LIMIT),
                   self.renderable)
        self._lock.acquire()
        try:
            self._wanted = request
            self._pending_seq = seq
        finally:
            self._lock.release()
        if not self._worker_started:
            started = self._start_worker()
        else:
            started = self.worker_error is None
        if not started:
            # A board without enough task memory still gets a working input
            # method: fall back to the same lookup on the UI thread.
            self._lock.acquire()
            try:
                self._wanted = None
                self._result = None
                self._pending_seq = None
            finally:
                self._lock.release()
            self._refresh_sync()

    def _start_worker(self):
        self._worker_started = True
        try:
            if _is_micropython_runtime():
                stack_size = getattr(self._thread_module, "stack_size", None)
                if stack_size is not None:
                    stack_size(32 * 1024)
            self._thread_module.start_new_thread(self._worker_loop, ())
        except Exception as exc:
            self.worker_error = exc
            return False
        return True

    def _worker_loop(self):
        """Daemon owned by this composer; the only user of the lexicon."""
        thread_module = self._thread_module
        try:
            self.worker_ident = thread_module.get_ident()
        except Exception:
            pass
        search = None
        pacer = _worker_pacer() if _is_micropython_runtime() else None
        last_claimed = 0
        while not self._closed:
            self._lock.acquire()
            try:
                if self._closed:
                    return
                wanted = self._wanted
                if wanted is not None and wanted[0] != last_claimed:
                    self._wanted = None
                    request = wanted
                    last_claimed = wanted[0]
                else:
                    request = None
            finally:
                self._lock.release()
            if request is None:
                if (search is None and self._preload_default
                        and self.search is None):
                    self._preload_default = False
                    try:
                        search = default_pinyin_search(yield_callback=pacer)
                    except Exception:
                        pass
                    continue
                sleep_ms = getattr(time, "sleep_ms", None)
                if sleep_ms is not None:
                    sleep_ms(1)
                else:
                    time.sleep(0.001)
                continue
            seq, letters, limit, renderable = request
            if search is None:
                try:
                    if self.search is None and pacer is not None:
                        search = default_pinyin_search(yield_callback=pacer)
                    else:
                        search = (default_pinyin_search() if self.search is None
                                  else self.search)
                except Exception as exc:
                    self._publish_worker(seq, (), exc)
                    continue
            # Bounded fuzzy scans poll this closure.  A newer letter (or a
            # clear/close) raises out of the old query without publishing it.
            def cancel(seq=seq):
                if self._closed or self._generation != seq:
                    raise _SearchCancelled()
                if pacer is not None:
                    pacer()
            try:
                entries = self._lookup(search, letters, limit, renderable, cancel)
            except _SearchCancelled:
                continue
            except Exception as exc:
                self._publish_worker(seq, (), exc)
                continue
            self._publish_worker(seq, entries, None)

    def _publish_worker(self, seq, entries, error):
        self._lock.acquire()
        try:
            if not self._closed and self._generation == seq:
                self._result = (seq, entries, error)
        finally:
            self._lock.release()

    def poll(self):
        """Apply one ready worker result; call from ticks on the UI thread."""
        if not self.background:
            return False
        ready = None
        self._lock.acquire()
        try:
            if self._result is not None:
                ready = self._result
                self._result = None
        finally:
            self._lock.release()
        if ready is None:
            return False
        seq, entries, error = ready
        if self._pending_seq != seq:
            return False
        self._pending_seq = None
        self.error = error
        self.entries = entries if error is None else ()
        self.selected_index = 0 if self.entries else None
        return True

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
