# EspCalc

**基于 ESP32-S3 与 MicroPython 的彩屏科学计算器：Firefly UI、中文拼音输入、可扩展「快应用」平台愿景。**

EspCalc 是一台自制的掌上科学计算器：2.8 英寸彩屏、50 键实体键盘、microSD、PCF8563 实时时钟，并带 2.4 GHz Wi-Fi 与 Bluetooth LE。项目希望以 MicroPython 为底座，提供声明式 Firefly UI、中文拼音输入，并最终长成一个可扩展的掌上「快应用」平台。

> **项目状态：早期原型（2026-12-20）**
> 硬件 bring-up、Firefly UI 与中文输入原型已在实板跑通；计算器本体、快应用平台和设置页还未实现。Home 的「计算器 / 快应用 / 设置」目前是占位，只有「主菜单」能进入测试页面。

| Home | 中文输入 |
| :---: | :---: |
| ![EspCalc Home](docs/assets/preview-home.png) | ![EspCalc 中文输入候选](docs/assets/preview-input-method.png) |

*左：Home；右：输入法页面输入 `huanying` 后的候选状态。两者都是主机端预览（共用同一份节点、布局与字体资产），不是实机拍照。*

## 现在能做什么

- **启动与页面导航**：实板从 Splash（至少显示 1 s）进入 Home，再进入测试主菜单；导航栈、焦点管理、通用消息框、输入法页，以及保存/丢弃确认框均已可用。
- **Firefly UI**：用声明式节点搭建界面，带主题、状态栏、焦点与按键分发、软换行和光标布局。板端可通过 `native_scene` 交给 Firefly C 引擎布局并整帧绘制；没有原生后端时使用纯 Python 参考渲染，主机端预览也走这条路径。
- **中文输入原型**：手选全拼，默认词库按精确词频 → 前缀补全（≥2 个字母）→ 一位 Levenshtein 模糊匹配（≥3 个字母）召回，最多显示 20 个候选；支持光标编辑、整页滚动、状态栏行号，以及 `Alpha+7` 切换中英文词库。50 个物理键中已有 23 个绑定逻辑角色，支持 `Shift`、`Alpha`，以及多击输入字母。
- **板级支持**：ST7789 显示（支持局部刷新）、microSD、PCF8563 只读时钟、9×6 键盘扫描与 25 ms 去抖；中文词库位于内部 Flash，缺失时可回退 SD 卡。
- **开发工具**：主机端截图预览、预烘字库/T9 词库/UI 资源构建脚本、逐文件回读校验的部署脚本、主机回归和实板 bring-up 测试。

## 尚未实现与已知边界

- 计算器模式（包括科学计算）、快应用加载器/框架、设置页内容和统一键盘事件层尚未实现。输入法也还不是完整 IME：缺少长按/连发、字符选区、整句语义联想、用户词频学习、换位纠错和完整符号键等。
- 电池 ADC 与充电未测，电源部分需改板；实板 RTC 当前处于电压偏低状态，时钟显示 `--:--`，需接入正常 VBAT 后复测。
- 键盘目前只验证了单键，尚未验证多键同时按下与鬼键；BLE 只验证了控制器启动和广播调用，未做连接与数据收发。
- 实板回归由 raw REPL 自动注入键盘角色和白盒驱动完成，不等同于人工逐键按压、拍照或机械测试；目前没有性能达标承诺。

### 验证快照

- **主机**：13 套回归共 233 项，230 通过，3 项旧 Figma 参考用例跳过。
- **实板**：26 个 golden 检查点通过；另做过原生后端、23 键映射和预烘字库的白盒检查。
- **固件**：MicroPython v1.29.0 自定义固件，含 Firefly C 引擎。

