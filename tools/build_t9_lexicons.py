#!/usr/bin/env python3
"""Build the compact Firefly T9 dictionaries from pinned open-source inputs.

Chinese: the original jieba 0.42.1 frequency list (unchanged first 30,000
records), then the most frequent previously missing wordfreq 3.1.1 zh entries,
then a small curated CC-CEDICT cover-only tier of everyday greetings and
politeness phrases. English: the most frequent ASCII-alpha entries in wordfreq.
The runtime only reads the two .t9 files; none of these packages is imported
on the board.  Audio/input integration is deliberately out of scope.

    python -m pip install -r tools/requirements-t9.txt
    python tools/build_t9_lexicons.py
    python tools/build_t9_lexicons.py --check

Default codebook is the current Figma ALPHA faces with the new user decision:
7 toggles Chinese/English and is therefore not a T9 code digit.  --mapping
standard builds the old 7=PQRS baseline for comparison only; it is not what
the checked-in resources/t9 assets use.
"""
import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
from collections import defaultdict
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "resources" / "t9"
ZH_LIMIT = 30000
ZH_WORDFREQ_LIMIT = 10000
EN_LIMIT = 20000
EN_SCAN = 30000
MAX_CODE_DIGITS = 32
ZH_CONVERSATIONAL = ROOT / "tools" / "data" / "t9" / "zh_conversational.txt"
CEDICT_SHA256 = "846109d6202d3b4d5b1dbd8c642675ed5a65c5439ed84471ac55be7c2e3f8d9"
MAGIC = b"F9L1"
VERSION = 1
HEADER_SIZE = 64
KEY_BYTES = 16
INDEX_ENTRY_FMT = "<16sIHH"
INDEX_ENTRY_SIZE = struct.calcsize(INDEX_ENTRY_FMT)
HEADER_FMT = "<4sHHBBH" + "I" * 10
assert struct.calcsize(HEADER_FMT) == 52 and INDEX_ENTRY_SIZE == 24

# The groups are the ALPHA faces in docs/design/keymap.md.  7 is deliberately
# absent: it is the planned input-language toggle, not a letter group.
CODEBOOKS = {
    "alpha": {
        "id": 1,
        "name": "figma_alpha_digit7_toggle",
        "groups": {"1": "pqrs", "2": "tuv", "3": "wxyz", "4": "ghi",
                   "5": "jkl", "6": "mno", "8": "abc", "9": "def"},
        "note": "ALPHA mode only: digit 7 toggles Chinese/English input; it is not an index digit.",
    },
    "standard": {
        "id": 2,
        "name": "standard_t9_baseline",
        "groups": {"2": "abc", "3": "def", "4": "ghi", "5": "jkl",
                   "6": "mno", "7": "pqrs", "8": "tuv", "9": "wxyz"},
        "note": "Historical standard-T9 comparison codebook; not used by checked-in assets.",
    },
}


def _letter_keys(name):
    keys = {}
    for digit, letters in CODEBOOKS[name]["groups"].items():
        for letter in letters:
            keys[letter] = digit
    if set(keys) != set("abcdefghijklmnopqrstuvwxyz"):
        raise ValueError("codebook does not cover a-z exactly")
    return keys


def encode_key(code):
    """Pack T9 digits into a fixed binary-sortable key (two nibbles per byte)."""
    if not 1 <= len(code) <= MAX_CODE_DIGITS:
        raise ValueError("code length out of range")
    raw = bytearray(b"\xff" * KEY_BYTES)
    for pos, ch in enumerate(code):
        if ch not in "0123456789":
            raise ValueError("non-digit T9 code")
        value = ord(ch) - 48
        # Preserve the other nibble (initialised to 0xf padding).
        if pos & 1:
            raw[pos >> 1] = (raw[pos >> 1] & 0xf0) | value
        else:
            raw[pos >> 1] = (raw[pos >> 1] & 0x0f) | (value << 4)
    return bytes(raw)


def _need_packages():
    missing = [name for name in ("pypinyin", "jieba", "wordfreq")
               if importlib.util.find_spec(name) is None]
    if missing:
        raise SystemExit("missing build dependencies: %s; install tools/requirements-t9.txt" % ", ".join(missing))


