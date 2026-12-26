#!/usr/bin/env python3
"""Host tests for the checked-in F9L1 T9 assets and on-demand query runtime."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RESOURCES = ROOT / "resources" / "t9"


def _load_runtime():
    # core/__init__.py imports the board-only display adapter; load this pure
    # standard-library module directly so the host does not need a fake machine.
    spec = importlib.util.spec_from_file_location("firefly_t9_runtime", ROOT / "src" / "core" / "t9.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


t9 = _load_runtime()


def _header(data):
    fields = struct.unpack_from(t9._HEADER_FORMAT, data, 0)
    names = ("magic", "version", "header_size", "language_code", "mapping_id", "reserved",
             "record_count", "offsets_offset", "records_offset", "full_index_offset",
             "full_index_count", "initial_index_offset", "initial_index_count",
             "postings_offset", "postings_count", "file_size")
    return dict(zip(names, fields))


def _digits_from_key(key):
    digits = []
    for value in key:
        for nibble in (value >> 4, value & 15):
            if nibble == 15:
                return "".join(digits)
            digits.append(str(nibble))
    return "".join(digits)


def _alpha_digits(letters):
    groups = {"1": "pqrs", "2": "tuv", "3": "wxyz", "4": "ghi",
              "5": "jkl", "6": "mno", "8": "abc", "9": "def"}
    return "".join(next(d for d, members in groups.items() if ch in members)
                     for ch in letters)


class T9AssetTests(unittest.TestCase):
    def test_manifest_hashes_and_exact_sizes_match_shipped_files(self):
        manifest = json.loads((RESOURCES / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual((manifest["schema"], manifest["version"]), ("firefly-t9-assets", 1))
        self.assertEqual(manifest["codebook"]["id"], 1)
        self.assertEqual(manifest["codebook"]["name"], "figma_alpha_digit7_toggle")
        self.assertEqual(manifest["codebook"]["groups"],
                         {"1": "pqrs", "2": "tuv", "3": "wxyz", "4": "ghi",
                          "5": "jkl", "6": "mno", "8": "abc", "9": "def"})
        self.assertNotIn("7", manifest["codebook"]["groups"])
        self.assertIn("7 toggles", manifest["codebook"]["note"])
        expected = {"zh": (1711088, "0771ffb00144c3c49c0972a33d115c94fa550e97f507e7dd2f932d802da40b41", 40059),
                    "en": (741733, "2de1ebac9716c9303fefc5600d631f946dab3a4610de013c6ef14e8c837589b9", 20000)}
        for language, (byte_count, digest, count) in expected.items():
            data = (RESOURCES / (language + ".t9")).read_bytes()
            self.assertEqual(len(data), byte_count)
            self.assertEqual(hashlib.sha256(data).hexdigest(), digest)
            self.assertEqual(manifest["datasets"][language]["sha256"], digest)
            self.assertEqual(manifest["datasets"][language]["source"]["records"], count)
        self.assertEqual(manifest["builder_versions"],
                         {"jieba": "0.42.1", "pypinyin": "0.55.0", "wordfreq": "3.1.1"})
        zh_source = manifest["datasets"]["zh"]["source"]
        self.assertEqual(zh_source["order"], ["jieba", "wordfreq_zh", "cedict_phrases"])
        self.assertEqual(zh_source["tiers"]["jieba"]["frequency_min"], 138)
        self.assertEqual(zh_source["tiers"]["jieba"]["frequency_max"], 883634)
        tiers = zh_source["tiers"]
        self.assertEqual((tiers["jieba"]["records"], tiers["wordfreq_zh"]["records"],
                          tiers["cedict_phrases"]["records"]), (30000, 10000, 59))
        self.assertEqual(sum(tier["records"] for tier in tiers.values()), 40059)
        self.assertEqual(tiers["wordfreq_zh"]["counts_before_pinyin_filter"],
                         {"not_pure_han_1_8": 37922, "existing": 29043, "not_simplified": 0})
        self.assertEqual(tiers["cedict_phrases"]["upstream_cedict_gz_sha256"],
                         "846109d6202d3b4d5b1dbd8c642675ed5a65c5439ed84471ac55be7c2e3f8d9")
        self.assertGreater(tiers["wordfreq_zh"]["frequency_min"], 0)
        self.assertGreater(tiers["wordfreq_zh"]["frequency_max"], tiers["wordfreq_zh"]["frequency_min"])
        self.assertIn("CC-BY-SA-4.0", manifest["terms"]["zh"])

    def test_binary_layout_indexes_postings_and_coverage(self):
        for language, code, record_count, full_codes, initial_codes in (
                ("zh", 1, 40059, 21595, 2130), ("en", 2, 20000, 17622, 0)):
            data = (RESOURCES / (language + ".t9")).read_bytes()
            h = _header(data)
            self.assertEqual((h["magic"], h["version"], h["header_size"]), (b"F9L1", 1, 64))
            self.assertEqual((h["language_code"], h["mapping_id"], h["reserved"]), (code, 1, 0))
            self.assertEqual((h["record_count"], h["full_index_count"], h["initial_index_count"]),
                             (record_count, full_codes, initial_codes))
            self.assertEqual((h["offsets_offset"], h["file_size"]), (64, len(data)))
            offsets = struct.unpack_from("<%dI" % (record_count + 1), data, 64)
            self.assertEqual((offsets[0], offsets[-1]), (0, h["full_index_offset"] - h["records_offset"]))
            self.assertTrue(all(a <= b for a, b in zip(offsets, offsets[1:])))
            # The selected index reserves one posting id per record; Chinese initials
            # are an additional index over the same record table.
            self.assertEqual(h["postings_count"], record_count + (record_count if language == "zh" else 0))
            covered = set()
            for index_offset, count in ((h["full_index_offset"], full_codes),
                                        (h["initial_index_offset"], initial_codes)):
                last = None
                for pos in range(count):
                    key, post_off, ids, unused = struct.unpack_from("<16sIHH", data, index_offset + pos * 24)
                    self.assertEqual(unused, 0)
                    self.assertGreater(ids, 0)
                    self.assertLessEqual(post_off + ids * 4, h["postings_count"] * 4)
                    if last is not None:
                        self.assertGreater(key, last)
                    last = key
                    digits = _digits_from_key(key)
                    self.assertTrue(1 <= len(digits) <= 32)
                    self.assertTrue(set(digits) <= set("12345689"), digits)
                for pos in range(h["postings_offset"], h["postings_offset"] + h["postings_count"] * 4, 4):
                    rid = struct.unpack_from("<I", data, pos)[0]
                    self.assertLess(rid, record_count)
            # The full index is written first and has one posting per record.
            for pos in range(h["postings_offset"], h["postings_offset"] + record_count * 4, 4):
                covered.add(struct.unpack_from("<I", data, pos)[0])
            self.assertEqual(covered, set(range(record_count)))


class T9RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.z = None
        self.e = None

    def tearDown(self):
        if self.z is not None:
            self.z.close()
        if self.e is not None:
            self.e.close()

    def test_open_reads_only_header_offsets_and_selected_index(self):
        self.z = t9.load_lexicon("zh", base_dir=str(RESOURCES))
        self.e = t9.load_lexicon("en", base_dir=str(RESOURCES))
        self.assertEqual((self.z.language, self.z.mapping, self.z.mode), ("zh", "alpha", "full"))
        self.assertEqual((self.e.language, self.e.mapping, self.e.mode), ("en", "alpha", "full"))
        self.assertEqual((self.z.record_count, self.z.index_count), (40059, 21595))
        self.assertEqual(len(self.z.offsets), 40060 * 4)
        self.assertEqual(len(self.z.index), 21595 * 24)
        self.assertEqual(self.z.stats(), (0, 0, 0, 0, 3, 64 + 160240 + 518280, 0))
        self.assertEqual(self.e.stats(), (0, 0, 0, 0, 3, 64 + 80004 + 422928, 0))
        self.assertEqual(self.z.blob_offset, 160304)
        self.assertEqual(self.e.index_count, 17622)
        self.assertEqual((self.z.full_index_count, self.z.initial_index_count), (21595, 2130))
        self.assertEqual((self.e.full_index_count, self.e.initial_index_count), (17622, 0))

    def test_chinese_known_queries_pinyin_and_collisions_are_frequency_ordered(self):
        self.z = t9.load_lexicon("zh", base_dir=str(RESOURCES))
        self.assertEqual(self.z.search("34664426"), ("中国", "雄浑"))
        self.assertEqual(self.z.search("846641464"), ("重庆",))
        self.assertEqual(self.z.search("3464864"), ("银行", "新港"))
        self.assertEqual(self.z.search_entries("846641464"), (("重庆", "chong qing"),))
        self.assertEqual(self.z.search_entries("3464864")[0], ("银行", "yin hang"))
        self.assertEqual(self.z.search_entries("346329")[0], ("音乐", "yin yue"))
        self.assertEqual(self.z.search("34", 10), ("一", "以", "已", "自", "字", "子", "西", "意", "系", "亦"))
        self.assertEqual(self.z.search("346", 10), ("新", "因", "心", "信", "银", "引", "印", "饮", "音", "阴"))
        self.assertEqual(len(self.z.search("34", 100)), 100, "limit caps a >100 candidate collision group")
        self.assertEqual(self.z.search("84268426"), ())
        self.assertEqual(self.z.search_entries("84268426"), ())

    def test_all_entries_is_uncapped_frequency_order_with_a_distinct_cache_key(self):
        self.z = t9.load_lexicon("zh", base_dir=str(RESOURCES))
        lex = self.z
        empty_stats = lex.stats()
        self.assertEqual(lex.all_entries(""), ())
        self.assertEqual(lex.stats(), empty_stats, "empty input is answered without touching the cache")
        full = lex.all_entries("34")
        self.assertEqual(len(full), 132, "a manual-pinyin query must not stop at MAX_RESULTS")
        self.assertEqual(full[0], ("一", "yi"))
        self.assertEqual(full[100], ("轶", "yi"))
        self.assertEqual(full[101], ("溢", "yi"))
        after_full = lex.stats()
        self.assertEqual((after_full[0], after_full[1], after_full[2], after_full[3], after_full[6]), (1, 0, 1, 0, 1))
        capped = lex.search_entries("34", 100)
        self.assertEqual(len(capped), 100)
        self.assertEqual(capped, full[:100])
        after_capped = lex.stats()
        self.assertEqual((after_capped[0], after_capped[1], after_capped[2], after_capped[6]), (2, 0, 2, 2))
        self.assertIs(lex.all_entries("34"), full)
        self.assertEqual(lex.stats()[1:4], (1, 2, 0))
        self.assertEqual(lex.stats()[4:], after_capped[4:], "warm all_entries adds no file reads")
        for invalid in ("7", "404", "34x"):
            with self.assertRaises(ValueError):
                lex.all_entries(invalid)
        self.assertEqual(lex.all_entries("111"), ())

    def test_chinese_initials_index_differs_from_full_codes(self):
        lex = t9.load_lexicon("zh", mode="initial", base_dir=str(RESOURCES))
        self.z = lex
        self.assertEqual((lex.mode, lex.index_count), ("initial", 2130))
        opened_read_bytes = lex.read_bytes
        entries = lex.search_entries("34", 15)
        self.assertEqual(entries[:5], (("一个", "yi ge"), ("中国", "zhong guo"), ("这个", "zhe ge"),
                                        ("文化", "wen hua"), ("武汉", "wu han")))
        self.assertIn("中国", lex.search("34", 100))
        self.assertEqual(opened_read_bytes, 64 + 160240 + 51120, "initial index only, no full index loaded")
        with self.assertRaisesRegex(ValueError, "only Chinese"):
            t9.load_lexicon("en", mode="initial", base_dir=str(RESOURCES))

    def test_english_known_queries_and_key_collisions(self):
        e = t9.load_lexicon("en", base_dir=str(RESOURCES))
        self.e = e
        self.assertEqual(e.search("49556"), ("hello",))
        self.assertEqual(e.search("3615"), ("work", "york"))
        self.assertEqual(e.search_entries("36159"), (("world", ""),))
        self.assertEqual(e.search("91246829"), ("estimate",))
        self.assertEqual(e.search("19224641"), ("settings",))
        self.assertEqual(e.search("8858258261"), ("calculator",))
        self.assertEqual(e.search("8111"), ("apps",))
        self.assertEqual(e.search("198184"), ("search",))
        self.assertEqual(e.search("8858"), (), "coverage is the selected top-20k list, not every word")
        self.assertEqual(e.search_entries("3615"), (("work", ""), ("york", "")))

    def test_hot_queries_do_not_read_even_for_empty_results(self):
        self.z = t9.load_lexicon("zh", base_dir=str(RESOURCES))
        z = self.z
        first = z.search_entries("34664426", 8)
        self.assertEqual(first, (("中国", "zhong guo"), ("雄浑", "xiong hun")))
        after_miss = z.stats()
        self.assertEqual(after_miss[:3], (1, 0, 1))
        self.assertEqual((after_miss[4], after_miss[6]), (6, 1), "three startup + postings + two records; one cache entry")
        self.assertEqual(z.search("34664426", 8), ("中国", "雄浑"))
        self.assertEqual(z.search_entries("34664426", 8), first)
        after_hit = z.stats()
        self.assertEqual(after_hit[:3], (3, 2, 1))
        self.assertEqual(after_hit[4:6], after_miss[4:6], "hot queries issue zero reads and zero bytes")
        self.assertEqual(after_hit[1], 2)
        self.assertEqual(z.search("34664426", 1), ("中国",), "limit is part of the cache key")
        self.assertEqual(z.stats()[2], 2)
        self.assertEqual(z.search("84268426"), ())
        after_empty_miss = z.stats()
        self.assertEqual(z.search("84268426"), ())
        self.assertEqual(z.stats()[1:3], (after_empty_miss[1] + 1, after_empty_miss[2]))
        self.assertEqual(z.stats()[4:6], after_empty_miss[4:6], "a cached empty result also reads nothing")
        self.z = None
        z.close()

    def test_lru_refreshes_hits_and_evicts_the_least_recently_used(self):
        self.z = t9.T9Lexicon(str(RESOURCES / "zh.t9"), max_cache_entries=2)
        z = self.z
        z.search("34", 1)
        z.search("346", 1)
        self.assertEqual(list(z.cache.keys()), [("34", 1), ("346", 1)])
        self.assertEqual(z.search("34", 1), ("一",))
        self.assertEqual(list(z.cache.keys()), [("346", 1), ("34", 1)], "hit moved to newest")
        c0 = z.stats()[4]
        z.search("34664426", 1)
        self.assertEqual(list(z.cache.keys()), [("34", 1), ("34664426", 1)])
        self.assertEqual(z.evictions, 1)
        after_miss = z.stats()[4]
        self.assertGreater(after_miss, c0)
        self.assertEqual(z.search("34", 1), ("一",), "refreshed entry survived eviction")
        self.assertEqual(z.stats()[4], after_miss, "hit on surviving entry read nothing")
        self.assertEqual(z.search("346", 1), ("新",), "evicted entry had to be fetched again")
        self.assertEqual(z.evictions, 2)
        z.clear_cache()
        self.assertEqual((len(z.cache), len(z.offsets), len(z.index)), (0, 160240, 518280))
        self.assertEqual(z.stats()[6], 0)
        self.assertEqual(z.search("34", 1), ("一",))
        with self.assertRaises(ValueError):
            t9.T9Lexicon(str(RESOURCES / "zh.t9"), max_cache_entries=0)

    def test_invalid_inputs_limit_and_digit7_toggle_boundary(self):
        self.z = t9.load_lexicon("zh", base_dir=str(RESOURCES))
        z = self.z
        for digits in ("7", "27", "17", "012", "346 7", "abc", "１２"):
            with self.assertRaises(ValueError, msg=repr(digits)):
                z.search(digits)
            with self.assertRaises(ValueError, msg=repr(digits)):
                z.search_entries(digits)
        for bad in (34, None, b"34", ["3", "4"]):
            with self.assertRaisesRegex(ValueError, "must be a string"):
                z.search(bad)
        with self.assertRaisesRegex(ValueError, "exceeds 32"):
            z.search("1" * 33)
        self.assertEqual(z.search("1" * 32), ())
        for limit in (0, -1, 101, "3", 2.0, None):
            with self.assertRaisesRegex(ValueError, "result limit"):
                z.search("34", limit)
        with self.assertRaisesRegex(ValueError, "toggles ALPHA input language"):
            z.search("7")
        self.assertEqual((z.queries, z.misses, len(z.cache)), (1, 1, 1), "only the valid 32-digit probe was queried; rejected inputs never entered the path")
        self.assertEqual(z.search(""), ())
        self.assertEqual(z.stats(), (1, 0, 1, 0, 3, 64 + 160240 + 518280, 1))
        with self.assertRaisesRegex(ValueError, "language must be zh or en"):
            t9.load_lexicon("fr", base_dir=str(RESOURCES))

    def test_close_is_idempotent_clears_buffers_and_blocks_queries(self):
        lex = t9.load_lexicon("en", base_dir=str(RESOURCES))
        self.assertEqual(lex.search("49556"), ("hello",))
        before = lex.stats()
        lex.close()
        lex.close()
        self.assertTrue(lex.closed)
        self.assertIsNone(lex.file)
        self.assertEqual((lex.offsets, lex.index, len(lex.cache)), (b"", b"", 0))
        for call in (lambda: lex.search("49556"), lambda: lex.search_entries("49556"), lex.clear_cache):
            with self.assertRaisesRegex(ValueError, "closed"):
                call()
        self.assertEqual(lex.stats()[:6], before[:6])
        self.assertEqual(lex.stats()[6], 0)
        with t9.load_lexicon("en", base_dir=str(RESOURCES)) as entered:
            self.assertEqual(entered.search("49556"), ("hello",))
        self.assertTrue(entered.closed)


class T9CooperativeReadTests(unittest.TestCase):
    def test_yield_callback_paces_large_reads_without_changing_result(self):
        for language in ("zh", "en"):
            with self.subTest(language=language):
                baseline = t9.load_lexicon(language, base_dir=str(RESOURCES))
                calls = []
                yielded = None
                try:
                    yielded = t9.load_lexicon(language, base_dir=str(RESOURCES),
                                              yield_callback=lambda: calls.append(None))
                    table_bytes = (baseline.record_count + 1) * 4
                    index_bytes = baseline.index_count * 24
                    # Chunks yield before and after each logical table read;
                    # validation of both tables also yields every 16 entries.
                    read_yields = sum((size + 4095) // 4096 + 1
                                      for size in (table_bytes, index_bytes))
                    check_yields = (baseline.record_count // 16 + 1
                                    + (baseline.index_count + 15) // 16)
                    expected = read_yields + check_yields
                    self.assertEqual(len(calls), expected)
                    self.assertEqual(yielded.read_calls, baseline.read_calls)
                    self.assertEqual(yielded.read_bytes, baseline.read_bytes)
                    self.assertEqual(yielded.offsets, baseline.offsets)
                    self.assertEqual(yielded.index, baseline.index)
                    self.assertEqual(yielded.entries_with_rank("42863464"),
                                     baseline.entries_with_rank("42863464"))
                finally:
                    if yielded is not None:
                        yielded.close()
                    baseline.close()

    def test_invalid_yield_callback_is_rejected(self):
        for bad in (0, False, "checkpoint", object()):
            with self.subTest(callback=bad):
                with self.assertRaisesRegex(TypeError, "yield_callback must be callable or None"):
                    t9.load_lexicon("zh", base_dir=str(RESOURCES), yield_callback=bad)


class T9RankedHelperTests(unittest.TestCase):
    """Contracts for the bounded helpers used by T9FuzzySearch."""

    def setUp(self):
        self.z = t9.load_lexicon("zh", base_dir=str(RESOURCES))
        self.addCleanup(self.z.close)

    def test_entries_with_rank_matches_uncapped_postings_and_only_caches_unbounded(self):
        z = self.z
        digits = "42863464"
        full = z.entries_with_rank(digits)
        self.assertEqual(len(full), 7)
        self.assertEqual(tuple((word, pinyin) for _, word, pinyin in full), z.all_entries(digits))
        self.assertEqual([rid for rid, _, _ in full], sorted(rid for rid, _, _ in full))
        self.assertIn(("欢迎", "huan ying"), [(word, pinyin) for _, word, pinyin in full])
        self.assertEqual(full[0][1:], ("欢迎", "huan ying"))
        self.assertEqual(z.entries_with_rank(digits, 3), full[:3])
        self.assertEqual(z.entries_with_rank(digits, 1), full[:1])
        self.assertTrue(all(0 <= rid < z.record_count for rid, _, _ in full))
        self.assertEqual(z.decode_entry(full[0][0]), full[0][1:])
        self.assertEqual(z.entries_with_rank(digits), full, "uncapped query is a cached hit")
        self.assertIn((digits, -1), z.cache)
        self.assertIn((digits, 0), z.cache)
        self.assertNotIn((digits, 3), z.cache)
        for limit in (0, -1, 101, True, "3", 2.0):
            with self.assertRaisesRegex(ValueError, "result limit"):
                z.entries_with_rank(digits, limit)

    def test_prefix_entries_bruteforce_odd_even_boundaries_merge_in_rid_order(self):
        z = self.z
        digits = "42863464"
        self.assertEqual(len(z.entries_with_rank(digits)), 7)
        self.assertTrue(z.prefix_entries(digits), "unbounded prefix also includes longer codes")
        self.assertIn(("prefix", digits), z.cache)
        self.assertNotIn(("prefix", digits, 20), z.cache)
        for prefix in ("428", "4286", "428634", "42863464"):
            with self.subTest(prefix=prefix):
                bounded = z.prefix_entries(prefix, 20)
                brute_rids = []
                for pos in range(z.index_count):
                    key, unused_off, unused_count, unused = struct.unpack_from("<16sIHH", z.index, pos * 24)
                    code = _digits_from_key(key)
                    if code.startswith(prefix):
                        brute_rids.extend(z.posting_ids(code))
                brute_rids.sort()
                brute = tuple((rid,) + z.decode_entry(rid) for rid in brute_rids)
                self.assertEqual(z.prefix_entries(prefix, None), brute)
                self.assertEqual(bounded, brute[:20])
                if prefix == digits:
                    exact = z.entries_with_rank(digits)
                    self.assertEqual(tuple(e for e in brute if e[0] in {x[0] for x in exact}), exact)
                self.assertEqual([rid for rid, _, _ in bounded], sorted(rid for rid, _, _ in bounded))
                self.assertTrue(bounded)
                for rid, word, pinyin in bounded:
                    actual_code = _digits_from_key(z._encode(_alpha_digits(pinyin.replace(" ", ""))))
                    self.assertTrue(actual_code.startswith(prefix), "%s %s" % (word, pinyin))
                self.assertIn(("prefix", prefix), z.cache)
                self.assertNotIn(("prefix", prefix, 20), z.cache)

    def test_posting_ids_decode_entry_and_closed_validation(self):
        z = self.z
        digits = "42863464"
        full = z.entries_with_rank(digits)
        rids = z.posting_ids(digits)
        self.assertEqual(rids, tuple(rid for rid, _, _ in full))
        self.assertEqual(z.posting_ids(digits, 3), rids[:3])
        self.assertEqual(z.decode_entry(rids[0]), ("欢迎", "huan ying"))
        self.assertEqual(z.decode_entry(rids[-1]), full[-1][1:])
        self.assertEqual(len(z.posting_ids("1111111111")), 0, "a well-formed absent code is empty")
        for limit in (0, -1, 101, True, "3", 2.0):
            with self.assertRaisesRegex(ValueError, "result limit"):
                z.posting_ids(digits, limit)
        for bad in (-1, z.record_count, z.record_count + 1, True, "0", 1.0, None):
            with self.assertRaisesRegex(ValueError, "record id is out of range"):
                z.decode_entry(bad)
        for digits_bad in ("7", "27", "17", "012", "346 7", "abc"):
            with self.assertRaises(ValueError, msg=repr(digits_bad)):
                z.entries_with_rank(digits_bad)
            with self.assertRaises(ValueError, msg=repr(digits_bad)):
                z.prefix_entries(digits_bad)
            with self.assertRaises(ValueError, msg=repr(digits_bad)):
                z.posting_ids(digits_bad)
            with self.assertRaises(ValueError, msg=repr(digits_bad)):
                z.prefix_entries(digits_bad, 5)
        z.close()
        for call in (lambda: z.entries_with_rank(digits), lambda: z.prefix_entries("428"),
                     lambda: z.posting_ids(digits), lambda: z.decode_entry(0)):
            with self.assertRaisesRegex(ValueError, "closed"):
                call()


class T9CorruptionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="firefly-t9-corrupt-")
        self.dir = Path(self.temp.name)
        self.good = (RESOURCES / "zh.t9").read_bytes()

    def tearDown(self):
        self.temp.cleanup()

    def _load(self, data, name="zh.t9", **kwargs):
        (self.dir / name).write_bytes(data)
        return t9.T9Lexicon(str(self.dir / name), **kwargs)

    def test_header_and_section_corruption_are_rejected_and_files_closed(self):
        cases = []
        def add(label, change):
            data = bytearray(self.good)
            change(data)
            cases.append((label, data, "magic/version" if label in ("magic", "version") else None))
        add("magic", lambda d: d.__setitem__(slice(0, 4), b"NOPE"))
        add("version", lambda d: struct.pack_into("<H", d, 4, 2))
        add("header_size", lambda d: struct.pack_into("<H", d, 6, 63))
        add("language", lambda d: struct.pack_into("<H", d, 8, 3))
        add("mapping", lambda d: d.__setitem__(9, 3))
        add("reserved", lambda d: struct.pack_into("<H", d, 10, 5))
        add("record_count", lambda d: struct.pack_into("<I", d, 12, 0))
        add("index_count", lambda d: struct.pack_into("<I", d, 28, 0))
        add("bad_records_offset", lambda d: struct.pack_into("<I", d, 20, 64))
        def bad_postings_offset(d):
            struct.pack_into("<I", d, 40, 127)
        add("bad_postings_offset", bad_postings_offset)
        add("postings_count", lambda d: struct.pack_into("<I", d, 44, 1))
        add("file_size", lambda d: struct.pack_into("<I", d, 48, len(d) - 1))
        cases.append(("short", bytearray(self.good[:-1]), "length"))
        cases.append(("truncated_header", bytearray(self.good[:20]), "header is truncated"))
        for label, data, message in cases:
            with self.subTest(label=label):
                with self.assertRaises(ValueError) as caught:
                    self._load(data)
                if message:
                    self.assertIn(message, str(caught.exception))
        self.assertEqual(list(self.dir.iterdir())[0].name, "zh.t9", "no temp file handle blocks cleanup")

    def test_bad_offsets_index_order_and_language_mismatch(self):
        data = bytearray(self.good)
        struct.pack_into("<I", data, 64, 1)  # first record offset must be zero
        with self.assertRaisesRegex(ValueError, "monotonic from zero"):
            self._load(data)
        data = bytearray(self.good)
        struct.pack_into("<I", data, 64 + 4, 3_000_000)  # outside records blob
        with self.assertRaises(ValueError):
            self._load(data)
        data = bytearray(self.good)
        full_index_offset = _header(data)["full_index_offset"]
        data[full_index_offset:full_index_offset + 16] = b"\xff" * 16
        with self.assertRaisesRegex(ValueError, "strictly sorted"):
            self._load(data)
        (self.dir / "zh.t9").write_bytes((RESOURCES / "en.t9").read_bytes())
        with self.assertRaisesRegex(ValueError, "does not match"):
            t9.load_lexicon("zh", base_dir=str(self.dir))
        with self.assertRaises(OSError):
            t9.T9Lexicon(str(self.dir / "absent.t9"))

    def test_invalid_posting_and_corrupt_record_raise_on_read_not_silently(self):
        h = _header(self.good)
        key, post_off, count, _ = struct.unpack_from("<16sIHH", self.good, h["full_index_offset"])
        digits = _digits_from_key(key)
        data = bytearray(self.good)
        struct.pack_into("<I", data, h["postings_offset"] + post_off, h["record_count"])
        lex = self._load(data)
        try:
            with self.assertRaisesRegex(ValueError, "invalid record id"):
                lex.search(digits)
            self.assertEqual(lex.misses, 1)
            self.assertNotIn((digits, 20), lex.cache)
        finally:
            lex.close()
        data = bytearray(self.good)
        first_rid = struct.unpack_from("<I", self.good, h["postings_offset"] + post_off)[0]
        record_start = h["records_offset"] + struct.unpack_from("<I", self.good, 64 + first_rid * 4)[0]
        # A record begins with its UTF-8 word length.  Zero is invalid.
        data[record_start] = 0
        lex = self._load(data)
        try:
            with self.assertRaises(ValueError):
                lex.search(digits)
        finally:
            lex.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
