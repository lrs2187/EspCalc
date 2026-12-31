# EspCalc Board Keys · PySide6 桌面按键台（协议 v2）

为 ESP32-S3 上的 EspCalc 固件 UI 提供一个 Windows 桌面操作界面：在电脑上点屏幕键盘，经串口把真实按键事件送进固件的 `MatrixKeyboard` → `main._run_home_live` 输入链，适合手工点按、长按、测试新中文多击输入。界面外观使用 **Qt 默认系统 UI**：窗口与控件都是原生 QPA/Qt Widgets，跟随系统主题、调色板和字体，不再加载手写 QSS 或自定义主题。除日志正文外的界面文案为中文；**键盘区沿用 Figma Board 的配色**（`#5A5A5A` 石墨灰板面、`#8E8E93` 键帽、白色字形），日志使用 **Maple Mono NF CN**，**50 个键全部可点**。

> 当前状态（2026-12-20 晚，v2.1.0）：固件已把 **KEY8→`page_up`、KEY14→`page_down`** 加入 `src/core/keyboard.py` 的 `KEY_ROLES`。catalog 从源文件动态读取为 **23 个绑定角色 / 50 个物理键 / 27 个真实未绑定键**（50−23=27；旧读数 29 是在这两个角色加入之前）。最终离线 fake 回归 **142 项 OK**，随后在 lead 批准并部署新固件/新 UI 后完成了 **COM4 真板短烟测**：真实 `READY v=2 input=poll keys=23 roles=23 physical=50 unbound=27`；KEY8/KEY14 实走 D/U `page_up`/`page_down` 并收到真 `UI_KEY ... handled=True`（revision 16→17→18）；抽验仍未绑定的 KEY7 走 K/role=None，ACK OK UNBOUND、固件 `HOME_KEY_IGNORED` 且无 UI_KEY。详见下文「v2.1.0 实板烟测」。
>
> **限制与恢复仍有效**：新固件下正常 Disconnect 仍可观察到 `SD_STORAGE_UNAVAILABLE` / `DISPLAY_READY ... bus=private` / `HOME_INTERACTIVE 1`；随后经 lead 批准的 **一次 GUI Hard reset** 已真实恢复 `SD_STORAGE_READY` + `bus=shared` + `HOME_INTERACTIVE 1`，最终窗口关闭、串口释放、无 Python 进程。本次短测未触发中文首键重同步渲染；ACK 超时仍为 5 s、心跳 8 s，未改超时。旧 v2.0.0（21/29）实板证据仅作历史存档，不当作新翻页键证据。

![Qt 默认系统界面按键台（中文界面、跟随系统原生主题、Figma Board 灰阶键盘；假串口/内存模拟板演示）](../../build/board-keys-work/screenshots/pyside-active.png)

> **2026-12-31 系统键帽重排（当前生效）**：固件 `KEY_ROLES` 把 Back 改为 `KEY10`、OK 改为 `KEY13`；`KEY7`（设置）与 `KEY9`（菜单）仍未绑定。桌面按键台 `layout.py`/`gui.py` 同步为：上排 `SHIFT(KEY3)`、`ALPHA(KEY4)`、`Up(KEY5)`、`设置(KEY7)`、`PageUp(KEY8)`；行间 `Left(KEY11)`、`Right(KEY6)`；下排 `菜单(KEY9)`、`返回(KEY10)`、`Down(KEY12)`、`确定(KEY13)`、`PageDown(KEY14)`（开关位置未动，仍为 23 绑定 + 27 未绑定）。2026-12-31 已将更新后的 MicroPython UI 重新部署到实板（71 个文件哈希一致），实板 raw REPL 与重启日志确认新映射生效；原生 C 固件未重烧。下方 v2.1.0 实板记录与测试计数是 2026-12-20 旧键帽/旧映射的历史证据。
>
> 2026-12-26：界面最终调整为 **Qt 默认系统 UI**（撤掉手写 MD3 样式表与自绘外观，跟随系统原生主题）；除日志正文外界面保持中文，日志为 Maple Mono NF CN，键盘区继续沿用 Figma Board 的灰阶配色。只改 `gui.py` 的呈现层及对应测试/文档，controller / protocol / catalog / layout 未改。下方 v2.1.0 实板记录与截图证据保留为历史记录。

## 启动（本机已装好隔离环境）

在 `C:\Users\lrs2187\Projects\EspCalc` 下运行：

```powershell
& '.\build\board-keys-work\venv\Scripts\python.exe' .\tools\board_keys\run.py
# 或显式指定：
& '.\build\board-keys-work\venv\Scripts\python.exe' .\tools\board_keys\run.py --port COM4 --baud 115200
```

