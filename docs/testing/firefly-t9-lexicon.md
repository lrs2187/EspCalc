# Firefly T9：中英文词库原型与数字 7 语言切换规划（历史 SD 实测）

> **历史快照**：本文记录词库最初部署在 SD `/sd/resources/t9/` 时的实测与选择。之后同一套三件已写入片上 Flash `/resources/t9/` 并设为默认，SD 副本保留作后备；最新实板结果见 [Flash 资产迁移报告](firefly-v0.3.1-flash-assets.md)。下文 SD 数字只作历史证据，不能当作当前默认路径或性能；规划仍有效但输入 UI 尚未实现。
>
> 日期：2026-12-20 · ESP32-S3-WROOM-1-N16R8（16 MB Flash、8 MB PSRAM）· 当时板端固件 `firefly_native 0.3.0-native-font`，未为词库改动固件。当前上板版本为 `0.3.1-native-font`（[图标/新版 Home 修复报告](firefly-v0.3.1-icon-fix.md)）；SD T9 资产未改，当前轮次未重跑 T9 实板查询。
> 范围：完成可重建的中英文词库资产、MicroPython 查询层、SD 部署脚本与实板验证；**没有接入键盘、输入法状态机或 UI**。本文的耗时是板载 raw REPL 查询样本，不是输入延迟或整机性能验收。

## 1. 结论与已实现边界

- **词库查询原型已可用**：中文全拼、中文首字母和英文三条查询路径都已在真实板端通过；结果按各自的词频顺序返回，支持前缀码、多音字、多候选与重复查询缓存。数据与代码不是界面演示的占位表。
- **本文记录的当时存储位置是 SD 卡**：`/sd/resources/t9/zh.t9`、`en.t9`、`manifest.json`，合计 2,014,455 B。当时未内嵌固件或片内 Flash；三个文件均由部署工具写入并从板端整文件回读 SHA-256 核验。后续已写片内 `/resources/t9` 并默认使用，SD 原三件保留。
- **低内存与热查询零追加读取**：打开一本词库时只读 64 B 头、记录偏移表和所选索引到 RAM；词条、posting 和 JSON 留在文件里按需读取。相同 `(digits, limit)` 在 Python 缓存命中后，逻辑读调用和字节计数都不增加。它不是内存映射，也不是全词库常驻 RAM。
- **新规划只写入设计文档，尚未实现按键行为**：在 **ALPHA 模式**下，短按主键盘 **数字 `7`** 切换中文／英文输入语言。该键是物理 `KEY33`、矩阵 `ROW_5/COL_0`、Figma `#3:175`，不是顶部系统菜单 `KEY7`（Figma `#1:175`，硬件 `KEY6`）。当前原型没有键码处理、字母输入、候选栏、上屏或切换动作；这条计划不是对已有功能的描述。

## 2. 词库资产、来源与可重建性

生成器是 [tools/build_t9_lexicons.py](../../tools/build_t9_lexicons.py)，依赖锁定在 [tools/requirements-t9.txt](../../tools/requirements-t9.txt)（jieba 0.42.1、pypinyin 0.55.0、wordfreq 3.1.1）。本次是在主机离线生成；板端只消费二进制，不需要安装这些依赖。

| 文件 | 大小 | 内容与排序 | SHA-256 |
| --- | ---: | --- | --- |
| `resources/t9/zh.t9` | 1,269,978 B | jieba 词频从高到低取 30,000 条纯汉字词（1–8 字）；全拼 16,378 个索引键、首字母 1,590 个索引键，共 60,000 个 posting。拼音用 `pypinyin` NORMAL 风格按音节空格分隔，`ü` 规范为 `v`。 | `4edc0fd5783aad9f5527924cb6a6cefe499faea9d467d3fd6ca8315e142bc152` |
| `resources/t9/en.t9` | 741,733 B | `wordfreq.top_n_list("en", 30000)` 中筛出前 20,000 个 2–16 位纯小写 ASCII 字母词，保留原词频顺序；17,622 个索引键，无首字母索引。 | `2de1ebac9716c9303fefc5600d631f946dab3a4610de013c6ef14e8c837589b9` |
| `resources/t9/manifest.json` | 2,744 B | schema／格式版本、生成器版本、码表、数量、来源说明、许可提示与各资产 SHA-256。 | `df8e76d79fdb7f115167ef44114ff66a0e2314774c803dc9a3f5e6a38b9b3130` |

