# EspCalc

**基于 ESP32-S3 与 MicroPython 的彩屏科学计算器：retained Firefly UI、中文拼音输入、可扩展「快应用」平台愿景。**

EspCalc 是一台自制的掌上科学计算器：2.8 英寸彩屏、50 键实体键盘、microSD、PCF8563 实时时钟，并带 2.4 GHz Wi-Fi 与 Bluetooth LE。项目以 MicroPython 为底座，当前默认入口是服务式、保留式的 Firefly UI；产品目标仍是长成可扩展的掌上「快应用」平台。

> **项目状态：早期原型（2027-01-01）**
> 硬件 bring-up、retained Firefly UI、中文输入原型与快应用 v1 已在实板跑通；计算器已实现第一版线性四则运算界面。设置页提供「主题」与「关于」入口：主题页（Light / Dark / Blue LT / Blue DT）用 primary 标记当前配置的主题，按 OK 保存并应用当前焦点主题后返回设置页，按返回取消；关于页显示 UI / MicroPython / Firefly 前端 / 固件版本与许可信息，可用方向键滚动查看完整内容。Home 的「计算器」进入线性计算器（见 [计算核心](docs/design/calc-core.md)），「快应用」进入快应用启动器，「主菜单」进入测试页面，「设置」进入设置页。

| Home | 中文输入 |
| :---: | :---: |
| ![EspCalc Home](docs/assets/preview-home.png) | ![EspCalc 中文输入候选](docs/assets/preview-input-method.png) |

*左：Home；右：输入法页面输入 `huanying` 后的候选状态。两者是 retained 迁移前的主机端预览，仅作界面示意，不是当前构建产物或实机拍照。*

## 现在能做什么

- **启动与页面导航**：实板从 Splash（至少显示 1 s）进入 Home，再进入测试主菜单；导航栈、焦点管理、通用消息框、输入法页，以及保存/丢弃确认框均已可用。「设置」进入设置页，主题行进入主题页：四套主题（Light / Dark / Blue LT / Blue DT）中 primary 标记当前配置里的主题，移动焦点只移动焦点环；按 OK 保存并应用当前焦点主题后关闭返回设置页，按返回取消、不保存也不应用。设置页的「关于」行（右侧显示 UI 版本）进入关于页，可用上/下键（以及 PageUp/PageDown）在 208 px 的裁剪视口内滚动正文、查看完整的许可行，返回后焦点回到该行。主题切换时已挂载控件与原生场景整体重绘，保存的主题在下次启动构建 Splash 前生效。
- **计算器（第一版）**：Home 的「计算器」进入线性计算器页面：数字键、`.`、`+ - × ÷`、`( )`、`Ans`、`DEL/AC`、`←/→`、`PageUp/PageDown`、`↑/↓`、`EXE` 已接入，支持四则运算、括号、一元正负号、Ans 链与内存历史；状态栏显示 HasUp/HasDown/Shift/Alpha，不可用的历史方向以 38% 不透明度显示。其余科学函数/变量/格式键尚为占位，返回时如有历史会先询问是否丢弃。
- **Firefly UI**：`src/firefly` 提供 Host 服务、Property/Binding、Control 树、Dispatcher、输入 hooks、FocusManager、NavigationView、ScrollViewer、StackPanel、Grid 与 Canvas。控件通过宽高/最小最大尺寸、margin、横纵对齐和容器 padding 参与统一 measure/arrange，只有 Canvas 显式放置子控件。setter 只标脏，Dispatcher 合并刷新；C `NativeRenderer` 按控件 clip 和脏矩形绘制，ST7789 用 `show_region` 上传变化区域，过大时回退整帧。默认启动链为 `DeviceShell` → Splash → `EspCalcApp`，旧 `firefly_ui`/`mini_apps` 包已退役。状态栏右侧状态槽统一按 Figma 几何布局，时钟使用 Regular16，中文/英文指示在 16×16 槽内居中。
- **中文输入原型**：手选全拼，默认词库按精确词频 → 前缀补全（≥2 个字母）→ 一位 Levenshtein 模糊匹配（≥3 个字母）召回，最多显示 20 个候选；支持光标编辑、整页滚动、状态栏行号，以及 `Alpha+7` 切换中英文词库。50 个物理键均已绑定逻辑角色，支持 `Shift`、`Alpha`，以及多击输入字母。
- **板级支持**：ST7789 显示（支持局部刷新）、microSD、PCF8563 只读时钟、9×6 键盘扫描与 25 ms 去抖；中文词库位于内部 Flash，缺失时可回退 SD 卡。
- **开发工具**：预烘字库/T9 词库/UI 资源构建脚本、逐文件回读校验的部署脚本、真实 C 主机回归和实板 bring-up/串口输入测试。