- 也可从 `tools` 目录运行 `..\build\board-keys-work\venv\Scripts\python.exe -m board_keys`。
- 需要图形桌面；不需要联网。窗口约 1114×912（本机 Windows 11 原生深色主题，默认缩放 0.82，适合 1920×1080；原生样式不同时尺寸会略有变化），`--scale 0.4..2.0` 可缩放键盘；启动时会按包含系统标题栏的最终窗口尺寸在所在屏幕的可用区域内居中。日志字体在本机缺失时，可把 `MapleMono-NF-CN-Regular.ttf` 放到用户字体目录 `%LOCALAPPDATA%\Microsoft\Windows\Fonts` 或 `%WINDIR%\Fonts`，GUI 启动时会显式注册它。
- `--list-ports` 只枚举串口后退出，不打开端口。`--port` 缺省 `COM4`，`--baud` 缺省 `115200`，均沿用 `tests/board_runner.py` / `tools/deploy_ui.py` 的现有设置。
- 依赖：Python 3.14.7、**PySide6-Essentials 6.12.1**（含 shiboken6；Qt 6）、**pyserial 3.5**。没有任何 Tkinter 运行时依赖。
- 未向系统 Python 全局安装。隔离 venv 位于 `build/board-keys-work/venv`，如需重建：

```powershell
& 'C:\Python314\python.exe' -m venv .\build\board-keys-work\venv
& '.\build\board-keys-work\venv\Scripts\python.exe' -m pip install -r .\tools\board_keys\requirements.txt
```

旧的 `E:\ESP\...\python.exe`（IDF Python）有 pyserial 但**没有 PySide6**，不能启动新版 GUI。

## 界面与操作

- **串口 / 波特率 / 刷新 / 连接 / 断开**：点击“连接”前端口与波特率可选；连接期间锁定，断开后可改。端口下拉来自 `pyserial.tools.list_ports.comports()`，只枚举不打开；默认优先 COM4，其次 Espressif USB VID:PID 303A / USB JTAG，再其次第一个口。下拉缺省项 `COM4（未列出）` 仍允许在端口未列出时手工尝试。
- **状态区**：原生 QFrame 面板跟随系统主题，只切换文字与 `tone` 属性（供离线测试识别）。“未连接”→“正在连接 · 加载 RAM 桥接”→“已连接 · 桥接运行中”（显示端口/波特率/RTT ms）；清理/恢复时显示“正在断开 · 恢复界面”“正在关闭 · 正在释放串口”“正在恢复 · 等待界面”；失败/需注意的断开显示“已断开 · 需要处理”，成功恢复显示“已断开 · 界面已恢复”。重新点击“连接”，或用“恢复界面”/“硬件复位”即可重试。
- **点按（默认）**：点一下/按一次快捷键，立刻发 down + up。适合普通点按，也可快速连点同一数字测试新版拼音 500 ms 多击窗口。
- **按住**：鼠标按住键只发 down，松开才发 up；快捷键同理（keydown 发送并在自动重复时去重，keyup 抬起）。切到点按、窗口失焦、点“全部释放”都会发协议 `R` 释放当前按住键。
- **全部释放**：窗口失焦/异常后再发一次安全的总释放 R；并清除界面按住状态。
- 支持焦点与无障碍：50 个键都是真实 `QAbstractButton`，有 accessibleName/工具提示。悬停/键盘聚焦某键时底部提示显示 `KEY43 · digit1 ...` 或 `KEY7 · 设置 · 未绑定（role=None）— 仍可点击 ...`。

### 键盘快捷键（可选）

| 快捷键 | 角色/键 | 快捷键 | 角色/键 |
|---|---|---|---|
| `0`–`9` | `digit0`–`digit9` | 方向键 | `up` / `down` / `left` / `right` |
| `PageUp` / `PageDown` | `page_up` / `page_down` | `Enter` / 小键盘 Enter | `ok` |
| `Esc` | `back` | `Backspace` | `del` |
| `S` / `A` | `shift` / `alpha` | `C` / `X` | `ac` / `exe` |
| `Backspace` | `del` | `S` / `A` | `shift` / `alpha` |
| `C` | `ac` | `X` | `exe` |

快捷键是数字/字母键码映射，不是文本字符输入；焦点在日志/端口下拉等文本控件时禁用，以免输入冲突。23 个有固件角色的键均有快捷键（`PageUp`→`page_up`、`PageDown`→`page_down` 对应右侧长滚动键的上下两半）；27 个没有固件角色的键（菜单、设置、空白符号键、× ÷ + −、小数点等）没有伪映射的快捷键，但仍可鼠标点击并测试未绑定（UNBOUND）路径。

### 日志

