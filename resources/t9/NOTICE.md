# T9 词库来源、归属与许可

本目录的 `zh.t9`、`en.t9` 是构建产物，不是原始上游数据的再分发；生成脚本见 [`tools/build_t9_lexicons.py`](../../tools/build_t9_lexicons.py)，具体记录数、哈希、频次范围和工具版本见 [`manifest.json`](manifest.json)。上游工具只用于开发机生成资产，不进入固件或板端运行时。

## 中文：`zh.t9`

- 词条取自 **jieba 0.42.1** 的 `dict.txt`，按词频选择前 30,000 个纯汉字词（1–8 字，并列按码点）。jieba 的词典是 MIT 许可；上游 jieba 的 `dict.txt` 汇聚自公开语料，其项目也说明词典数据来自互联网语料并仅在 MIT 项目下提供。这里保留并随附上游许可证原文，不另行声称对上游语料拥有额外权利。
- 拼音标注由 **pypinyin 0.55.0**（`Style.NORMAL`，空格分隔音节，`ü` 归一为 `v`）在构建时生成；pypinyin 为 MIT 许可。
- 上游项目与许可文本：
  - jieba：<https://github.com/fxsjy/jieba>，Copyright (c) 2013 Sun Junyi，见 [`licenses/jieba-MIT.txt`](licenses/jieba-MIT.txt)。
  - pypinyin：<https://github.com/mozillazg/python-pinyin>，Copyright (c) 2016 mozillazg, 闲耘 &lt;hotoo.cn@gmail.com&gt;，见 [`licenses/pypinyin-MIT.txt`](licenses/pypinyin-MIT.txt)。
- 上游 jieba `dict.txt` SHA-256（生成时记录）：`7197c3211ddd98962b036cdf40324d1ea2bfaa12bd028e68faa70111a88e12a8`。

### 追加词条：原有 30,000 条的兼容扩展

`zh.t9` 共 **40,059** 条，是以下三层按顺序拼接的改编数据；前 30,000 条仍是上面的 jieba 词表及其原顺序和频次，后两层只追加、不重排。所有新词条的读音仍由 pypinyin 标注（同一版本/规则）。层间分数不可直接比较，不能把并列的层号当作词频。

- **wordfreq 中文补全层（10,000 条）**：起点为 wordfreq 3.1.1 的 `get_frequency_dict("zh", "large")`（334,609 条）。先排除已有词条 29,043 条、非纯汉字或长度不在 1–8 的 37,922 条；再保留满足 `wordfreq.chinese.simplify_chinese(word) == word` 的词（被该规范化拒绝 0 条，但这不等于剔除所有地区用字变体）。其余候选按 wordfreq 原始频率从高到低、同值按码点排序，取前 10,000 条，全部通过拼音过滤。原始频率范围约为 `4.168693834703355e-4` 至 `1.2589254117941661e-6`；它们是语料估计值，不是句子或短语出现次数，也不能与 jieba 的整数 token 频次直接相加或比较。该层是 wordfreq 数据的**改编部分**，按 **CC BY-SA 4.0** 分发；wordfreq 项目、许可及数据来源署名见下文英文 `en.t9` 的 wordfreq 条目（同样适用于本层），须保留署名、注明修改并遵守相同方式共享。
- **CC-CEDICT 问候/礼貌短语覆盖层（59 条）**：候选表 [`tools/data/t9/zh_conversational.txt`](../../tools/data/t9/zh_conversational.txt) 仅是由人工从 **CC-CEDICT** 2026-12-20 快照挑选的 108 个简体词头，逐条核对该快照；其中 59 条此前未收录而追加，其余已在前两层中。只取词头，不复制英文释义；拼音由 pypinyin 生成，**没有任何语料“短语频次”或计数**。顺序是候选表文件顺序，不是频率；manifest 明确记为 `cedict_phrases` 覆盖层。CC-CEDICT 由 MDBG 发布，社区维护，其数据以 **Creative Commons Attribution-ShareAlike 4.0 International（CC BY-SA 4.0）** 提供，完整许可见 [`licenses/CC-BY-SA-4.0.txt`](licenses/CC-BY-SA-4.0.txt)，归属与快照见 [`licenses/CC-CEDICT-NOTICE.txt`](licenses/CC-CEDICT-NOTICE.txt)。上游快照 `cedict_1_0_ts_utf-8_mdbg.txt.gz` 的 SHA-256 是 `846109d6202d3b4d5b1dbd8c642675ed5a65c5439ed84471ac55be7c2e3f8d9`，候选表 SHA-256 是 `a54804230eb8e98b151448707d18d246feb6940d0f71daf077ad09c4aeff8bd4`；构建脚本固定校验快照身份并把这层追加在最后，必须保留 CC-CEDICT 署名、注明摘选/重排修改并相同方式共享。