**码表**：采用 [Figma 键面稿的 ALPHA 组](../../docs/design/keymap.md)，`id=1`、`figma_alpha_digit7_toggle`：`1→PQRS、2→TUV、3→WXYZ、4→GHI、5→JKL、6→MNO、8→ABC、9→DEF`。因此中文全拼查询实际用 Figma 码表而不是常见的标准 T9 数字映射；旧标准表 `id=2` 仅在生成/对照格式中保留，未作为当前出厂资产。Figma 的 7 号键 ALPHA 槽原本空白，文档保留此事实；新规划是人工约定，并非把稿件改写成已印有该标签。**`7` 不编码任何字母，查询遇到它会报 `digit 7 toggles ALPHA input language; it is not a T9 index digit`，也不会读取词条或改动查询统计。**

**F9L1 v1 格式**：小端，64 B 头（`F9L1` 魔数、版本、语言/码表、各区偏移和计数、文件长度）；固定偏移表、按记录频次排序的 records、按 16 B 补 `F` 的数字键排序的索引、每项 24 B（键、posting 偏移 u32、计数 u16、保留 0 u16）、u32 posting 与词条 blob。每两个数字压一字节，高半字节在前的数字键可字节排序。中文记录保留词、UTF-8 词长度、ASCII 拼音长度与拼音；英文记录为词长和 ASCII 词。详细字段、范围和来源统计在 `manifest.json`，解析时校验魔数、计数、分区边界、偏移单调性、索引严格排序和 posting 范围。

**来源归属**：中文词表来自 jieba `dict.txt`（MIT；Copyright (c) 2013 Sun Junyi），拼音标注来自 pypinyin（MIT；Copyright (c) 2016 mozillazg、闲耘）。英文来自 wordfreq 3.1.1（代码 Apache-2.0 仅用于生成；其频率数据按 **CC BY-SA 4.0** 使用），`en.t9` 是对该数据的筛选改编，分发时需保留署名、注明修改并遵守相同方式共享。NOTICE 列有 Google Books Ngrams、Leeds Internet Corpus、Wikipedia、ParaCrawl、OPUS OpenSubtitles2018、SUBTLEX（Marc Brysbaert 等）与 Twitter 统计等来源、Robyn Speer 2022 的引用和 DOI `10.5281/zenodo.7199437`。全文见 [resources/t9/NOTICE.md](../../resources/t9/NOTICE.md) 与 `resources/t9/licenses/` 随附的 jieba MIT、pypinyin MIT、wordfreq Apache-2.0、CC-BY-SA-4.0 文本。

**重建／核对**：先准备生成依赖（本次实验装在被忽略的 `build/t9-deps/`），再用主机 Python 运行 `PYTHONPATH=build/t9-deps python tools/build_t9_lexicons.py --check`；`--check` 核对现有三个资产，去掉它可重新生成。词频是源词典/语料顺序，不是板端使用统计或自创语言模型；同音多条按源词频排序，未做上下文整句打分。

## 3. MicroPython 查询接口与边界

实现位于 [src/core/t9.py](../../src/core/t9.py)，不依赖 Firefly 原生扩展、SD 写权限或输入法状态。公开用法：

```python
from core.t9 import load_lexicon
zh = load_lexicon("zh", "full")          # 中文全拼；mode="initial" 是首字母
zh.search("34664426")                     # ("中国", "雄浑")
zh.search_entries("34664426", limit=20)  # (("中国", "zhong guo"), ("雄浑", "xiong hun"))
en = load_lexicon("en")                  # 默认 full；英文没有 initial 索引
en.search("49556")                       # ("hello",)
print(zh.stats())                         # (queries, hits, misses, evictions, read_calls, read_bytes, cached_entries)
zh.close()                               # 也可 with；重复 close 安全，关闭后查/清缓存抛 ValueError
```