def _version(dist):
    return importlib.metadata.version(dist)


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def build_chinese(codebook_name):
    _need_packages()
    from pypinyin import Style, lazy_pinyin
    from wordfreq import get_frequency_dict
    from wordfreq.chinese import simplify_chinese
    keys = _letter_keys(codebook_name)

    def annotate(word, skipped):
        syllables = lazy_pinyin(word, style=Style.NORMAL, errors="ignore")
        if len(syllables) != len(word):
            skipped["pronunciation"] += 1
            return None
        normalized = []
        for syllable in syllables:
            syllable = syllable.lower().replace("ü", "v")
            if not re.fullmatch(r"[a-z]+", syllable):
                skipped["pronunciation"] += 1
                return None
            normalized.append(syllable)
        full = "".join("".join(keys[ch] for ch in syllable) for syllable in normalized)
        if len(full) > MAX_CODE_DIGITS:
            skipped["long_code"] += 1
            return None
        initial = "".join(keys[syllable[0]] for syllable in normalized)
        return {"text": word, "pinyin": " ".join(normalized),
                "full": full, "initial": initial}

    jieba_file = Path(importlib.util.find_spec("jieba").origin).parent / "dict.txt"
    source = jieba_file.read_bytes()
    candidates = []
    for line in source.decode("utf-8").splitlines():
        parts = line.split(" ")
        if len(parts) < 2 or not parts[1].isdigit():
            continue
        word = parts[0]
        if re.fullmatch(r"[\u4e00-\u9fff]{1,8}", word):
            candidates.append((word, int(parts[1])))
    candidates.sort(key=lambda item: (-item[1], item[0]))
    records = []
    seen = set()
    skipped = {"pronunciation": 0, "long_code": 0}
    for word, freq in candidates:
        if len(records) >= ZH_LIMIT:
            break
        if word in seen:
            continue
        record = annotate(word, skipped)
        if record is None:
            continue
        record["freq"] = freq
        seen.add(word)
        records.append(record)
    if len(records) != ZH_LIMIT:
        raise RuntimeError("only %d Chinese records passed filters" % len(records))
    base_meta = {
        "records": len(records), "limit": ZH_LIMIT,
        "selection": "top %d pure-Han entries (1-8 characters) by jieba 0.42.1 token frequency; ties by codepoint" % ZH_LIMIT,
        "frequency_min": records[-1]["freq"], "frequency_max": records[0]["freq"],
        "skipped_before_limit": skipped,
        "upstream_jieba_dict_sha256": _sha256(source),
    }

    # Append-only extension: keep every original record and its original order.
    wf_all = get_frequency_dict("zh", "large")
    wf_candidates = []
    wf_counts = {"not_pure_han_1_8": 0, "existing": 0, "not_simplified": 0}
    for word, frequency in wf_all.items():
        if not re.fullmatch(r"[\u4e00-\u9fff]{1,8}", word):
            wf_counts["not_pure_han_1_8"] += 1
        elif word in seen:
            wf_counts["existing"] += 1
        elif simplify_chinese(word) != word:
            wf_counts["not_simplified"] += 1
        else:
            wf_candidates.append((word, frequency))
    wf_candidates.sort(key=lambda item: (-item[1], item[0]))
    wf_records_start = len(records)
    wf_skipped = {"pronunciation": 0, "long_code": 0}
    for word, frequency in wf_candidates:
        if len(records) - wf_records_start >= ZH_WORDFREQ_LIMIT:
            break
        record = annotate(word, wf_skipped)
        if record is None:
            continue
        record["freq"] = frequency
        seen.add(word)
        records.append(record)
    wf_records = records[wf_records_start:]
    if len(wf_records) != ZH_WORDFREQ_LIMIT:
        raise RuntimeError("only %d wordfreq additions passed filters" % len(wf_records))
    wf_meta = {
        "records": len(wf_records), "limit": ZH_WORDFREQ_LIMIT,
        "selection": "top %d previously missing pure-Han entries (1-8 characters) from wordfreq 3.1.1 get_frequency_dict('zh', 'large'), descending raw corpus-derived frequency; ties by codepoint; appended after jieba" % ZH_WORDFREQ_LIMIT,
        "frequency_min": wf_records[-1]["freq"], "frequency_max": wf_records[0]["freq"],
        "upstream_entries": len(wf_all), "counts_before_pinyin_filter": wf_counts,
        "skipped_before_limit": wf_skipped,
        "script_filter": "wordfreq.chinese.simplify_chinese(word) == word; this is wordfreq's simplified normalization, not a guarantee against regional variants",
        "note": "raw wordfreq values are corpus-derived frequencies, not directly comparable with jieba integer frequencies; appended tier never reorders the original 30,000",
    }

    # Curated phrases are a coverage tier, not a frequency claim. No count is invented.
    phrase_source = ZH_CONVERSATIONAL.read_bytes()
    phrase_requested = []
    for line in phrase_source.decode("utf-8").splitlines():
        word = line.strip()
        if word and not word.startswith("#") and word not in phrase_requested:
            phrase_requested.append(word)
    phrase_seen = set(seen)
    conv_skipped = {"already_present": [], "not_pure_han_1_8": [],
                    "pronunciation": [], "long_code": []}
    conv_start = len(records)
    for word in phrase_requested:
        if word in phrase_seen:
            conv_skipped["already_present"].append(word)
            continue
        if not re.fullmatch(r"[\u4e00-\u9fff]{1,8}", word):
            conv_skipped["not_pure_han_1_8"].append(word)
            continue
        problem = {"pronunciation": 0, "long_code": 0}
        record = annotate(word, problem)
        if record is None:
            conv_skipped["pronunciation" if problem["pronunciation"] else "long_code"].append(word)
            continue
        phrase_seen.add(word)
        seen.add(word)
        records.append(record)
    conv_records = records[conv_start:]
    conv_meta = {
        "records": len(conv_records), "listed": len(phrase_requested),
        "selection": "curated everyday greeting/politeness coverage from CC-CEDICT snapshot 2026-12-20; file order, no frequency or corpus-count claim; appended last",
        "source_file": "tools/data/t9/zh_conversational.txt",
        "source_file_sha256": _sha256(phrase_source),
        "upstream_cedict_gz_sha256": CEDICT_SHA256,
        "skipped": conv_skipped,
    }

    meta = {
        "records": len(records),
        "order": ["jieba", "wordfreq_zh", "cedict_phrases"],
        "tiers": {"jieba": base_meta, "wordfreq_zh": wf_meta, "cedict_phrases": conv_meta},
        "pinyin": "pypinyin %s, Style.NORMAL, space-separated syllables, ü normalized to v" % _version("pypinyin"),
        "upstream_jieba_dict_sha256": _sha256(source),
        "note": "tiers are concatenated for append-only compatibility; scores across tiers are not comparable and no phrase count is claimed",
    }
    return records, meta


