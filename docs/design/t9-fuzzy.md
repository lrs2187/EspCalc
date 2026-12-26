# T9 中文词库扩充与模糊匹配

日期：2026-12-20。范围：`src/core/t9.py`、`src/core/t9_fuzzy.py`、`resources/t9/`、`tools/build_t9_lexicons.py`、核心 T9 测试与本文。输入法状态机、字体、串口、固件不由本子任务修改。

## 1. 诊断：欢迎并不缺，缺的是更广的常用词覆盖和拼写容错

- 「欢迎」原本就在 `zh.t9` 的原 30,000 条中：rid `1715`，拼音 `huan ying`。不是字库过滤、频序截断或缺词条。
- 按实际 ALPHA 键组 `4=ghi, 2=tuv, 8=abc, 6=mno, 3=wxyz, 9=def` 手选 `h u a n y i n g` 得到数字序列 `42863464`。`48863464` 把 `u` 放到了 `8`，是错误意图码；`u` 在 `2`。
- 旧查询只在原始数字桶的拼音串与已选字母完全相等时保留候选，因此 `huanying` 能出「欢迎」，漏一个字母的 `huanyng` 没有任何回退。现在默认引擎在**已手选的具体字母串**上做分层排序，`huanyng` 的第一个候选是「欢迎」。不能从用户最初文字反推其实际按键；能确认的是词条、编码、旧精确查询均正常，旧查询缺拼写容错。
- 核对结果：欢迎是 `enable exact` 时仍排第一；数字码相同但真实拼音不同的词不会冒充已选字母。已选 `huanying` 时同码的「唤醒」「环形」等不会混入精确层；同拼写的「幻影」则确实是完全同音候选，按词库顺序在「欢迎」之后。

## 2. 数据扩充：保留原序、追加两种来源层

`zh.t9` 从 30,000 条增为 **40,059 条**。前 30,000 条是原 jieba 条目，顺序、文本、拼音、rid 全部保留；新增内容只追加，不重排、不删旧条目。

| 层（rid 递增） | 条数 | 来源与排序 | 许可 |
| --- | ---: | --- | --- |
| `jieba` | 30,000 | 原 jieba 0.42.1 词典的高频纯汉字词，`pypinyin` 标注；保持原频序 | jieba MIT；pypinyin MIT |
| `wordfreq_zh` | 10,000 | `wordfreq` 3.1.1 `get_frequency_dict("zh", "large")` 中此前缺失的纯汉字 1–8 字候选，按原始语料频率降序，同频按码点；取前 10,000 | wordfreq 数据 CC BY-SA 4.0；wordfreq 代码 Apache 2.0；pypinyin 标注 |
| `cedict_phrases` | 59 | 从 CC-CEDICT 2026-12-20 快照人工按问候/礼貌语语义挑选 108 个简体词头，去重后追加 59 个；`tools/data/t9/zh_conversational.txt` 是随构建器版本化的候选表 | CC-CEDICT / MDBG CC BY-SA 4.0；pypinyin 标注 |

来源和选择细节：

