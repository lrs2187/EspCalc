"""Real-board smoke/performance test for the T9 runtime (run with board_runner).

Requires the three resources in the internal Flash VFS /resources/t9,
installed and SHA-256 verified by tools/deploy_flash_assets.py.  This script
reads only those Flash files and measures Python/VFS I/O; it does not touch
the UI or keyboard.
"""
import gc
import os
import time
from core.t9 import T9_RESOURCE_DIR, T9_SD_RESOURCE_DIR, default_resource_dir, load_lexicon


def elapsed_us(start):
    return time.ticks_diff(time.ticks_us(), start)


def median(values):
    return sorted(values)[len(values) // 2]


def warm_search(lexicon, digits, limit, expected_words, samples=7):
    samples_us = []
    for _ in range(samples):
        start = time.ticks_us()
        words = lexicon.search(digits, limit)
        samples_us.append(elapsed_us(start))
        assert words == expected_words, (digits, words)
    ordered = sorted(samples_us)
    print("T9_ONBOARD_WARM language=%s mode=%s digits=%s limit=%d samples_us=%s min_us=%d median_us=%d max_us=%d" % (lexicon.language, lexicon.mode, digits, limit, samples_us, ordered[0], ordered[samples // 2], ordered[-1]))
    return ordered[samples // 2]


assert T9_RESOURCE_DIR == "/resources/t9" and T9_SD_RESOURCE_DIR == "/sd/resources/t9"
assert default_resource_dir() == T9_RESOURCE_DIR
print("T9_ONBOARD_START free_bytes=%d resource_dir=%s default=%s" % (gc.mem_free(), T9_RESOURCE_DIR, default_resource_dir()))
for name, expected_size in (("manifest.json", 6488), ("zh.t9", 1711088), ("en.t9", 741733)):
    path = T9_RESOURCE_DIR + "/" + name
    actual_size = os.stat(path)[6]
    assert actual_size == expected_size, (path, actual_size)
    print("T9_ONBOARD_ASSET path=%s bytes=%d" % (path, actual_size))

# Runtime-cache cold opens: each validates its header, offsets and full index.
start = time.ticks_us()
zh = load_lexicon("zh", "full")
zh_open_us = elapsed_us(start)
print("T9_ONBOARD_OPEN language=zh mode=full us=%d stats=%s" % (zh_open_us, zh.stats()))
start = time.ticks_us()
en = load_lexicon("en", "full")
en_open_us = elapsed_us(start)
print("T9_ONBOARD_OPEN language=en mode=full us=%d stats=%s" % (en_open_us, en.stats()))
start = time.ticks_us()
zi = load_lexicon("zh", "initial")
zi_open_us = elapsed_us(start)
print("T9_ONBOARD_OPEN language=zh mode=initial us=%d stats=%s" % (zi_open_us, zi.stats()))

assert zh.language == "zh" and zh.mapping == "alpha" and zh.allowed_digits == "12345689"
assert en.language == "en" and en.mapping == "alpha" and en.allowed_digits == "12345689"
assert zi.language == "zh" and zi.mode == "initial"
# Open reads: header + offsets table + selected index only.
assert zh.stats() == (0, 0, 0, 0, 3, 678584, 0), zh.stats()
assert en.stats() == (0, 0, 0, 0, 3, 502996, 0), en.stats()
assert zi.stats() == (0, 0, 0, 0, 3, 211424, 0), zi.stats()
gc.collect()
print("T9_ONBOARD_OPEN_MEMORY after_gc_free_bytes=%d" % gc.mem_free())

# Chinese full-pinyin: first lookup after open, then repeated cached lookups.
before = zh.stats()
start = time.ticks_us()
entries = zh.search_entries("34664426")
zh_cold_us = elapsed_us(start)
assert entries == (("中国", "zhong guo"), ("雄浑", "xiong hun")), entries
zh_cold = zh.stats()
assert zh_cold[0] == before[0] + 1 and zh_cold[1] == before[1] and zh_cold[2] == before[2] + 1
assert zh_cold[3] == before[3] and zh_cold[4] > before[4] and zh_cold[5] > before[5] and zh_cold[6] == before[6] + 1
print("T9_ONBOARD_COLD language=zh mode=full digits=34664426 us=%d results=%s stats_before=%s stats_after=%s read_calls_delta=%d read_bytes_delta=%d" % (zh_cold_us, entries, before, zh_cold, zh_cold[4] - before[4], zh_cold[5] - before[5]))
warm_search(zh, "34664426", 20, ("中国", "雄浑"))
before = zh.stats()
assert zh.search("34664426") == ("中国", "雄浑")
after = zh.stats()
assert after[0] == before[0] + 1 and after[1] == before[1] + 1 and after[2] == before[2]
assert after[3] == before[3] and after[4] == before[4] and after[5] == before[5] and after[6] == before[6]
print("T9_ONBOARD_CACHE_HIT_ZERO_READ stats_before=%s stats_after=%s" % (before, after))

# More real Chinese lookups: polyphonic words, ordering, limits and misses.
assert zh.search("846641464") == ("重庆",), zh.search("846641464")
assert zh.search_entries("3464864") == (("银行", "yin hang"), ("新港", "xin gang"))
assert zh.search_entries("346329") == (("音乐", "yin yue"), ("新月", "xin yue"), ("心血", "xin xue"), ("隐约", "yin yue"), ("新学", "xin xue"))
assert zh.search("34", 10) == ("一", "以", "已", "自", "字", "子", "西", "意", "系", "亦")
assert zh.search("34", 10) == ("一", "以", "已", "自", "字", "子", "西", "意", "系", "亦")
hundred = zh.search("34", 100)
assert len(hundred) == 100 and hundred[:3] == ("一", "以", "已")
assert zh.search("54264") == ()
before = zh.stats()
assert zh.search("54264") == () and zh.stats()[:6] == (before[0] + 1, before[1] + 1, before[2], before[3], before[4], before[5])
print("T9_ONBOARD_ZH_RESULTS PASS polyphone=音乐/重庆/银行 limit100_len=%d empty_cached=True stats=%s" % (len(hundred), zh.stats()))
before = zh.stats()
assert zh.search("") == () and zh.stats() == before
print("T9_ONBOARD_EMPTY_ZERO_WORK PASS stats=%s" % (before,))

# The new plan reserves the number 7 for ALPHA language switching, not lookup.
before = zh.stats()
try:
    zh.search("37")
    raise AssertionError("digit 7 was accepted as a lookup digit")
except ValueError as exc:
    message_7 = str(exc)
assert message_7 == "digit 7 toggles ALPHA input language; it is not a T9 index digit", message_7
assert zh.stats() == before
print("T9_ONBOARD_DIGIT7_BOUNDARY PASS rejected=True stats_unchanged=True message=%s" % message_7)

# Chinese initials index. It is a separate index over the same records file.
before = zi.stats()
start = time.ticks_us()
zi_entries = zi.search_entries("34", 5)
zi_cold_us = elapsed_us(start)
assert zi_entries == (("一个", "yi ge"), ("中国", "zhong guo"), ("这个", "zhe ge"), ("文化", "wen hua"), ("武汉", "wu han")), zi_entries
zi_cold = zi.stats()
assert zi_cold[0] == 1 and zi_cold[2] == 1 and zi_cold[4] > before[4]
print("T9_ONBOARD_COLD language=zh mode=initial digits=34 us=%d results=%s stats_before=%s stats_after=%s read_calls_delta=%d read_bytes_delta=%d" % (zi_cold_us, zi_entries, before, zi_cold, zi_cold[4] - before[4], zi_cold[5] - before[5]))
warm_search(zi, "34", 5, ("一个", "中国", "这个", "文化", "武汉"))
zi_more = zi.search_entries("34", 100)
assert len(zi_more) == 100 and ("中国", "zhong guo") in zi_more
before = zi.stats()
assert zi.search("34", 5) == ("一个", "中国", "这个", "文化", "武汉")
after = zi.stats()
assert after[0] == before[0] + 1 and after[1] == before[1] + 1 and after[4] == before[4] and after[5] == before[5]
print("T9_ONBOARD_ZH_INITIAL PASS limit100_len=%d stats=%s" % (len(zi_more), after))

# English full mapping, including words where the same code is shared.
before = en.stats()
start = time.ticks_us()
en_words = en.search("49556")
en_cold_us = elapsed_us(start)
assert en_words == ("hello",), en_words
en_cold = en.stats()
assert en_cold[0] == 1 and en_cold[2] == 1 and en_cold[4] > before[4]
print("T9_ONBOARD_COLD language=en mode=full digits=49556 us=%d results=%s stats_before=%s stats_after=%s read_calls_delta=%d read_bytes_delta=%d" % (en_cold_us, en_words, before, en_cold, en_cold[4] - before[4], en_cold[5] - before[5]))
warm_search(en, "49556", 20, ("hello",))
assert en.search("3615") == ("work", "york")
assert en.search("36159") == ("world",)
assert en.search("91246829") == ("estimate",)
assert en.search("19224641") == ("settings",)
assert en.search("8858258261") == ("calculator",)
assert en.search("8111") == ("apps",)
assert en.search("198184") == ("search",)
assert en.search("8858") == ()
entry_words = en.search_entries("3615")
assert entry_words == (("work", ""), ("york", ""))
before = en.stats()
assert en.search("3615") == ("work", "york")
after = en.stats()
assert after[0] == before[0] + 1 and after[1] == before[1] + 1 and after[4] == before[4] and after[5] == before[5]
print("T9_ONBOARD_EN_RESULTS PASS work_york_shared_code=True calculator=True stats=%s" % (after,))

print("T9_ONBOARD_SUMMARY zh.full=%s en.full=%s zh.initial=%s free_bytes=%d" % (zh.stats(), en.stats(), zi.stats(), gc.mem_free()))
zh_stats_before = zh.stats()
zh.close()
zh.close()
assert zh.closed is True
try:
    zh.search("34")
    raise AssertionError("closed lexicon allowed a search")
except ValueError as exc:
    assert str(exc) == "T9 lexicon is closed", str(exc)
assert zh.stats()[:6] == zh_stats_before[:6] and zh.stats()[6] == 0
en.close()
zi.close()
assert en.closed and zi.closed
del zh, en, zi
gc.collect()
print("T9_ONBOARD_CLOSE PASS free_bytes_after_gc=%d" % gc.mem_free())
print("RESULT PASS T9_LEXICON_ONBOARD_LOOKUPS_LIMITS_CACHE_AND_DIGIT7_BOUNDARY")
