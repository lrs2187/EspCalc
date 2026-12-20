# EspCalc 文档

这里是项目的文字资料入口。根目录的 [README](../README.md) 给出项目概览，本目录按“硬件事实 → 设计与原型 → 实测证据 → 固件操作”组织；可运行源码在 [src](../src/)，原始 EDA 工程在 [EspCalcEDA](../EspCalcEDA/)，字体资产及其自包含说明在 [design/fonts](../design/fonts/README.md)。

## 硬件

| 文档 | 内容 |
| --- | --- |
| [硬件组成与现状](hardware/board.md) | 板卡规格、各功能块器件、结构约束、已完成的 bring-up 与暂缓项。 |
| [ESP32-S3-WROOM-1-N16R8 引脚图](hardware/pinout.md) | ASCII 41 脚排列图、物理脚/脚名/网络速查、功能归类、悬空脚；依据 LCEDA 当前原理图网表逐脚核对。 |
| [GMT028-17 屏幕结构图 V1](hardware/GMT028-17结构图V1.pdf) | 金逸晨 2.8 英寸 240×320 TFT 屏幕原厂结构图（PDF）；含外形尺寸、10P FPC 与引脚定义。 |

## 软件设计基线（v0.2）

设计基线保留原编号并按主题拆成三份；基线章节标为 v0.2 属历史归档。**当前板载进度以 [Firefly UI §7.14](design/firefly-ui.md#statusbar-theme-current) 为准：2026-12-20 已部署 §7.14 Python UI（33 文件/1,340,549 B）与更新片上词库，底层为 §7.13 修复 TTF 裁剪的 `0.3.1-native-font` 固件（§7.14 未改 C/未重烧）；主机 13 套 233 项（230 通过、3 旧 Figma 参考跳过），实板 26 golden 检查点 PASS 后再次硬复位 live。** Button/TextField/InputSelect/通用 InputMethod/MessageBox/测试 Menu/Navigator/真实键盘/隐藏式状态指示/原子配色主题均接入。中文与英文同样多击选具体字母，默认从手选字母精确词频→前缀补全→一位近邻召回并过滤可绘字形（≤20）；OK/EXE 接受候选，无候选 EXE 换行，KEY8/14 整页并跟随光标，编辑器状态栏显示 Ln 绝对视觉行。词库 40,059 条但非完备，无整句语义/学习/换位纠错。§7.7–§7.13 为历史里程碑。

| 文档 | 原章节 | 内容 |
| --- | --- | --- |
| [软件架构与快应用约定](design/README.md) | 1–2 | 产品目标、MicroPython 主线、C/C++ 热点边界、PSRAM/Flash/SD 分层、FATFS 缓存、快应用包与内核 API。 |
| [键盘、模式与 T9 输入设计](design/input.md) | 3–5 | 9×6 扫描/去抖、无二极管多键策略、Toggle 锁存、统一事件、模式状态机、T9 词源；含当前已实现词库查询、实测边界及 ALPHA 数字 7 切换输入语言的实现。 |
| [实施顺序与待定事项](design/roadmap.md) | 6–7 | 从键盘到应用层的推荐顺序、当前进度说明、仍需冻结的设计决策。 |

同日另有 [Figma 按键图定义与 PCB 键位对应（当前稿）](design/keymap.md)：逐键记录 Figma `Board` 键盘框 50 个实例的主标、ALPHA/SHIFT 副标、18 个符号空位和底行占位；并按用户提供的 PCB 位号布局图绑定到 `KEY3`～`KEY52` 与实测 `ROW/COL`，附完整反查索引和[布局图原件](assets/keyboard-pcb-layout.png)。稿件仍有空位；ALPHA 字母组已用于实际输入。**当前 §7.14 已实现 ALPHA 下 KEY33 切换中/英文、Shift/Alpha 锁存及中英文数字组多击选字母；KEY8/14 新增为编辑器整页滚动键**；底部 X/Y/Z、符号副标及其余键仍未分配。

## Firefly UI 原型（已实现部分）

| 文档 | 内容 | 实现/测试 |
| --- | --- | --- |
| [Firefly UI、Splash 与 Home](design/firefly-ui.md) | 声明式节点、Button 新配色、TextField/InputSelect、通用 InputMethod/MessageBox 与导航、Home/Splash/Menu 的 Figma 坐标与色板、24 px 浅色 StatusBar、原始色原子→语义主题、真实键盘（23 个绑定键、500 ms 多击、手选中文拼音、精确/前缀/一位近邻候选、OK/EXE 接收、KEY8/14 整页跟随、Ln 行号、128 行草稿、DEL/AC/光标/保存确认）、v0.2 C 场景编译/native 布局/整帧绘制、三层字体、裁剪 TTF 流式解析/prebaked regular16、原生裁剪 mask 修复与实板部署证据；并保留历史证据、限制与预览。 | [src/firefly_ui](../src/firefly_ui/)、[t9_input.py](../src/firefly_ui/t9_input.py)、[key_input.py](../src/firefly_ui/key_input.py)、[native_scene.py](../src/firefly_ui/native_scene.py)、[fonts.py](../src/firefly_ui/fonts.py)、[prebaked.py](../src/firefly_ui/prebaked.py)、[core/t9.py](../src/core/t9.py)、[C 引擎](../native/firefly_native/)、[firefly_ttf.c](../native/firefly_native/firefly_ttf.c)、[test_native_ttf.py](../tests/test_native_ttf.py)、[test_t9_input_host.py](../tests/test_t9_input_host.py)、[preview_manual_pinyin.py](../tools/preview_manual_pinyin.py) |

当前板端（2026-12-20 §7.14 最新，[Firefly UI §7.14](design/firefly-ui.md#statusbar-theme-current)）：ESP32-S3 `ota_0` 运行 `0.3.1-native-font` 固件（§7.13 重编 `firefly-native-ttf-fix.bin` raw 1,752,160 B，SHA-256 `a3f78e79…2cc68`；§7.14 未改 C/未重烧）。§7.14 配套 Python/烘焙 UI **33 文件、1,340,549 B** 已上传回读；片上 Flash 中文 `zh.t9` 更新为 **40,059 条/1,711,088 B**，manifest 6,488 B，八件 Flash 资产共 6,146,494 B 回读一致，VFS 剩 2,674,688 B；SD 旧副本未同步。硬复位确认预烘 regular16 3755 字、SD/shared display、HOME_INTERACTIVE、23 键（含 KEY8 page_up/KEY14 page_down），实板 **26 golden 点 PASS**（含 EXE 接收候选、无候选换行、欢迎精确/漏字模糊、晚安新词、20 行翻页/边界跟随）后再硬复位 live；主机 **13 套 233 项 = 230 通过 + 3 跳过**。`_assets.py` 仍 618,059 B、SHA-256 `41a9866e…f09c`；`regular16.bin` 512,353 B。状态图标默认隐藏、仅激活项显示；中英文多击手选拼音字母，默认分层召回最多 20 条可绘候选，不是数字 T9。OK/EXE 有候选插入并清组字留编辑器；无候选 EXE 换行、OK 才保存询问；草稿最多 128 视觉行、可见6行，KEY8/14整页携光标、方向键自动最小滚动；Ln 仅编辑器显示。词库较旧30,000新增真实高频/口语但仍非完备；支持前向前缀与单次插删替，不支持换位/语义/学习。较早§7.7–§7.13快照均历史。

## T9 中英文词库（已接入手选拼音与实板回归）

[词库与模糊召回](../src/core/t9_fuzzy.py)不依赖 Firefly 渲染：§7.14 `zh.t9` 中文全拼 **40,059 条、1,711,088 B**（原 jieba 30,000 条逐项同序保留，追加 wordfreq 真实高频词和 CC-CEDICT 筛重口语补充），英文 20,000 条未变；来源/许可/覆盖缺口见 [t9-fuzzy.md](design/t9-fuzzy.md) 与 [NOTICE](../resources/t9/NOTICE.md)。三份文件现为 1,711,088 + 741,733 + manifest 6,488 B；旧总数 2,014,455 B/30,000 是历史。默认从片上 `/resources/t9/` 读取，SD 旧副本未同步。`T9FuzzySearch(lexicon).search(letters,limit=20,renderable=None,allow_fuzzy=True)` 仅接收手选字母：精确规范化拼音（频序）→前向补全（≥2字母）→一位 Levenshtein 插/删/替（≥3字母），每层去重、最后按当前字库可绘过滤；`T9Lexicon.all_entries` 等底层查询与缓存保留。`huanying` 与漏 g 的 `huanyin` 均首选欢迎，`wanan` 首选万安/晚安在列。无换位/整句语义/学习，不声称词表完整。

**键盘语言模式现状（§7.14）**：`TextKeyboard` 在 ALPHA 下按主键盘数字 `7`（`KEY33`，`ROW_5/COL_0`，不是系统菜单 `KEY7`）切换中/英文并显示当前语言状态。中文每个数字键与英文一样先多击选字母：`1 pqrs / 2 tuv / 3 wxyz / 4 ghi / 5 jkl / 6 mno / 8 abc / 9 def`；输入法只在 ALPHA 中文时接管这些字母为拼音。候选来自新片上 `zh.t9` 的默认保守模糊召回，精确优先、最多20并按可绘过滤；OK 或 EXE 有候选时上屏并清组字，无候选 EXE 换行、OK 询问保存，Back 先清组字，DEL 逐字母回退，左右选候选/无候选移光标；KEY8/KEY14整页并携带光标，Ln为当前视觉行。英文仍直接编辑拉丁文本，0 直出数字。实板证据见 [Firefly UI §7.14](design/firefly-ui.md#statusbar-theme-current)，设计说明见[输入设计](design/input.md)、[键位对应](design/keymap.md)及 [t9-fuzzy.md](design/t9-fuzzy.md)。

## 外设与射频实测

实测日期 2026-12-19，板卡为配 EspCalc 自定义 MicroPython 固件的 ESP32-S3-WROOM-1-N16R8。报告保留实跑输出、失败与修复经过、可重跑脚本和未覆盖边界。

| 文档 | 内容 | 正式自检 |
| --- | --- | --- |
| [外设实测总览与运行方法](testing/README.md) | 总表、串口/固件环境、runner 用法、凭证注入方式、文件索引；另列最新新 StatusBar/配色 UI 实板回归、Flash 资产迁移时快照，以及历史 v0.3 字体/总线和 v0.2 的真实板端回归与耗时。 | `tests/board_runner.py` |
| [T9 中英文词库原型与语言切换规划（历史 SD 实测）](testing/firefly-t9-lexicon.md) | F9L1/Figma ALPHA 码表、来源许可、查询接口/内存、SD 部署、早期 cold/warm 与逻辑读统计、内部 Flash 对照；当前 Flash 部署改见新报告。 | [`test_t9_lexicon.py`](../tests/test_t9_lexicon.py)（主机）、[`test_t9_onboard.py`](../tests/test_t9_onboard.py)（实板，已更新默认断言） |
| [实板存储占用清单：内部 VFS 与 SD 卡（初版只读实测）](testing/storage-inventory.md) | 16 MiB Flash 分区账、VFS 32 文件的逐项字节与分类、初版 SD 7 文件（只有 Regular）、statvfs 容量/文件系统开销、保留的回退资产与未删除边界。 | [`board_runner.py`](../tests/board_runner.py) 运行只读探针；脚本与原始输出在本地忽略目录，报告 §6 说明 |
| [SD 完整 EspCalc Sans 三字重与 VFS 数学字体容量](testing/sd-full-fonts.md) | 补齐 Medium/Bold，三份完整 TTF 的大小/哈希/回读，SD 前后 statvfs，当前 VFS 4.57 MiB 可容纳数学字体的量级、TTC/CFF 与授权/排版边界。 | [`deploy_sd_fonts.py`](../tools/deploy_sd_fonts.py)（哈希一致跳过、整文件回读）；原始日志在忽略目录 |
| [Firefly 20 px 图标清晰度修正（上一状态栏里程碑快照）](testing/firefly-icon-sharpness.md) | 原始覆盖率发灰量化、4× 覆盖估计与对比度端点拉伸、不改变字号/几何、逐图标 alpha 改善、主机 13+90 与实板新黄金。 | [`build_ui_assets.py`](../tools/build_ui_assets.py)、[`test_ui_host.py`](../tests/test_ui_host.py)、[`test_native_render.py`](../tests/test_native_render.py) |
| [Firefly 裁剪字体、图标与 T9 迁入片上 Flash](testing/firefly-v0.3.1-flash-assets.md) | 八资产 SHA、FontTools 裁剪/精简、VFS 容量账目、Flash 优先和 SD 后备、三字重/图标原生对照、实板回归与新耗时边界。 | [`test_flash_resource_defaults.py`](../tests/test_flash_resource_defaults.py)、[`test_flash_assets_onboard.py`](../tests/test_flash_assets_onboard.py)、[`build_flash_fonts.py`](../tools/build_flash_fonts.py)、[`deploy_flash_assets.py`](../tools/deploy_flash_assets.py) |
| [Firefly v0.3.1 图标、TTF 与新版 Home 修复（迁入 Flash 前快照）](testing/firefly-v0.3.1-icon-fix.md) | 实机快应用缺笔的烘焙根因、统一官方 Regular 20 px、最新 Figma regular16/28 px 布局、C 带孔轮廓修复、Fluent MIT、VFS 0.96 MiB 清点、最终实板回归。 | [`test_native_ttf.py`](../tests/test_native_ttf.py)、[`test_prebaked_onboard.py`](../tests/test_prebaked_onboard.py)、[`test_native_render.py`](../tests/test_native_render.py) |
| [Firefly v0.3.0 字体上板与性能报告（历史）](testing/firefly-v0.3-fonts.md) | 共用 SPI3、完整 TTF 流式内核、Flash 预烘、三层路由/回退、当时 ESP32-S3 哈希/冷热耗时、错误修复与保留备份。 | [`test_prebaked_onboard.py`](../tests/test_prebaked_onboard.py) |
| [Firefly v0.2 上板记录](testing/firefly-v0.2-onboard.md) | OTA 槽切换与重试、旧 UI/槽备份、自动启动、真实 MicroPython 五个黄金哈希、实板耗时与未覆盖边界。 | [`test_native_render.py`](../tests/test_native_render.py) |
| [ST7789 屏幕](testing/display.md) | SPI、初始化、反相问题、四色目视结果和限制。 | [`test_display.py`](../tests/test_display.py) |
| [microSD](testing/sd.md) | SPI3/slot=2、容量、64 KiB 写入/重挂/逐字节校验、deinit 经验。 | [`test_sd.py`](../tests/test_sd.py) |
| [PCF8563 RTC](testing/rtc.md) | I2C、ACK/走时、连锡排查、VL/无效 BCD 自动初始化、精度边界。 | [`test_rtc.py`](../tests/test_rtc.py) |
| [键盘矩阵](testing/keyboard.md) | 扫描方法与判读、KEY1–52/行列映射、分轮实测、50/50 键覆盖与限制。 | [`test_keyboard.py`](../tests/test_keyboard.py) |
| [Wi‑Fi 与 BLE](testing/wireless.md) | 芯片/固件能力、Wi‑Fi 扫描、百度联网 11/11 与旧端点对比、多站点探针、BLE 广播调用及未测项。 | [`test_wifi.py`](../tests/test_wifi.py)、[`test_wifi_link.py`](../tests/test_wifi_link.py)、[`test_ble.py`](../tests/test_ble.py) |

界面/渲染的主机与板上专项测试见 [Firefly UI §7–8](design/firefly-ui.md#verification)，T9 资产/查询的主机与实板证据见 [T9 报告](testing/firefly-t9-lexicon.md)，不在上表外设 bring-up 的通过范围内。

## 固件与资产说明

- [MicroPython 固件](firmware.md)：版本/工具链、带 Firefly native 模块的产物/哈希、16 MB Flash + Octal PSRAM 配置、OTA 验证和烧录命令。v0.0/v0.1.0 的产物与记录为历史；**当前（§7.14）** `ota_0` 运行 `0.3.1-native-font` 的 `build/ui-deploy-work/firmware-native-ttf-fix.bin`（raw 1,752,160 B，SHA-256 `a3f78e79…2cc68`；OTA padded SHA-256 `b16e47bf…0974d7`），修复 `firefly_ttf.c` 裁剪 mask；§7.14 未重烧固件，只更新 Python UI **33 文件/1,340,549 B**（含 `regular16.bin` 512,353 B）及片上 Flash 词库（zh 40,059 条/1,711,088 B 等 8 件），回读一致并实板 26 黄金检查点通过后 live。此前 §7.9 控件镜像 `firmware-native-controls.bin` 与 v0.3.1 旧版为历史。二进制被 Git 忽略，本地由哈希清单核对。
- [EspCalc Sans 字体](../design/fonts/README.md)：合并规则、三档字重、来源与 OFL、验证证据、安装说明和打包文件。字体 README 随字体 ZIP 一并分发，因此仍放在资产目录。
- Fluent 图标字体：[官方固定字号 Regular](../fonts/FluentSystemIcons-Regular.ttf)用于生成当前 5 个 20 px 烘焙图标（alpha 再经 4× 覆盖估计与对比度拉伸），`FluentSystemIcons-Resizable.ttf` 保留但不再用于生成。Fluent System Icons 为 **MIT License, Copyright (c) 2020 Microsoft Corporation**，正文随字体保存在 [`fonts/FluentSystemIcons-LICENSE.txt`](../fonts/FluentSystemIcons-LICENSE.txt)；详见 [v0.3.1 报告](testing/firefly-v0.3.1-icon-fix.md)。
- [UI 烘焙 Logo 输入](../design/ui/assets/logo-256.png)：从 Figma 导出参考整理并独立保留的可追踪输入；`design/ui/references/`、`design/ui/previews/`、打包 ZIP 和日志不进入版本控制。
- [EspCalcEDA 工程格式说明](../EspCalcEDA/eprj3-intro.md)：嘉立创 EDA 专业版文件夹工程各文件的格式说明，随原始 EDA 工程保留。

新增或移动资料时，请同步更新根 [README](../README.md)、本索引与受影响链接；测试结论与证据放在 `testing/`，不要只改概述而遗漏限制条件。