- `load_lexicon(language, mode="full", base_dir="/sd/resources/t9", max_cache_entries=128)` 接受 `zh/en`、`full/initial`；校验头内语言与所选索引，英文 `initial` 明确报错。只有中文资产含首字母索引；`search(digits, limit=20)` 返回按记录频次排序的词元组，`search_entries` 另带拼音（英文拼音为空串）。
- `digits` 必须为字符串，长度 0–32；空串返回 `()` 且不计数；`limit` 必须为 1–100 的整数，否则抛 `ValueError`；无匹配返回 `()`。未做输入历史、自动分词、下一词预测或把拼音转成汉字之外的语言处理。
- 缓存键包含 `(digits, limit)`，每本默认最多 128 项并用 `OrderedDict` LRU 淘汰；空结果与未命中索引也缓存。切换 limit 是不同的缓存项，`clear_cache()` 清空结果缓存但保留偏移表和索引；缓存只存返回的结果/元组，不缓存整个词条文件。
- `stats()` 的 `read_calls/read_bytes` 是 Python 运行时逻辑 `seek/read` 计数，**不是物理 SPI 事务或扇区计数**；文件系统自身的块缓存不在这些数字内。热命中零追加逻辑读是直接观测，不能据此承诺所有层都没有任何总线流量。
- 词库不含用户词、手写/手选频次、上下文语言模型或模糊纠错；当前只提供确定性查询原语。缺文件、坏 header/索引、关闭后调用等会明确失败；尚未做多任务并发访问或损坏自愈设计。

## 4. SD 部署与复现

板端当前资产位于 `/sd/resources/t9/`，属于 MicroPython 内部文件系统之外的 SD 数据，不由 `tools/deploy_ui.py` 上传，也不会随固件 OTA 自动更新。新增 [tools/deploy_t9.py](../../tools/deploy_t9.py)：通过正常 MicroPython REPL 的 raw REPL 写入 `/sd/resources/t9`，每块 32 KiB（须为 4 的倍数且 ≥256），默认 `--port COM4`，可先 `--dry-run`。它逐文件做板端 `uhashlib.sha256` **整文件回读**并核对生成器清单/已知 SHA；显示 `T9_ON_SD`、`T9_ASSET_OK sha256_exact=True`、`T9_DEPLOY_OK files=3 bytes=2014455`。需要带 `pyserial` 的环境，例如本机 ESP-IDF Python。

本次先用本地 `build/t9_work/upload_t9_asset.py` 分块上传，随后以入库脚本再次部署到同一目录，三个文件全部整文件哈希一致、内容未变；最终日志为 `build/t9_work/deploy-t9-tracked-uploader.log`。上传耗时随块大小/REPL 往返变化，本次入库脚本样本 manifest 约 1.2 s、en 约 22.5 s、zh 约 60.1 s，只是部署成本，不是启动或按键延迟。固件仍为 v0.3 字体版；部署 UI 22 个文件后板端能导入 `core.t9`。

## 5. 主机与真实板端验证

**主机**：`tests/test_t9_lexicon.py` 的 13 项全部通过，覆盖生成格式、清单/哈希、范围边界、中文全拼/多音字/首字母排序、英文结果、limit、缓存、缺失/拒绝 7 等。**真实板端**：`tests/test_t9_onboard.py` 经 `tests/board_runner.py` 在 COM4 执行通过，最终 UTF-8 日志 `build/t9_work/verify-t9-onboard.log` 的结尾是 `RESULT PASS T9_LEXICON_ONBOARD_LOOKUPS_LIMITS_CACHE_AND_DIGIT7_BOUNDARY`。实板运行使用 MicroPython v1.29.0-dirty；脚本只读取词库并计时，不触碰 Firefly 画面或矩阵键。

### 5.1 打开词库、RAM 与重复查询

打开会扫描并验证选定索引；以下为最终一次实测的原始微秒 ticks。首跑另一组样本为 3,275,916／3,006,506／1,090,314 µs，说明打开耗时存在波动，不能把单样本当硬实时承诺。