复跑方法与逐项记录见 [Firefly UI：实板验证](docs/design/firefly-ui.md#verification) 和 [测试文档](docs/testing/README.md)。

## 硬件

| 部件 | 规格 |
| --- | --- |
| 主控 | ESP32-S3-WROOM-1-N16R8：16 MB Flash、8 MB Octal PSRAM，2.4 GHz Wi-Fi + Bluetooth LE |
| 显示 | 金逸晨 GMT028-17（[结构图](docs/hardware/GMT028-17结构图V1.pdf)），2.8 英寸 TFT，ST7789，240×320 SPI；UI 以 320×240 横屏使用 |
| 输入 | 50 键矩阵键盘（无二极管），另有 RESET / BOOT；当前软件只验证了单键 |
| 存储 | TF-01A microSD 卡槽（SPI，与显示共用 SCK/MOSI） |
| 实时时钟 | PCF8563 + 32.768 kHz 晶振（I²C） |
| 供电与电池 | USB Type-C 5 V；TP4056 充电、1100 mAh 锂电池（404650）；电池 ADC 与充电尚未实测 |
| 无线 | 2.4 GHz Wi-Fi 已在板上验证扫描与 HTTP；BLE 仅验证启动与广播调用 |
| PCB | 76 × 156 mm，2 层板；LCEDA Pro 工程见 `EspCalcEDA/` |

屏幕模组的 FPC 为 10P，线宽与线距均为 1 mm；板载 FPC1 座为 0.5 mm 间距，采购另需 **FPC 1 mm 转 0.5 mm 的 10P 转接板**。更多规格、引脚和上电边界见 [硬件说明](docs/hardware/board.md) 与 [引脚表](docs/hardware/pinout.md)；板卡 EDA 工程见 [EspCalcEDA 工程说明](EspCalcEDA/eprj3-intro.md)。

## 软件架构

```text
按键矩阵 → Runtime / Navigator → mini-app 节点树 → 布局与绘制 → RGB565 Surface → ST7789
```

- **应用层** `src/mini_apps/`：Splash、Home、导航与测试菜单、InputMethod、MessageBox；页面通过 `Navigator` 入栈/返回。
- **Firefly UI** `src/firefly_ui/`：节点、主题、布局与文本排版、运行时焦点、输入控件、拼音编辑器、字体运行时。纯 Python 渲染器作为可移植参考，也服务于主机预览与测试。
- **板级服务** `src/core/`：ST7789、SD、PCF8563、键盘扫描，以及 T9 词库读取与精确/前缀/模糊检索。
- **原生引擎** `native/firefly_native/`：C 实现的场景编译/布局与整帧 RGB565 绘制、流式 TTF 栅格化及 MicroPython 绑定。
- **资源回退**：词库优先读取内部 Flash 的 `/resources/t9`，再回退 SD 卡；字形优先使用预生成字库，缺字时从已安装的 TTF 栅格化，TTF 可来自内部 Flash 或 SD 卡。

## 仓库结构

```text
src/                 设备端应用代码，也可在 CPython 中运行 UI 逻辑与测试
  main.py            启动流程与主循环
  core/              显示、存储、RTC、键盘扫描与中文词库检索
  firefly_ui/        控件、主题、布局、渲染、输入法编辑器与字体
  mini_apps/         Splash、Home、导航、测试菜单、InputMethod、MessageBox
native/firefly_native/  Firefly C 引擎、流式 TTF 栅格化与 MicroPython 绑定
tools/               主机预览、资产构建与部署、串口按键控制台，以及词库数据源
tests/               主机回归、实板 bring-up 测试与 board_runner
resources/t9/        中文/英文 T9 词库、manifest 与许可说明
design/              EspCalc Sans 字体及设计资源
docs/                硬件、设计、测试记录与固件说明（入口：docs/README.md）
firmware/            MicroPython 板级配置；固件镜像不入库
EspCalcEDA/          板卡原理图/PCB 工程
fonts/               Fluent System Icons 字体与许可
```

## 快速开始

### 主机端：预览与测试

不需要开发板即可运行 UI 逻辑和主机回归。以下命令以 Windows PowerShell 为例；Linux/macOS 改用已激活环境中的 `python` 即可。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r tools\requirements-ui.txt

# 生成主机端预览到 design/ui/previews/（该目录不入库）
.\.venv\Scripts\python.exe tools\preview.py home --time 19:42
.\.venv\Scripts\python.exe tools\preview.py input-method --time 19:42 --scale 1

# 运行一套主机回归
.\.venv\Scripts\python.exe -m unittest tests.test_ui_host -v
```

- `preview.py` 还支持 `splash`、`menu`、`message-box`；可用 `--out` 指定输出、`--scale` 调整缩放。
- 其余主机测试按 `python -m unittest tests.<module>` 运行。Firefly C 引擎和原生 TTF 的主机回归需要本机 C 编译器（设置 `FIREFLY_CC=gcc` 并确保它在 `PATH` 中）；完整 13 套命令见 [Firefly UI：验证](docs/design/firefly-ui.md#verification)。

### 实板

实板运行依赖 MicroPython v1.29.0 自定义固件、USB 串口和生成的板端资产。固件的构建、烧录，以及 UI、词库与字体的部署，请从 [固件说明](docs/firmware.md) 和 [设计文档入口](docs/design/README.md) 开始。`*.bin` 固件、裁剪字体与预烘字库等生成物不被 Git 跟踪，可按 `tools/` 下的脚本和对应文档重建。

## 文档

| 想了解 | 从这里看 |
| --- | --- |
| 文档总索引 | [docs/README.md](docs/README.md) |
| 硬件、引脚与板卡 bring-up | [硬件说明](docs/hardware/board.md) · [引脚表](docs/hardware/pinout.md) |
| Firefly UI 架构、交互约定、实板验证记录 | [docs/design/firefly-ui.md](docs/design/firefly-ui.md) |
| 输入、键位与 T9 模糊搜索设计 | [输入设计](docs/design/input.md) · [键位](docs/design/keymap.md) · [T9 模糊搜索](docs/design/t9-fuzzy.md) |
| 路线图与未完成项 | [docs/design/roadmap.md](docs/design/roadmap.md) |
| 测试与实板验证记录 | [docs/testing/README.md](docs/testing/README.md) |
| 固件构建、烧录与部署 | [docs/firmware.md](docs/firmware.md) |
| 字体与词库许可 | [字体说明](design/fonts/README.md) · [T9 词库来源与许可](resources/t9/NOTICE.md) |

## 路线图

接下来的工作方向：

- 实现计算器模式：按键映射、基础界面与科学计算。
- 实现快应用加载器/框架、设置页内容和统一键盘事件层（长按、连发等）。
- 补齐输入能力：英文预测与学习、整句输入、符号键副标、字符选区等。
- 完善电源/充电、外设服务稳定性及整机测试。

更完整的长期路线和已知缺口见 [docs/design/roadmap.md](docs/design/roadmap.md)。

## 许可与致谢

除另有说明的第三方资产外，EspCalc 作者编写的源代码采用 [MIT License](LICENSE) 授权（Copyright © 2026 lrs2187）。

以下第三方字体、图标、词库与厂商资料不适用上述 MIT 许可，请遵守各自条款：

- **EspCalc Sans** 基于 Noto Sans，遵循 SIL Open Font License 1.1；详见 [design/fonts/README.md](design/fonts/README.md)。
- **Fluent System Icons** 来自 Microsoft，MIT 许可；见 [fonts/FluentSystemIcons-LICENSE.txt](fonts/FluentSystemIcons-LICENSE.txt)。
- **T9 中文/英文词库** 由 jieba、pypinyin、wordfreq、CC-CEDICT 等数据构建；来源和许可见 [resources/t9/NOTICE.md](resources/t9/NOTICE.md) 与 [resources/t9/licenses/](resources/t9/licenses/)。
- **GMT028-17 结构图**：深圳市金逸晨电子有限公司提供的屏幕资料，原样归档供硬件对接与采购参考；见 [docs/hardware/GMT028-17结构图V1.pdf](docs/hardware/GMT028-17结构图V1.pdf)。