- **开发板输出**：设备原始文本（固件 `KG_READY`、`UI_KEY`、`HOME_ACTION`、`HOME_KEY_IGNORED`、`UI_KEY`、启动标记等），只读，带时间戳。两栏日志使用原生纯文本与系统主题默认前景色（不再按事件着色），正文保留固件/协议原文，字体为 Maple Mono NF CN。
- **发送日志**：主机 TX、`KG_ACK` 的 OK/失败、RTT（发→收 ACK 的墙钟毫秒）、状态/恢复说明及 UNBOUND 解释。“清空”只清显示，不影响连接。
- `TX #n D role` / `TX #n U role` = 23 个绑定键走角色路径，包含 KEY8 `page_up` 和 KEY14 `page_down`。
- `TX #n K down KEYn` / `TX #n K up KEYn` = 27 个未绑定键走物理键路径；ACK 显示 `op=kdown/kup ... role=none UNBOUND ...`。对已绑定的 KEY8/KEY14 不再发 K。
- 未绑定键点下后：桥会收到 `ACK OK kdown`；真实固件的 `_run_home_live` 对 `role is None` 的 down 事件打印 `HOME_KEY_IGNORED key=KEYn cell=N role=none` 并 `continue`，**不调用 navigator，不产生 UI_KEY / HOME_ACTION**。GUI 看到该行时在 Send log 明确写 `UNBOUND KEYn was delivered ... No UI_KEY and no UI action (expected).`。没有这条回显时只表示 `ACK OK`，底部提示仍在等待固件忽略回显，绝不伪造成功 UI 输入。
- 绑定键的 `ACK OK` 表示桥/固件输入入口已接受并调用导航；是否真的改变屏幕状态仍以 Board output 的 `UI_KEY` / `HOME_ACTION` 等真实回显为准（重复按相同模式可能不重绘）。

## 50 个物理键：23 个有角色 + 27 个可点但未绑定

键表不是硬编码在 GUI：`catalog.py` 从 `src/core/keyboard.py` 读取 `ROWS/COLS/matrix_key/KEY_ROLES`；`--` 表示 `role=None`。

| KEYn | role | KEYn | role | KEYn | role | KEYn | role |
|---|---|---|---|---|---|---|---|
| KEY3 | `shift` | KEY4 | `alpha` | KEY5 | `up` | KEY6 | `right` |
| KEY8 | `page_up` ⬆ | KEY10 | `back` | KEY11 | `left` | KEY12 | `down` |
| KEY13 | `ok` | KEY14 | `page_down` ⬇ | KEY33 | `digit7` | KEY34 | `digit8` |
| KEY35 | `digit9` | KEY36 | `del` | KEY37 | `ac` | KEY38 | `digit4` |
| KEY39 | `digit5` | KEY40 | `digit6` | KEY43 | `digit1` | KEY44 | `digit2` |
| KEY45 | `digit3` | KEY48 | `digit0` | KEY52 | `exe` |  |  |

**新绑定翻页键**：KEY8=`page_up`（右侧长滚键上半，cell=5）、KEY14=`page_down`（下半，cell=11）。二者仍保留参考图的双箭头图标，不额外破坏外观；离线启动即可在悬停底栏/工具提示/无障碍名看到 `page_up` / `page_down`、“绑定按键”、“快捷键 PageUp”/“PageDown” 和 `D + U`，不会显示“未绑定”。连接后按真实 READY 校验的同一键表走 D/U，日志显示 `D page_up`/`U page_up` 与 `D page_down`/`U page_down`；按钮、点按/按住、快捷键、无障碍都按已绑定翻页键处理。

未绑定（role=None，计 27）：`KEY7, KEY9, KEY15–KEY32, KEY41, KEY42, KEY46, KEY47, KEY49, KEY50, KEY51`。它们的外观和可点性**不置灰、不 disabled**，与有角色键相同；悬停提示/无障碍描述明确标 `未绑定（role=None）`。有角色键的图例（中英/ABC/DEF/…、DEL/AC/EXE/×÷+−/数字等）按参考图保留；未绑定键不冒充“可用输入”。

## 串口线协议 v2（主机侧编解码纯函数）

既有仓库 `tests/board_runner.py`、`tools/deploy_ui.py` 证明：raw REPL 进入用 `Ctrl-C Ctrl-B Ctrl-C`、`Ctrl-A` 上传、`Ctrl-D` 运行、raw 回复以 `0x04` 分隔；COM4 @ 115200。固件原先没有主机按键协议，因此本工具在连接时经 raw REPL **在 RAM 中**装入桥。

主机 → 板（ASCII 行，`\n`；seq 为正整数）：

| 命令 | 语义 |
|---|---|
| `D <seq> <role>` / `U <seq> <role>` | 仅绑定角色：按下/抬起，覆盖全部 23 个角色（含 KEY8 `page_up` / KEY14 `page_down`） |
| `K <seq> down KEYn` / `K <seq> up KEYn` | 仅未绑定物理键：注入 `(kind, cell, key_number, None)` |
| `R <seq>` | 释放当前按住（角色或物理键都适用，未按住也成功） |
| `P <seq>` | 心跳 ping，板回 `KG_PONG seq=N` |
| `Q <seq>` | 优雅退出桥：先释放按住，ACK 后面板返回 raw REPL |

板 → 主机关键回显：

