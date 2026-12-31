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

首版每个应用一个目录，入口脚本为 `main.py`：

```text
/sd/apps/
  calc/
    app.json
    main.py
  graph/
    app.json
    main.py
```

`app.json` 草案：

```json
{
  "id": "calc",
  "name": "科学计算",
  "version": "1.0.0",
  "entry": "main.py",
  "api": 1
}
```

- 必填字段：`id`、`name`、`version`、`entry`、`api`；`api` 表示所需的最小运行时接口版本。后续可增加图标、作者、权限声明等可选字段。
- 启动器扫描合法清单，展示应用列表并只运行一个前台应用。
- 应用只调用稳定的内核 API，不直接碰 GPIO。首版 API 规划：`ui`（绘图、文字、局部刷新）、`keys`（按键事件）、`storage`（自己的应用目录）、`clock`（RTC）、`system`（退出、返回启动器、重启）。
- 生命周期草案：`on_start(ctx)`、`on_key(ctx, event)`、`on_tick(ctx)`、`on_exit(ctx)`。控制台、屏幕和按键由内核统一调度，应用通过事件驱动，不写自己的死循环。
- 应用抛出可捕获异常时，内核记录错误并退回启动器；应用卡死时由看门狗触发软复位并回到启动器。
- MicroPython 应用不是安全沙箱：同一解释器内的死循环或内存耗尽可能拖垮系统，首版面向用户可信的轻量扩展，不运行不可信代码。

---

继续阅读：[键盘、模式与 T9 输入设计](input.md) → [实施顺序与待定事项](roadmap.md)