## 尚未实现与已知边界

- 计算器目前只实现第一版线性四则运算（+ - × ÷、括号、一元正负号、Ans、历史；见 [计算核心](docs/design/calc-core.md)），科学函数、幂、变量、SHIFT/ALPHA 副标与 MathIO 尚未实现；设置页目前包含主题选择与关于信息。输入层已有 `InputService`、`KeyEvent`、hook 与焦点冒泡，但长按/连发/组合键尚未实现。输入法也还不是完整 IME：缺少字符选区、整句语义联想、用户词频学习、换位纠错和完整符号键等。
- 电池 ADC 与充电未测，电源部分需改板；实板 RTC 当前处于电压偏低状态，时钟显示 `--:--`，需接入正常 VBAT 后复测。
- 键盘目前只验证了单键，尚未验证多键同时按下与鬼键；BLE 只验证了控制器启动和广播调用，未做连接与数据收发。
- 实板回归由 raw REPL 自动注入键盘角色和白盒驱动完成，不等同于人工逐键按压、拍照或机械测试；目前没有性能达标承诺。RTC 电压低标志未清除时，新默认主循环仍回退到 `--:--`。

### 验证快照

- **主机**：33 套纯主机回归 440 项全部通过，覆盖服务/保留式控件、自动 measure/arrange、StackPanel/Grid/Canvas、真实 C clip 与 golden、脏区/flush、焦点/导航/滚动、编辑器、绑定、默认入口、状态栏对齐、设置/主题/关于页与关于页滚动、RGB565/RGB666 渲染、原始键盘事件到 Button/TextField 的 EXE 激活链路、线性计算核心与计算器页面，以及低层字体/T9/键盘逻辑。复跑方法见下方「快速开始」。
- **实板**：`0.4.0-rgb666` 固件（同时支持 RGB565/RGB666）仍在 `ota_0`；按实测反馈已将 Python UI 的 `DISPLAY_PIXEL_FORMAT` 切回 `'rgb565'`。最新 UI（设置/主题/关于页、主题说明与英文主题标签、关于页滚动、`views/settings_views/` 与 `views/common/` 包重构，以及补齐「前端」字形的烘焙资产）已重新部署到 COM4（76 文件 / 1,549,005 B，逐项 SHA 回读一致，板端已清理旧的 `/views/about.py`、`/views/theme.py` 等平铺模块）。干净启动日志 `build/rgb666-work/boot-after-about-scroll.log` 确认 `OTA_BOOT confirmed`、`DISPLAY_READY ... pixel_format=rgb565`、`HOME_INTERACTIVE 1`、`HOME_LOOP retained`、`RESET_CAPTURE_RGB565_UI_OK`，板子现运行 RGB565 渲染的 Home。
- **固件**：MicroPython v1.29.0 自定义固件，含 `render_clip`/`render_nodes_clip`（RGB565）与 `render_nodes_clip_rgb666`（18-bit，ST7789 COLMOD 0x66）；`src/main.py` 的 `DISPLAY_PIXEL_FORMAT` 默认 `'rgb565'`，设为 `'rgb666'` 可启用实验路径。