- wordfreq 上游 334,609 条；构建统计中已存在 29,043、非纯汉字或长度不在 1–8 为 37,922、简体过滤命中数为 0（`simplify_chinese(w)==w` 是词频库的规范化，不保证剔除所有地区异体，如实测仍有「鑷」「鎬」等罕见/异体字被选入）。剩余候选 267,644，取前 10,000。入选原始频率范围 `0.0004168693834703355` 到 `1.2589254117941661e-06`。这些是 wordfreq 的语料派生频率，不是人工编造的计数，也不能与 jieba 的整数频次直接比较；追加层不覆盖原层次序。
- CC-CEDICT 上游快照头部 `version=1 subversion=0 entries=125603 date=2026-12-20T08:26:29Z`，gzip SHA-256 `846109d6202d3b4d5b1dbd8c642675ed5a65c5439ed84471ac55be7c2e3f8d9`。仅提取词头（不带英文释义），拼音由 pypinyin 0.55.0 生成，存在多音词按 pypinyin 默认读音、未人工逐词审音的限制。覆盖层没有语料频次，绝不声称文件顺序是使用频率；只作为精确/前缀候选的补充，且排在原有层之后。
- 已评估但没有装入发布资源的来源：FrequencyWords、TUBELEX、SUBTLEX-CH、Tatoeba 句子表等。原因是混杂英文/乱码/繁体、数据许可或出处边界不清、句子频次过稀且与词频不可比等；本仓库没有把它们直接塞进资产。最终只使用上表来源。
- 完整署名、改动说明、对应上游版本/界面见 `resources/t9/NOTICE.md`、`resources/t9/licenses/CC-CEDICT-NOTICE.txt`、`resources/t9/licenses/CC-BY-SA-4.0.txt`。wordfreq 原有英文署名段现在明确同时覆盖 `en.t9` 和 `zh.t9` 的 wordfreq 部分；新增来源的 share-alike 适用于相应派生数据，分发时不要删掉这些文件。
- 构建版本在 `tools/requirements-t9.txt` 固定：jieba 0.42.1、pypinyin 0.55.0、wordfreq 3.1.1。本轮使用 CPython 3.14 环境重跑 `tools/build_t9_lexicons.py --check`，它按同一选择逻辑在内存重建并与三个落盘资源逐字节/哈希对照；输出 `T9_ASSET_CHECK PASS`。运行期不需要 jieba、pypinyin、wordfreq，也没有新增运行期依赖。

### 2.1 覆盖抽查（实际资产，按词形 + 实际拼音精确匹配）

- 原有 jieba 层命中：欢迎（rid 1715）、你好（9307）。
- wordfreq 层新增命中示例：您好、早上好、早安、晚安、太棒了。
- CC-CEDICT 覆盖层新增命中示例：欢迎光临、下午好、晚上好、午安、不客气、不用谢、没问题、慢走、回头见、请进、请多关照、借过、哈喽。部分词原本已有同码近音，但这里是按完整词形追加的。
- 已核实仍**没有**精确词条的常见表达（21 个）：好的、辛苦了、谢谢你、最近怎么样、吃了吗、咋了、在吗、我回来了、你还好吗、太感谢了、谢啦、麻烦你了、大家好啊、好呀、好的呀、好嘞、行吧、谢谢啦、多谢了、不辛苦、请慢用。

因此结论是明显扩充了覆盖并补齐一批可公开许可的日常词，但 **40,059 条不是完整现代汉语/口语短语表**，不能声称所有常用词都已覆盖。个别未入表短语仍可能靠前缀部分命中，不等于本身有词条。

### 2.2 资源核对

| 资源 | 大小（字节） | SHA-256 |
| --- | ---: | --- |
| `resources/t9/zh.t9` | 1,711,088 | `0771ffb00144c3c49c0972a33d115c94fa550e97f507e7dd2f932d802da40b41` |
| `resources/t9/en.t9`（未改） | 741,733 | `2de1ebac9716c9303fefc5600d631f946dab3a4610de013c6ef14e8c837589b9` |
| `resources/t9/manifest.json` | 6,488 | `b3ac8c23322c0e51a55b311d1fff91e02ac3223e6f49f534010b290263fae8d9` |
| `resources/t9/NOTICE.md` | 8,001 | `d072e46345a1f78fa10029d33150a6048d9dabc260239b281f28a23094ec9044` |
| `resources/t9/licenses/CC-CEDICT-NOTICE.txt` | 1,366 | `8de7658788f5764374f9b8d7661d2f91da4da54820d7455782328cd28db6f1b1` |

`zh.t9` 旧为 1,269,978 字节，增加 **441,110 B（+34.73%）**；manifest 增加 3,744 B；三文件合计 2,014,455 → **2,459,309 B**，增加 **444,854 B（约 434.43 KiB）**。中文头变为 records `40059`、full-index codes `21595`、initial-index codes `2130`、posting ids `80118`；旧值是 30,000 / 16,378 / 1,590 / 60,000。载荷仍为原 `F9L1` v1 布局，没有引入运行期 JSON 或额外资源文件；`manifest.json` 仅作说明/校验。

