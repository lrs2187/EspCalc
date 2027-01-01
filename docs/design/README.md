# 软件架构与快应用约定

> **归档提示（2026-12-26）**：下方 2026-12-20 §7.14 的进度、旧 Runtime/立即式整帧引擎与旧 `firefly_ui` 链接是历史设计记录。当前已落地的 retained/服务式架构与实板结果见 [Firefly 新架构](../firefly.md)；本文件仍保留目标与快应用约定。

> 状态：原 v0.2 设计基线（第 1–2 节，2026-12-19 归档）保留为目标与约定，除已链接的实现/实测外并未全部完成。**当前实板（2026-12-20 §7.14 最新，[Firefly UI §7.14](firefly-ui.md#statusbar-theme-current)）**：ESP32-S3 `ota_0` 仍运行 §7.13 重编的 `0.3.1-native-font` 固件（裁剪 mask 紧 packed；§7.14 未改 C、未重烧），其上 **33 文件/1,340,549 B Python UI** 已上传回读，片上中文词库更新为 40,059 条/1,711,088 B；硬复位后实板 **26 golden 检查点 PASS** 并再次恢复 live。新 Button/TextField/InputSelect、通用 InputMethod/MessageBox、测试 Menu(主菜单)、Navigator/动态父标题、KEY9 Back/KEY10 OK/KEY52 EXE、24 px 浅色 StatusBar、11 原子→19 语义 Theme 均已实现。真实键盘 23/50 个已绑定角色，状态指示默认隐藏仅激活项显示；中英文均 ALPHA 数字多击选具体字母，中文经 `PinyinComposer` 默认按真实 `zh.t9` 精确词频→前向补全→一位近邻召回，最多 20 个可绘候选；OK/EXE 有候选接受并清组字留编辑器、无候选 EXE 换行/OK 保存询问，KEY8/14 整页并携带光标，其他编辑/方向键自动最小滚动，编辑器 Ln 为绝对视觉行，草稿最多 128 行/可见 6 行，Back先清组字、dirty才放弃确认。非数字 T9、无换位/整句语义/学习/选区/软键盘/长按连发；词库仍非完备；SD 旧词库副本未同步，默认读片上 Flash。统一事件层、快应用加载器、计算器/设置仍待实现。
>
> **验证与边界（2026-12-20 §7.14）**：主机 13 套 233 项（230 通过、3 旧 Figma 参考跳过），真实 C 主机与纯 Python 整帧/按键状态逐字节相符；实板 `verify-board-editor-fuzzy.log` 26 golden 点 PASS（含 EXE 上屏尼、再 EXE 无候选换行 Ln2、huanying/漏 g huanyin 欢迎首选、原因 yuan’yin、wanan 新词晚安、20 行整页/跟随/边界），另有原生 backend、23 键映射、预烘 regular16 白盒检查；随后硬复位 `HARD_RESET_CAPTURE_OK` 恢复 live。板测由 raw REPL 自动注入物理 KEY_ROLES/白盒 Runtime 驱动，不是人手实按/屏幕照片；RTC 仍 voltage-low `--:--`，无通用性能/稳定性承诺。§7.7–§7.13 为历史里程碑，§7.13 的 32 文件/1,316,897 B/23 检查点/12 套 212 项是上一轮记录。
>
> [硬件组成与现状](../hardware/board.md) · [引脚图](../hardware/pinout.md) · [输入设计](input.md) · [Figma 按键稿](keymap.md) · [实施顺序与待定](roadmap.md) · [Firefly UI 原型](firefly-ui.md) · [外设实测](../testing/README.md) · [文档索引](../README.md)

## 1. 产品目标与设计边界

- 目标：做一台带 WiFi/BLE、RTC、SD 卡、中文输入和可扩展应用的 ESP32-S3 彩屏科学计算器。
- “快应用”的目标：向 SD 卡添加应用文件并重启/重新进入启动器后，就能看到并运行新程序，不需要重新编译或烧录固件。
- 当前主线是 **50 键矩阵 + 软件状态机 + T9 拼音**。键盘不做全键无冲，不依赖同时按键的组合功能。
- 核心原则：**矩阵只负责稳定输出事件；T9、计算器逻辑和各个快应用都放在上层状态机里。**

## 2. 固件与应用技术路线

### 2.1 固件主线：MicroPython

- 采用 MicroPython 作为固件主线，直接运行在 ESP32-S3-WROOM-1-N16R8（16MB Flash、8MB PSRAM）上。
- 选择它主要是为了快应用的“加文件即加应用”：把 `.py` 应用放到 SD 卡，由启动器扫描、导入和运行。
- 内核统一管理外设：TFT、SD、键盘矩阵、RTC、WiFi/BLE、电源与休眠。应用不得自行初始化或抢占这些硬件。
- C/C++ 保留为后期加速手段：若全屏刷新、复杂绘图或关键驱动成为瓶颈，把热点下沉为固件原生模块，应用 API 保持不变。
- 第一批联合验证：同一固件下完成屏幕初始化、键盘扫描、SD 挂载、从 SD 导入并运行一个最小应用；同时记录刷新速度、内部 RAM/PSRAM 的占用以及 SD 冷读与缓存命中的差别。

### 2.2 内存与存储分层

总体思路：**PSRAM 承担大块运行数据与缓存，SD 卡承担快应用和大型/可替换只读资源，Flash 除固件外也存一组实测容量内的紧凑只读资源，内部 SRAM 留给实时热路径。** v0.3.1 实测后调整：常用字体与 T9 的三份紧凑资产写片内 VFS 默认读取，完整字体/旧词库保留 SD 后备；不是所有资源已搬入 Flash。

| 存储层次 | 存放内容 | 约定 |
|----------|----------|------|
| 内部 SRAM | 启动关键路径、中断/SPI/DMA 热路径、栈、小块热缓存 | 不放入体积大的冷资源；显示/SD 的 DMA 缓冲优先留内部 RAM |
| Flash | MicroPython 内核、固件原生代码、启动/恢复及片内 VFS（当前 `/resources/`、设置回退 `/settings.json` 与旧预烘） | 固件本体经烧录/OTA；VFS 可在运行态按文件更新，但空间受限。当前含裁剪字体、精简图标 TTF 与 T9，VFS 11.0625 MiB 中已用6.48828125 MiB |
| PSRAM | 程序加载器本体（动态模块/字节码、模块对象、运行状态）、可复用的工作内存、FATFS 缓存（目录项、FAT 表、扇区缓存等）、资源热数据 | 8MB 为各缓冲和运行时共享的总预算，不把某一项默认当成可以独占全部容量；容量划分待实测 |
| SD 卡（FAT） | `/sd/settings.json` 用户设置、`/sd/apps/` 快应用，以及完整字体与旧 T9 后备等大资源 | 加文件即安装；只读资源按需读取并缓存。完整 Regular/Medium/Bold 三份都在 `/sd/fonts/`（各约10.7MB，逐份SHA与源相同），原 T9 在 `/sd/resources/t9/`；当前仍是后备而非默认读源，main 只会自动回退 SD Regular；片内预烘 `regular16.bin`（3755 个 GB2312 一级汉字，512,353 B）是 `regular16` 的快速表。 |

- **加载器驻留约定**：启动后让程序加载器的动态字节码/模块对象、运行状态和可回收工作内存驻留 PSRAM，退出应用时复用或释放大块缓冲，避免反复产生大碎片。
- **FATFS 缓存约定**：“FATFS 放缓存”指把 FATFS 的目录项、FAT 表、扇区等缓存分配在 PSRAM，以减少重复的 SD 读操作；这不是把 FATFS 代码搬进 PSRAM。缓存大小待定，按内部 SRAM 余量、PSRAM 预算和实际命中率调整。
- **共享 SPI 的现实限制与现状**：SD 与 TFT 共用 SCK/MOSI，FATFS/资源缓存在 PSRAM 里并不能消除总线竞争。v0.3 已把 ST7789 作为 SD 已初始化 SPI3 总线的第二设备，实板交错刷屏和文件读写通过；这不等于 SD 读没有耗时。缓存未命中时的读取会占用总线和 CPU，因此字体/词库应复用缓存；最初 SD 词库实板冷查询约12–27ms、热查询约0.4–0.85ms、打开索引1.1–3.0s，属历史数据；当前 Flash 三本打开约1.37/1.43/0.78s、热查询约0.93/0.56/0.40ms，仍有首次轮廓栅格/索引打开成本，不能默认把冷 I/O 塞进动画和按键关键路径，也不能把热门字样本当整页帧率保证。
- **实现边界（须实测）**：ESP32-S3 的常规固件由 Flash XIP 执行，PSRAM 主要作为数据与缓存扩展。这里的“加载器放 PSRAM”指 MicroPython 层的启动器字节码、模块对象、状态与缓存；MicroPython 内核、启动代码和中断/DMA 热路径不强行搬进 PSRAM。若要把原生机器码复制到 PSRAM 后执行，需单独做可行性、缓存一致性和性能验证，不能作为首版的前置假设。

共享资源目录约定：

```text
/sd/
  settings.json         # 用户设置（优先读取/写入；可被外部直接修改）
  apps/
  fonts/                # 完整后备 Regular/Medium/Bold 三份（共32,213,328 B；main 回退只用 Regular）
  resources/
    icons/               # 旧 SD 目录约定；当前精简图标 TTF 在内部 VFS
    t9/                 # 当前仍是 SD 后备：原 zh.t9 / en.t9 / manifest.json
# 片内 VFS（默认读源，v0.3.1 实测）
/settings.json          # 设置回退（SD 读取/写入失败时使用）
/resources/
  fonts/EspCalcSans-{Regular,Medium,Bold}.ttf + manifest.json
  icons/FluentSystemIcons-Regular.ttf
  t9/{zh.t9,en.t9,manifest.json}
```

**设置存储（2026-12-31）**：[src/settings.py](../../src/settings.py) 的 `SettingsStore` 实现用户设置持久化：JSON 固定为 `{"version": 1, "data": {...}}`，顶层键名是 `version`（不缩写），不设 `rev`；每次 `load()` 现读 SD，再回退片内，再回退默认值并合并，因此 SD 被外部直接修改后立即生效。`save(data)` 先写 SD，失败才写片内；每处先写同目录 `.tmp` 并回读校验 `version` 与完整内容，再替换正式文件；残留合法 `.tmp` 而正式文件缺失/损坏时，下次读取从 `.tmp` 恢复，读取不会改写或删除损坏文件。当前只接入主菜单测试输入框（`menu_field_value`），尚无设置页面，其它设置项未持久化。

**当前 T9 中文词库与模糊匹配（2026-12-20 §7.14）**：仓库 [resources/t9](../../resources/t9/) 下 `zh.t9`、`en.t9`、`manifest.json` 与归属/许可文件，由 `tools/build_t9_lexicons.py` 生成。§7.14 `zh.t9` 扩至 **40,059 条、1,711,088 B**（旧 jieba 30,000 逐项同序保留，追加 wordfreq 高频词与筛重口语；仍非完整词表），`en.t9` 未变，manifest 6,488 B；默认从片内 `/resources/t9/` 读，`T9Lexicon.all_entries` 等全量底层查询供 [T9FuzzySearch](../../src/core/t9_fuzzy.py) 使用：只接收手选字母，精确拼音频序→前缀补全（≥2字母）→一位插/删/替（≥3字母），每层去重、按最终 renderable 过滤、最多 20 条。它接入 `PinyinComposer`/`InputMethodApp`；`huanying`与漏 g `huanyin` 欢迎首选，无换位/语义/学习。详见[输入设计](input.md#当前实现与决定2026-12-20)与 [t9-fuzzy.md](t9-fuzzy.md)。

### 2.3 快应用包与内核接口

第一版已实现（2027-01-01）：解析/加载/存储在 `src/quickapps/`，启动器与前台页面在 `src/views/quickapps.py`，示例应用在 `resources/apps/`（当前只保留 `clock` 时钟；`counter` 示例已移除），宿主契约测试见 `tests/test_quickapps_host.py`。同日快应用界面改为直接使用 Firefly：应用从稳定的 `quickapps.ui` 门面导入 `ContentView` 及控件并组合页面，用 `ctx.set_view(view)` 发布，宿主只负责挂载，不再把应用文本行重建为控件；旧的 `ctx.ui.line/clear`/`lines` 兼容接口以及 `ctx.ui.set_root` 入口均已删除。

2027-01-01 实板验证（COM4，硬复位）：内部 Flash 更新 icons 字体（1,482,444 B、6,331 glyph）后启动日志为 `FIREFLY_ICON_FONT ready=1`；部署到 `/sd/apps/` 的 `clock` 与 `counter` 被发现并渲染为图标按钮；启动器与计数器整帧渲染正常，OK 键刷新为 `1` 后销毁并重建仍读到 `1`（验证后已用 AC 复位回 `0`）。注意：本板软复位后挂卡会报 `SD_STORAGE_UNAVAILABLE OSError: (-259, 'ESP_ERR_INVALID_STATE')`，硬复位即恢复 `SD_STORAGE_READY`，与快应用代码无关。

**Firefly UI 改造验证（2027-01-01）**：宿主 `test_quickapps_host` 38 项与 31 套主机回归全部通过。实板（COM4）重新部署 84 个 UI 源文件（1,588,621 B，回读 SHA-256 一致）及 4 个快应用示例文件（3,388 B），硬复位后启动日志正常（`SD_STORAGE_READY`、`FIREFLY_ICON_FONT ready=1`、`RESULT PASS SPLASH_VISIBLE_MS>=1000`、`HOME_LOOP retained`）。板端探针确认计数器 `ctx.ui.root` 为含 2 个 `TextBlock` 与 4 个 `Button` 的 `StackPanel`，旧 `line/clear/lines/max_lines` 属性均不存在；按键 `on_key` 对 OK 返回未消费（`False`）、对 DEL/AC 返回消费（`True`），`+1`/`-1`/`清零` 按钮的 `action` 依次更新文本，退出按钮动作触发 `QUICKAPP_STOPPED reason=user` 并释放根控件树；板端初始帧 SHA-256 `8fb47458…73662b`（153,600 B，105 种字节）与主机渲染一致，持久化计数复位为 `0`。验证后板已硬复位回到 Home。

**大号字形平滑性（2027-01-01）**：计数器 `regular32` 的 `0` 此前不是烘焙字形，而由设备 TTF 光栅器生成；旧 `firefly_ttf.c` 每像素只取 8×8 个点样本，覆盖率只有约 65 级，实板大号数字边缘有肉眼可见的阶梯。现将 `rasterize()` 改为 16 条垂直子扫描线（`FF_VS=16`）加每条跨度对像素的水平解析重叠积分（`FF_HCOV=256`，总分 4096 级，仍用 uint16），保持 nonzero winding、紧裁剪、24 项缓存与 ABI 不变；32 px `0` 的覆盖率级数 53→85、部分覆盖像素 117→128（`tests/test_native_ttf.py` 新增回归测试），外观更接近 FreeType 渲染。未新增烘焙字形，临时烘焙方案已撤回，`regular32` 仍只有原来的 11 个烘焙字形。固件重新编译并写入/校验 `ota_1`（raw 1,770,160 B，SHA-256 `266f8a54…fdfca4fc`；OTA padded 1,773,568 B，SHA-256 `765dd1d9…07cd6f53`），Python UI 重新部署 83 文件并全部回读一致；启动日志 `boot-after-ttf-smooth.log` 确认新固件与 RGB565 启动。实板探针确认 32 px `0` 的 mask SHA-256 为 `abb61709…d54e648d4`，与主机逐字节一致；导出的整帧与主机暗色主题参考逐像素相同（153,600 B，SHA-256 `257f1ee5…5bdd0761`），板端 `/sd/apps/counter/data/count.txt` 为 `0`。其它未烘焙的 regular24/32 动态文字也走同一新光栅器。

**入口视图按 ApplicationsView 调整（2027-01-01）**：启动器按 Figma `ApplicationsView` 改为状态栏 24 px + 阅读区：内容 `StackPanel` 四边 8 px、间距 8 px；顶部只保留一行 `regular14`、左对齐、`on-background` 的统计文案「共 N 个快应用，加载失败 M 个」；合法应用为 304×28、带应用图标的胶囊按钮，首个按钮位于 y=60。没有应用时只显示「共 0 个快应用，加载失败 0 个」；有坏清单或加载失败时只累加到同一行的失败数（仍打印 `QUICKAPP_SKIPPED` 诊断），不显示旧空态说明或错误列表。宿主 `tests/test_quickapps_host.py` 入口布局与空/坏目录断言后共 39 项通过，`test_firefly_input_navigation_host.py` 21 项通过。实板（COM4）重新部署 84 个 UI 文件（1,588,429 B，回读 SHA-256 一致）并硬复位；探针确认浅色主题下布局边界、4 个按钮/标题/提示文本、空目录与坏清单三种状态，整帧 153,600 B、SHA-256 `dbf58032…e9b782d5` 与主机（`build/flash_bundle/fonts` + 预烘 `regular16.bin`）逐字节一致；验证后板已硬复位回到 Home（`HOME_LOOP retained`）。

**Clock 按 Figma 重构实板验证（2027-01-01）**：示例目录已删去 `counter`（源码与板端 `/sd/apps/counter` 含 `data` 均已删除），板端 `/sd/apps/` 仅余 `clock`（`main.py` 1,314 B、`manifest.json` 116 B）。前台宿主改为交出完整 320×216 内容区；时钟根 `StackPanel` 四边 padding 8 px、spacing 8 px，`Border(height=164)` 槽内为水平/垂直居中的 `regular32` 时间（`on-background`），底部 304×28 无图标「退出」按钮。宿主 `test_quickapps_host.py` 39 项、`test_firefly_input_navigation_host.py` 21 项通过；浅色主题启动器（单按钮）整帧 SHA-256 `697201ad092a6e7b0827137a4283a33acca07f311188d527cb915c0d891160c1`（153,600 B）与板端探针一致。板端时钟边界 `root(0,24,320,216)`、时间槽 `(8,32,304,164)`、时间块 `(8,93,304,42)`、按钮 `(8,204,304,28)` 全部吻合；初始 `19:42` 帧 SHA-256 `faa1a58c…039db22d0`，`tick(500)` 文本不变，`tick(1500)` 更新为 `19:43` 且帧 SHA-256 `5d78a46f…1bcdebaedbc19`；激活「退出」按钮后 `exit_requested`、`reason=user`、运行时与根控件均已释放。探针后已硬复位，启动日志确认 `SD_STORAGE_READY`、`FIREFLY_ICON_FONT ready=1`、`RESULT PASS SPLASH_VISIBLE_MS>=1000`、`HOME_LOOP retained`，板停在 Home。

**ContentView 作为快应用视图（2027-01-01）**：公开入口改为 `ctx.set_view(view)`，只接受 Firefly `ContentView`（或其子类）；旧的 `ctx.ui`/`ui.set_root`/`ui.root` 已删除，`quickapps.ui` 导出 `ContentView`。`clock` 示例改为 `ClockView(ContentView)`，内部仍是 8 px/8 px 的 `StackPanel`、`Border(height=164)` 时间槽和底部 304×28「退出」按钮。宿主 `test_quickapps_host.py` 40 项、`test_firefly_input_navigation_host.py` 21 项通过；主机浅色时钟整帧 SHA-256 `0e485792…4089a53d`，暗色 `b7e3c9f1…d2f7ec78`，布局边界与 Figma `Clock` 一致。实板部署更新后的 `src`（86 文件）与 `clock` 示例（2 文件 1,782 B）后探针全部通过：`ClockView` 是 `ContentView`、`ctx.ui` 不存在、`ctx.set_view` 可用、旧 `ui.set_root/root` 不存在；`page/layout` 均为 `(0,24,320,216)`、时间槽 `(8,32,304,164)`、时间块 `(8,93,304,42)`、按钮 `(8,204,304,28)`；浅色初始 `19:42` 整帧与主机一致（`0e485792…4089a53d`），`tick(500)` 不变、`tick(1500)` 更新为 `19:43` 且整帧 `d5e7bb3a…e768124ea` 与主机一致，激活「退出」后 `exit_requested/reason=user/runtime.disposed/page._disposed` 全为真。随后硬复位启动日志确认 `SD_STORAGE_READY`、`FIREFLY_ICON_FONT ready=1`、`RESULT PASS SPLASH_VISIBLE_MS>=1000`、`HOME_LOOP retained`，板停在 Home。

每个应用一个目录：

```text
/sd/apps/
  calc/
    manifest.json
    main.py
  graph/
    manifest.json
    main.py
```

`manifest.json`（v1，UTF-8 JSON，不超过 8192 字节；旧的 `app.json` 已改名）：

```json
{
  "id": "calc",
  "name": "科学计算",
  "version": "1.0.0",
  "entry": "main.py",
  "api": 1,
  "icon": "\uF20A"
}
```

- 必填字段：`id`（1–32 字符，小写字母 `a-z` 开头，其后 `a-z0-9_-`）、`name`（1–12 字符）、`version`（1–16 字符）、`entry`（`.py` 文件名，不含路径分隔符或 `..`）、`api`（整数 `1`）。字段不能带首尾空白。
- `icon` 可选：`\uXXXX` 转义字符串（如 `"\uF20A"`）、单个 BMP 字符或整数码点，范围 U+E000–U+F8FF（Fluent 图标字体 PUA 码点）；缺省 `0xF133`（apps_20_regular）。启动器通过运行时 icons TTF 字体面按 20 px 渲染（部署到 `/resources/icons/FluentSystemIcons-Regular.ttf`）；icons 字体面不可用时回退为静态烘焙的 apps 图标。示例码点：calculator_20_regular `0xF20A`、clock_20_regular `0xF2DD`、settings_20_regular `0xF6A9`。
- 启动器：打开 Home 的「快应用」后扫描 `/sd/apps/` 下带 `manifest.json` 的子目录，合法应用按名称排序显示为带图标的 304×28 胶囊按钮（按 Figma `ApplicationsView`：内容区四边 8 px 内边距、8 px 间距）；顶部一行 `regular14` 文案始终显示「共 N 个快应用，加载失败 M 个」。没有应用时只显示「共 0 个快应用，加载失败 0 个」，不显示其它空态内容；坏清单、入口加载失败、重复 `id` 的目录被跳过并计入 M（仍打印 `QUICKAPP_SKIPPED` 诊断），不额外显示失败列表。同一时刻只运行一个前台应用。
- 应用只调用稳定的内核 API，不直接碰 GPIO。第一版已实现：
  - 界面直接使用 Firefly：从 `quickapps.ui` 导入受控门面 `ContentView`/`Border`/`Button`/`CheckBox`/`Grid`/`GridLength`/`Image`/`ScrollViewer`/`StackPanel`/`Switch`/`TextBlock`/`measure_text`/`theme_color`，编写 `ContentView` 子类（或实例）并在其中组合控件树，然后调用 `ctx.set_view(view)` 发布。宿主把该 `ContentView` 挂进状态栏下方完整的 `Border` 内容区（320×216），由应用自行设置内边距（例如 Clock 按设计稿使用四边 8 px），测量、布局、焦点导航、主题绑定与绘制均由 Firefly 负责；`ctx.set_view` 可在回调中再次调用以整体替换页面，旧页面由宿主移除并释放，未挂载的旧页面立即释放；传 `None` 可清空。视图必须是无父节点且未释放的 `ContentView`，否则报 `ValueError`；非 `ContentView` 或其它非法值报 `TypeError`。旧的 `ctx.ui`、`ui.set_root` 与 `ui.root` 接口已删除；`quickapps.ui` 不导出导航、焦点管理器和输入服务等内部实现。
  - `ctx.keys.last`、`ctx.keys.kind` 为最近按键及其类型；`on_key` 的 `event` 含 `key`（如 `'ok'`、`'up'`、`'back'`）与 `kind`（`'down'`/`'up'`）。
  - `ctx.storage.read(name, default=None)`、`write(name, value)`、`delete(name)`、`exists(name)`、`list_names()`：UTF-8 文本文件，存于应用自己的 `<应用目录>/data/<name>`；`name` 为 1–64 字符的 `[A-Za-z0-9._-]`，拒绝 `.`/`..`。
  - `ctx.clock.now_ms()` 与 `ctx.clock.time_text()`（`HH:MM`，时间不可用时 `--:--`）。
  - `ctx.system.exit()` 请求退出并返回启动器；`ctx.manifest`/`ctx.id`/`ctx.name`/`ctx.version`/`ctx.api` 为应用信息。
- 生命周期已实现，四个回调均可选：`on_start(ctx)`、`on_key(ctx, event)`、`on_tick(ctx)`、`on_exit(ctx)`。入口脚本在导入时执行（异常或回调非可调用者视为加载失败）；`on_tick` 由 InputService 的共享 tick 驱动；`on_exit` 在正常退出、BACK 返回或页面销毁时调用一次。
  - 按键归属：应用在前台时，按键事件由焦点控件沿父链冒泡，经过宿主时先调用 `on_key(ctx, event)`。`on_key` 返回真值表示消费，Firefly 的默认处理被跳过；返回 `None`/`False` 则继续交给 Firefly：方向键移动焦点，OK/EXE 激活当前焦点控件（`Button(action=...)` 的 `action(now_ms)` 被调用，时钟示例用该方式触发「退出」）；`on_key` 无需处理这些默认按键。BACK 按下若未被 `on_key` 消费，则由导航宿主弹回启动器。应用请求退出（`ctx.system.exit()`）后宿主立即以 `navigator.pop()` 关闭页面、释放控件树并恢复启动器焦点。
  - 错误：`on_start` 抛异常时记录 `QUICKAPP_ERROR`，不进入应用并弹「应用启动失败」对话框；`on_key`/`on_tick` 抛异常以及按钮等控件 `action` 抛异常时记录错误，弹回启动器并弹「快应用出错」对话框；控件 `action` 的异常由应用 UI 包装隔离，不会冲出 Firefly 的输入派发。出错路径不调用 `on_exit`。
- 尚未实现：卡死看门狗与软复位、统一事件层、计算器、完整的外设服务；当前应用不是安全沙箱，与宿主共用同一 MicroPython 解释器，死循环或内存耗尽可能拖垮系统，只运行用户可信的轻量扩展。

---

继续阅读：[键盘、模式与 T9 输入设计](input.md) → [实施顺序与待定事项](roadmap.md)
