"""Read the compact F9L1 T9 dictionaries with bounded on-demand record reads.

This is the transport/storage prototype for Chinese and English word lookup.
It does not own keyboard state, draw candidate bars, or change the active
language.  The codebook id in each file is checked against its header; the
ALPHA codebook deliberately has no code containing 7, which is the planned
number-7 language toggle in ALPHA mode (not the system menu KEY7).

Only the small offsets table and the selected index are held in RAM.  Word
and pinyin records plus posting ids are read from the file on a cache miss;
cached queries issue zero file reads.  Read counters are logical Python I/O
counters, not a measure of physical SPI sectors.
"""
import os
import struct
from collections import OrderedDict

MAGIC = b"F9L1"
VERSION = 1
HEADER_SIZE = 64
KEY_BYTES = 16
MAX_CODE_DIGITS = 32
MAX_RESULTS = 100
DEFAULT_CACHE_ENTRIES = 128
# Prefer the T9 files on internal Flash VFS; retain SD as a boot-time
# fallback for older deployments that have not copied them to Flash yet.
T9_RESOURCE_DIR = "/resources/t9"
T9_SD_RESOURCE_DIR = "/sd/resources/t9"
_HEADER_FORMAT = "<4sHHBBH" + "I" * 10
_INDEX_FORMAT = "<16sIHH"
LANGUAGE_CODES = {"zh": 1, "en": 2}
LANGUAGE_NAMES = {1: "zh", 2: "en"}
MAPPING_CODES = {"alpha": 1, "standard": 2}
MAPPING_NAMES = {1: "alpha", 2: "standard"}
# ALPHA: 7 toggles input language and can never be sent to search().  The old
# standard baseline is retained only so the two formats can be compared.
CODE_DIGITS = {1: "12345689", 2: "23456789"}


def _encode_digits(digits):
    """Two digits per byte, high nibble first, padded with F; bytes-sortable."""
    raw = bytearray(b"\xff" * KEY_BYTES)
    for pos, ch in enumerate(digits):
        value = ord(ch) - 48
        # Preserve the other nibble (initialised to 0xf padding).
        if pos & 1:
            raw[pos >> 1] = (raw[pos >> 1] & 0xf0) | value
        else:
            raw[pos >> 1] = (raw[pos >> 1] & 0x0f) | (value << 4)
    return bytes(raw)