```text
KG_READY v=2 input=poll keys=23 keymap=KEY3:shift,... physical=KEY3:0,KEY4:1,...
KG_ACK seq=12 op=down ok=1 role=digit1 key=KEY43 cell=42 held=digit1
KG_ACK seq=13 op=up ok=1 role=digit1 key=KEY43 cell=42 held=none
KG_ACK seq=14 op=kdown ok=1 role=none key=KEY7 cell=4 bound=0 held=KEY7
KG_ACK seq=15 op=kup ok=1 role=none key=KEY7 cell=4 bound=0 held=none
KG_ACK seq=16 op=release ok=1 released=KEY7 held=none
KG_PONG seq=17
KG_ERR reason=bad-args cmd=...
```

失败例：`KG_ACK seq=N op=kdown ok=0 role=none key=KEY7 cell=4 bound=0 reason=busy held=digit1`；未按住抬起 `reason=not-held`；重复按住 `already-held`；未知角色 `unknown-role`；未知物理键 `unknown-key`；未知命令 `unknown-command`。对已绑定 KEY 发 `K down` 会被拒：`reason=use-role bound=1 role=<role>`（强制绑定键走 D/U 的真角色路径）。holding token 对角色是小写 role，对物理键是 `KEYn`。

`KG_READY` 由板上的 core 源构造并校验：当前 `keys=23`、`keymap=` 23 条（包含 `KEY8:page_up`、`KEY14:page_down`）、`physical=` 全部 50 个非空矩阵格 `KEYn:cell`。主机逐项与本地 `src/core/keyboard.py` 的期望比对，不一致则拒绝激活，避免把 23 个角色映射到错键或把两个翻页键误当未绑定。

### 主机状态机

`controller.py` 只有一个 `SerialController`/一个 pyserial handle；连接/恢复/硬复位只在状态允许时操作。所有发送在调用线程串行写入，没有并发写。实板首键同步拼音渲染阻塞 1.9–2.5 s 后，调整为 **ACK 超时 5.0 s、心跳间隔 0.9 s、心跳超时 8.0 s、退出排空 4.0 s**（仍为有限超时，板端 watchdog 15 s）。TAP 每次发独立 seq 的 D+U；ACK 只更新 RTT/日志，不改变按住状态。真实 HOLD 带 generation 才可修改 `held_role/held_key`，旧 ACK 不会污染新 TAP/新 HOLD。HOLD 先乐观标记再以当前 generation 的 ACK 校准。TAP 时若真的还按着键会被拒，先 `Release all`。

## 仅 RAM 注入、恢复与资源安全

- 连接 = pyserial 打开一个口（`timeout=0, write_timeout=3`）→ raw REPL → Ctrl-A 写脚本 → Ctrl-D 执行。**从不打开第二个串口句柄**；连接期间禁用端口/波特率编辑及 Connect。
- 板端桥（`bridge_agent.py` + `bridge_state.py`，MicroPython 语法；用 `device_script.py` 拼成一个 raw REPL 载荷）只把 `main.MatrixKeyboard` 换成 `_KGSerialKeyboard`，把 `main._save_log` 换成仅打印（避免写 `/splash_timing.log`），然后用既有固件 `main.run(live=True)` 跑真实界面循环。桥自身不调用刷写、擦除、NVS、文件写入 API。
- 它仍会经过**原固件正常启动流程**（例如原样保留的 OTA confirm、读 SD 字体、初始化显示）。为了在 Ctrl-C 打断旧 UI 后重入，脚本在 `main.run` 前做 RAM 预检 `os.umount('/sd')`（仅当已挂载）并 `gc.collect()`，输出 `KG_PREFLIGHT ...`。这是潜在硬件风险，见下。
- 串口 I/O 异常/设备拔除：控制器捕到异常，关闭句柄，显示 `ATTENTION` 与重试提示；不会留半开端口。
- **断开**：如持有角色/物理键先发 U/K up，再发 Q；ACK 后退出 raw REPL（`Ctrl-B`）并 `Ctrl-D` 软复位回正常固件；监控到 `RESULT PASS SPLASH_VISIBLE_MS>=` / `HOME_KEYBOARD READY ` / `HOME_INTERACTIVE 1` 才标绿（干净断开）；超时则转失败提示。**实板注意**：绿色 UI RESTORED 只证明固件回到可交互 HOME；实测 Ctrl-D 后是 `HOME_INTERACTIVE 1` 但 `SD_STORAGE_UNAVAILABLE OSError (-259)` / `DISPLAY_READY ... bus=private`，并非原始启动态。要恢复 SD/shared 用一次“硬件复位”：在 raw REPL 执行 `machine.reset()`，关闭并重开同一 COM 口（实板第 5 次重试成功），观测正常启动标记后释放。“恢复界面”用于已关闭串口但想重新软复位恢复 UI；成功后底部错误提示会清除。
- **窗口关闭**：先走与“断开”相同的清理；最多等 6 s，超时则强制 `force_close()` 关句柄并退出，提示板端 watchdog 会在约 15 s 串口无主机输入后软复位恢复。`run()` 的 finally 也保证异常退出关句柄。正常有事件循环的关闭路径有 Qt 测试；进程被强杀不可能由本进程关句柄。

