# EspCalc

EspCalc 是一台自制 **ESP32-S3 彩屏科学计算器**：2.8 英寸彩屏、50 键矩阵、microSD、PCF8563 RTC，并带 2.4 GHz Wi‑Fi 与 Bluetooth LE。目标是用 MicroPython 做可扩展的“快应用”平台——向 SD 卡添加程序即可新增应用，同时提供中文 T9 拼音输入、科学计算与设置菜单。

> 当前阶段（2026-12-20 §7.14 最新）：硬件 bring-up 与 **Firefly UI** 已实现，板端自动显示 **Splash → Home → 测试主菜单 → 通用输入法/消息框**。板载仍运行 §7.13 重编确认的 `0.3.1-native-font` C 固件（裁剪 mask 紧 packed 修复，§7.14 无 C 改动、未重烧），其上已部署 §7.14 Python UI **33 文件/1,340,549 B**（逐文件回读一致）和新片上 Flash 中文词库，硬复位确认 `OTA_BOOT`、字体/预烘、SD/shared display、`HOME_INTERACTIVE`、23 键就绪；实板 **26 个 golden 检查点 + 白盒字库/键映射 PASS** 后再次恢复 live（[Firefly UI §7.14](docs/design/firefly-ui.md#statusbar-theme-current)）。**本轮新增**：① OK 与 EXE 在有候选时都把高亮候选插到光标处并留在编辑器；无候选时 EXE 仍换行、OK 询问保存退出；② KEY8/KEY14 在输入编辑器整页上下滚动（可见 6 行、草稿最多 128 视觉行），携带光标并在编辑/方向移动时自动跟随；③ 编辑器状态栏在中英文指示左侧显示 `Ln` 当前光标的绝对视觉行号（显式/软换行都计，Home/Menu/MessageBox 不显示）；④ 词库从 30,000 扩至 **40,059 条**（旧条目原顺序保留），默认手选拼音先精确词频、再前向补全（≥2 字母）、最后一位 Levenshtein 近邻（≥3 字母），最多 20 条并过滤不可绘字形；`huanying`（欢迎）与漏 g 的 `huanyin` 都首选欢迎，选原因时显示 `yuan’yin`。Home 状态栏为 Figma 24 px 浅色带，原子 sRGB→语义 Theme；RTC 仍 voltage-low 只显示 `--:--`。不是完整 IME：无整句语义联想、词频学习、换位纠错，词库仍非完备；计算器/快应用加载器/统一键盘事件层等依旧未实现。
>
> **最新验证（2026-12-20 §7.14）**：主机 **13 套执行 233 项 = 230 通过 + 3 旧 Figma 参考跳过**，真实 C 主机与纯 Python 整帧逐字节一致；实板 `verify-board-editor-fuzzy.log` 为 **26 golden 点 PASS**（EXE 接收 ni→尼与漏字 huanyin→欢迎、EXE 无候选换行 Ln2、新词 wanan→万安/晚安，20 行草稿翻页/跟随加退格/上下边界），另有原生 backend、键映射 23、预烘 regular16 白盒检查；随后硬复位恢复 live。测试由 raw REPL 自动注入物理 `KEY_ROLES`/白盒 Runtime 驱动，不是人手实按、照片或性能承诺。设计/限制见 [§7.14](docs/design/firefly-ui.md#statusbar-theme-current) 与 [词库模糊匹配](docs/design/t9-fuzzy.md)。
>
> 同日 **Firefly v0.2** 将布局与整帧 RGB565 绘制移入 C 引擎。真实板端回归已通过：C 布局与参考一致，五个 Splash/Home/时钟黄金哈希与主机相符；v0.2 已写入 `ota_1` 并确认运行，配套 UI 上传校验通过。自动启动日志中 Splash 渲染样本从 v0.1 的 108 ms 降到 15 ms，但 Home 整帧仍约 0.26–0.33 s，不能宣称通用流畅帧率；详见[实板上板记录](docs/testing/firefly-v0.2-onboard.md)。下面未标注版本的板端实测与耗时属于 v0.1.0。
>
> **此前资源里程碑（历史）**：v0.3.1 完成裁剪字体、图标与 T9 迁入片上 Flash；§7.9 的 `firefly-native-controls.bin`（1,752,080 B）与 §7.11 的 31 文件/1,208,519 B UI 已被 §7.13 取代。当前板载固件为 `firmware-native-ttf-fix.bin`（raw 1,752,160 B，SHA-256 `a3f78e7994e372b081360437be207a7cdf7d80e828c6deda13f1a9150582cc68`），§7.14 当前 UI 33 文件/1,340,549 B（`_assets.py` 618,059 B、SHA-256 `41a9866e…f09c`），§7.13 的 32 文件/1,316,897 B 已被取代；预烘表切换为新 `regular16.bin`（3,755 个 GB2312 一级汉字，512,353 B），旧 `regular14.bin` 已从板上删除。片上 Flash 字体、图标与 T9 仍共八资源，§7.14 更新 zh.t9/manifest 后实测共 6,146,494 B、VFS 剩 2,674,688 B（较早 5,701,640 B 为历史快照）；完整 Regular/Medium/Bold TTF 仍在 SD `/sd/fonts/`，运行时自动回退只用 Regular。详见 [Firefly UI §7.13](docs/design/firefly-ui.md#statusbar-theme-current)、[固件说明](docs/firmware.md)与 [Flash 资产迁移报告](docs/testing/firefly-v0.3.1-flash-assets.md)。
>
> **片上 T9 词库（已接入输入法）**：默认从片上 Flash `/resources/t9/` 读取。§7.14 中文全拼扩至 **40,059 条、1,711,088 B**（SHA-256 `0771ffb001443c49c0972a33d115c94fa550e97f507e7dd2f932d802da40b41`），旧 30,000 条逐项保留同序并追加 wordfreq 真实高频词与口语补充，manifest 6,488 B；`en.t9` 未变。来源/许可/覆盖缺口见 [t9-fuzzy.md](docs/design/t9-fuzzy.md)。`TextKeyboard` 在 ALPHA 下按主键盘数字 7（`KEY33`）切中/英文；中文与英文同样多击手选字母，`PinyinComposer` 默认用 `T9FuzzySearch` 分层召回、按当前字库过滤到 ≤20，选中后由 OK 或 EXE 上屏。SD 上的旧词库副本未同步，默认成功路径为已更新的片上 Flash；资产程序与实板证据见 [Firefly UI §7.14](docs/design/firefly-ui.md#statusbar-theme-current)。

## 当前进展

- **硬件**：ESP32-S3-WROOM-1-N16R8 主控已点亮；原理图、PCB 与工程文件在 [EspCalcEDA](EspCalcEDA/)。详见[硬件组成](docs/hardware/board.md)与[引脚图](docs/hardware/pinout.md)。
- **固件**：MicroPython v1.29.0 专用固件已实际烧录。当前 `ota_0` 运行的仍是 `0.3.1-native-font` §7.13 重编固件（§7.14 只改 Python UI/词库，未重烧） `build/ui-deploy-work/firmware-native-ttf-fix.bin`（raw 1,752,160 B，SHA-256 `a3f78e7994e372b081360437be207a7cdf7d80e828c6deda13f1a9150582cc68`；OTA 块对齐 padded SHA-256 `b16e47bfd9df7d6acb4a472ff15459a10b27052da553e2f8e27929633f0974d7`），修复 `firefly_ttf.c` 裁剪字形 mask 的紧 packed 行跨度；写入非活动槽、428 块回读一致、切槽硬复位后 `OTA_BOOT confirmed`。此前 §7.9 的控件固件 `firmware-native-controls.bin`（raw 1,752,080 B，SHA-256 `db8c8fa8…9fc35`）与旧 UI 备份保留在 `build/ui-deploy-work/` 为历史。详见[固件说明](docs/firmware.md)与 [Firefly UI §7.9–§7.14](docs/design/firefly-ui.md#statusbar-theme-current)。
- **外设验证**：ST7789、TF-01A SD、PCF8563 RTC、50 键矩阵均有实物测试；Wi‑Fi 做过扫描和公网 HTTP 实测，BLE 只做到控制器启动与广播调用。结果与边界见[外设实测总览](docs/testing/README.md)。
- **UI 原型**：`src/` 有声明式节点、布局/绘制、逻辑焦点 Runtime、Navigator 返回栈、ST7789 适配、RTC 读取，以及 Splash、Home、测试 Menu、通用 InputMethod 与 MessageBox 页面。**最新板载 §7.14**（33 文件/1,340,549 B）：Button 新配色、TextField/InputSelect 保持 §7.13；23 个物理键/23 种逻辑角色。默认状态只显示返回组/页名/时钟，Shift/Alpha 激活才显示中英与 alpha 图标。中文 Alpha 与英文相同多击选具体字母（如 `ni`=6×2、4×3），默认精确词频→前向补全→一位近邻，最多 20 条可绘候选；`ni` 是精确同音（含妳）后接前缀，`nihao` 首选你好，`huanying`/漏 g 的 `huanyin` 首选欢迎。OK 或 EXE 有候选都插入并清组字留在编辑器，无候选 EXE 才换行/OK 才保存询问；Back 只清组字不脏，dirty 返回才询问放弃；AC 询问清空保留锁存；DEL 组字退字母。可见 6 行、草稿最多 128 行，KEY8/14 整页带着光标，其它编辑/方向键自动最小滚动；状态栏 `Ln` 为光标绝对视觉行，仅编辑器显示。字段页 Label 为 PageName（默认测试），对话框固定消息，父提示动态。无选区、文字整句语义联想/学习、撤销剪贴板；计算器/设置等仍占位。详见 [Firefly UI §7.14](docs/design/firefly-ui.md#statusbar-theme-current)。
- **Figma 键面稿与实物键位**：Figma `Board` 键盘框的 50 个实例已按用户提供的 PCB 位号布局图逐一绑定到 `KEY3`～`KEY52` 及实测 `ROW/COL`。例如上排依次是 `KEY3/4/5/7/8`，`KEY11`、`KEY6` 夹在两排之间分任 Left、Right；主键盘 `KEY33`～`KEY52` 按 Figma 的 4×5 顺序保留 DEL、AC、`×/%`、`÷/Abs`、`EXE/≈` 等面标。当前主标、ALPHA/SHIFT 副标、18 个符号空位、完整索引与取证方法见 [Figma 按键图定义与 PCB 键位对应](docs/design/keymap.md)。它仍是设计草稿：符号空位未填，7 的 ALPHA 槽未印字。§7.13 已实现 ALPHA 下数字 7 切换中/英文、Shift/Alpha 锁存，以及数字 1–6/8/9 在英文和中文的手动多击；底部 X/Y/Z、符号副标与其余键未分配。§7.13 以 21 键实板 Runtime 注入验证键盘逻辑；§7.14 映射扩为 23 键（KEY8/14 为编辑器翻页）并将真实手选拼音/EXE/翻页/Ln/模糊词库上板验证（自动注入非机械手实录）。
- **软件设计基线**：已写[软件架构与快应用约定](docs/design/README.md)、[键盘与 T9 输入设计](docs/design/input.md)、[词库模糊匹配设计](docs/design/t9-fuzzy.md)和[实施顺序](docs/design/roadmap.md)；这些文档保留 v0.2 基线并新增当前实现边界。§7.14 通用 InputMethod 已接入真实 `TextKeyboard` 与 `PinyinComposer`（别名 T9Composer）：英文和中文都多击手选具体字母，真实片上词库分层召回，OK/EXE 接收候选，支持光标/翻页/Ln/保存与放弃确认。仍没有长按、连发、完整符号键、字符选区、换位纠错、整句语义联想或学习、统一键盘事件层；计算器、外设服务与加载器仍未实现。
- **字体**：已生成可安装的 [EspCalc Sans](design/fonts/README.md)（Regular / Medium / Bold）。运行时优先用最新 `_assets.py` 的烘焙 regular16/20/24/32 与 bold14，其次 `regular16.bin` 的 3,755 个 GB2312 一级汉字（FFP1 packed，512,353 B，SHA-256 `cb01867020664bd0d729d0e1aa5daea89cbe18281b0448343311063426c19112`）；未预烘字符由片上 `/resources/fonts/EspCalcSans-Regular.ttf` 裁剪字体（5,032 glyph，1,227,840 B）经 native 按需解析，Flash 字体缺失时回退 SD `/sd/fonts/EspCalcSans-Regular.ttf` 完整字体。`_assets.py` 618,059 B、SHA-256 `41a9866e…f09c`，含 20 px 按钮图标 7 个（含 cancel/check）、16 px 状态栏图标 3 个与 `bold14`；动态 TTF 仍只装 Regular。§7.13 修复 C 栅格器裁剪后 mask 的紧 packed 行跨度，导致 `尼` 等被裁边字形错乱的根因；`tools/build_prebaked_han16.py` 可重建/校验预烘表，`tools/build_ui_assets.py` 重建烘焙，Flash 三字重/图标/T9 与 SD 字体工具保持原有入口。完整 TTF 授权为 MIT/OFL，详见 [EspCalc Sans](design/fonts/README.md) 与 [`fonts/FluentSystemIcons-LICENSE.txt`](fonts/FluentSystemIcons-LICENSE.txt)。早期 fixed 图标与 `regular14.bin` 快照只作历史。
- **暂缓项**：电源插头焊盘损坏，电池电量 ADC 与充电相关实测暂缓，待后续修订 PCB 再继续；现有结果不把电池或充电当作已验证功能。

## 仓库结构

```text
EspCalc/
├── README.md                      # 本页：概述、结构与入口
├── .gitignore                     # 缓存/生成物/本地凭证与参考图规则
├── docs/
│   ├── README.md                  # 全部项目文档索引
│   ├── hardware/                  # 硬件组成与 41 脚引脚图
│   ├── design/                    # 软件架构基线、输入设计、路线图、Firefly UI
│   ├── testing/                   # 外设/射频测试报告与运行方式
│   └── firmware.md                # 固件产物、源配置、烧录和实机验证
├── src/                           # 板端与主机共用应用源码
│   ├── main.py                    # 入口：OTA 确认 → Splash → 保持 ≥1000 ms → Home
│   ├── core/                      # ST7789/ST7789+SD共享SPI、PCF8563 RTC、键盘矩阵扫描
│   ├── firefly_ui/                # 节点/布局/渲染、Theme/Navigator、TextField/InputSelect、InputMethod/MessageBox、StatusBar
│   └── mini_apps/                 # Splash/Home/Menu，以及页面对象与 InputMethod/MessageBox 适配
├── native/firefly_native/         # native 布局/整帧绘制、流式TTF、共用SPI与 MicroPython 绑定
├── tools/                         # UI/预烘字体资产生成、桌面预览、串口部署与依赖
├── tests/                         # 主机 UI/字体/真实C引擎测试、外设/射频板端自检、字体/原生回归
├── firmware/board/                # 可复现的板型配置文件（镜像本身在本地忽略）
├── design/fonts/                  # EspCalc Sans 成品、来源、许可、构建/验证脚本
├── design/ui/assets/logo-256.png  # Splash Logo 的规范烘焙输入
├── fonts/                         # 用户提供的 Fluent 系统图标 TTF
└── EspCalcEDA/                    # 嘉立创 EDA 专业版原理图/PCB 工程及格式说明
```

本地生成物如 `*.bin`、`*.uf2`、`*.elf`、`*.map`、`*.log`、`*.zip`、Python 缓存/虚拟环境、`design/ui/previews/` 和 Figma 导出参考目录 `design/ui/references/` 不进入 Git；对应文件和可重建输入仍保留在工作区供当前开发。打包字体时本 README 随 TTF、OFL 和样张一起分发，因此仍放在资产目录；[EDA 格式说明](EspCalcEDA/eprj3-intro.md)同样留在工程旁。文档里的二进制产物以本地文件与 `firmware/SHA256SUMS.txt` 核对，不用版本控制保存。

## 文档入口

| 想了解什么 | 从这里开始 |
|---|---|
| 板上有哪些器件、当前做到哪 | [硬件组成与现状](docs/hardware/board.md) |
| 41 脚模组引脚 / GPIO / 原理图网络 | [引脚图与速查](docs/hardware/pinout.md) |
| 为什么用 MicroPython、快应用与存储分层 | [软件架构与快应用约定](docs/design/README.md) |
| 扫描/去抖/Toggle/模式状态机/T9 | [键盘、模式与 T9 输入设计](docs/design/input.md) |
| Figma 键盘稿的键面、对应哪个 PCB `KEYn`、哪些还空着 | [Figma 按键图定义与 PCB 键位对应](docs/design/keymap.md) |
| Firefly UI 数据流、Button/Splash/Home、native 布局/渲染与验证边界 | [Firefly UI 与原生渲染](docs/design/firefly-ui.md) |
| 下一步做什么、哪些还没决定 | [实施顺序与待定事项](docs/design/roadmap.md) |
| 屏幕、SD、RTC、键盘、Wi‑Fi/BLE 的实测结果 | [外设实测总览](docs/testing/README.md) |
| 固件怎么构建、烧录和验证 | [MicroPython 固件说明](docs/firmware.md) |
| 设计稿字体安装、来源和许可 | [EspCalc Sans](design/fonts/README.md) |
| 所有文档的导航 | [文档索引](docs/README.md) |

## 快速使用

- **电脑看 UI 预览**（无需串口或开发板；只用 Pillow 把同一 RGB565 帧缓冲存成 PNG）：

  ```powershell
  py -3 -m venv .venv
  .\.venv\Scripts\python.exe -m pip install -r .\tools\requirements-ui.txt
  .\.venv\Scripts\python.exe .\tools\preview.py splash --scale 2
  .\.venv\Scripts\python.exe .\tools\preview.py home --scale 2 --time 17:28
  .\.venv\Scripts\python.exe -m unittest discover -s .\tests -p 'test_ui_host.py' -v
  .\.venv\Scripts\python.exe -m unittest discover -s .\tests -p 'test_keyboard_host.py' -v
  .\.venv\Scripts\python.exe -m unittest discover -s .\tests -p 'test_rtc_decoder.py' -v
  ```

  默认写到被忽略的 `design/ui/previews/`；`--out` 可指定其他 PNG 路径。Home 的 `--time HH:MM` 用于固定预览时刻，省略时取主机本地时间；板上由 RTC 提供同一格式的文本。预览是主机 CPython 纯 Python 参考渲染；v0.2 板上会自动选择 `firefly_native` 的 C 布局与整帧绘制（未安装时为纯 Python 回退），`tests/test_native_render.py` 是已在实际 ESP32-S3 上通过的 v0.2 回归脚本。Figma 原参考仅本地保留，`tests/test_ui_host.py` 在参考缺失时会跳过纯像素对照，不跳过黄金屏幕/行为检查。

  **真实 C 引擎的主机对齐测试**需要 C 编译器（下面沿用本机 ESP-IDF 的 MinGW GCC 路径；其他机器换成可用的 GCC/Clang 即可）。ctypes 直接调用平台独立的 C 引擎，不经过 MicroPython 绑定：

  ```powershell
  $env:PATH = 'E:\ESP\msys64\mingw64\bin;' + $env:PATH
  $env:FIREFLY_CC = 'gcc'
  .\.venv\Scripts\python.exe .\tests\test_native_engine_host.py
  ```

  该测试自动把引擎编成被忽略的 `build/native-host/` 动态库，核对布局/裁剪/计数、原生渲染、键盘与编辑状态；不需要 Pillow 或开发板。同一套主机环境可继续运行真实 C 字体/预烘测试与 T9 词库查询/手动拼音测试：

  ```powershell
  .\.venv\Scripts\python.exe -m unittest tests.test_native_ttf tests.test_font_runtime tests.test_prebaked_font -v
     .\.venv\Scripts\python.exe -m unittest tests.test_t9_lexicon tests.test_t9_fuzzy tests.test_t9_input_host -v
   .\.venv\Scripts\python.exe tools\preview_manual_pinyin.py
   .\.venv\Scripts\python.exe tools\preview_editor_features.py
  .\.venv\Scripts\python.exe -m unittest tests.test_t9_lexicon -v
  ```

SD 完整三字重用 `tools/deploy_sd_fonts.py --dry-run` 预览、去掉 `--dry-run` 上传；它会先比整文件 SHA，精确已有文件跳过。预烘表现行 `tools/build_prebaked_han16.py --check` 校验 `regular16.bin`（旧 regular14 工具/资产仅历史）；改图标/UI 字体时运行 `tools/build_ui_assets.py` 重建 `_assets.py`。裁剪 TTF、精简图标字体与 manifest 由 `tools/build_flash_fonts.py` 生成到被忽略的 `build/flash_bundle/`（需要 FontTools）；`tools/deploy_flash_assets.py --dry-run` 预览，去掉 `--dry-run` 仅上传 `/resources/` 八件，写前校验并逐件回读 SHA。**最新主机回归（2026-12-20 §7.14）**：13 套共执行 233 项（230 通过、3 项旧 Figma 参考跳过），含真实 C 引擎 18、原生 TTF 10、预烘字体 5、T9 词库 17、模糊引擎 12、手动拼音/输入法集成 35；`_assets.py` 仍 618,059 B。图标清晰度修正的实机实测见[专项报告](docs/testing/firefly-icon-sharpness.md)。说明与限制见 [Firefly UI](docs/design/firefly-ui.md)、[Flash 资产迁移报告](docs/testing/firefly-v0.3.1-flash-assets.md)和[v0.3.1 图标修复报告](docs/testing/firefly-v0.3.1-icon-fix.md)。

**T9 词库与手动拼音**的归属说明在 [resources/t9](resources/t9/NOTICE.md)，查询层为 `src/core/t9.py`；当前默认 `/resources/t9`（Flash），缺失才用 `/sd/resources/t9`。最初 SD 实测见 [T9 词库报告](docs/testing/firefly-t9-lexicon.md)，当前 Flash 结果见 [Flash 资产迁移报告](docs/testing/firefly-v0.3.1-flash-assets.md)。主机运行 `tests.test_t9_lexicon`（17 项）、`tests.test_t9_fuzzy`（12 项，精确→补全→近邻、去重/过滤/缓存/错误）与 `tests.test_t9_input_host`（35 项，手动多击拼音、真实片上词库、欢迎/模糊和渲染）；`zh.t9` 已由 30,000 增至 40,059 条（1,711,088 B），许可/再生成见 [t9-fuzzy.md](docs/design/t9-fuzzy.md)；带 pyserial 的 IDF Python 可用 `tests/board_runner.py --timeout 120 tests/test_t9_onboard.py` 重跑只读查询。`tools/deploy_flash_assets.py` 写当前 Flash 资源；旧 `tools/deploy_t9.py --port COM4` 仅上传三个 SD 副本并核对 SHA-256，词库不由 `deploy_ui.py` 或固件上传。

- **上传已改的 Python UI 并运行（当前板载 §7.14）**：开发板正常 REPL 串口（当前为 COM4），使用带 `pyserial` 的 ESP-IDF 环境执行 `IDFPY -u tools/deploy_ui.py --port COM4`（不带 `--reset`）；上传后逐文件回读 SHA-256。**最新部署（2026-12-20 §7.14 EXE 选候选/整页滚动/Ln/扩充词库与模糊匹配）为 33 文件、1,340,549 B**，日志 `build/ui-deploy-work/deploy-editor-fuzzy-ui.log` 记录 `DEPLOY_PLAN files=33 bytes=1340549`、`DEPLOY_HASH_VERIFIED files=33`、`DEPLOY_OK`。同时 `tools/deploy_flash_assets.py --port COM4` 将中文 `zh.t9` 更新为 1,711,088 B/40,059 条并更新 manifest（八件共 6,146,494 B 回读一致，VFS 剩 2,674,688 B）；SD 旧词库副本未同步。回退备份为 `build/ui-deploy-work/ui-before-editor-fuzzy`（`BACKUP_OK files=34 bytes=1317546`）。硬复位 `build/ui-deploy-work/final-hardreset-editor-fuzzy.log`：`OTA_BOOT confirmed`、预烘 regular16 3755 字、`SD_STORAGE_READY`、`DISPLAY shared`、`HOME_INTERACTIVE 1`、23 键（含 KEY8 page_up / KEY14 page_down）就绪，`HARD_RESET_CAPTURE_OK`。真实板端 `build/ui-deploy-work/verify_board_editor_fuzzy.py` 经 `tests/board_runner.py`（RAM-only）执行：**26 golden 帧/状态检查点 PASS**（`verify-board-editor-fuzzy.log`），包括 EXE 上屏尼、再次无候选 EXE 换行 Ln2、`huanying`/漏 g `huanyin` 欢迎首选、选原因显示 `yuan’yin`、`wanan` 新词首选万安与晚安、20 行翻页/边界跟随；随后再次硬复位 live。配色仍为 11 原子/19 语义角色，C 固件/ABI 未改未重烧。完整命令、回退与边界见 [Firefly UI §7.14](docs/design/firefly-ui.md#statusbar-theme-current)。

- **固件镜像**：本地 `firmware/` 保留基础合并镜像、v0.1.0 C 原语版镜像和后续阶段归档，由 `firmware/SHA256SUMS.txt` 核对。**当前板载固件（§7.13 重编，§7.14 未重烧）**是外部构建目录增量输出的 `build/ui-deploy-work/firmware-native-ttf-fix.bin`（raw 1,752,160 B，SHA-256 `a3f78e7994e372b081360437be207a7cdf7d80e828c6deda13f1a9150582cc68`；OTA padded 1,753,088 B，SHA-256 `b16e47bfd9df7d6acb4a472ff15459a10b27052da553e2f8e27929633f0974d7`），在 §7.9 原生控件基础上仅修复 TTF 裁剪 mask 紧 packed 行跨度。`ota-native-ttf-fix.log` 记录 428 块写非活动 `ota_0`、回读一致并请求切槽；硬复位确认 `OTA_BOOT confirmed`。此前 §7.9 `firefly-native-controls.bin` 1,752,080 B 与旧 v0.3.1 镜像为历史快照。详见[固件与烧录](docs/firmware.md)及 [Firefly UI §7.13](docs/design/firefly-ui.md#statusbar-theme-current)。

- **外设自检**：主机需要带 `pyserial` 的 Python 与 USB 连接的开发板；命令、串口假设及每个脚本的行为见[运行测试](docs/testing/README.md#运行测试)。自检通过 raw REPL 在内存中执行，不向板载文件系统写测试程序。联网测试凭证只通过主机环境注入，不写进仓库或板载文件。

- **电脑端串口模拟按键台（PySide6）**：想在电脑上点屏幕键盘操作开发板，可运行 `& '.\build\board-keys-work\venv\Scripts\python.exe' .\tools\board_keys\run.py`，在界面选择端口后点 `Connect`。界面按深色实体键盘参考图绘制，**50 个物理键全部可点**：23 个已绑定键发送真实角色事件（含 KEY8/KEY14 编辑器翻页），27 个未绑定键也发到固件输入入口并收到真实 `HOME_KEY_IGNORED`（不伪造输入或 UI 动作）；支持 TAP、HOLD/Release all、快捷键、日志与正常断开恢复。连接时经 raw REPL 仅向 RAM 注入桥，不写 Flash/NVS/板载文件；异常软复位后可能残留 SD 状态，可用 GUI `Hard reset` 或重新上电恢复。隔离 venv 仅本机 `build/` 生效，重建依赖与详细行为/限制见 [串口按键台说明](tools/board_keys/README.md)与[交付报告](build/board-keys-work/report.md)。

- **设计稿字体**：本机已安装 EspCalc Sans；其他机器可安装 `design/fonts/EspCalcSans/` 的三个 TTF。字体与 OFL 许可须一起分发；本地 ZIP 是被忽略的可再生归档。

## 边界与约定

- 实测结论以原始输出、日期、固件及测试条件为边界；初测通过不等于性能或长期稳定性验收。**最新 2026-12-20 §7.14**：主机 13 套 233 项（230 通过、3 旧参考跳过），真实 C 主机与纯 Python 整帧/输入状态逐字节相符；实板 26 golden 点 PASS后再次硬复位 live，另有 backend/keymap23/prebaked 白盒检查。当前 Python UI 默认读 Flash 裁剪字体与40,059条新词库；中文手选字母→精确/前缀/一位近邻候选（≤20、可绘过滤），OK/EXE 接收候选，EXE无候选换行，KEY8/14翻页跟随，编辑器Ln为当前视觉行。均为自动注入/主机验证，无照片或机械手实录。20 px 图标覆盖率与对比度修正后的像素帧保持黄金锁定；无屏幕照片/机械手实录。历史耗时样本（预烘五字帧冷约 32.5 ms、混合17 TTF字形冷约0.73 s、热约0.12 s，GC有波动）只作历史，不能宣称整页流畅；RTC VL 仍使实板时钟 `--:--`，实时冒号/分钟刷新由主机/原生黄金覆盖。
- T9 资产、查询层、Flash/SD 上传器与实板只读回归已存在并已接入中文输入：当前 Flash 当次三本打开约 1.37 / 1.43 / 0.78 s，缓存热查询中位约 0.93 / 0.56 / 0.40 ms（较早 Python 逻辑读统计样本，不含全部底层缓存，不作输入延迟保证）。`PinyinComposer` 手选字母后全匹配真实词条；`尼` 字形错乱已在 C 原生栅格器修复并实板验证，不能把旧错图当当前效果。详见 [Flash 资产迁移报告](docs/testing/firefly-v0.3.1-flash-assets.md)、[Firefly UI §7.13](docs/design/firefly-ui.md#statusbar-theme-current)与历史 [T9 报告](docs/testing/firefly-t9-lexicon.md)。
- `docs/design/` 同时包含设计基线与已实现原型：Firefly 已含 Splash/Home、测试 Menu/Menu 字段页、通用 InputMethod、MessageBox 与导航；Home 状态栏按 Figma 更新为浅色 24 px 带与原子/语义配色，时钟由只读 PCF8563 RTC 驱动（实板 VL 回退 `--:--`）。主菜单入口现在是真实导航到测试 Menu（字段可进入输入法、按钮可打开 MessageBox），但计算器、快应用平台、设置内容与统一事件层仍未实现，不要把这些占位当作已交付功能。
- 根目录保持精简；实现放在 `src/`，素材与生成脚本放在 `tools/`、`design/fonts/` 与 `native/`，说明集中到 `docs/`。当前不自动提交 Git；版本控制只保留可审查、可重建的输入与文档。