复跑方法见下方「快速开始」。`docs/design/firefly-ui.md` 与 `docs/testing/` 的旧 UI 记录是迁移前历史快照，其中旧包、旧测试和旧预览脚本路径已退役。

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
物理按键/串口桥 → EspCalcKeyboard → InputService/hooks → FocusManager → NavigationView → Control.paint
Property/Binding setter → 失效与脏区 → Dispatcher.flush → NativeRenderer(C, per-node clip) → RGB565/RGB666 → DisplayST7789.show_region
```

- **UI 基础设施** `src/firefly/core/`：Subscription、Property/Binding、Control 与像素级生效 clip、DirtyRegion、FocusManager、Surface、字体/预烘/T9 低层与文本布局。
- **服务与适配** `src/firefly/{application,dispatcher,input,rendering}.py`：服务字典、单 now 驱动的输入/定时/帧调度、RetainedHost。`platform/` 适配 ST7789 和矩阵键盘，`native/` 编译场景并只薄包装 C 后端；这些通用设施不依赖 EspCalc 的用户代码。
- **可复用控件与逻辑** `src/firefly/controls/`：Border/Button/TextBlock/Image、ContentView、StackPanel、Grid、Canvas、ScrollViewer、NavigationView、FocusWrapper。`Control` 统一提供 `width/height`、`min_width/min_height`、`max_width/max_height`、`margin` 与横纵 `horizontal_alignment/vertical_alignment`（start/center/end/stretch）；这些布局属性是 `Property`，修改只标失效，由父容器在下一泵统一 measure/arrange。Border 支持 padding；StackPanel 支持纵/横向与固定间距；Grid 支持 Auto、像素和带权重的 Star 轨道、行列间距与跨行跨列；两者不裁剪外溢的焦点环。只有 `Canvas.place(child, left, top)` 使用显式坐标。输入法状态机在 `src/firefly/core` 的字体/文本/Property 支持之上由 `src/firefly/input_method/` 提供；`src/firefly/themes/` 提供原始色原子、语义主题和注册切换。
- **具体页面** `src/views/`：EspCalc 的 Splash、Home、Menu，以及 `common/` 共享的 InputMethod、MessageBox、StatusBar；设置页入口 `SettingsHomeView` 与子页面 `ThemeView`、`AboutView` 位于 `src/views/settings_views/`（`settings_views/__init__.py` 重导出三者）。Home、Menu、InputMethod、MessageBox、Settings、Theme、About 各自组合并管理自己的 StatusBar。Home 点击“设置”推入 `SettingsHomeView`，设置页的主题行推入 `ThemeView`，关于行推入 `AboutView`。`ContentView` 只是通用 Firefly 控件，不持有或更新状态栏。页面继承 `ContentView`，入栈时由 `NavigationView.push` 自动绑定只读的 `navigator`（隐藏页保留绑定，pop/dispose 自动解除），页面及调用者不再手工传入 `Navigator`；绑定失败时随入栈一起回滚。子页面由当前页面自己创建并推入：`HomeView` 点击“主菜单”时构造 `MenuView` 并 `self.navigator.push(menu, initial_focus=menu.field)`，`MenuView` 同样推入编辑器或消息框；`EspCalcApp` 只注入 `input_service`/`settings` 并记录 `last_action`，不再负责页面跳转。
- **板级驱动** `src/core/`：ST7789、SD、PCF8563、键盘扫描，以及词库读取与精确/前缀/模糊检索。`src/main.py` 负责硬件 bring-up、OTA 确认和字体安装；用户启动层 `src/startup.py` 的 `DeviceShell` 负责 Splash→Home 交接、默认 `EspCalcApp` 的创建、live `pump` 循环与释放。
- **原生引擎** `src/firefly_native/`：C 布局/整帧/按脏矩形与 per-node clip 的 RGB565 与 RGB666（高 6 位/通道，3 字节/像素）栅格化、流式 TTF 栅格化及 MicroPython 绑定。旧 `ff_paint`/`ff_render` 全屏语义保留；主要路径使用 `render_nodes_clip`，RGB666 走 `render_nodes_clip_rgb666`，默认像素格式仍是 RGB565，由 `src/main.py` 的 `DISPLAY_PIXEL_FORMAT` 选择。
- **资源回退**：词库优先读取内部 Flash 的 `/resources/t9`，再回退 SD 卡；字形优先使用预生成字库，缺字时从已安装的 TTF 栅格化，TTF 可来自内部 Flash 或 SD 卡。

`Property.bind(source)` 默认建立与参考 `amber/core` 一致的双向绑定；`Binding(source, target)` 保留原单向默认。`BindingMode` 还提供 `ONE_WAY_TO_SOURCE`，`convert` / `reverse_convert` 分别转换两个方向。写入只改 Property 并触发控件标脏，不直接绘制；重入改写排队收敛，`detach()` 幂等释放两端订阅。当前这是轻量绑定内核，不是完整 MVVM：暂无自动生命周期、路径绑定、验证或 DataContext，实际页面仍由事件回调更新 Property。

## 仓库结构

```text
src/                 设备端应用代码，也可在 CPython 中运行 UI 逻辑与主机测试
  main.py            硬件初始化与默认 retained live 入口
  app.py             EspCalc 用户组合根 EspCalcApp
  startup.py         EspCalc 启动外壳 DeviceShell（Splash 展示/保持、Home 首帧、pump）
  core/              ST7789、存储、RTC、键盘扫描与 T9 词库读取/检索
  firefly/           服务、保留式控件、Dispatcher、渲染、输入法、主题/字体、适配器
  views/             EspCalc 的 Splash/Home/Menu/InputMethod/MessageBox/Settings 及各自的状态栏组合
    settings_views/  设置主页 SettingsHomeView 与子页面 ThemeView、AboutView
  firefly_native/    Firefly C 引擎、流式 TTF 栅格化与 MicroPython 绑定
  assets/            UI 烘焙 Logo 的原始资产（logo-256.png）
