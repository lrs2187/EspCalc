# Firefly 裁剪字体、图标与 T9 词库片上 Flash 试验

日期：2026-12-20。结论：8 个资源文件已写入内部 VFS，Python 默认从片上 Flash 读取裁剪字体和 T9；实板回归通过。固件仍是 `0.3.1-native-font`，本次没有重烧固件。

> **后续更新（历史续记）**：实板反馈 20 px 图标仍略发虚后，先仅重新生成了 `_assets.py` 的五个图标 mask（4× 覆盖估计 + 有限对比度拉伸），不改字号/几何、文字、八个 Flash 资源或固件，当时 UI 为 22 文件/892,805 B、`_assets.py` 375,544 B（SHA-256 `6b92e06f…814f`）、Home `da476a…26a7`，详见 [20 px 图标清晰度修正报告](firefly-icon-sharpness.md)。**当前（2026-12-20 更晚）**已部署按 Figma 重做的 24 px 浅色 StatusBar 与原始 sRGB 原子→语义主题配色：UI **23 文件/914,568 B**、`_assets.py` 383,447 B（SHA-256 `4980e771…fe7e`）、新增 `palette.py`，逐文件回读后硬件复位，实板新五黄金（Home `001bea47…71bc`、初始焦点 `97a88549…bd17`）与焦点回归 PASS，详见 [Firefly UI §7.7](../design/firefly-ui.md#statusbar-theme-current)。两轮都未改固件或八个 Flash 资源；VFS used 6,803,456 B / free 4,796,416 B 为迁移时测量、本轮未重测。下文第1–6节保留迁移当时快照；本页旧 UI 字节数、102 项计数、旧图标/Home 帧哈希均非当前值。

## 1. 最终资源布局

| VFS 路径 | 大小 (B) | SHA-256 |
|---|---:|---|
| `/resources/fonts/EspCalcSans-Regular.ttf` | 1,227,840 | `0d8ce8fa9b7463a30c469c291eaa3afc83495fe95d4612151734d487e1a59f6c` |
| `/resources/fonts/EspCalcSans-Medium.ttf` | 1,227,120 | `44a55ce9cf999457bdd71fb4d9815121d4c47e148e7b7cf6781ec4bfbc0f4475` |
| `/resources/fonts/EspCalcSans-Bold.ttf` | 1,226,496 | `08f02c0261d42fbef3a1753aa492d30d1efa855d5038897e4700e4e1f2c0a8fc` |
| `/resources/fonts/manifest.json` | 3,645 | `68cfe378ab6c32406f1ec5d01223c9007159d6dada56380dff33836fe50db7c9` |
| `/resources/icons/FluentSystemIcons-Regular.ttf` | 2,084 | `b0e091ab43eb99c5649e731f51e8cd9ac7305a4b8c559a9b7bbe6a9063ac51d2` |
| `/resources/t9/zh.t9` | 1,269,978 | `4edc0fd5783aad9f5527924cb6a6cefe499faea9d467d3fd6ca8315e142bc152` |
| `/resources/t9/en.t9` | 741,733 | `2de1ebac9716c9303fefc5600d631f946dab3a4610de013c6ef14e8c837589b9` |
| `/resources/t9/manifest.json` | 2,744 | `df8e76d79fdb7f115167ef44114ff66a0e2314774c803dc9a3f5e6a38b9b3130` |

8 文件合计 5,701,640 B，整文件写入后逐文件回读 SHA-256 一致。主文本字库与 T9 的核心数据共 5,697,995 B。

### 1.1 数据来源和可重建性

- `tools/build_flash_fonts.py` 从仓库原始三字重 EspCalcSans 生成裁剪 TTF，依赖 FontTools 4.69.1（`tools/requirements-flash-fonts.txt`）。覆盖 Basic Latin、Latin-1、希腊字母、标点、货币/数学/箭头/框线/几何/杂项符号、CJK 标点、全角与 GB2312 一级 3,755 汉字；不含二级汉字、假名等。三份各 5,032 glyph / 5,034 映射；保留原字体度量与 glyf，去掉 kern/shaping 表。源文件未修改。
- T9 仍由先前 `tools/build_t9_lexicons.py` 的可校验产物原样迁入；中文 30,000 词、英文 20,000 词和 Figma ALPHA 组码表不变。此步未改输入层，也没有接入数字 7 切换。
- 图标 Flash 字体只保留五个官方 20 px 字形（`arrow_right=F181`、`calculator=F20A`、`apps=F133`、`apps_list=F8CB`、`settings=F6A9`），用于 native TTF 解析验证；当前 Home 仍绘制经校对的 `_assets.py` 烘焙 mask，未切到 TTF 图标路径。这些八件 Flash 资产在后续图标清晰度修正中完全未改。
- `tools/deploy_flash_assets.py` 只写上述 `/resources/` 八个文件，不写固件、SD 或 Python UI；默认通过 COM4 的 raw REPL，按板端 SHA-256 与长度跳过完全相同的文件。写前有 `--dry-run` 计划。

## 2. Flash 容量变化

内部 VFS 是 16 MiB Flash 中 `0x4f0000` 到末尾的 11,599,872 B MicroPython 文件系统；不是 RAM，也不是整片可用 Flash。完整约 10.7 MB 的 TTF 和原先 T9 在 SD 上，不计入这里的占用。

| 状态 | used | free | 说明 |
|---|---:|---:|---|
| 写资源前（最终 v0.3.1 UI） | 1,007,616 B = 0.9609375 MiB，8.69% | 10,592,256 B = 10.1015625 MiB | 24 个普通文件 891,782 B + 元数据 |
| 写入 8 资源后 | 6,803,456 B = 6.48828125 MiB，58.65% | 4,796,416 B = 4.57421875 MiB | 增量 5,795,840 B（资产 5,701,640 + 元数据 94,200） |

`statvfs("/")` 从 `(4096,4096,2832,2586,2586,…)` 变为 `(4096,4096,2832,1171,1171,…)`。`bfree/free` 的单位是 4096 B 块。当前仍有约 4.57 MiB 余量；不需要为了本次试验删旧预烘资产或改分区表。

## 3. Python 接入与缺省回退

- `src/firefly_ui/fonts.py`：`TTF_DIR="/resources/fonts"`，`SD_TTF_DIR="/sd/fonts"`，`ICON_TTF_PATH="/resources/icons/FluentSystemIcons-Regular.ttf"`。`src/main.py` 先尝试 `install_ttf_fonts(FLASH_TTF_DIR)`，只有 faces 为空或失败才尝试 SD 完整 Regular。`FIREFLY_FONT_RUNTIME … source=flash_trimmed` 标识成功来源。
- 默认成功时启动不读取 SD 字体文件；sd 卡上的完整字体和 T9 均保留作后备。预烘资产仍最优先；`regular14.bin` 的 3,755 汉字和 `_assets.py` 烘焙基础字符不会因为装裁剪 TTF 而变。因此不是“所有文字都只能走裁剪 TTF”。
- `src/core/t9.py`：新增 `/resources/t9` 常量和 `default_resource_dir()`；`load_lexicon(None)` 默认存在 zh.t9 就走 Flash，否则查 SD。显式 `base_dir` 可绕过。坏 Flash 资产不自动吞错切换；调用方可显式使用 `T9_SD_RESOURCE_DIR`。T9 API 其余未改。
- 已写资源的 Medium/Bold 本次只做 native glyph 对照，没有启用为当前 UI 字体；当前装的是 Regular 单面。图标 TTF 也是已写入并验证的低层资源，不是当前 Home 的绘制来源。

## 4. 主机验证

- **当前（清晰度修正后）**：真实 C 引擎 13 项通过（`build/v03_work/icon-sharp-host-engine.log`）；其余测试 90 项通过、3 项跳过（`build/v03_work/icon-sharp-host-rest.log`），合计 103 项。下面两条是迁移当时的主机快照。
- 生成器重复生成哈希一致；三字重对照原字体：全部 glyph 结构/栅格校验 `validate_all` 通过，各 352 个样本（ASCII/符号/希腊/CJK × 14/16/24/32 px）与原字体 tuple 逐字节相同，mismatch 0；裁剪掉日文假名是有意边界。图标原/裁剪字体 5 cp × 5 px（16/20/24/32/64）mask 全等。
- `python tests/test_native_engine_host.py`：13 项通过，0.524 s，日志 `build/flash_work/host-engine-flash-default.log`。
- 加入新的 `tests.test_flash_resource_defaults` 后，其余 UI/字体/键盘/RTC/预烘/T9 共 89 项通过、3 项跳过（旧 Figma 参考门），1.403 s，日志 `build/flash_work/host-rest-flash-default-final.log`。总计 102 项。

## 5. 实板上板与回归

- **图标清晰度里程碑（历史，其后已部署新 UI）**：只重传 Python UI 22 文件 **892,805 B**（`DEPLOY_HASH_VERIFIED files=22`，日志 `build/v03_work/deploy-icon-sharpening.log`）；`boot-icon-sharpening.log` 与 `verify-icon-sharpening-native.log`、`verify-icon-sharp-asset.log` 为该里程碑证据。下表是迁移当时的记录；详情见 [清晰度修正报告](firefly-icon-sharpness.md)；最新新 StatusBar/配色部署见 [Firefly UI §7.7](../design/firefly-ui.md#statusbar-theme-current)。
- 迁移当时：固件镜像和 OTA 槽没有更换；只上传 Python UI 22 文件 892,664 B（`DEPLOY_HASH_VERIFIED files=22`），日志 `build/flash_work/deploy-ui-flash-first.log`。之后实板测试由 `tests/board_runner.py` 执行：

| 项目 | 结果 / 证据 |
|---|---|
| 冷启动 | `TTF_FONT_READY … file=/resources/fonts/EspCalcSans-Regular.ttf bytes=1227840 glyphs=5032 sizes=14,16,24,32`；`source=flash_trimmed`；Splash 20 ms，upload 128 ms，Home 下一帧 343 ms，boot-to-next 4058 ms，RESULT PASS，键盘 READY。日志 `build/flash_work/boot-flash-first.log`。 |
| native 整帧回归 | 五黄金帧、裁剪/布局原语 parity、焦点与计数器全部通过；日志 `build/flash_work/verify-flash-native-render.log`。 |
| 预烘回归/后备 | 纯 Flash 五字帧 SHA `fdc388…` 未变；混合 TTF 帧 SHA `2165bc…` 未变；无 SD 时纯 Flash 与预烘仍可用；测试后可显式切回 `/sd/fonts` 的 34,328 glyph 完整字体，再恢复 Flash；日志 `build/flash_work/verify-flash-prebaked.log`。 |
| T9 实板 | 默认载入 `/resources/t9`；中文全拼、英文全拼、中文首字母的查询/翻页/容错/热缓存全部 PASS；日志 `build/flash_work/verify-flash-t9.log`。 |
| 新增资源直读 | `tests/test_flash_assets_onboard.py`：直接打开 `/resources/fonts/*.ttf` 和图标 TTF，三字重与图标每个样本 dims/advance/len/mask SHA 均与主机一致；全通过，日志 `build/flash_work/verify-flash-assets-onboard.log`。 |
| 符号/希腊样本走 Python runtime | Box 内 `Aα√─阿é`，regular24，320×240 冷渲染 SHA `b2349836632fddeeafbeb4d84df9ba1993b58ffacd5b405088d567a901f73ea3`；冷 194,655 µs，7 次热中位 21,736 µs；缓存热后 native 字体读计数冻结。只证明样本可用，不是 Home 性能。 |

### 5.1 当次性能（ESP32-S3 实板，原始 tick 换算，未做统计保证）

| 动作 | 当次实测 |
|---|---|
| T9 `zh.full` 打开 / 缓存热查询中位 | 1,367,134 µs / 934 µs（7 次 817–1,519 µs） |
| T9 `en.full` 打开 / 热查询中位 | 1,428,725 µs / 555 µs（542–1,104 µs） |
| T9 `zh.initial` 打开 / 热查询中位 | 779,428 µs / 403 µs（390–1,198 µs） |

和早先 SD 上三本打开约 2.97 / 3.05 / 1.08 s 相比，本次 Flash 打开约快 2.17 / 2.14 / 1.39 倍；冷查询只读几块，也更快。热查询样本有波动，历史 SD zh.full 中位 847 µs，因此不声称热查询必然全面变快。

预烘五项（`汉语言文学`）纯 Flash 帧冷约 32.5 ms；混合 17 个 TTF 字形帧冷 730,150 µs、单次热 119,280 µs。相较此前 SD 冷 1.43–1.57 s 有下降，但仍远非流畅整页；热样本偶见 GC 尖峰，不报保证值。本次未重写栅格或光栅缓存策略，也未测全程不卡顿。

## 6. 备份、回退和未完成范围

- 清晰度修正部署前又备份了 `build/v03_work/ui-v0.3.1-before-icon-sharpening`（`BACKUP_OK files=24 bytes=893313`；日志 `build/v03_work/backup-before-icon-sharpening.log`），当前生效的 `_assets.py` 为新哈希；`/resources/` 八资产仍是原文中的版本。
- 写前 UI 备份 `build/v03_work/ui-v0.3.1-before-flash-assets`（24 文件 891,782 B）；更早 v0.2/v0.3.0/v0.3.1 前次备份仍在。Flash 旧布局实际增量写，不覆盖备份区域以外的资源。
- 回退不要求动固件：保留新 UI 时，可显式用 SD 全字体（缺 Flash 文件时 main 自动回退）或 `T9_SD_RESOURCE_DIR`；需要旧应用则必须固件与 UI 配套回滚。当前板仍运行 v0.3.1-native-font、`ota_0`。
- 未接入完整输入法、数字 7 切换、图标 TTF 运行时替换、所有 Unicode/二级汉字、bold/medium UI 或动态热更新。Flash 的容量结论仅针对本次 8 个资产，不代表可无限增加。

证据目录：`build/flash_work/`（日志、生成/部署脚本和 host reference）；报告以原始实板日志为准。