内存/存储预算（待实机确认）：载入 RAM 的紧凑索引数组由 64 + 30001×4 + 16378×24 = 513,140 B 增为 64 + 40060×4 + 21595×24 = **678,584 B**，增量 **165,444 B**；`zh.t9` 必须整份可读，文件比旧版多 441,110 B。旧迁移快照的 VFS 空闲空间若原为 4,796,416 B，只在三文件上替换时静态估算余 4,351,562 B；实际还取决于板上 Python/字节分配粒度、4 KiB 块占用和其它同时部署的改动，必须用板上 `statvfs`/实测为准，不能把该估算当保证。以上是本子任务的新增资产贡献，不冒充实机实测。

## 3. 模糊匹配契约：只在手选字母上做拼写容错

新增 `src/core/t9_fuzzy.py` 的 `T9FuzzySearch`。它不重新定义数字到拼音的输入规则：键盘仍让用户逐字母多击选出具体字母（如 `h u a n y i n g`），引擎才把该字面串按 ALPHA 键组映射去查索引。输入数字 7 仍是中英切换，不进入码表。

```python
from core.t9 import load_lexicon
from core.t9_fuzzy import T9FuzzySearch

lexicon = load_lexicon("zh")                 # 调用方拥有，并在退出时 lexicon.close()
searcher = T9FuzzySearch(lexicon)            # 可选 max_cache_entries=32
rows = searcher.search("huanyng", limit=20)  # -> (("欢迎", "huan ying"), ("幻影", "huan ying"))
```

接口：`T9FuzzySearch(lexicon, max_cache_entries=32)`；`search(letters, limit=20, renderable=None, allow_fuzzy=True)` 返回按序的 `tuple[(word, spaced_pinyin)]`，拼音保留音节间空格。`letters` 必须是调用方已手选的小写 ASCII `a-z`、非空、至多 32 字母；`limit` 是 1–20 的整数，在所有过滤后截断；`renderable(word)` 可选的布尔谓词由 UI 字体层提供；`allow_fuzzy=False` 只留精确层；非法参数抛 `ValueError`。`clear_cache()` 只清结果缓存，`stats()` 返回 `(queries, hits, misses, evictions, cache_entries)`。`lexicon` 必须已经以 `full` 模式载入中文；不要用 `initial` 索引或英文词典构造它。

当前 `src/firefly_ui/t9_input.py` 中 lead 的 `RankedPinyinSearch`/`default_pinyin_search` 已经委托给该引擎；旧的注入式测试搜索函数仍保持其严格精确过滤契约。UI 不应再对默认排序提供器的结果套一层旧的“拼音必须完全等于输入字母”过滤，否则补全和纠错会被二次过滤掉。

### 3.1 分层与优先级

1. **精确层**：词的完整实际拼音（去分隔空格）严格等于 `letters`，任何长度都适用；同一数字桶里真实拼音不同的词不会入选。精确结果永远整体排在模糊结果之前，按 rid 递增的词库顺序输出（原 30,000 条仍是原频序；追加层按各自来源顺序，所以跨层的 rid 不是统一的合成词频分数）。
2. **前向补全**：至少手选 2 个字母，且实际拼音以该字母串开头并严格更长。只是把已选字母向前接完，例如 `zenme` 先出精确的「怎么」，再补「怎么样／怎么着／怎么办／怎么回事／怎么弄」等同前缀词。不能凭数字前缀凭空换掉已选字母，不使用语义猜测。
3. **一位近邻拼写**：至少手选 3 个字母；把实际完整拼音与已选字母串比较，接受 Levenshtein 距离**恰好为 1** 的少打一个字母（目标更长）、多打一个字母（已选更长）或同长度错一个字母（可能包括把字母按错到另一个键）。是否接受由真实拼音字符串验证，数字桶只用于召回。**不支持换位**（如 `hunagying`、`huanigng` 与正确串的距离为 2，返回空）。同码不同拼音只有在真实拼音恰好一位之差时才会进入这一层，绝不把整个同码桶当模糊结果。