def build_english(codebook_name):
    _need_packages()
    from wordfreq import top_n_list
    keys = _letter_keys(codebook_name)
    ranked = top_n_list("en", EN_SCAN)
    records = []
    seen = set()
    for word in ranked:
        if len(records) >= EN_LIMIT:
            break
        if not re.fullmatch(r"[a-z]{2,16}", word) or word in seen:
            continue
        seen.add(word)
        code = "".join(keys[ch] for ch in word)
        records.append({"text": word, "freq_rank": len(records) + 1,
                        "full": code, "initial": ""})
    if len(records) != EN_LIMIT:
        raise RuntimeError("only %d English records passed filters" % len(records))
    meta = {
        "records": len(records), "limit": EN_LIMIT, "scan_limit": EN_SCAN,
        "selection": "first %d lowercase ASCII alphabetic tokens (2-16 letters) in wordfreq 3.1.1 top_n_list(en, %d), original frequency order" % (EN_LIMIT, EN_SCAN),
        "source_tail_rank": records[-1]["freq_rank"],
        "tokens_filtered": "punctuation, mixed script, digits, single letters and entries longer than 16 letters excluded",
    }
    return records, meta


def _index(entries_groups, postings):
    out = bytearray()
    codes = 0
    for code in sorted(entries_groups, key=encode_key):
        rids = entries_groups[code]
        if len(rids) > 65535:
            raise ValueError("posting list too large")
        offset = len(postings)
        for rid in rids:
            postings.extend(struct.pack("<I", rid))
        out.extend(struct.pack(INDEX_ENTRY_FMT, encode_key(code), offset, len(rids), 0))
        codes += 1
    return bytes(out), codes