class T9Lexicon:
    """One language file, either the full-code or the Chinese initials index."""
    __slots__ = ("path", "file", "language", "mapping", "mapping_id", "mode",
                 "record_count", "index_count", "full_index_count", "initial_index_count",
                 "size", "blob_offset", "blob_bytes", "index_offset", "postings_offset",
                 "postings_count", "offsets", "index", "allowed_digits",
                 "cache", "max_cache_entries", "queries", "hits", "misses",
                 "evictions", "read_calls", "read_bytes", "closed")

    def __init__(self, path, mode="full", max_cache_entries=DEFAULT_CACHE_ENTRIES,
                 yield_callback=None):
        if mode not in ("full", "initial"):
            raise ValueError("T9 mode must be full or initial")
        if type(max_cache_entries) is not int or max_cache_entries < 1:
            raise ValueError("T9 cache entries must be a positive integer")
        if yield_callback is not None and not callable(yield_callback):
            raise TypeError("T9 yield_callback must be callable or None")
        self.path = path
        self.file = None
        self.language = ""
        self.mapping = ""
        self.mapping_id = 0
        self.mode = mode
        self.record_count = 0
        self.index_count = 0
        self.full_index_count = 0
        self.initial_index_count = 0
        self.size = 0
        self.blob_offset = 0
        self.blob_bytes = 0
        self.index_offset = 0
        self.postings_offset = 0
        self.postings_count = 0
        self.offsets = b""
        self.index = b""
        self.allowed_digits = ""
        self.cache = OrderedDict()
        self.max_cache_entries = max_cache_entries
        self.queries = 0
        self.hits = 0
        self.misses = 0
        self.evictions = 0
        self.read_calls = 0
        self.read_bytes = 0
        self.closed = True
        try:
            self.file = open(path, "rb")
            self.closed = False
            self._load(yield_callback)
        except Exception:
            if self.file is not None:
                try:
                    self.file.close()
                except Exception:
                    pass
            self.file = None
            self.closed = True
            raise

    def _read_at(self, offset, length):
        self.read_calls += 1
        self.file.seek(offset)
        data = self.file.read(length)
        self.read_bytes += len(data)
        if data is None or len(data) != length:
            raise ValueError("T9 lexicon is truncated")
        return data

    def _read_at_yielding(self, offset, length, yield_callback):
        """Read a large table cooperatively without holding the UI lock."""
        # Keep one logical read for diagnostics/API behaviour, but hand the
        # interpreter back between small physical reads on the shared GIL.
        self.read_calls += 1
        self.file.seek(offset)
        chunks = []
        remaining = length
        while remaining > 0:
            if yield_callback is not None:
                yield_callback()
            part = self.file.read(min(4096, remaining))
            if not part:
                raise ValueError("T9 lexicon is truncated")
            chunks.append(part)
            self.read_bytes += len(part)
            remaining -= len(part)
        if yield_callback is not None:
            yield_callback()
        return b"".join(chunks)

    def _load(self, yield_callback=None):
        self.size = os.stat(self.path)[6]
        if self.size < HEADER_SIZE:
            raise ValueError("T9 lexicon header is truncated")
        fields = struct.unpack_from(_HEADER_FORMAT, self._read_at(0, HEADER_SIZE), 0)
        (magic, version, header_size, language_code, mapping_id, reserved,
         record_count, offsets_offset, records_offset, full_index_offset,
         full_index_count, initial_index_offset, initial_index_count,
         postings_offset, postings_count, file_size) = fields
        if magic != MAGIC or version != VERSION:
            raise ValueError("T9 lexicon magic/version is not F9L1 v1")
        if header_size != HEADER_SIZE or reserved != 0:
            raise ValueError("T9 lexicon header layout is invalid")
        if language_code not in LANGUAGE_NAMES or mapping_id not in MAPPING_NAMES:
            raise ValueError("T9 lexicon language or codebook id is invalid")
        if record_count < 1 or full_index_count < 1 or postings_count < record_count:
            raise ValueError("T9 lexicon counts are invalid")
        if file_size != self.size:
            raise ValueError("T9 lexicon length does not match its header")
        offsets_bytes = (record_count + 1) * 4
        if offsets_offset != HEADER_SIZE or records_offset != offsets_offset + offsets_bytes:
            raise ValueError("T9 lexicon offsets table bounds are invalid")
        if full_index_offset < records_offset or postings_offset < full_index_offset:
            raise ValueError("T9 lexicon sections are out of order")
        if initial_index_offset != full_index_offset + full_index_count * 24:
            raise ValueError("T9 lexicon initial-index bounds are invalid")
        if postings_offset != initial_index_offset + initial_index_count * 24:
            raise ValueError("T9 lexicon postings bounds are invalid")
        if file_size != postings_offset + postings_count * 4:
            raise ValueError("T9 lexicon postings length is invalid")
        self.language = LANGUAGE_NAMES[language_code]
        self.mapping = MAPPING_NAMES[mapping_id]
        self.mapping_id = mapping_id
        self.allowed_digits = CODE_DIGITS[mapping_id]
        self.record_count = record_count
        self.full_index_count = full_index_count
        self.initial_index_count = initial_index_count
        self.postings_count = postings_count
        self.blob_offset = records_offset
        self.blob_bytes = full_index_offset - records_offset
        self.postings_offset = postings_offset
        if self.mode == "initial":
            if self.language != "zh":
                raise ValueError("only Chinese T9 assets have an initials index")
            if initial_index_count < 1:
                raise ValueError("T9 initials index is absent")
            self.index_offset = initial_index_offset
            self.index_count = initial_index_count
        else:
            self.index_offset = full_index_offset
            self.index_count = full_index_count
        self.offsets = self._read_at_yielding(offsets_offset, offsets_bytes, yield_callback)
        previous = 0
        for rid in range(record_count + 1):
            if yield_callback is not None and (rid & 15) == 0:
                yield_callback()
            current = struct.unpack_from("<I", self.offsets, rid * 4)[0]
            if current < previous or (rid == 0 and current != 0):
                raise ValueError("T9 lexicon record offsets are not monotonic from zero")
            previous = current
        if previous != self.blob_bytes:
            raise ValueError("T9 lexicon record offsets do not cover the records blob")
        self.index = self._read_at_yielding(self.index_offset, self.index_count * 24, yield_callback)
        # Check ordering and the section bounds for every selected index entry.
        last_key = None
        for pos in range(self.index_count):
            if yield_callback is not None and (pos & 15) == 0:
                yield_callback()
            key, post_off, count, unused = struct.unpack_from(_INDEX_FORMAT, self.index, pos * 24)
            if unused != 0 or count < 1 or post_off % 4 or post_off + count * 4 > self.postings_count * 4:
                raise ValueError("T9 lexicon index entry bounds are invalid")
            if last_key is not None and key <= last_key:
                raise ValueError("T9 lexicon index keys are not strictly sorted")
            last_key = key

    def _closed(self):
        if self.closed:
            raise ValueError("T9 lexicon is closed")

    def _encode(self, digits):
        self._closed()
        if not isinstance(digits, str):
            raise ValueError("T9 digits must be a string")
        if len(digits) > MAX_CODE_DIGITS:
            raise ValueError("T9 code exceeds %d digits" % MAX_CODE_DIGITS)
        for ch in digits:
            if ch not in self.allowed_digits:
                if ch == "7" and self.mapping_id == 1:
                    raise ValueError("digit 7 toggles ALPHA input language; it is not a T9 index digit")
                raise ValueError("digit %r is not available in the %s codebook" % (ch, self.mapping))
        return _encode_digits(digits)

    def _find(self, key):
        low = 0
        high = self.index_count - 1
        while low <= high:
            mid = (low + high) >> 1
            entry = struct.unpack_from(_INDEX_FORMAT, self.index, mid * 24)
            if entry[0] == key:
                return entry
            if entry[0] < key:
                low = mid + 1
            else:
                high = mid - 1
        return None

    def _read_rids(self, post_off, count, cancel=None):
        raw = self._read_at(self.postings_offset + post_off, count * 4)
        postings = struct.unpack_from("<%dI" % count, raw, 0)
        result = []
        for rid in postings:
            if cancel is not None:
                cancel()
            if rid >= self.record_count:
                raise ValueError("T9 lexicon posting references an invalid record id")
            result.append(rid)
        return tuple(result)

    def _decode_record(self, rid):
        start = struct.unpack_from("<I", self.offsets, rid * 4)[0]
        end = struct.unpack_from("<I", self.offsets, (rid + 1) * 4)[0]
        record = self._read_at(self.blob_offset + start, end - start)
        if not record:
            raise ValueError("T9 lexicon record is empty")
        word_bytes = record[0]
        if word_bytes < 1 or 1 + word_bytes > len(record):
            raise ValueError("T9 lexicon word length exceeds its record")
        try:
            word = bytes(record[1:1 + word_bytes]).decode("utf-8")
        except Exception:
            raise ValueError("T9 lexicon word is not valid UTF-8")
        if self.language == "zh":
            cursor = 1 + word_bytes
            if cursor >= len(record):
                raise ValueError("T9 lexicon Chinese record has no pinyin length")
            pinyin_bytes = record[cursor]
            if pinyin_bytes < 1 or cursor + 1 + pinyin_bytes != len(record):
                raise ValueError("T9 lexicon pinyin length does not match its record")
            try:
                pinyin = bytes(record[cursor + 1:]).decode("ascii")
            except Exception:
                raise ValueError("T9 lexicon pinyin is not ASCII")
            return (word, pinyin)
        if 1 + word_bytes != len(record):
            raise ValueError("T9 lexicon English record has trailing bytes")
        return (word, "")

    def _entries_at(self, post_off, count, cancel=None):
        rids = self._read_rids(post_off, count, cancel)
        result = []
        for rid in rids:
            if cancel is not None:
                cancel()
            result.append(self._decode_record(rid))
        return tuple(result)

    def _entries_with_rank_at(self, post_off, count, limit=None, cancel=None):
        rids = self._read_rids(post_off, count, cancel)
        if limit is not None:
            rids = rids[:limit]
        result = []
        for rid in rids:
            if cancel is not None:
                cancel()
            result.append((rid,) + self._decode_record(rid))
        return tuple(result)

    def _remember(self, cache_key, value):
        self.cache[cache_key] = value
        while len(self.cache) > self.max_cache_entries:
            oldest = next(iter(self.cache))
            self.cache.pop(oldest)
            self.evictions += 1

    def _cached(self, cache_key):
        cached = self.cache.get(cache_key)
        if cached is not None:
            self.hits += 1
            self.cache[cache_key] = self.cache.pop(cache_key)
        return cached

    def search_entries(self, digits, limit=20, cancel=None):
        """Return frequency-ordered (word, pinyin) pairs, or () for no match."""
        if cancel is not None and not callable(cancel):
            raise ValueError("T9 cancel must be callable or None")
        key = self._encode(digits)
        if type(limit) is not int or limit < 1 or limit > MAX_RESULTS:
            raise ValueError("T9 result limit must be between 1 and %d" % MAX_RESULTS)
        if not digits:
            return ()
        cache_key = (digits, limit)
        self.queries += 1
        cached = self.cache.get(cache_key)
        if cached is not None:
            self.hits += 1
            self.cache[cache_key] = self.cache.pop(cache_key)
            return cached
        self.misses += 1
        entry = self._find(key)
        if entry is None:
            result = ()
        else:
            result = self._entries_at(entry[1], min(entry[2], limit), cancel)
        self.cache[cache_key] = result
        while len(self.cache) > self.max_cache_entries:
            oldest = next(iter(self.cache))
            self.cache.pop(oldest)
            self.evictions += 1
        return result

    def search(self, digits, limit=20):
        """Return a tuple of at most limit words, most frequent first."""
        return tuple(entry[0] for entry in self.search_entries(digits, limit))

    def all_entries(self, digits, cancel=None):
        """Return every frequency-ordered posting for digits, uncapped.

        Manual pinyin letter selection filters the whole posting by exact
        reading, so it must not silently lose readings beyond MAX_RESULTS.
        Uses a distinct (digits, 0) cache key; search_entries accepts only
        positive limits, so the two result shapes never collide.
        """
        if cancel is not None and not callable(cancel):
            raise ValueError("T9 cancel must be callable or None")
        key = self._encode(digits)
        if not digits:
            return ()
        cache_key = (digits, 0)
        self.queries += 1
        cached = self.cache.get(cache_key)
        if cached is not None:
            self.hits += 1
            self.cache[cache_key] = self.cache.pop(cache_key)
            return cached
        self.misses += 1
        entry = self._find(key)
        if entry is None:
            result = ()
        else:
            result = self._entries_at(entry[1], entry[2], cancel)
        self.cache[cache_key] = result
        while len(self.cache) > self.max_cache_entries:
            oldest = next(iter(self.cache))
            self.cache.pop(oldest)
            self.evictions += 1
        return result

    def entries_with_rank(self, digits, limit=None, cancel=None):
        """Return (rid, word, pinyin) postings, smallest rid (most frequent) first.

        rid is the global frequency rank in the record table.  With limit=None
        the complete posting is returned and cached under the same uncapped
        convention as all_entries.  A bounded limit only decodes that many
        records and is not cached, so exploratory fuzzy variants do not evict
        the normal hot-query cache.
        """
        if cancel is not None and not callable(cancel):
            raise ValueError("T9 cancel must be callable or None")
        key = self._encode(digits)
        if limit is not None and (type(limit) is not int or limit < 1 or limit > MAX_RESULTS):
            raise ValueError("T9 result limit must be between 1 and %d" % MAX_RESULTS)
        if not digits:
            return ()
        cache_key = (digits, -1) if limit is None else None
        self.queries += 1
        if cache_key is not None:
            cached = self._cached(cache_key)
            if cached is not None:
                return cached
        self.misses += 1
        entry = self._find(key)
        if entry is None:
            result = ()
        else:
            result = self._entries_with_rank_at(entry[1], entry[2], limit, cancel)
        if cache_key is not None:
            self._remember(cache_key, result)
        return result

    def prefix_entries(self, digits_prefix, limit=None, cancel=None):
        """Return full-code postings whose index code starts with digits_prefix.

        The caller has already chosen concrete digits; a prefix is only a
        forward completion of that code, never a wildcard for other readings.
        Results from all matching code buckets are merged in global rid order.
        limit=None caches the merged tuple; an integer limit bounds decode/IO
        work (after sorting ids) and is not cached.
        """
        if cancel is not None and not callable(cancel):
            raise ValueError("T9 cancel must be callable or None")
        raw_prefix = self._encode(digits_prefix)
        if limit is not None and (type(limit) is not int or limit < 1 or limit > MAX_RESULTS):
            raise ValueError("T9 result limit must be between 1 and %d" % MAX_RESULTS)
        if not digits_prefix:
            return ()
        cache_key = ("prefix", digits_prefix) if limit is None else None
        self.queries += 1
        if cache_key is not None:
            cached = self._cached(cache_key)
            if cached is not None:
                return cached
        self.misses += 1
        nbytes = (len(digits_prefix) + 1) >> 1
        odd = len(digits_prefix) & 1
        # Smallest 16-byte key that can carry this prefix.  For an odd number
        # of digits, the low nibble of the last byte is the next (unknown)
        # digit, so it must range from 0, not from the 0xf end padding.
        if odd:
            target = raw_prefix[:nbytes - 1] + bytes((raw_prefix[nbytes - 1] & 0xf0,))
        else:
            target = raw_prefix[:nbytes]
        target += b"\x00" * (KEY_BYTES - len(target))
        low = 0
        high = self.index_count
        while low < high:
            mid = (low + high) >> 1
            key = self.index[mid * 24:(mid + 1) * 24]
            if key < target:
                low = mid + 1
            else:
                high = mid
        rids = []
        pos = low
        while pos < self.index_count:
            if cancel is not None:
                cancel()
            key, post_off, count, unused = struct.unpack_from(_INDEX_FORMAT, self.index, pos * 24)
            if odd:
                matches = (key[:nbytes - 1] == raw_prefix[:nbytes - 1]
                           and (key[nbytes - 1] & 0xf0) == (raw_prefix[nbytes - 1] & 0xf0))
            else:
                matches = key[:nbytes] == raw_prefix[:nbytes]
            if not matches:
                break
            rids.extend(self._read_rids(post_off, count, cancel))
            pos += 1
        rids.sort()
        if limit is not None:
            rids = rids[:limit]
        result = []
        for rid in rids:
            if cancel is not None:
                cancel()
            result.append((rid,) + self._decode_record(rid))
        result = tuple(result)
        if cache_key is not None:
            self._remember(cache_key, result)
        return result

    def posting_ids(self, digits, limit=None, cancel=None):
        """Return up to limit posting rids without decoding their records.

        Fuzzy typo exploration needs the smallest rids from many spelling
        variants so it can merge them and decode only a bounded prefix of the
        global frequency order.  This uncached helper reads only the posting
        list, not word/pinyin records.
        """
        if cancel is not None and not callable(cancel):
            raise ValueError("T9 cancel must be callable or None")
        key = self._encode(digits)
        if limit is not None and (type(limit) is not int or limit < 1 or limit > MAX_RESULTS):
            raise ValueError("T9 result limit must be between 1 and %d" % MAX_RESULTS)
        if not digits:
            return ()
        self.queries += 1
        self.misses += 1
        entry = self._find(key)
        if entry is None:
            return ()
        rids = self._read_rids(entry[1], entry[2], cancel)
        if limit is not None:
            return rids[:limit]
        return rids

    def decode_entry(self, rid, cancel=None):
        """Decode one valid global rank to (word, pinyin); validated, uncached."""
        if cancel is not None and not callable(cancel):
            raise ValueError("T9 cancel must be callable or None")
        self._closed()
        if type(rid) is not int or rid < 0 or rid >= self.record_count:
            raise ValueError("T9 record id is out of range")
        if cancel is not None:
            cancel()
        return self._decode_record(rid)

    def clear_cache(self):
        self._closed()
        self.cache.clear()

    def stats(self):
        """(queries, hits, misses, evictions, read_calls, read_bytes, cache_entries)."""
        return (self.queries, self.hits, self.misses, self.evictions, self.read_calls,
                self.read_bytes, len(self.cache))

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.cache.clear()
        self.offsets = b""
        self.index = b""
        if self.file is not None:
            self.file.close()
            self.file = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
        return False