## 测试（纯主机、fake serial、可重复）

从 `C:\Users\lrs2187\Projects\EspCalc\tools`：

```powershell
& '..\build\board-keys-work\venv\Scripts\python.exe' -m unittest discover -s board_keys/tests -t . -v
```

当前 v2.1.0 结果（2026-12-20 晚，PySide6 6.12.1 / Python 3.14.7，**离线 fake / Qt offscreen；测试不打开 COM4**）：实板烟测后两次复跑均 **Ran 142 tests — OK**（最终一次 1.598s，此前 1.578s；较早一次 `-v` 为 3.933s；墙钟耗时随机器负载变化）。逐模块计数：protocol 20、bridge_state 26、device_script 7、catalog 6、controller 46、layout 11、gui(Qt offscreen) 26。**2026-12-26 Qt 默认系统 UI 调整及窗口居中修复后** GUI 为 31 项（全通过）；全套 `Ran 147 tests`，唯一失败仍是基线既有且与 GUI 无关的 `DeviceScriptTests.test_payload_is_ascii_and_matches_script`（`19747 != 19748`，来自既有未提交改动），其余 146 项通过。较上一版 138 项新增 4 个：离线和实路径的 KEY8/14 已绑定翻页断言、`page_up`/`page_down` 的 D/U 编解码、物理 K 对已绑定翻页键的拒绝、对应热键/无障碍/说明验证。另保留此前超时、tap/hold ACK generation、快速六击、恢复后清提示等回归。

- `tests/fake_board.py` 是内存模拟板：伪 raw REPL、FakeSerial、FakeClock、BridgeState 和主机可观测的固件风格回显。GUI 测试用 `QT_QPA_PLATFORM=offscreen`，真实创建 Qt 窗口/按钮、按 `.click()` 或发送 QKeyEvent，逐 tick 驱动同款 `_pump()`/controller；**未用真实串口、未打开 COM4**。
- GUI 覆盖：全部 50 键 enabled/可见/同色；**23** 绑定（含 KEY8/KEY14）点击发 D/U 并收 ACK + UI_KEY；**27** 未绑定点击发 K down/up、记 UNBOUND、固件只回 HOME_KEY_IGNORED 且不发 UI_KEY；离线悬停/工具提示/无障碍名对 KEY8/KEY14 显示已绑定和 `PageUp`/`PageDown`；HOLD 指针与快捷键、自动重复去重、焦点输入框禁用快捷键、模式切换/失焦/Release all；断开/恢复/硬复位/脚本失败/拔线重试/窗口关闭超时等。2026-12-26 Qt 默认系统 UI 调整及窗口居中修复后 GUI 共 **31 项全通过**：新增 Figma 键盘色值（板面/键帽/字形）与日志字体实际解析为 Maple Mono NF CN Regular 的回归，并验证窗口无内联/级联样式表、端口/波特率/按钮均为原生 Qt 控件、日志为纯文本；启动路径回归会先显示最终窗口，再断言包含标题栏的窗口框在可用屏幕区域居中。
- controller 覆盖：raw REPL 握手、READY 校验/错键表拒绝、单句柄、ACK 超时、心跳、脚本失败清理、held 状态、K/D 混用拒绝、软复位恢复、硬复位 USB 重枚举；新增实路径断言：KEY8/KEY14 只走 D/U 并触发 UI_KEY，对其 `tap_key`/`hold_key_down` 被本地拒绝（须走 role API）。
- protocol/bridge 覆盖：编解码、非法行、all 23 roles + all 50 physical roundtrip、新 `page_up`/`page_down` 的 D/U ACK、对已绑定 KEY8/KEY14 的 K 拒绝（`use-role`）、busy/already-held/not-held/unknown、release/quit 清理。
- layout 覆盖：参考图坐标 50 个不重叠回合法的键、图例/图标/热键映射。

只读枚举可用 `python tools\board_keys\run.py --list-ports`（不开串口）。

## 交付文件

目录 `tools/board_keys/`：

- `gui.py` — PySide6 **Qt 默认系统 UI**（跟随 QPA 原生主题，无手写 QSS；除日志正文外 UI 为中文；只有键盘区用 QPainter 自绘 Figma Board 灰阶键帽/字形，其余为原生 Qt 控件；日志使用 Maple Mono NF CN）+ 50 个真实 QAbstractButton、日志、快捷键、关闭清理；角色/绑定/未绑定状态与计数从 catalog 动态获得。布局仍按 `layout.py` 的参考图几何。
- `layout.py` — 参考图几何、图例、热键与提示（23 个角色均有快捷键）；`catalog.py` — 从固件源码动态加载并校验 23 绑定 / 50 物理键表。
- `protocol.py` — v2 纯主机编解码/ACK/READY；`controller.py` — 单串口状态机。
- `bridge_state.py`、`bridge_agent.py`、`device_script.py` — 板端 RAM 桥/测试载荷。
- `run.py`、`__main__.py`、`requirements.txt`、本 README。
- `tests/` — 全部离线测试与 fake board。