tools/               资产构建与部署、串口按键控制台，以及词库数据源
tests/               主机回归（含真实 C 后端）、实板 bring-up 测试与 board_runner
resources/           设备端资源与字体资料
  t9/                中文/英文 T9 词库、manifest 与许可说明
  fonts/             EspCalc Sans 与 Fluent System Icons 字体、许可及构建资料
design/              设计参考与预览等资料
docs/                硬件、设计、测试记录与固件说明（入口：docs/README.md）
firmware/            MicroPython 板级配置；固件镜像不入库
EspCalcEDA/          板卡原理图/PCB 工程
```

## 快速开始

### 主机端：测试

不需要开发板即可运行 UI 逻辑和主机回归。以下以 Windows PowerShell 为例；Linux/macOS 改用已激活环境中的 `python` 即可。主机测试使用标准库和已提交的烘焙资产；真实 C 渲染、字体与 clip 回归需要本机 GCC（设置 `FIREFLY_CC=gcc` 并把编译器加入 `PATH`）。

```powershell
# 例如：把 MinGW GCC 放入当前 PowerShell 的 PATH；其他环境按本机路径设置。
$env:PATH = "E:\ESP\msys64\mingw64\bin;$env:PATH"
$env:FIREFLY_CC = "gcc"

python tests/test_firefly_app_host.py -v
python tests/test_firefly_native_clip_host.py -v
```

全部 33 套纯主机回归（其中 `test_firefly_*` 使用真实 C 后端；实板专用脚本不在其中）：

```powershell
$suites = @(
  "test_firefly_skeleton_host", "test_firefly_native_clip_host", "test_firefly_retained_host",
  "test_firefly_scroll_host", "test_firefly_input_navigation_host", "test_firefly_editor_host",
  "test_firefly_app_host", "test_firefly_device_host", "test_firefly_binding_host",
  "test_firefly_layout_host", "test_firefly_stackpanel_host", "test_firefly_exe_host",
  "test_firefly_controls_host", "test_theme_host", "test_theme_schema_host",
  "test_status_bar_clock_host",
  "test_keyboard_host", "test_keyboard_input_host", "test_flash_resource_defaults",
  "test_font_runtime", "test_prebaked_font", "test_t9_lexicon", "test_t9_fuzzy",
  "test_t9_input_host", "test_t9_async_host", "test_native_ttf", "test_rtc_decoder",
  "test_settings_host", "test_settings_theme_host", "test_rgb666_host",
  "test_quickapps_host", "test_calc_core_host", "test_calculator_view_host"
)
$failed = @()
foreach ($suite in $suites) {
  python "tests/$suite.py" -q
  if ($LASTEXITCODE -ne 0) { $failed += $suite }
}
if ($failed.Count) { throw "HOST_TEST_FAILED: $($failed -join ", ")" }
```

旧整帧 `Runtime`/`Navigator` 引擎及其专属测试和截图预览工具已经退役；历史文档里的旧 13 套计数不再代表当前入口。

### 实板

实板运行依赖 MicroPython v1.29.0 自定义固件、USB 串口和生成的板端资产。固件的构建、烧录，以及 UI、词库与字体的部署，请从 [固件说明](docs/firmware.md) 和 [设计文档入口](docs/design/README.md) 开始。首次上传新包时必须保留部署脚本的旧包清理步骤；`regular16.bin` 的当前位置是 `src/firefly/core/regular16.bin`。`*.bin` 固件、裁剪字体与预烘字库等生成物不被 Git 跟踪，可按 `tools/` 下的脚本和对应文档重建。

## 文档

| 想了解 | 从这里看 |
| --- | --- |
| 文档总索引 | [docs/README.md](docs/README.md) |
| 硬件、引脚与板卡 bring-up | [硬件说明](docs/hardware/board.md) · [引脚表](docs/hardware/pinout.md) |
| Firefly 当前 retained/服务式架构与实施状态 | [docs/firefly.md](docs/firefly.md) |
| 旧声明式原型、Figma 约定与历史验证（归档） | [docs/design/firefly-ui.md](docs/design/firefly-ui.md) |
| 输入、键位与 T9 模糊搜索设计 | [输入设计](docs/design/input.md) · [键位](docs/design/keymap.md) · [T9 模糊搜索](docs/design/t9-fuzzy.md) |
| 路线图与未完成项 | [docs/design/roadmap.md](docs/design/roadmap.md) |
| 测试与实板验证记录 | [docs/testing/README.md](docs/testing/README.md) |
| 固件构建、烧录与部署 | [docs/firmware.md](docs/firmware.md) |
| 字体与词库许可 | [字体说明](resources/fonts/README.md) · [T9 词库来源与许可](resources/t9/NOTICE.md) |

## 路线图

接下来的工作方向：

- 实现计算器模式：按键映射、基础界面与科学计算。
- 实现快应用加载器/框架、完善设置页的其他设置项，以及输入层的长按、连发等能力。
- 补齐输入能力：英文预测与学习、整句输入、符号键副标、字符选区等。
- 完善电源/充电、外设服务稳定性及整机测试。

更完整的长期路线和已知缺口见 [docs/design/roadmap.md](docs/design/roadmap.md)。

## 许可与致谢

除另有说明的第三方资产外，EspCalc 作者编写的源代码采用 [MIT License](LICENSE) 授权（Copyright © 2026 lrs2187）。

以下第三方字体、图标、词库与厂商资料不适用上述 MIT 许可，请遵守各自条款：

- **EspCalc Sans** 基于 Noto Sans，遵循 SIL Open Font License 1.1；详见 [resources/fonts/README.md](resources/fonts/README.md)。
- **Fluent System Icons** 来自 Microsoft，MIT 许可；见 [resources/fonts/FluentSystemIcons/FluentSystemIcons-LICENSE.txt](resources/fonts/FluentSystemIcons/FluentSystemIcons-LICENSE.txt)。
- **T9 中文/英文词库** 由 jieba、pypinyin、wordfreq、CC-CEDICT 等数据构建；来源和许可见 [resources/t9/NOTICE.md](resources/t9/NOTICE.md) 与 [resources/t9/licenses/](resources/t9/licenses/)。
- **GMT028-17 结构图**：深圳市金逸晨电子有限公司提供的屏幕资料，原样归档供硬件对接与采购参考；见 [docs/hardware/GMT028-17结构图V1.pdf](docs/hardware/GMT028-17结构图V1.pdf)。