三层共享按词形去重；精确词不够 20 个时才用后层补足。典型结果（20 上限）：`huanying` 精确「欢迎、幻影」，接前缀「欢迎您、欢迎光临」，再是真实一位近邻如「环境、患病、汉英」等；`huanyng` 回「欢迎、幻影」；`niho` 回「鸟、你好」；`xiexie` 精确「谢谢、歇歇」，接「谢谢你们、谢谢您」和少量近邻。候选再乱也不能挤掉精确词，最多 20 条。

### 3.2 字体过滤、缓存与所有权

- `renderable(word)` 在去重和最终 `limit` 之前生效；若某字不可绘，会继续看既有原始排序池中的下一词，返回可少于 `limit` 也不会为补数越过原始召回上限。字体不在核心层判断，核心只调用 UI 传入的谓词。
- 原始候选 LRU 默认 32 项，键为 `(letters, allow_fuzzy)`，**不缓存 renderable 过滤后的视图**，也不把 `limit` 写进缓存键（保存完整有序原始池，再按本次参数取前若干）。因此同一拼写不同字体集合/不同 limit 不会返回已被截断或隐藏了词的旧视图。`renderable` 可能有副作用或字体表热更新，缓存设计仍保持每次调用都重新判定。
- `T9Lexicon` 继续持有文件和记录 LRU，`T9FuzzySearch` 不关闭它；一个 lexicon 可共用，退出时只由所有者 `close()`。不要在每次按键创建新 lexicon/重复 mmap/重复载入大文件。

### 3.3 `src/core/t9.py` 增加的底层只读辅助

为了不让模糊模块直接摸二进制私有布局，扩展了以下公开方法；现有 `search_entries`、`search`、`all_entries` 的原始数字码查询与缓存语义未改。

- `entries_with_rank(digits, limit=None)` → `tuple[(rid, word, pinyin)]`。`limit=None` 取完整 posting，利于全拼音过滤且缓存于 `(digits, -1)`；整数 `limit` 仅取并按 rid 序解码前若干个、不进缓存。精确层必须取完整原始桶再按实际字母过滤，不能只取前 20 后误丢真实拼写匹配。
- `prefix_entries(digits_prefix, limit=None)` → 同上形状，按数字前缀在完整码索引中二分范围，合并匹配桶的 rids 并升序排序后解码至多 `limit`。奇数位前缀按半字节处理，普通字节 `startswith` 不适用。
- `posting_ids(digits, limit=None)` → 原始 rid 序列（不缓存，先读该桶再截取）；`decode_entry(rid)` → `(word, pinyin)`，校验 rid 且不缓存。

## 4. 性能与边界（真实测得的，与未测得的）

在主机随仓库 bundled Python 上，用 `build/t9_work/bench_report.py` 对同一已载入 lexicon、逐步填充缓存测量。"冷"是**本进程内该拼写第一次查询**（此前别的查询可能已让底层记录 LRU 命中）；"读"是 Python 层 `T9Lexicon._read_at` 调用次数与逻辑字节数，**不是示波器上的 SPI 事务数或板上耗时**。`limit=20`，无字体过滤，`allow_fuzzy=True`：

| 已选字母 | 首次查询耗时 | 逻辑读次数 / 字节 | 返回数 |
| --- | ---: | ---: | ---: |
| `huanying`（欢迎、精确+模糊） | 3.822 ms | 96 / 1,436 B | 14 |
| `huanyin`（前缀不完整） | 2.213 ms | 100 / 1,499 B | 13 |
| `huanyng`（欢迎、漏 i） | 1.238 ms | 35 / 508 B | 2 |
| `huanxing`（换一字母，精确唤醒等） | 1.961 ms | 87 / 1,272 B | 20 |
| `huanyingx`（多一字母） | 1.661 ms | 7 / 130 B | 2 |
| `zenme` | 1.238 ms | 28 / 316 B | 6 |
| `nih`（部分前缀） | 1.343 ms | 117 / 2,003 B | 18 |
| `niho` | 0.833 ms | 33 / 454 B | 2 |
| `xiexie` | 1.707 ms | 82 / 1,080 B | 8 |
| `hao`（高同码桶） | 2.999 ms | 631 / 9,583 B | 20 |
| `zhongguo` | 2.085 ms | 117 / 2,001 B | 20 |
| `hunagying`、`huanigng`（换位不支持） | 约 1.9–2.0 ms | 44 / 599 B 与 2 / 26 B | 0 |