| 词库／模式 | 打开一次 | 打开后逻辑读统计 `(queries,hits,misses,evictions,read_calls,read_bytes,entries)` |
| --- | ---: | --- |
| 中文全拼 `zh/full` | 2,972,886 µs（约 2.97 s） | `(0,0,0,0,3,513140,0)` |
| 英文全拼 `en/full` | 3,050,978 µs（约 3.05 s） | `(0,0,0,0,3,502996,0)` |
| 中文首字母 `zh/initial` | 1,084,169 µs（约 1.08 s） | `(0,0,0,0,3,158228,0)` |

打开三本前后 `gc.mem_free()`：开始 7,539,488 B；三本同时存活并 `gc.collect()` 后 6,371,136 B（少 1,168,352 B，包含各自的头、偏移表、所选索引以及缓存/对象开销）；全部关掉并 `gc.collect()` 后 7,546,688 B。它是该次启动的堆观测值，不等于静态文件占用，也没有证明长期无碎片。

### 5.2 首次查询与缓存命中

`cold` 是那本词库刚打开后的第一次查询（含读 posting、记录及 Python 分词/解码开销，不含打开）；`warm` 是紧接着同参数共七次查询的耗时，包含把已缓存元组转为返回值的开销。表中读增量是 Python 逻辑读，不是物理 SPI。

| 词库／模式 | 查询 digits → 结果示例 | cold | cold 后逻辑读增量 | warm 七次 µs（升序范围；中位） |
| --- | --- | ---: | --- | --- |
| `zh/full` | `34664426` → `search_entries`: `(("中国","zhong guo"),("雄浑","xiong hun"))` | 22,143 µs | +3 次、42 B | 745–1,437；**847 µs**（样本 1437, 828, 932, 847, 753, 1132, 745） |
| `en/full` | `49556` → `("hello",)` | 12,088 µs | +2 次、10 B | 562–1,192；**575 µs**（1192, 578, 569, 562, 567, 575, 579） |
| `zh/initial` | `34` → `search`: `("一","中国","这个","文化","武汉")` 开头 | 26,902 µs | +6 次、93 B | 425–1,187；**439 µs**（1187, 439, 429, 425, 433, 446, 444） |

**命中确实不追加逻辑读取**：中文全拼热查询后的下一次查询，`stats()` 从 `(8,7,1,0,6,513182,1)` 变为 `(9,8,1,0,6,513182,1)`：仅 queries/hits 各 +1，misses、evictions、read_calls、read_bytes、entries 不变。英文和首字母的七次热样本同样保持逻辑读冻结。最终退出前统计：zh.full `(17,10,7,0,129,514549,7)`，en.full `(18,9,9,0,20,503095,9)`，zh.initial `(10,8,2,0,110,160260,2)`；包含测试中各种不同 limit/查询及空结果命中，所以 misses 不等于仅上面的三次 cold。

### 5.3 结果正确性与拒绝边界

板端断言通过的实查含：`846641464 → ("重庆",)`；`3464864 → ("银行","新港")`（多音字/同码异序）；`346329 → ("音乐","新月","心血","隐约","新学")`；`34, limit=10 → ("一","以","已","自","字","子","西","意","系","亦")`；`limit=100` 返回 100 条且次序一致；不存在码 `54264` 返回 `()`，再次查命中缓存且读计数不增；`search("")` 不改变统计。英文 `3615 → ("work","york")`，`36159 → ("world",)`，`91246829 → ("estimate",)`，`19224641 → ("settings",)`，`8858258261 → ("calculator",)`，`8111 → ("apps",)`，`198184 → ("search",)`；`8858` 无结果。首字母 `limit=100` 也返回 100 条；同码多音与不同 limit 均没有错误合并缓存。

`search("37")` 等含 7 的调用抛出带计划说明的 `ValueError`，拒绝后 `stats()` 不变；上述当前资产是全字母组映射，不代表决定或验证了最终 50 键的完整逻辑码表。测试没有覆盖所有 30,000＋20,000 词的每一种输入，也没有穷举所有畸形文件 fuzz；已有主机格式边界测试与实板代表查询。

