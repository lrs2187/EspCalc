#!/usr/bin/env python3
"""Host contract tests for ranked exact / completion / one-edit T9 lookup."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
RESOURCES = ROOT / "resources" / "t9"
GROUPS = {"1": "pqrs", "2": "tuv", "3": "wxyz", "4": "ghi",
          "5": "jkl", "6": "mno", "8": "abc", "9": "def"}


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


t9 = _load("firefly_t9_fuzzy_runtime", ROOT / "src" / "core" / "t9.py")
fuzzy = _load("firefly_t9_fuzzy_search", ROOT / "src" / "core" / "t9_fuzzy.py")


def _letters(pinyin):
    return pinyin.replace(" ", "")


def _digits(letters):
    return "".join(next(d for d, group in GROUPS.items() if ch in group)
                     for ch in letters)


class T9FuzzySearchTests(unittest.TestCase):
    def _open(self, max_cache_entries=32):
        lex = t9.load_lexicon("zh", base_dir=str(RESOURCES))
        self.addCleanup(lex.close)
        fz = fuzzy.T9FuzzySearch(lex)
        if max_cache_entries != 32:
            fz = fuzzy.T9FuzzySearch(lex, max_cache_entries=max_cache_entries)
        return lex, fz

    def test_welcome_is_present_at_the_manual_alpha_code_and_ranks_first(self):
        lex, fz = self._open()
        self.assertEqual(_digits("huanying"), "42863464")
        # u is on key 2 (tuv), unlike the earlier mistaken 48863464 intent.
        self.assertEqual(_digits("huanying"), "4" + "2" + "8" + "6" + "3" + "4" + "6" + "4")
        exact = fz.search("huanying", allow_fuzzy=False)
        self.assertEqual(exact, (("欢迎", "huan ying"), ("幻影", "huan ying")))
        self.assertEqual(lex.search_entries("42863464", 100)[0], exact[0])
        self.assertIn(exact[1], lex.all_entries("42863464"))
        self.assertEqual(fz.search("huanying", limit=2), exact)
        self.assertIn(("欢迎您", "huan ying nin"), fz.search("huanying"))
        self.assertIn(("欢迎光临", "huan ying guang lin"), fz.search("huanying"))

    def test_cancel_is_checked_during_ranked_scan_and_bad_cancel_is_rejected(self):
        lex, fz = self._open()
        class StopScan(Exception):
            pass

        calls = []

        def cancel():
            calls.append(1)
            if len(calls) >= 3:
                raise StopScan("superseded")

        with self.assertRaises(StopScan):
            fz.search("ni", limit=20, renderable=lambda word: True,
                      cancel=cancel)
        self.assertGreaterEqual(len(calls), 3)
        self.assertEqual(fz.search("ni", limit=3, allow_fuzzy=False),
                         (("你", "ni"), ("泥", "ni"), ("尼", "ni")))
        with self.assertRaises(ValueError):
            fz.search("ni", cancel=True)

    def test_common_everyday_phrases_are_reachable_by_exact_pinyin(self):
        lex, fz = self._open()
        phrases = ("欢迎", "欢迎光临", "下午好", "晚上好", "午安", "不客气",
                   "不用谢", "没问题", "慢走", "回头见", "请进", "请多关照", "借过", "哈喽")
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                # These readings come from pypinyin in the asset.  One exact
                # search per phrase asserts both coverage and usable spelling.
                lookup = {"欢迎": "huanying", "欢迎光临": "huanyingguanglin",
                          "下午好": "xiawuhao", "晚上好": "wanshanghao", "午安": "wuan",
                          "不客气": "bukeqi", "不用谢": "buyongxie", "没问题": "meiwenti",
                          "慢走": "manzou", "回头见": "huitoujian", "请进": "qingjin",
                          "请多关照": "qingduoguanzhao", "借过": "jieguo", "哈喽": "halou"}[phrase]
                self.assertIn(phrase, [word for word, _ in fz.search(lookup, allow_fuzzy=False)])

    def test_only_exact_spellings_when_fuzzy_is_disabled(self):
        lex, fz = self._open()
        self.assertEqual(fz.search("huanyin", allow_fuzzy=False), ())
        for letters in ("huanying", "zenme", "xiexie", "nihao"):
            exact = fz.search(letters, allow_fuzzy=False)
            self.assertTrue(exact)
            for word, pinyin in exact:
                self.assertEqual(_letters(pinyin), letters, word)
            # Exact-only results are the actual letter matches in global
            # frequency order, not every posting sharing the numeric code.
            expected = tuple((word, pinyin)
                             for rid, word, pinyin in lex.entries_with_rank(_digits(letters))
                             if _letters(pinyin) == letters)
            self.assertEqual(exact, expected)
        self.assertEqual(fz.search("huanyin", allow_fuzzy=True, limit=1),
                         (("欢迎", "huan ying"),))

    def test_exact_matches_precede_completion_and_one_edit_results(self):
        lex, fz = self._open()
        for letters in ("huanying", "huanxing", "zenme", "xiexie"):
            with self.subTest(letters=letters):
                exact = fz.search(letters, allow_fuzzy=False)
                ranked = fz.search(letters, renderable=lambda word: True)
                self.assertEqual(ranked[:len(exact)], exact,
                                 "exact readings must remain the frequency-ordered prefix")
                self.assertGreater(len(ranked), len(exact), "completion/edit layer should fill later slots")

    def test_forward_completion_requires_a_real_letter_prefix(self):
        lex, fz = self._open()
        examples = (("huanyin", "欢迎光临"), ("zenm", "怎么样"),
                    ("zhongguo", "中国共产党"), ("haod", "好多"), ("nih", "你好"))
        for letters, phrase in examples:
            with self.subTest(letters=letters, phrase=phrase):
                self.assertNotIn(phrase, [w for w, _ in fz.search(letters, allow_fuzzy=False)])
                ranked = fz.search(letters, renderable=lambda word: True)
                self.assertIn(phrase, [w for w, _ in ranked])
        self.assertEqual(fz.search("zenm", limit=1), (("怎么", "zen me"),))
        zenm = [w for w, _ in fz.search("zenm", renderable=lambda word: True)]
        self.assertEqual(zenm[:6], ["怎么", "怎么样", "怎么着", "怎么办", "怎么回事", "怎么弄"])

    def test_missing_extra_and_substituted_letters_can_recover_a_typo(self):
        lex, fz = self._open()
        cases = {"huanyng": "欢迎", "huanyingx": "欢迎", "huanxing": "欢迎", "niho": "你好"}
        for letters, phrase in cases.items():
            with self.subTest(letters=letters, phrase=phrase):
                self.assertNotIn(phrase, [w for w, _ in fz.search(letters, allow_fuzzy=False)])
                ranked = fz.search(letters, renderable=lambda word: True)
                self.assertIn(phrase, [w for w, _ in ranked])
        self.assertEqual(fz.search("huanyng"), (("欢迎", "huan ying"), ("幻影", "huan ying")))
        self.assertEqual(fz.search("niho")[0][0], "鸟")
        self.assertIn("你好", [word for word, _ in fz.search("niho")])

    def test_every_result_is_an_exact_prefix_or_one_edit_match(self):
        lex, fz = self._open()
        for letters in ("huanying", "huanyin", "huanxing", "zenm", "nih", "niho", "haod", "xiex"):
            with self.subTest(letters=letters):
                ranked = fz.search(letters, renderable=lambda word: True)
                self.assertTrue(ranked)
                self.assertLessEqual(len(ranked), fuzzy.MAX_RESULTS)
                seen = set()
                for word, pinyin in ranked:
                    actual = _letters(pinyin)
                    self.assertNotIn(word, seen)
                    seen.add(word)
                    self.assertTrue(actual == letters or actual.startswith(letters)
                                    or fuzzy._is_one_edit(letters, actual),
                                    "%s / %s is not exact, completion, or one edit" % (word, pinyin))
        # An adjacent transposition is distance two and is deliberately not
        # claimed as one-edit support; it must not fall back to same-code noise.
        self.assertEqual(fz.search("hunagying"), ())
        self.assertEqual(fz.search("huanigng"), ())

    def test_renderable_filter_is_at_the_final_candidate_layer_and_not_cached(self):
        lex, fz = self._open()
        everything = fz.search("huanyin", limit=fuzzy.MAX_RESULTS, renderable=lambda word: True)
        self.assertEqual(len(everything), 13)
        blocked = {"欢迎", "幻影"}
        filtered = fz.search("huanyin", limit=fuzzy.MAX_RESULTS,
                             renderable=lambda word: word not in blocked)
        self.assertEqual(filtered, tuple(pair for pair in everything if pair[0] not in blocked))
        self.assertEqual(filtered[0], ("欢迎您", "huan ying nin"))
        # If the cap ran before the filter, this candidate-only view would
        # return nothing.  It instead searches later raw candidates for 谢谢.
        self.assertEqual(fz.search("xiexie", limit=1, renderable=lambda word: word == "谢谢"),
                         (("谢谢", "xie xie"),))
        self.assertEqual(fz.search("huanyin"), everything)

    def test_cache_hits_do_not_read_and_renderable_views_are_not_cached(self):
        lex, fz = self._open()
        first = fz.search("huanying", allow_fuzzy=False)
        reads = lex.stats()[4]
        self.assertEqual(fz.stats(), (1, 0, 1, 0, 1))
        self.assertGreater(reads, 3, "load reads header/offsets/index; exact lookup also reads its posting")
        warm = fz.search("huanying", allow_fuzzy=False)
        self.assertEqual(warm, first)
        self.assertEqual(lex.stats()[4], reads, "warm raw cache performs zero reads")
        self.assertEqual(fz.stats(), (2, 1, 1, 0, 1))
        # allow_fuzzy is part of the raw-cache key: exact-only and full views
        # must never alias each other.
        full = fz.search("huanying", allow_fuzzy=True)
        self.assertEqual(full[:len(first)], first)
        self.assertGreater(len(full), len(first))
        self.assertEqual(fz.stats()[:4], (3, 1, 2, 0))
        after_full = lex.stats()[4]
        for renderable in (lambda word: True, lambda word: word != "欢迎"):
            fz.search("huanying", allow_fuzzy=True, renderable=renderable)
            self.assertEqual(lex.stats()[4], after_full, "font predicate never triggers I/O")
        self.assertEqual(fz.stats()[:4], (5, 3, 2, 0))
        self.assertEqual(fz.stats()[4], 2)
        fz.clear_cache()
        self.assertEqual(fz.stats()[:4], (5, 3, 2, 0), "clear_cache only clears entries")
        self.assertEqual(fz.stats()[4], 0)
        fz.search("huanying", allow_fuzzy=True)
        self.assertEqual(fz.stats()[:4], (6, 3, 3, 0))
        self.assertGreater(lex.stats()[4], after_full)

    def test_lru_evicts_least_recently_used_and_refreshes_hits(self):
        lex, fz = self._open(max_cache_entries=2)
        fz.search("zenme")
        fz.search("nih")
        self.assertEqual(list(fz.cache.keys()), [("zenme", True), ("nih", True)])
        zenme = fz.search("zenme")
        self.assertEqual(list(fz.cache.keys()), [("nih", True), ("zenme", True)])
        self.assertEqual(fz.stats()[:4], (3, 1, 2, 0))
        fz.search("huanying")
        reads = lex.stats()[4]
        self.assertEqual(fz.stats()[:4], (4, 1, 3, 1))
        self.assertEqual(list(fz.cache.keys()), [("zenme", True), ("huanying", True)])
        self.assertEqual(fz.search("zenme"), zenme)
        self.assertEqual(lex.stats()[4], reads, "refreshed entry survived eviction")
        self.assertEqual(fz.stats()[:4], (5, 2, 3, 1))
        fz.search("nih")
        self.assertEqual(fz.stats()[:4], (6, 2, 4, 2), "the earlier hit refreshed zenme, so nih was evicted")

    def test_bad_arguments_leave_stats_and_cache_unchanged(self):
        lex, fz = self._open()
        for letters in ("", "Huanying", "ni hao", "ni7", "ni-hao", "你", "a" * 33,
                        None, 123, b"nihao", ["n"]):
            with self.subTest(letters=letters):
                with self.assertRaises(ValueError):
                    fz.search(letters)
        for limit in (0, -1, 21, True, False, "3", 2.0, None):
            with self.assertRaisesRegex(ValueError, "limit must be between 1 and 20"):
                fz.search("nihao", limit=limit)
        for renderable in (1, "truthy", []):
            with self.assertRaisesRegex(ValueError, "renderable must be callable"):
                fz.search("nihao", renderable=renderable)
        for allow_fuzzy in (1, 0, None, "yes"):
            with self.assertRaisesRegex(ValueError, "allow_fuzzy must be a bool"):
                fz.search("nihao", allow_fuzzy=allow_fuzzy)
        self.assertEqual(fz.stats(), (0, 0, 0, 0, 0))
        self.assertEqual(lex.stats()[4], 3)
        self.assertEqual(fz.search("a" * 32, limit=20), ())
        self.assertEqual(fz.stats()[:5], (1, 0, 1, 0, 1))
        for bad_cache in (0, -1, True, None, "32", 1.5):
            with self.assertRaisesRegex(ValueError, "positive integer"):
                fuzzy.T9FuzzySearch(lex, max_cache_entries=bad_cache)
        with t9.load_lexicon("zh", mode="initial", base_dir=str(RESOURCES)) as initial:
            with self.assertRaisesRegex(ValueError, "full-code Chinese"):
                fuzzy.T9FuzzySearch(initial)
        with t9.load_lexicon("en", base_dir=str(RESOURCES)) as en:
            with self.assertRaisesRegex(ValueError, "full-code Chinese"):
                fuzzy.T9FuzzySearch(en)

    def test_closed_lexicon_is_not_silently_searched(self):
        lex, fz = self._open()
        lex.close()
        for call in (lambda: fz.search("huanying", allow_fuzzy=False),
                     lambda: fz.search("huanyin"), lambda: fz.search("zenm")):
            with self.assertRaisesRegex(ValueError, "closed"):
                call()


if __name__ == "__main__":
    unittest.main(verbosity=2)