热命中复测 7 个已查拼写为约 **3.1–12.8 µs**、额外逻辑读 0。21 次查询后 fuzzy 自身统计 `(21, 7, 14, 0, 14)`。新开 CPython 3.14 进程直接加载轻量实测约 17.8–26.7 ms（本地文件系统缓存相关，两次样本），冷逻辑读为 3 次 / 678,584 B；先前带 `tracemalloc` 的 617 ms 是观测开销，不代表正常载入耗时。主机数字只是相对回归基线，不代表 MCU。

界限与已知性能风险：

- 结果数最多 20，原始池 `RAW_CAP=200`，前缀解码上限 `PREFIX_SCAN_CAP=96`、保留最多 32，近邻每数字变体最多取前 6 个 rid、总共最多解码 120 个候选并保留 64 个；对应常量在 `t9_fuzzy.py` 顶部。
- **不是常数时间**。`hao` 这类短而常见拼写原始同码桶很大（实测最大满码桶 1,974 个 posting，其次 1,231、1,199…）；精确层会取并解码完整桶，即使大多数真实拼音不匹配。前缀辅助也会读取所有匹配索引键的完整 posting，再按排序取前 96 个解码。`prefix_entries(..., limit=96)` 限制了解码数，不限制先读的 posting 字节。`posting_ids(..., limit=6)` 同理先读完整桶再切片。
- 一位编辑逐个删除/替换/插入数字生成不同桶；有 8 个可用数字、最长 32 字母时，变体码最多约 487 个（每位置替换 7 种、删除 1 种、插入 7 种，再加空串去重）。每个变体都是一次索引查找并会读匹配桶。短查询实测通常 0.8–3 ms，但长拼写在最坏桶分布下可能有明显更多逻辑 I/O；缓存未命中时延迟仍可能抖动。
- 所有 MicroPython 实机、板载 SPI Flash/LittleFS 延迟、逐字 TTF 可绘判断开销都**未由本子任务测量**；只使用现有纯 Python 结构/OrderedDict，未新增第三方运行库。交付前需由负责固件的 lead 在实机测按键到显示耗时、内存峰值、VFS 剩余空间，并确认可接受大桶延迟。若慢，优先考虑约束原始桶扫描/更少变体或后台预取；不能退回数字一次混全码拼音。
- 追加词库是开放语料选择，包含口语/网络词、少量地区用字和生僻项；不是教学内容审核表，也没有按用户输入学习或个性化排序。没有语义向量、没有整句预测、没有只按数字码的自动拼音补全。

## 5. 验证

- 核心测试：`tests/test_t9_lexicon.py`（17 个）与新增 `tests/test_t9_fuzzy.py`（12 个）共 **29 个**。使用随仓库 bundled Python 加 `-W error::ResourceWarning` 真跑，全部通过；覆盖原 Python 列表保留的编码/布局断言、词库计数和频序、前缀辅助与朴素枚举对照、有界查询、精确优先、前向补全、单字母漏/多/错、欢迎与日常短语、换位不出、禁用模糊、字体最终过滤、原始缓存隔离和 LRU、非法参数与已关闭词库。
- 与 lead 的 `tests.test_t9_input_host` 联跑：共 **64 个**（核心 29 + 输入集成 35）通过，用时约 5.6 s，退出码 0；含真实资产上欢迎精确/缺字母模糊、全量手选选字、EXE/翻页、字体与默认提供器接线回归。记录的退出时提示：在严格 `ResourceWarning` 下，lead 的模块级默认 lexicon 缓存未在解释器退出前显式关闭，出现一条 `Exception ignored ... unclosed file .../resources/t9/zh.t9`；它发生在测试全部通过后的垃圾回收阶段，非断言失败。核心 29 项自身无此警告。由 lead 决定是否改默认提供器生命周期或忽略该退出提示；本子任务没有修改 UI 代码。
- 资产 `--check` 通过，SHA/字节见 §2.2；原 30,000 条逐项与改造前 dump 对照 `30000/30000` 无差异；manifest 记录 builder 版本、来源、层级、上游哈希。验证日志为临时工作区 `build/t9_work/final_t9_tests.log`、`build/t9_work/core_tests_final.log`、`build/t9_work/final_asset_check.log`、`build/t9_work/verify-report.log`，不是运行期依赖。