参考图/截图/报告在 `build/board-keys-work/`：`reference-keypad.png`、`figma-board-main.png`（Figma Board 原始读取 `figma-board-current.json` 的渲染）、`screenshots/pyside-idle.png`（未连接，Qt 默认系统 UI/中文界面/Figma Board 灰阶键盘）、`screenshots/pyside-idle-pagekeys.png`（**离线 fake/未连接**：悬停 KEY8，底栏提示 `KEY8 · page_up · 快捷键 PageUp — 点按或按键发送 D + U page_up（绑定按键）`）、`screenshots/pyside-active.png`（**仅内存假串口，无 COM4**：点按 digit1 两次、KEY8 与 KEY14 均用 D/U 收到 `UI_KEY ... page_up/page_down`、点仍真正未绑定的 KEY7 才得到 `HOME_KEY_IGNORED`；按住 Shift 的按下态、Maple Mono NF CN 日志）、`report.md`。以上三张当前截图取自本机 Windows 11 原生深色主题。**v2.1.0 当前实板证据**是 `smoke-real-23keys-*.png`、`smoke-real-23keys-board-output.txt`、`smoke-real-23keys-send-log.txt`、`smoke-real-23keys-events.json`（原始记录，helper 尾部格式化异常使 success=false；交互均已发生）、`smoke-real-23keys-verified.json`（从原始记录提取的已核对结果）和 `smoke-real-23keys-restore-events.json`（一次 GUI Hard reset 恢复）；旧 `smoke-real-*.png` 保持 v2.0.0 历史原样。

## v2.1.0 实板烟测（当前，2026-12-20 晚，COM4 @ 115200）

真实 PySide6 窗口 + `BoardKeysApp` + `SerialController` + pyserial 驱动；未改固件、未写板上文件。三次 Connect 尝试（前两次的 helper 在真实交互后出现纯脚本 TypeError，不是产品/固件失败，证据分别归档在 `evidence-v21-attempt1-helper-predicate-bug/`、`evidence-v21-attempt2-helper-string-dict-bug/`、`evidence-v21-attempt3-interactions-passed-helper-tail-logging-bug/`）中，每次都真实得到 `READY v=2 input=poll keys=23 roles=23 physical=50 unbound=27`。第三次原始记录 `smoke-real-23keys-events.json`：