def pack(language, codebook_name, records):
    is_zh = language == "zh"
    language_code = 1 if is_zh else 2
    codebook = CODEBOOKS[codebook_name]
    blob = bytearray()
    offsets = [0]
    full_groups = defaultdict(list)
    initial_groups = defaultdict(list)
    for rid, record in enumerate(records):
        word = record["text"].encode("utf-8")
        if not 0 < len(word) < 256:
            raise ValueError("word length does not fit record")
        blob.append(len(word))
        blob.extend(word)
        if is_zh:
            pinyin = record["pinyin"].encode("ascii")
            if not 0 < len(pinyin) < 256:
                raise ValueError("pinyin length does not fit record")
            blob.append(len(pinyin))
            blob.extend(pinyin)
            initial_groups[record["initial"]].append(rid)
        offsets.append(len(blob))
        full_groups[record["full"]].append(rid)
    offset_bytes = struct.pack("<%dI" % len(offsets), *offsets)
    postings = bytearray()
    full_entries, full_codes = _index(full_groups, postings)
    initial_entries = b""
    initial_codes = 0
    if is_zh:
        initial_entries, initial_codes = _index(initial_groups, postings)
    offsets_offset = HEADER_SIZE
    records_offset = offsets_offset + len(offset_bytes)
    full_index_offset = records_offset + len(blob)
    initial_index_offset = full_index_offset + len(full_entries)
    postings_offset = initial_index_offset + len(initial_entries)
    file_size = postings_offset + len(postings)
    fields = (record_count := len(records), offsets_offset, records_offset,
              full_index_offset, full_codes, initial_index_offset, initial_codes,
              postings_offset, len(postings) // 4, file_size)
    del record_count
    header = struct.pack(HEADER_FMT, MAGIC, VERSION, HEADER_SIZE, language_code,
                         codebook["id"], 0, *fields)
    header += b"\x00" * (HEADER_SIZE - len(header))
    data = header + offset_bytes + bytes(blob) + full_entries + initial_entries + bytes(postings)
    if len(data) != file_size:
        raise AssertionError("file layout length mismatch")
    return data, {"full_codes": full_codes, "initial_codes": initial_codes,
                  "posting_ids": len(postings) // 4, "bytes": len(data), "sha256": _sha256(data)}


def build(mapping_name, output):
    zh_records, zh_source = build_chinese(mapping_name)
    en_records, en_source = build_english(mapping_name)
    zh, zh_meta = pack("zh", mapping_name, zh_records)
    en, en_meta = pack("en", mapping_name, en_records)
    zh_meta.update({"file": "zh.t9", "source": zh_source})
    en_meta.update({"file": "en.t9", "source": en_source})
    codebook = CODEBOOKS[mapping_name]
    manifest = {
        "schema": "firefly-t9-assets", "version": 1,
        "format": {"name": "F9L1", "magic": MAGIC.decode("ascii"), "version": VERSION,
                   "header_bytes": HEADER_SIZE, "index_entry_bytes": INDEX_ENTRY_SIZE,
                   "key_bytes": KEY_BYTES, "max_code_digits": MAX_CODE_DIGITS,
                   "endian": "little", "record_offsets_field": "uint32 offsets from records blob",
                   "record": "zh: u8 word_utf8_len, word UTF-8, u8 pinyin_len, pinyin ASCII; en: u8 word_len, word ASCII",
                   "index": "fixed sorted binary keys; uint32 posting offset from postings section, uint16 count; postings are uint32 record ids in frequency order"},
        "generator": "tools/build_t9_lexicons.py",
        "builder_versions": {"jieba": _version("jieba"), "pypinyin": _version("pypinyin"), "wordfreq": _version("wordfreq")},
        "codebook": {"id": codebook["id"], "name": codebook["name"], "groups": codebook["groups"], "note": codebook["note"]},
        "datasets": {"zh": zh_meta, "en": en_meta},
        "terms": {"zh": "mixed sources: jieba word list + pypinyin annotations (MIT); wordfreq zh frequency data and curated CC-CEDICT conversational coverage (CC-BY-SA-4.0); attribution, modification notice and share-alike apply to zh.t9; see NOTICE.md",
                  "en": "wordfreq frequency data, CC-BY-SA-4.0; attribution and share-alike apply to en.t9; see NOTICE.md"},
    }
    files = {"zh.t9": zh, "en.t9": en,
             "manifest.json": (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")}
    return files, manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mapping", choices=sorted(CODEBOOKS), default="alpha")
    parser.add_argument("--output", type=Path, default=OUT)
    parser.add_argument("--check", action="store_true", help="rebuild in memory and compare, do not write")
    args = parser.parse_args(argv)
    files, manifest = build(args.mapping, args.output)
    if args.check:
        mismatch = []
        for name, data in files.items():
            path = args.output / name
            if not path.is_file() or path.read_bytes() != data:
                mismatch.append(name)
        if mismatch:
            print("T9_ASSET_CHECK FAIL mismatch=" + ",".join(mismatch))
            return 1
        print("T9_ASSET_CHECK PASS mapping=%s %s" % (manifest["codebook"]["name"], " ".join("%s:%d:%s" % (name, len(data), _sha256(data)) for name, data in files.items())))
        return 0
    args.output.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (args.output / name).write_bytes(data)
    for language in ("zh", "en"):
        item = manifest["datasets"][language]
        print("%s records=%d bytes=%d sha256=%s full_codes=%d initial_codes=%d" % (
            language.upper(), item["source"]["records"], item["bytes"], item["sha256"],
            item["full_codes"], item["initial_codes"]))
    print("T9_BUILD_OK mapping=%s output=%s" % (args.mapping, args.output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