## 6. 集成与部署注意事项

1. `src/firefly_ui/t9_input.py` 的默认中文提供器已由 lead 改为 `T9FuzzySearch`；保持注入的老搜索回调严格精确的兼容行为，不要在默认排序后叠加精确二次过滤。UI 的字体谓词必须在最终层传入，不能假设引擎知道 TTF 字库。
2. 全设备生效需要更新实际上电加载的 `zh.t9` 与 `manifest.json`（`en.t9` 内容未改）；扩展的是中文，资源不能只更新 `manifest` 不更新二进制。本仓库 `tools/deploy_t9.py` 的现有目标是 `/sd/resources/t9`，而当前默认提供器的设备侧资源位置/回退布局由 lead 的接线决定；SD 上的旧副本也须用 `deploy_t9` 另行同步，免得将来回退路径优先读到旧词库。不要以为运行该脚本就必然覆盖了固件正在读的那一份。部署后按三文件 SHA-256 回读核对。**本子任务没有调用 COM4、没有上传或复位板子，也不声明实机已更新。**
3. 新增运行文件只有 `src/core/t9_fuzzy.py`；`t9.py` 的旧公开 API 保持兼容。若设备只选取部分模块部署，要包含新文件及更新的资源。
4. 仍需负责方处理：上述未入表口语短语扩充；实机性能/内存/VFS 验证；是否消除默认提供器退出时未关闭文件警告。许可边界是来源事实说明，不替代发布方对整体分发合规的最终审核。

## 7. 展示层只在原字母间投影引号分隔（2026-12-26）

- 交互规则（按用户后续澄清修订）：拼音组合时，用户手选的英文序列就是显示内容。无论选中的是精确、前缀补全、模糊纠错还是缩写候选，它只提供读音参考；展示层可以在**原有字母之间**加右单引号 `’`（U+2019）表示音节分隔，不能改写、补全或删除任何一个正在输入的字母。例如输入 `nh`、选到读音 `ni hui` 的候选时应显示 `n’h`，而不是 `ni’hui` 或 `ni'hui`。首版“只有读音与字母完全一致才加引号”的规则已由该口径取代。
- `PinyinComposer.composition` 保持展示派生职责。候选读音按空格拆成至少两个音节且每个音节均为非空小写 `a-z` 时，调用 [t9_input.py](../../src/firefly/input_method/t9_input.py) 的 `_with_syllable_separators(letters, syllables)`；否则原样返回 `self.letters`。该函数用正向追踪的后缀编辑距离对齐（`costs[i][j]` 为读音后缀 `i` 到输入后缀 `j` 的最小编辑距离），平手时优先选择立刻露出下一个精确匹配的缺口，避免更长候选把前面的输入字母吞到后面的音节。随后把除最后音节外的读音累计边界映射到已对齐的输入列；只保留两端之间的不同切点，用原字母切片加 `PINYIN_JOIN` 拼回。因此结果去掉 `’` 必须严格等于输入，最多插入 `音节数 - 1` 个引号，不会改字或增删字。这是 O(输入长度 × 读音长度) 的展示运算，仅在组合/选词同步时读取，不进入检索排序或缓存。
- 检索与排序不变，仍是精确优先、前向补全、单编辑近邻，并保留 `allow_fuzzy=False` 的精确模式、原始候选缓存与字体过滤。展示规则也不负责新增缩写召回：当前默认模糊检索并不把 `nh` 当作首字母索引查询，内置词库中也没有「你会」这一词；`nh` → `n’h` 使用注入的 `ni hui` 候选做规则回归（直接在 helper 和 `RankedPinyinSearch` 风格注入用例上验证）。不改变 `src/core/t9_fuzzy.py` 或词库。
- 典型结果（真实默认词库，`renderable` 在测试中视为全部可绘）：`nihao` 的精确首选「你好」仍显示 `ni’hao`；轮换到读音 `niao` 的「鸟」显示原样 `nihao`，选到别的同音位置也不能变成候选的 `si’hao`。`niho` 首选「鸟」时显示 `niho`，选「你好」时显示 `ni’ho`，确认仍插入「你好」。`huanyin` 的候选（如「欢迎您」「欢迎光临」）显示 `huan’yin`；`huanyng` → `huan’yng`，`huanyingx` → `huan’yingx`，`zenm` → `zen’m`，`nih` → `ni’h`。`huanying` 的更长补全显示 `huan’ying`，不会把尾部多出的音节错投到已有字母之间；单个音节（如「怎」）或边界落在两端的候选不加引号。
- [test_t9_input_host.py](../../tests/test_t9_input_host.py) 的 `FuzzyCompositionDisplayTests` 8 项覆盖上述真实词库结果、精确与模糊候选轮换、长词不抢边界、单音节/端界、投射尾音节、注入 `nh` → 读音 `ni hui`/`ni hao` → `n’h` 的两候选切换，以及 `InputMethodSession` 多击 `niho` → 向右选「你好」→ 左右轮换 → 确认提交的完整 T9 会话。逐候选断言去掉引号后严格等于用户输入，且只出现 `PINYIN_JOIN`。主机验证：`tests.test_t9_input_host` 26 项通过；T9 输入/模糊/词库三套件共 55 项通过；Firefly 实时界面主机套件 13 个文件 141 项通过。
- 该节记录先完成的主机修订与回归；随后已把这一修订版 `src/firefly/input_method/t9_input.py` 部署到开发板并实板核验，证据见 [firefly.md](../firefly.md) 的「T9 引号投影修订部署与实板核验（2026-12-26）」。