**交付前主机回归**：最终重跑共 97 项通过——真实 C 引擎 13、真实 C TTF 8、字体运行时 8、Flash 预烘 5、T9 词库 13（以上 T9＋字体/引擎合计为本报告主要相关项）、UI 33、键盘/局部刷新 10、RTC 解码 7；生成器 `--check` 再次打印 `T9_ASSET_CHECK PASS` 与上表三个完整 SHA-256。主机日志 `build/t9_work/host-engine-final.log`、`host-native-font-t9-final.log`、`host-ui-keyboard-rtc-final.log`；这些是主机检查，不替代 §5 的实板查询或 §6 的临时 Flash 对照。

## 6. 片上 Flash 对照：为什么当前仍放 SD

为回答“放 SD 还是 Flash”做了一次不改变正式部署的只读对照：临时把同样三份资产复制到内部文件系统的 `/t9bench`（逐个 SHA 核对），用独立的 `benchmark_flash_t9.py` 在 raw REPL 测三本词库后全部清理。日志 `build/t9_work/flash-upload-*.log`、`build/t9_work/benchmark-flash-t9.log`、`build/t9_work/cleanup-flash-bench.log`；这是临时实验路径，不是现存资源位置或可长期引用的板端安装。

| 对照项（分别打开、查询、关闭） | SD 样本 cold／warm 中位 | 内部 Flash 样本 cold／warm 中位 | Flash 打开一次 |
| --- | --- | --- | ---: |
| 中文全拼 `zh/full` | 22,143 µs／847 µs | 11,308 µs／713 µs | 1,340,827 µs |
| 英文全拼 `en/full` | 12,088 µs／575 µs | 9,963 µs／554 µs | 1,231,904 µs |
| 中文首字母 `zh/initial` | 26,902 µs／439 µs | 10,377 µs／418 µs | 571,153 µs |

Flash cold 读样本比本次 SD 样本快约 **1.21–2.59 倍**（全拼中文约 1.96×、英文约 1.21×、首字母约 2.59×），热查询差距很小，两边均为亚毫秒到约 1 ms 的小样本。Flash 打开的读取验证也更快。但 Flash 容量并非无成本：三资产合计 **2,014,455 B**，清理 `/t9bench` 后 `statvfs("/")` 显示内部文件系统约 **10,645,504 B** 空闲（4,096 B 块）；能放下，但将占去约 19% 空闲空间，且与 Python UI/其他片上资产竞争。当前总词库约 2 MB，SD 容量充裕、冷查询约十到几十毫秒、热查询不足 1 ms，因此**这次交付保持 SD 为正式位置**；Flash 更适合只放体积小、最常用的小部分（如首字母热索引）作为后续优化，而不是因为“能放下”就整库迁入。此次没有实现自动分层或把结果写成 Flash 已上线。

## 7. 尚未实现与后续接入点

- **规划已写、行为未做**：`docs/design/input.md`、`docs/design/keymap.md`、`docs/design/README.md`、`docs/design/roadmap.md` 均已记录“ALPHA 模式下主键盘数字 7＝`KEY33`＝`#3:175` 切换中文／英文”；`KEY7`/`KEY6` 是顶部系统菜单，两者不得混同。将切换标为未实现，需要后续统一键盘事件/模式状态机在 ALPHA 消费此键，而不是把它送进词库搜索。
- **T9 UI／输入法未接入**：尚无字母累积与删除、候选编号/翻页选中、确认上屏、自动分词/句级选择、标点/数字/符号页、语言指示或清空临时状态。下一阶段可按“模式与键事件 → T9 会话状态 → 查询/排序候选 → Firefly 候选栏”接入；模式切换要清空或明确隔离未上屏的临时 T9 状态，具体规则待实现时测试。
- **词库自身可继续做**：词频/领域词的可配置性、用户词与学习排序、简拼联想、词条压缩与 Flash 热层、错误恢复、更多授权核查。本次未更改 UI、键盘驱动、固件、OTA 槽或文档中的历史 v0.2/v0.3 性能结论。
- **边界结论**：词库资产和查询原型已经实板通过；这不等于完整中文输入法、整机 T9 或数字 7 切换已可用。原始脚本、日志与资产 SHA-256 均保留，可由上面的命令和板端脚本重跑核对。