- **真实 READY**：23 个角色含 `KEY8:page_up`、`KEY14:page_down`；50 个物理格含 `KEY7:4, KEY8:5, KEY9:6, KEY13:10, KEY14:11`；27 个未绑定不再包含 KEY8/14、仍包含 KEY7。
- **仍未绑定的真实 KEY7**：按真实 GUI 按钮 → `TX #1 K down KEY7 role=none UNBOUND` / `TX #2 K up KEY7 ...`；`ACK #1 OK kdown KEY7 role=none UNBOUND held=KEY7 RTT 20 ms`、`ACK #2 OK kup ... held=none RTT 20 ms`；真实固件 `HOME_KEY_IGNORED key=KEY7 cell=4 role=none`，无 KEY7 的 UI_KEY/HOME_ACTION；整轮只有这一条 `HOME_KEY_IGNORED`。
- **进入编辑器**：真实按钮 KEY12/down → UI_KEY handled=True revision=2；KEY10/ok 两次 → handled=True revision=3/4（到 `to_page=测试`）。随后 **12 次真实 KEY52/EXE** 全部 `UI_KEY key=KEY52 role=exe ... handled=True`，revision 5–16。按固件源码，无候选时 EXE 在编辑器插入换行，用于构造超过一屏的文本；日志未打印 LCD 文本/行号，因此没有声称肉眼或像素直接确认 Ln。
- **KEY8 已绑定 `page_up`**：`TX #38 D page_up` / `#39 U page_up`；`ACK #38 OK down page_up held=page_up RTT 28 ms`、`ACK #39 OK up page_up held=none RTT 28 ms`；真 `UI_KEY key=KEY8 role=page_up logical=page_up from_page=测试 to_page=测试 handled=True render_ms=65 show_ms=125 revision=17`。无 KEY8 的 UNBOUND/HOME_KEY_IGNORED/K 命令。
- **KEY14 已绑定 `page_down`**：`TX #40 D page_down` / `#41 U page_down`；`ACK #40 OK down page_down held=page_down RTT 20 ms`、`ACK #41 OK up page_down held=none RTT 43 ms`；真 `UI_KEY key=KEY14 role=page_down logical=page_down ... handled=True render_ms=67 show_ms=125 revision=18`。无 KEY14 的 UNBOUND/HOME_KEY_IGNORED/K 命令。
- **翻页效果边界**：固件 `InputMethodApp` 的 `page_up/page_down` 调 `_page(-1/+1)` 移动六行 viewport/光标并在 handled 时刷新；实板观察到 `handled=True`、logical=page_up/page_down、每次 revision 16→17→18 递增，且无任何忽略。`UI_KEY` 不带 Ln/viewport，不能从串口日志直接量 Ln 变化；本次未抓 LCD 摄像头，故只声称真实固件确认 handled 并产生新 revision。
- **传输健康**：`TIMEOUT=0`、`Unexpected ACK=0`、`fail_send=0`；36 条 ACK 的最大观测 RTT **43 ms**；`ACK_TIMEOUT=5.0 s`、`HEARTBEAT_TIMEOUT=8.0 s` 未改。短测没有触发中文首键约 2 s 的同步渲染，不断言本轮重新测了中文重渲染。
- **正常 Disconnect**：点 GUI Disconnect → `TX #43 Q`、`ACK #43 OK quit RTT 20 ms`、`KG_STOPPED reason=quit`、Ctrl-B/Ctrl-D；最终状态记录 `disconnected` level=ok、`Disconnected - firmware UI restored; serial port released.`，串口已释放。**仍有已知残留**：真实软重启打印 `SD_STORAGE_UNAVAILABLE OSError: (-259, 'ESP_ERR_INVALID_STATE')`、`DISPLAY_READY ... bus=private`、`HOME_INTERACTIVE 1`（与 v2.0.0 相同）。
- **一次 GUI Hard reset 恢复**：仅点 GUI `Hard reset` 一次（`smoke-real-23keys-restore-events.json` success=true），回到 disconnected/level ok/serial_open=False；真实日志 `TTF_FONT_READY ... glyphs=5032`、`SD_STORAGE_READY path=/sd capacity_bytes=3904897024 sector_bytes=512 free_bytes=3861946368`、`DISPLAY_READY landscape=320x240 spi_hz=10000000 bus=shared`、`HOME_INTERACTIVE 1`；状态牌 `DISCONNECTED · UI RESTORED`，底栏恢复默认 muted 提示（最终清提示修复本次实板已验证）。随后关闭窗口：`closed=True state=disconnected held_role=None held_key=None serial_open=False`；`Get-Process python,pythonw` → `NO_PYTHON_PROCESSES`。

当前实板 PNG：`smoke-real-23keys-ready.png`、`smoke-real-23keys-unbound-key7.png`、`smoke-real-23keys-editor.png`、`smoke-real-23keys-editor-longtext.png`、`smoke-real-23keys-page-up.png`、`smoke-real-23keys-page-down.png`、`smoke-real-23keys-after-hard-reset.png`。原始 helper 的 `success=false` 仅因它在 Disconnect 之后组装 `CHECKS.disconnect.tail_send` 时漏传可选 needle 参数抛 `TypeError: new_send() missing 1 required positional argument: 'needle'`；其真实交互与 Disconnect 已发生，已在 `smoke-real-23keys-verified.json` 从原始事件逐条提取核对，并由独立恢复 helper 完成一次 Hard reset。未隐瞒失败记录。

## 历史实板烟测（旧 v2.0.0 固件 21/29；仅存档，不当作当前页键证据）

> **以下是历史实板证据（旧固件 21/29），不是当前 23/27 映射的记录。** 这些测试发生在 2026-12-20 较早的固件/UI（v2.0.0）：当时 KEY8/KEY14 还没有绑定，故其中写到的 21/29、以及「KEY8 得到 UNBOUND」都是真实的当时结果；当前 v2.1.0 已把 KEY8 重绑为 `page_up`、KEY14 为 `page_down`（23 绑定、27 未绑定），新实板结果见上一节。旧文不能用来否定新的实测结果。

实板证据（旧固件历史）在 `build/board-keys-work/smoke-real*`，失败历史分别保留在 `evidence-attempt2-before-timeout-fix/`、`evidence-attempt3-aborted-script-error/`、`evidence-attempt4-completed-interactions-report-bug/`、`evidence-attempt5-tap-ack-race/`；`report.md` 有完整经过。当时成功轮 `smoke-real-events.json`：`success=True`，窗口已关、`state=disconnected`、无保持键、`serial_open=False`，无任何 Python 进程。