## 8. 异步后台匹配、取消点与预热（2026-12-26）

- `T9Lexicon` 的严格检索/排序/缓存契约不变。`load_lexicon(..., yield_callback=None)` 与 `T9Lexicon(..., yield_callback=None)` 新增可选协作者：仅当传入可调用对象时，`_load` 才用 `_read_at_yielding` 以 4 KiB 分块读偏移表/index、每块和每 16 项检查一次；`None` 路径保留三参数兼容。回调在 worker 内执行，可以短暂释放解释器锁。
- `search_entries`、`all_entries`、`entries_with_rank`、`prefix_entries`、`posting_ids`、`decode_entry` 增加可选末尾 `cancel=None`（`ValueError('T9 cancel must be callable or None')` 校验）；精确/enumeration/bucket 排序/每个记录解码前均检查取消，`_raw_candidates` 把取消透传到精确、前缀与 typo posting 获取。取消可抛控制异常，仅由 `PinyinComposer` worker 捕获为过期待次；不传 `cancel` 的同步调用保持原结果。
- 运行时归属：[t9_input.py](../../src/firefly/input_method/t9_input.py) 的 `PinyinComposer` 默认设备路径拥有 daemon 线程和唯一结果发布；[t9_service.py](../../src/firefly/input_method/t9_service.py) 暴露 `pending/poll/dispose` 供 `InputMethodSession` tick 轮询。固定到 core0 的是本地 MicroPython `_thread`，GIL 仍共享；固件差异见 [firmware.md](../firmware.md)，总体接线和实板测量见 [firefly.md](../firefly.md) 的 T9 后台工作线程章节。
- 回归：异步文件 13 项含取消/迟到发布、错误恢复、编辑器等待、预热接管与零延时让出；词库文件 19 项含新增的回调让出次数与结果不变检查；T9 四套件 71 项及关联 Firefly 等共 271 项独立进程通过。新增真板启动标记 `T9_PREWARM_STARTED` 只在 Home 首帧后出现；在 board 的 raw REPL 诊断确认预热加载的 `_DEFAULT_SEARCH` 已存在。仍有 GC 引起的后台预热停顿（实测最大约 207 ms），故不将迁移表述为零卡顿或实时延迟保证。