def default_resource_dir():
    """Pick Flash when its Chinese lexicon exists, otherwise the legacy SD copy."""
    try:
        os.stat(T9_RESOURCE_DIR + "/zh.t9")
        return T9_RESOURCE_DIR
    except OSError:
        return T9_SD_RESOURCE_DIR


def load_lexicon(language, mode="full", base_dir=None,
                 max_cache_entries=DEFAULT_CACHE_ENTRIES, yield_callback=None):
    """Open zh.t9 or en.t9 after validating header/language.

    base_dir=None prefers internal Flash VFS and falls back to SD only when
    the Flash asset is absent.  Explicit base_dir bypasses that discovery.
    """
    if language not in LANGUAGE_CODES:
        raise ValueError("T9 language must be zh or en")
    if base_dir is None:
        base_dir = default_resource_dir()
    separator = "" if base_dir.endswith("/") or base_dir.endswith("\\") else "/"
    path = base_dir + separator + language + ".t9"
    if yield_callback is None:
        # Keep the original three-argument constructor contract for callers
        # and test doubles which do not use cooperative yielding.
        lex = T9Lexicon(path, mode, max_cache_entries)
    else:
        lex = T9Lexicon(path, mode, max_cache_entries, yield_callback)
    if lex.language != language:
        lex.close()
        raise ValueError("T9 file language does not match the requested language")
    return lex