1. **当时已实板验证（旧映射，COM4 @ 115200，PySide6 真窗口 + pyserial）**：READY `v=2 input=poll keys=21 roles=21 physical=50 unbound=29`。绑定键走 D/U，实板抽验的 KEY12/down、KEY10/ok、Alpha、digit2 等都有 `ACK OK` 与真 `UI_KEY ... handled=True`；未绑定键走 K/role=None，旧固件实板实测 KEY8 得 `ACK OK kdown/kup ... UNBOUND`，固件 `HOME_KEY_IGNORED key=KEY8 cell=5 role=none` 且无 UI_KEY/HOME_ACTION。未在实板逐键点过的其余键由离线回环覆盖（见限制 6）。按住 Shift 实测 385 ms：down/up ACK OK、held 状态正确、UI_KEY KEY3。正常 Disconnect 后串口释放；一次 GUI Hard reset 恢复原始启动。
2. **Ctrl-D 断开的真实残留（仍为最重要已知限制；以下为旧映射实测，新固件未复验）**：正常 Disconnect 在约 11.6 s 后得到 `HOME_INTERACTIVE 1` 和绿色 `Disconnected - firmware UI restored; serial port released.`，但同次软重启实际打印 `SD_STORAGE_UNAVAILABLE OSError: (-259, 'ESP_ERR_INVALID_STATE')`、`DISPLAY_READY ... bus=private`，并伴随 raw REPL 的 `KeyboardInterrupt` traceback。也就是说 **Disconnect 只恢复到可交互 HOME，不是原始 SD/shared 启动态**。随后唯一一次 GUI Hard reset 才恢复 `SD_STORAGE_READY path=/sd ...`、`DISPLAY_READY ... bus=shared`、`HOME_INTERACTIVE 1`、`OTA_BOOT confirmed`。因此要还原板子原始启动态，请在 Disconnect 后按一次 Hard reset 并查看 BOARD OUTPUT 确认 `SD_STORAGE_READY` 和 `bus=shared`；不要只看绿色状态。
3. **重入 main.run(live=True)**：实板从 live UI 经 raw REPL 注入后能运行、能被真实按键驱动；预检会打印 `KG_PREFLIGHT old_sd_mounted=...`。残留来源是 Ctrl-C/旧显示/SPI/SD 状态，不是桥写 Flash。SharedSPI C 无 finalizer，不能保证所有固件版本/时序都能重入；Ctrl-C 过程中产生 traceback 属预期清理噪声，成功恢复后底部错误提示已清除（该最后修复在实板成功轮之后，只有离线回归，实板证据 PNG 底部仍显示旧提示，状态牌/日志/恢复结果不受影响）。
4. **Hard reset 只做了一次真实验证**：从 COM4 发起 machine.reset，重新枚举期间 fail-open 被计数，约 12 s 后第 5 次打开重试成功，仍为 COM4，最后回到 disconnected + 绿色，无自动无限重试。若换口，需要 Refresh 后选择新口再试；硬复位不是正常断开替代品；仍受 USB CDC/驱动状态影响。
5. **中文多击与 500 ms**：实板首键中文（digit4）同步词库/渲染阻塞 `render_ms=2295`（更早一次 1893），故 ACK 超时设为 5 s、心跳 8 s。测试先 warm-up 一次并等渲染/多击过期，再 Back 清未提交组合，然后真实快速点 `4,4,8,6,6,6`（KEY38,38,34,40,40,40）：固件 6 条 UI_KEY 全部 `handled=True`，revision 12–17，render_ms 22/22/74/111/182/250；主机点击跨度 422.1 ms。UI_KEY 在同步 render 后才打印，按到达时刻回推处理开始，估算固件开始间隔 176/196/219/287/318 ms，均 <500。首字母映射按固件源码为 4:g→h、8:a、6:m→n→o 即 `hao`；随后 OK 为 `handled=True` 且 page 仍为 测试 / `HOME_ACTION action=edit-field`，与有候选并插入一致（无候选会打开 Save/Exit）。**边界**：实板日志没有直接打印 LCD 上的字形；主机仿真验证该序列在固件纯输入逻辑下得到 hao→候选「好」，但本次没有摄像头/屏幕像素独立确认，故不要把它说成肉眼已确认显示「好」。未 warm-up 时首次中文同步渲染 >500 ms，快速连点不保证按预期组词；大量同步渲染也会让 ACK RTT 达 497 ms（仍 OK）。
6. **其他边界**：6 s 关闭宽限和板端 15 s watchdog 只有 fake 测试，未真实验证强关；真实成功轮是在已断开后正常关窗。HOLD/自动重复、全部 50 键的逐个真实回显并非全部在实板逐键点过：旧轮逐项覆盖代表性绑定/未绑定/HOLD/快速连点，全部 21+29 键的逐一 UI/协议循环由 fake board/真实 Qt 按钮测试覆盖。仅 Windows 本机 Python 3.14.7 / PySide6-Essentials 6.12.1 / pyserial 3.5；未打 exe。旧 Tkinter 版已被替换，不再是依赖或交付面。**本轮 v2.1.0 新实板已抽验 KEY8/14 真 page_up/page_down + handled=True、KEY7 真 UNBOUND/HOME_KEY_IGNORED，并验证断开残留与一次 Hard reset 恢复；其余 26 个未绑定键与其余 21 个绑定键本轮未逐键上板，由 142 项离线（其中真实 Qt 按钮 + fake serial 逐键）覆盖。**