因此，`zh.t9` 中的 wordfreq 与 CC-CEDICT 改编部分按 CC BY-SA 4.0 分发；再分发整个 `zh.t9` 时请保留本 NOTICE、全部归属、修改说明和相关许可。原 jieba 词表与 pypinyin 标注的 MIT 声明继续有效。`manifest.json` 记录每层数量、筛选计数、哈希、阈值及 `terms`；词频来源范围和筛选逻辑是实际构建记录，不把未获得的短语计数补进去。

## 英文：`en.t9`

- 从 **wordfreq 3.1.1** 的 `top_n_list("en", 30000)` 扫描，取前 20,000 个 2–16 个小写 ASCII 字母词，保留原频次顺序。已去除标点、混合文字、数字和单字母；这是从 wordfreq 频次表提取并重新封装的**改编数据**。
- `en.t9` 按 **Creative Commons Attribution-ShareAlike 4.0 International（CC BY-SA 4.0）** 分发；再分发 `en.t9` 或其改编版本时，须保留归属、注明修改并遵守相同方式共享条款。完整法律文本见 [`licenses/CC-BY-SA-4.0.txt`](licenses/CC-BY-SA-4.0.txt)，摘要与许可链接：<https://creativecommons.org/licenses/by-sa/4.0/>。
- 以下 wordfreq 数据来源、引用及许可署名适用于 **`en.t9` 和 `zh.t9` 的 wordfreq 部分**（后者是另行筛选、重排的改编层）。数据来源：**wordfreq**，Copyright 2022 Robyn Speer；项目 <https://github.com/rspeer/wordfreq/>。wordfreq 的代码为 Apache License 2.0（随附全文 [`licenses/wordfreq-Apache-2.0.txt`](licenses/wordfreq-Apache-2.0.txt)）；其随包数据可依上述 CC BY-SA 4.0 再分发。本仓库不包含 wordfreq 代码。
- wordfreq 汇总并引用的数据来源归属：
  - **Google Books Ngrams** / Google Books Syntactic Ngrams（<https://books.google.com/ngrams>）；wordfreq 项目感谢 Ngram Viewer 作为来源并保留链接。
  - **Leeds Internet Corpus**，University of Leeds Centre for Translation Studies（<http://corpus.leeds.ac.uk/list.html>）。
  - **Wikipedia**，the free encyclopedia（<https://www.wikipedia.org>）。
  - **ParaCrawl**，a multilingual Web crawl（<https://paracrawl.eu>）。
  - **OPUS OpenSubtitles 2018**（<http://opus.nlpl.eu/OpenSubtitles.php>），数据源自 OpenSubtitles 项目（<http://www.opensubtitles.org/>）；须署名 OpenSubtitles。
  - **SUBTLEX** 词表：SUBTLEX-US、SUBTLEX-UK、SUBTLEX-CH、SUBTLEX-DE、SUBTLEX-NL，由 **Marc Brysbaert et al.** 创建（<http://crr.ugent.be/programs-data/subtitle-frequencies>）。wordfreq 说明：衍生使用须署名 SUBTLEX 作者，并明确 SUBTLEX 数据可免费获取；这些条款与署名—相同方式共享许可相近。
  - **Twitter 词频统计**：wordfreq 说明其仅包含对公开流式统计的计数，不显示或再发布 Twitter 内容。
- 引用：Robyn Speer. (2022). *rspeer/wordfreq: v3.0* (v3.0.2). Zenodo. <https://doi.org/10.5281/zenodo.7199437>。上游 `METADATA` 同时列出 SUBTLEX 等词频研究论文的引用；本文件保留作者、项目与 DOI，未将上游论文纳入仓库。

## 使用边界

- 中文 `zh.t9` 已在 §7.13 接入 `InputMethodApp` 的 `PinyinComposer`：ALPHA 中文下用户仍在数字组内手动多击选择具体拼音字母；默认查询层 [`src/core/t9_fuzzy.py`](../../src/core/t9_fuzzy.py) 的 `T9FuzzySearch` 只在已选字母串上排序，先给真实拼音精确匹配，再在前向补全或单次编辑（插/删/改一个字母）可行时补候选；它不把一个数字码直接展开成所有同码拼音，也不是语义预测、联想学习或用户词频写入。字体可绘性由 UI 的 `renderable` 谓词在最终候选上过滤，结果至多 20 条；英文 `en.t9` 仍只用于查询原型与回归。接口和边界见 [`docs/design/t9-fuzzy.md`](../../docs/design/t9-fuzzy.md)；`manifest.json` 的 `terms` 是机器可读索引，本 NOTICE 与 `licenses/` 是归属及许可文本。
- 如再分发、合并或修改词库，请同时保留本 NOTICE、相关许可证和 upstream 署名；不要删除 `en.t9` 的 CC BY-SA 许可声明。