# Firefly 新架构

## 库

### firefly.constants

- KeyKind

### firefly.core

- retained visual tree
- host/services

- IDisplay
- IKeyboard
    - KeyEventKind
    - KeyEvent
- IRenderer

- Property
- Binding

- Control
- ContentControl
- Layout
- FocusManager

- ViewModelBase
- IView

#### 影响

Binding 影响 Property，Control 监听 Property 变化，通知重绘。
Layout 为包含多个子控件的容器，用于布局计算、子控件重绘处理。

重绘由 Control 和 Layout 处理。不做模板、样式系统。

Property 声明失效类型：AffectsMeasure / AffectsRender / None。
setter 只改值并标脏，不直接绘制；Binding 只负责读写 Property。
每帧由 Dispatcher flush：先处理 MeasureDirty（measure/arrange），再处理 RenderDirty。
对每个脏矩形调用根 paint(ctx)，ctx 带 clip；容器只负责裁剪并遍历子控件，
每个 Control.paint 只画自己；FocusWrapper 是透明容器，不走特殊绘制路径。
结果经 Display.show_region 只上传脏矩形，脏区过大时回退整帧。
NativeRenderer 用 C/C++ 实现，Python 只包一层用于调用；裁剪和按脏区绘制在 native 侧完成。

### firefly

- InputService
- Application
- Dispatcher

### firefly.controls

- Border
- Button
- TextBlock
- NavigationView
- ...

### firefly.native

- NativeRenderer（C/C++ 实现，Python 只做调用封装）

### firefly.platform.st7789

- DisplayST7789

### firefly.platform.espcalc

- EspCalcKeyboard

### firefly.input_method

- T9Service
- InputMethodSession
- 页面视图位于 `views.InputMethodView`

## 设计思路

在 Application 下面挂 Host，通过 Application.current().host.get_service 获取服务。
用户代码的 App(Application) 通过 initialize_host 进行进一步 host 注册，注册需要使用的平台服务和业务服务。
通过 App.initialize_app 初始化设备。main.py 负责更早期的初始化，接入 App。

InputService 从 IKeyboard 取事件 → 过 hook → 按焦点冒泡 → 交给 FocusManager 的默认处理。Application 只负责创建、接线和启动它。

事件先走全局注册的 hook，没处理再使用冒泡路由走。

服务主机目前可以简单一点，服务字典。

IKeyboard 传递 KeyEvent(key: KeyKind, kind: KeyEventKind)。KeyEvent 不带时间戳：
分发时把当前 now 直接传给 handler，handler 需要时间时直接读 now；
多击超时等定时判断也由 Dispatcher 传入 now 驱动。

### 渲染树

- RootNode
    - FocusWrapper -> 透明容器，处理冒泡上来的上下左右键，转发给 FocusManager 处理。绘制走普通容器路径：裁剪并遍历子控件。
        - NavigationView -> 导航视图，处理返回键
            - HomeView
                - StatusBar
                - ScrollViewer -> 负责滚动区域声明，受 FocusManager 控制，接收要滚动到的控件等信息，进行页面滚动。PageScroll 键仍为 FocusManager 处理：PageDown 直接当成连续按下 4 次下键，PageUp 直接当成连续按下 4 次上键，复用普通方向键逻辑，一次滚 4 行。
                    - TextBlock
                    - Button
                    - Button
                    - Button

对话框作为独立的 View 推送到 NavigationView 里面。本质上还是冒泡事件由 NavigationView 接收处理。

## 实施顺序

1. 建立 `src/firefly` 新包骨架：Host 服务字典、Application、Dispatcher 和最小接口，接入 ST7789 与矩阵键盘薄适配；与旧 `firefly_ui` 并存，保持现有主机回归通过。
2. 实现 C/C++ 的 NativeRenderer 与裁剪：所有图元统一应用 clip；旧的 `ff_paint`/`ff_render` 全屏语义保持不变，增加新的裁剪入口。Python 侧只负责组织绘制调用。验收“脏矩形绘制像素等于整帧同区域裁片”，检查 clip 外不变，覆盖文字 mask、圆角与焦点环，并通过主机测试与 ESP32 构建。
3. 实现 Property 的 `AffectsMeasure`/`AffectsRender`/`None` 三类失效、最小单向 Binding、Control/Layout 的 measure/arrange、脏矩形与 Dispatcher flush。尺寸变化脏区取旧、新 bounds 的并集；合并相邻脏区，超过阈值回退整帧。先让 Home 首次整帧对齐 golden，再验收时钟只标脏并只上传 48×24 区域，局部结果等于整帧裁片，区域外不变。
4. 实现 InputService、带注销的有序 hook、FocusManager/FocusWrapper、NavigationView 和基本 ScrollViewer。每轮只取一次 now 供 tick 与 handler 使用；焦点变化标脏旧、新视觉范围，包括溢出的焦点环。对话框保存、恢复焦点，返回键先给页面处理机会；PageDown 等价连续 4 次 Down，PageUp 等价连续 4 次 Up。让 Home 在新事件栈下可交互。
5. 迁移编辑器：T9Service 承载无 UI 的逻辑，InputMethodSession 保存每焦点输入会话，InputMethodView 负责显示。无按键但多击已到期时也要触发重绘；绑定显式 detach，热对象用 `__slots__`，保持 MicroPython 兼容，并核对编辑器 golden。
6. 迁移其余页面；全部迁移并验证后才删除旧的整帧重建路径。上板验收 `show_region`，测量整帧、时钟脏区、焦点、输入法与整帧回退的耗时，检查长时间运行后的内存与订阅数量稳定。

## 实施状态（2026-12-26）

- 第 1–6 步已在 `src/firefly` 落地，`src/main.py` 的默认入口已切换到 `DeviceShell` → Splash（独立 `RetainedHost`）→ `EspCalcApp` → `InputService`/`FocusManager`/`NavigationView` → `NativeRenderer` → `DisplayST7789`。旧 `_run_home_live` 和默认入口的整帧 `Runtime`/`render_tree` 循环已移除。
- 已迁移实际存在的 Splash、Home、Menu、InputMethod（T9、候选、编辑会话和保存/放弃/清空对话框）与 MessageBox。计算器、快应用和设置目前只有 Home 入口规划、没有旧页面实现；保留为 action 记录，不冒充已迁移页面。
- 随后完成旧库退役：主题、字体/预烘资源、文本布局、T9/键输入逻辑已迁入 `firefly`；Splash、Home、Menu、InputMethod、MessageBox 的具体页面位于 `src/views/`，通用控件在 `firefly.controls`。`src/firefly_ui/` 与 `src/mini_apps/` 已删除，资产工具、默认入口与主机测试已更新；只依赖已退役整帧引擎的旧测试和预览脚本也已移除。
- 退役后最终主机构建与回归（2026-12-26）：`src/firefly`、`src/views`、`src/main.py`、`tests`、`tools` 的 `compileall` 通过，`git diff --check` 通过。19 套纯主机测试共 184 项：183 通过、1 项跳过、0 失败；其中包括真实主机 C 的裁剪/保留式脏区、界面 golden、编辑器差分、设备生命周期以及迁移后的主题/字体/T9/键盘测试。
- 旧引擎退役前的上一轮主机回归为 21 套 314 项：309 通过、5 项因环境跳过、0 失败（历史）。
- COM4 实板（固件 native 0.3.1）：新默认入口完成 Splash（实测上传耗时约 164 ms，保持 1000 ms）→ Home，之后没有输入时泵约 2 ms 且不刷屏。用既有串口角色桥向运行中的新主循环注入 Down/OK/Back，实板日志确认焦点移动到主菜单、OK 打开对话框、Back 恢复焦点，泵耗时约 225/294/332 ms；退出桥后软重启回到正常 UI，再执行 `machine.reset()` 确认干净启动（SD/显示共享总线、HOME_LOOP）。这是串口角色注入而非人手按矩阵键；真实矩阵扫描在此之前已单独验证为空闲。
- 实板 RTC 因电压低标志回退到 `--:--`，没有在新主循环中看到真实数字时钟变化；RTC 驱动只读而不清标志。数字时间走同一 `set_clock`/48×24 脏区路径，由主机测试和前序实板注入时钟验收覆盖。
- 验收证据位于 `build/firefly-board-work/`：部署与启动日志、`live_keys_e2e_step6.py`/`live-keys-step6.log`，以及最终干净启动的 `boot-step6.log`。
- 实板长稳验收：`board_stress_step6.py` 在冷启动后使用真实 ST7789/C `NativeRenderer` 和真实 `EspCalcKeyboard` 适配（原始键元组与合成时间由脚本注入，不包含矩阵去抖或真实 RTC 走时），连续 40 轮完整 Home → Menu → 编辑器输入 → 保存取消/确认 → 说明对话框 → Back。400 次泵合计 75,603,430 µs，平均 189,008 µs；显示记录 281 次整帧、122 次局部写入，其中纯时钟刷新 80 次都只写 `(272,0,48,24)`。
- 长稳稳态：首个循环有约 2.12 s 的一次性预热（其余约 1.88 s/轮）；预热后 `gc.collect()` 的可用堆在全部 35 个采样（5 个预热轮之后的 cycle 6–40）恒为 7,071,376 B，首轮后其余各轮也相同，至末尾无逐轮下降。每轮离场后均为 1 个 View、9 个控件、16 个控件属性订阅、1 个 InputService tick、0 个 hook、1 层焦点作用域；`_next_sequence` 每轮增加 1 是单调分配令牌，不是残留订阅。最后一轮像素 SHA-256 为 `a7fd70099138b308c090f2fd1c9b4fbdb795ccce50e4b7db785a2f8b0d9cce14`，与焦点在主菜单的 Home golden 一致。
- 证据：`build/firefly-board-work/board_stress_step6.py`、`stress-step6.log`（通过）和 `stress-step6-dirty-session.log`（未先重置时的辅助复跑，不用于上述内存结论）。压力测试后再次 `machine.reset()`，板已恢复默认新 UI 并进入 `HOME_LOOP retained`；记录见最终 `boot-step6.log`。仍未做人工手按与外部相机验屏；此前的默认主循环导航由串口角色桥注入确认。
### 旧库退役后的实板复核（2026-12-26）

- `tools/deploy_ui.py --port COM4` 上传退役后的 63 个文件/1,386,679 B，逐文件哈希回读一致；工具在 `DEPLOY_HASH_VERIFIED files=63` 后清理 `/firefly_ui` 与 `/mini_apps`，板根目录为 `sd, boot.py, core, firefly, main.py, resources, splash_timing.log, views`。未重编或重烧 native 固件。证据：[deploy-retire-step6.log](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/deploy-retire-step6.log)。
- `machine.reset()` 后干净启动，无旧包导入错误：`PREBAKED_FONT_READY path=/firefly/core/regular16.bin glyphs=3755`、SD/shared display 就绪、Splash 上屏 276 ms、保持 1000 ms 后 Home 首帧 321 ms、`HOME_INTERACTIVE 1`、`HOME_LOOP retained`、`RESULT PASS SPLASH_VISIBLE_MS>=1000`。证据：[boot-step6.log](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/boot-step6.log)。
- 用串口角色桥再次驱动正常默认主循环：Down 后 `HOME_FOCUS 计算器→主菜单`（`regions=2`），OK 触发 `HOME_ACTION action=menu` 进入 Menu，Back 返回 Home 且恢复焦点（`presents=4`，pump 约 246/280/331 ms）；退出桥并软重启成功。是注入角色，不是人工按矩阵或外部相机验屏。证据：[live-keys-step6.log](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/live-keys-step6.log)。
- 退役后的完整流程压测 `board_stress_retire.py`（真实 ST7789/C `NativeRenderer`/`EspCalcKeyboard` 适配，40 轮 Home→Menu→编辑器输入→保存取消/确认→Back，共 400 次泵）通过：总 74,119,848 µs，平均 185,299 µs；281 次整帧、122 次局部写入；第 6–40 轮 `gc.collect()` 后可用堆恒为 7,096,336 B；每轮离场保持 1 View、9 控件、16 属性订阅、1 tick、0 hook、1 焦点作用域，无 drift；末帧 SHA-256 `a7fd70099138b308c090f2fd1c9b4fbdb795ccce50e4b7db785a2f8b0d9cce14`。证据：[stress-retire.log](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/stress-retire.log)。
- 压测后再执行 `machine.reset()`，最终板已恢复干净的新默认 UI（SD/shared display、新预烘路径、Splash→Home、`HOME_LOOP retained`），COM4 释放。默认时钟仍因 RTC voltage-low 回退 `--:--`。

### 状态栏时间字号对齐更新后的 Figma（2026-12-26）

- 更新后的 Figma `StatusBar` 主组件及 Home、Menu、MessageBox、InputMethod 实例中，时间统一为 EspCalc Sans Regular **16**、文本样式 `S:e7e86f84c4c4efd8721584c9ee4c34f077ddbe3c`，时钟文本框 41×23、y=0、x=275，贴状态栏右侧 4 px 留白。此前应用里 Home、MessageBox 和 `ContentView` 默认仍用 Regular14，Menu/InputMethod 已是 Regular16。
- `StatusBar` 现在固定使用 `CLOCK_FONT = "regular16"`，移除 `clock_font` 双字号入口及旧 Regular14 宽度常量；Home、`ContentView`、Menu、MessageBox、InputMethod 共用同一字号和 41×23 框，页面不能再各自覆盖。保留 Regular16 原有的右锚定算法，冒号隐藏/回退 `--:--` 不改变字体和框尺寸；时钟刷新仍只标脏 `(272,0,48,24)`，未改 C 渲染器、其他状态栏元素或 TextField 高度。
- 主机回归：更新 4 套受字号影响的 golden/边界值；新增 `tests/test_status_bar_clock_host.py` 4 项，覆盖 Regular16 常量与右锚点、冒号闪烁/回退几何、全部五个实时页的统一字体和框、拒绝旧混合字号参数。20 套纯主机测试共 188 项：187 通过、1 项因环境跳过、0 失败；`compileall` 与 `git diff --check` 通过（仅有既有文档换行提示）。Home 首屏（首项聚焦）新 SHA-256 为 `f0a977e6675e14fc52fe18e93670c0563898667c97b65b4420cb50f9c1f79163`；首页焦点在主菜单且时间为 `19:43`（冒号隐藏）时为 `e962a17aa0b52dbcb47474a8ca4dd7e0c20ffdbd57c47894c3627569e093dd8f`。
- 仅部署 Python：`tools/deploy_ui.py --port COM4` 上传 63 个文件并逐文件 SHA 回读一致；没有重编或重烧固件。`machine.reset()` 后默认入口成功：Splash 上屏 226 ms、保持 1000 ms、Home 首帧 321 ms、`HOME_INTERACTIVE 1`、`HOME_LOOP retained`、`RESULT PASS`。证据：[deploy-clock16.log](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/deploy-clock16.log)、[boot-clock16.log](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/boot-clock16.log)。
- COM4 实板压测 `board_stress_clock16.py` 通过（真实 ST7789、C `NativeRenderer`、`EspCalcKeyboard` 适配与串口注入原始键/合成时间）：40 轮、400 次泵，共 74,099,624 µs，平均 185,249 µs；281 次整帧、122 次局部写入。80 次纯时钟刷新每次都只写 `(272,0,48,24)`，完整 Home→Menu→编辑/保存取消/确认→Back 流程的最终帧 SHA 与上列 `e962…` 相同。40 轮中每轮离场仍为 1 View、9 控件、16 属性订阅、1 tick、0 hook、1 焦点作用域；预热后 `gc.collect()` 可用堆恒为 7,096,496 B（spread 0）。证据：[board_stress_clock16.py](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/board_stress_clock16.py)、[stress-clock16.log](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/stress-clock16.log)。
- 压测后再次干净重置，板已运行新默认 UI；真实 RTC 仍因电压低标志回退 `--:--`，未清标志或写 RTC。板测以显示写入/回读缓冲的像素 SHA 和局部写入记录核对，不是外部相机验屏；同版式的主机 C 输出预览为 [home-clock16-host-preview.png](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/home-clock16-host-preview.png)。

### ContentView 归位与状态栏所有权解耦（2026-12-26）

- 上节（141–142 行）记录的是解耦前的状态。`ContentView` 已移至 `src/firefly/controls/content_view.py` 并由 `firefly.controls` 导出：它是可复用的全屏内容容器，只负责背景、可选只读 `title` 和托管普通子控件，不引用 `StatusBar`，没有 `status` 字段、时钟构造参数或 `set_clock`，不创建、布局、更新或绘制状态栏；`src/views/content_view.py` 已删除。
- Home、Menu、InputMethod、MessageBox 各自在自己的构造函数中创建并 `add(StatusBar(...))`，状态栏仍是各自 `children[0]`；各页自己的 `set_clock` 只委托自己的状态栏，Menu 推入编辑器、对话框时读取自己的 `status.time_text/colon_visible`。`EspCalcApp.set_time` 仍向导航栈里各页面分发时间；Home/Menu/InputMethod/MessageBox 的时钟仍固定 Regular16，局部 `(272,0,48,24)` 刷新、焦点外环与退出销毁订阅行为不变。架构说明已同步至 [README.md](C:/Users/lrs2187/Projects/EspCalc/README.md)。
- 主机回归 19 套共 185 项：184 通过、1 项因环境跳过、0 失败；真实 C 渲染与原有 Regular16 像素 golden 保持一致。[test_firefly_app_host.py](C:/Users/lrs2187/Projects/EspCalc/tests/test_firefly_app_host.py) 现在验证通用 `ContentView` 只有自己添加的内容子控件且没有状态栏接口，并验证四个具体页面各自持有状态栏；[test_status_bar_clock_host.py](C:/Users/lrs2187/Projects/EspCalc/tests/test_status_bar_clock_host.py) 新增 1 项所有权测试，覆盖独立 `set_clock`、显隐页同步和 dispose。`compileall` 与 `git diff --check` 通过。
- `tools/deploy_ui.py` 新增受管源码树陈旧文件清理（仅 `firefly`、`views`）：部署到 COM4 时 63 个文件逐项 SHA 回读一致（`DEPLOY_HASH_VERIFIED files=63`、`DEPLOY_OK`），并清除了板上此前移动留下的 `/views/content_view.py` 和 `/firefly/controls/{home,input_method,menu,message_box,splash,status_bar}.py`。本次仅部署 Python，未重编或重烧 native 固件。证据：[deploy-contentview.log](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/deploy-contentview.log)。
- 干净 `machine.reset()` 后新的默认 `main.py` 直接跑通：预烘字体从 `/firefly/core/regular16.bin` 加载 3755 字形，Splash 253 ms、保持 1000 ms、Home 首帧 322 ms、`RESULT PASS`、`HOME_INTERACTIVE 1`、`HOME_LOOP retained`。证据：[reset_and_capture_contentview.py](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/reset_and_capture_contentview.py)、[boot-contentview.log](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/boot-contentview.log)。
- 真板回归使用真实 ST7789、C `NativeRenderer`、`EspCalcKeyboard` 包装的注入原始键与合成时间：[board_stress_contentview.py](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/board_stress_contentview.py) 实际断言 `ContentView` 是 `firefly.controls.content_view`、没有状态栏接口，旧 `views.content_view`/旧 `firefly.controls` 页面模块已不存在；Home、Menu、编辑器、两种 MessageBox 的 `status` 均为各自独立持有的 `StatusBar`，每次编辑/对话框离场后各自释放。40 轮、400 次泵全流程通过：总 73,359,070 µs，平均 183,397 µs；281 次整帧、122 次局部写入，80 次纯时钟更新仍只写 `(272,0,48,24)`；末帧 SHA-256 与解耦前 `e962a17aa0b52dbcb47474a8ca4dd7e0c20ffdbd57c47894c3627569e093dd8f` 一致。每轮离场仍为 1 View、9 控件、16 属性订阅、1 tick、0 hook、1 焦点作用域（`next_sequence` 每轮从临时编辑器的 tick 注册单调 +1，最终 41 为预期，不是活跃订阅增长）；预热后 `gc.collect()` 可用堆在 6,935,536–6,935,584 B 内波动（48 B，无增长趋势），最终回收后 6,935,344 B。证据：[stress-contentview.log](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/stress-contentview.log)。
- 压测后再次干净重置，COM4 已释放；板已恢复干净运行的新默认 UI。RTC 电压低标志未改，默认时钟仍回退 `--:--`。实板验证为 raw REPL/串口注入与显示写缓冲 SHA，不是人手矩阵按压或外部相机验屏。
### 用户应用归位与导航自动绑定（2026-12-26）

- `EspCalcApp` 已从 Firefly 基础库移到用户代码 [src/app.py](C:/Users/lrs2187/Projects/EspCalc/src/app.py)，原 `src/firefly/espcalc_app.py` 已删除；`src/firefly/device.py` 启动默认应用时从 `app` 导入，Firefly 仍提供 Application/Dispatcher/Host/控件与平台适配，不包含 EspCalc 的组合根。
- 导航所有权由 `NavigationView.push` 自动建立：推入的 `ContentView` 获得只读 `navigator` 属性，隐藏页保留绑定以便返回后继续导航，pop/dispose 自动解绑；在 push 的焦点安装阶段失败时会撤销绑定和父子关系。四类用户页面不再通过构造器接收/保存 `Navigator`，菜单及编辑器也不再把导航器手工赋给对话框；页面仅使用继承的 `self.navigator`。窗口回调、焦点恢复和状态栏所有权不变。
- 主机回归 19 套共 188 项：187 通过、1 项因环境跳过、0 失败；`compileall` 与 `git diff --check` 通过。新增 [test_firefly_input_navigation_host.py](C:/Users/lrs2187/Projects/EspCalc/tests/test_firefly_input_navigation_host.py) 的 3 项绑定测试覆盖只读属性、隐藏页保留、跨栈拒绝、pop/dispose 解除和焦点安装失败回滚；[test_firefly_app_host.py](C:/Users/lrs2187/Projects/EspCalc/tests/test_firefly_app_host.py) 的真实编辑流程验证 Home/Menu/InputMethod/对话框的绑定和离场释放，像素 golden 与行为保持一致。
- 仅部署 Python 到 COM4：[deploy-appbind.log](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/deploy-appbind.log) 记录 63 个文件逐项 SHA 回读一致，并明确清除了板上的 `/firefly/espcalc_app.py`；根目录出现 `app.py`。没有重编或重烧 native 固件。
- 干净 `machine.reset()` 后默认 `main.py` 经 `DeviceShell` → `app.EspCalcApp` 正常启动：Splash 283 ms、保持 1000 ms、Home 首帧 321 ms、`RESULT PASS`、`HOME_INTERACTIVE 1`、`HOME_LOOP retained`。证据：[reset_and_capture_appbind.py](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/reset_and_capture_appbind.py)、[boot-appbind.log](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/boot-appbind.log)。
- 真板压测 [board_stress_appbind.py](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/board_stress_appbind.py) 使用真实 ST7789、C `NativeRenderer`、`EspCalcKeyboard` 适配与注入键/合成时间，实际断言 `EspCalcApp.__module__ == "app"`、旧模块不存在、Home 入栈自动绑定、Menu/编辑器/对话框绑定、隐藏页保留绑定、取消/确认/返回后各自解绑以及最终 dispose 全部释放。40 轮、400 次泵共 73,462,005 µs，平均 183,655 µs；281 次整帧、122 次局部写入，80 次纯时钟更新仍只写 `(272,0,48,24)`；末帧 SHA-256 仍为 `e962a17aa0b52dbcb47474a8ca4dd7e0c20ffdbd57c47894c3627569e093dd8f`。每轮离场仍为 1 View、9 控件、16 属性订阅、1 tick、0 hook、1 焦点作用域（`next_sequence` 最终 41 是临时编辑器一次性令牌的预期分配，不是残留订阅）；预热后 `gc.collect()` 可用堆恒为 7,090,160 B（spread 0），基线 7,096,288 B，最终回收后 7,089,968 B。证据：[stress-appbind.log](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/stress-appbind.log)。
- 压测后再次 `machine.reset()` 恢复新默认 UI，COM4 已释放。RTC 电压低标志未改，默认时钟仍回退 `--:--`；实板验证为 raw REPL/串口注入与显示写缓冲 SHA，不是人手矩阵按压或外部相机验屏。
### DeviceShell 归位用户启动层（2026-12-26）

- 上节记录中的 `src/firefly/device.py` 是归位前的历史路径。EspCalc 专用的 `DeviceShell` 与 `IdleKeyboard` 已移至用户层 [src/startup.py](C:/Users/lrs2187/Projects/EspCalc/src/startup.py)，直接从 `firefly.dispatcher`、`firefly.native`、`firefly.rendering` 使用通用设施；[src/main.py](C:/Users/lrs2187/Projects/EspCalc/src/main.py) 改从 `startup` 导入。旧 `src/firefly/device.py` 已删除，通用 Firefly 包不再导入 `app` 或 `views`。
- 启动行为与像素不变：`DeviceShell` 仍负责 Splash 展示/背光/最短可见时间、创建 `EspCalcApp` 并泵出 Home 首帧、持续 `pump(now_ms)` 以及退出释放。主机启动测试改为验证 `startup.DeviceShell`；新增架构断言确认旧模块不存在、类属于 `startup`，且遍历 `src/firefly/**/*.py` 不存在对用户 `app`/`views` 的导入。19 套共 189 项：188 通过、1 项环境跳过、0 失败；`compileall`、`git diff --check` 通过。
- COM4 仅部署 Python，63 个文件逐项 SHA 回读一致；部署日志确认上传 `/startup.py`、更新 `/main.py`，并 `PRUNED_STALE /firefly/device.py`。干净 `machine.reset()` 后默认入口经新的 `startup.DeviceShell` 正常启动：预烘字体 3755 字形、Splash 267 ms、保持 1000 ms、可见下界 1005 ms、Home 首帧 322 ms、`RESULT PASS`、`HOME_LOOP retained`，COM4 已释放。未重编或重烧 native 固件，RTC 仍因电压低标志回退 `--:--`。证据：[deploy-startup.log](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/deploy-startup.log)、[reset_and_capture_startup.py](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/reset_and_capture_startup.py)、[boot-startup.log](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/boot-startup.log)。

### Property 与绑定系统升级（2026-12-26）

- 上节记录的验证数字是当时快照。参考 `CCDown-legacy/amber/core` 的 `AmberProperty.bind(source, mode=BindingMode.TwoWay)` 后，[binding.py](C:/Users/lrs2187/Projects/EspCalc/src/firefly/core/binding.py) 的 `Binding` 现在支持 `BindingMode.ONE_WAY`（仅 source→target）、`ONE_WAY_TO_SOURCE`（仅 target→source）和 `TWO_WAY`；也接受参考库的 `OneWay`、`OneWayToSource`、`TwoWay` 别名。`convert` 做 source→target，`reverse_convert` 做 target→source；双向带转换时必须同时给出反向转换，避免把显示字符串误写回数值源。
- 兼容入口：直接构造 `Binding(source, target, ...)` 仍默认 `ONE_WAY`，原有单向代码不变；新增的 `Property.bind(source, mode=None, convert=None, reverse_convert=None)` 与参考库一致，省略 mode 时默认双向，返回同一个显式句柄。`ONE_WAY_TO_SOURCE` 在建立时以 target 初始化 source。
- `_drain` 用同步重入保护串行收敛相互改写：自身写入的等值回声被抑制，其他订阅者在写入通知中再做重定向或再次改值会保留为 dirty 并在当前传播结束后继续同步，不丢失最后一次修改。转换函数抛错时异常原样传播、binding 仍可继续使用；若转换中调用了 `detach()`，在写另一端前停止。`detach()` 幂等并释放所有 Property 订阅，停止后续两个方向的传播。
- Binding 只读写 Property，不直接绘制。与真实 `TextBlock` 的主机集成测试验证：模型和控件互写时只立即更新值、扩展旧/新 bounds 脏区并请求下一泵，`Dispatcher.flush` 后才局部栅格化上传，脏区输出等于最终整帧裁片；detach 后不产生新写入、脏区或显示调用。
- 边界：这是对现有轻量系统的三模式/转换/重入完善，不是照搬整个 amber 框架；没有类注解自动属性、`AmberObject` 的反射序列化、弱引用/终结器、自动订阅生命周期、路径绑定、验证规则、DataContext、命令或 MVVM 模板。控件和绑定句柄仍显式持有、显式 `detach()`；实际 `src/views` 页面尚未改成绑定驱动，仍以事件回调写 Property（测试中的绑定是可选用法）。
- 新增 [test_firefly_binding_host.py](C:/Users/lrs2187/Projects/EspCalc/tests/test_firefly_binding_host.py) 14 项，覆盖三种模式、别名与构造校验、转换往返、双向默认、两种订阅顺序下的重入改写、传播中 detach、转换失败及恢复、真实 C 渲染的脏区/flush/detach。全量 21 套主机回归 207 项：206 通过、1 项环境跳过、0 失败；`compileall` 与 `git diff --check` 通过。本轮仅 Python，无固件改动、未部署或操作 COM4。

### StackPanel 与现有视图的顺序布局（2026-12-26）

- `firefly.controls` 新增并导出 `StackPanel`（[stack.py](C:/Users/lrs2187/Projects/EspCalc/src/firefly/controls/stack.py)）。它继承透明的 `Border`，支持 `orientation="vertical"`（默认）/`"horizontal"`、非负整数 `spacing`、可选 `children` 以及 `x/y/width/height/background`。`orientation` 和 `spacing` 是带校验的 Property，修改只触发 `AFFECTS_MEASURE` 失效与下一泵重新布局，不直接绘制；非法值在改变属性或通知订阅者前抛出 `ValueError`。
- measure 沿主轴累加子控件测得尺寸与相邻间距，交叉轴取最大值；显式面板宽高覆盖期望尺寸。arrange 将子控件排列在面板边界内的主轴起点并忽略子控件自身的 `x/y`，每个子控件保留显式尺寸或使用其测得尺寸；面板自身不裁剪溢出内容。现有 `Control` 的旧/新视觉边界跟踪继续负责脏区，滚动与焦点环外溢不受影响。
- 具体页面改用顺序布局：Home 用纵向面板组合欢迎文字与四个按钮（间距 8）；Menu 用纵向面板组合输入字段与消息按钮（间距 8）；MessageBox 用横向面板并排取消/确认按钮（间距 8）；InputMethod 的候选条改为横向面板（间距 4），候选增删仍由编辑器状态驱动并释放退场 chip。Splash 是固定美术排版，保留显式坐标；其他非顺序定位的文本/图标/分隔线也保留绝对坐标。状态栏所有权、焦点顺序、导航与像素输出未改变。
- 新增 [test_firefly_stackpanel_host.py](C:/Users/lrs2187/Projects/EspCalc/tests/test_firefly_stackpanel_host.py) 11 项，覆盖纵/横向、自动与显式尺寸、增删子控件、属性校验与失效、改变方向/间距、与 ScrollViewer 组合的焦点可见性，以及真实 C 后端下 reflow 的脏区输出等于最终整帧裁片。全量 22 套纯主机回归 218 项：217 通过、1 项因环境跳过、0 失败；`compileall` 与 `git diff --check` 通过（仅已有换行符提示）。
- COM4 仅部署 Python，[deploy-stackpanel.log](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/deploy-stackpanel.log) 记录新增 `/firefly/controls/stack.py` 等 64 个文件逐项 SHA 回读一致及 `DEPLOY_OK`，未重编或重烧 native 固件。完整 `machine.reset()` 后新默认 UI 加载更新后的模块并正常启动：真实预烘字体 3755 字形，Splash 259 ms、保持 1000 ms、可见下界 1005 ms、Home 首帧 322 ms、`RESULT PASS`、`HOME_INTERACTIVE 1`、`HOME_LOOP retained`；证据 [reset_and_capture_stackpanel.py](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/reset_and_capture_stackpanel.py)、[boot-stackpanel.log](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/boot-stackpanel.log)。
- 真板压力 [board_stress_stackpanel.py](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/board_stress_stackpanel.py) 使用真实 ST7789、原生 C `NativeRenderer`、`EspCalcKeyboard` 包装的注入原始键与合成时间，实际断言四种页面的 StackPanel 实例、子控件归属及布局后的绝对 bounds；Home→Menu→InputMethod→保存取消/确认对话框→返回 Home 共 40 轮、400 次泵通过，末帧 SHA-256 仍为 `e962a17aa0b52dbcb47474a8ca4dd7e0c20ffdbd57c47894c3627569e093dd8f`。总泵耗时 74,556,658 µs、平均 186,391 µs；281 次整帧、122 次局部写入，80 次纯时钟更新仍只写 `(272,0,48,24)`。基线与每轮离场为 1 View、10 控件、19 属性订阅、1 tick、0 hook、1 焦点作用域（`next_sequence` 每轮增长是临时编辑器一次性令牌，最终 41 为预期）；预热后 `gc.collect()` 可用堆恒为 7,082,720 B（spread 0），最终回收后 7,082,528 B。证据 [stress-stackpanel.log](C:/Users/lrs2187/Projects/EspCalc/build/firefly-board-work/stress-stackpanel.log)。
- 压测后再次干净重置，COM4 已释放，板恢复默认新 UI；RTC 电压低标志未改，时钟仍回退 `--:--`。实板验证为 raw REPL/串口注入与显示写缓冲 SHA，不是人手矩阵按压或外部相机验屏。

### 自动布局：父容器拥有位置（2026-12-26）

- 上节保留顺序布局与显式尺寸的历史记录。现在 [Control](../src/firefly/core/control.py) 把 `width/height`、`min_width/min_height`、`max_width/max_height`、`margin` 和横纵 `horizontal_alignment/vertical_alignment`（`start`、`center`、`end`、`stretch`）统一为受验证的 `Property`；通用控件不再暴露可写 `x/y`。`bounds` 是父容器 arrange 后的绝对矩形；布局属性 setter 只触发 `AFFECTS_MEASURE`，下一泵重排，旧/新视觉范围（含外溢焦点环）继续进入脏区。
- [Border](../src/firefly/controls/basic.py) 成为带背景、padding 与内容槽的通用容器；`stretch` 在遵守显式尺寸和 min/max 后填入剩余空间，其他对齐按剩余空间定位，子控件自己的 margin 在父槽内生效。[StackPanel](../src/firefly/controls/stack.py) 在主轴顺序排列并尊重 padding/spacing、在交叉轴应用子控件对齐。新增 [Grid](../src/firefly/controls/grid.py)：`rows/columns` 支持 Auto、固定像素和带权重的 Star，`GridLength.auto()` / `.pixels(n)` / `.star(w)`，`add/place(..., row, column, row_span, column_span)`，`row_spacing/column_spacing`。轨道是布局 Property；若新轨道数小于已有 cell 的跨行/跨列范围，在改值前抛 `ValueError`。自然尺寸测量已包含行列间距，避免嵌套 Grid 少算 gap。
- [Canvas](../src/firefly/controls/canvas.py) 是唯一保留显式定位的容器，位置由父容器通过 `place(child, left, top)` 管理，`position(child)` 只读；移动只标脏子控件的旧位置，arrange 后新位置一并计入。现有页面已迁移：Home 和 Menu 用纵向 StackPanel 组合状态栏与内容；MessageBox 主体用 Grid（Auto 行、可伸缩留白、底部两列 Star 操作区），InputMethod 用 StackPanel 组合状态栏与编辑 Canvas；文本行、光标、组字和候选条在编辑 Canvas 内精确定位，候选条内部仍是横向 StackPanel；Splash 保留美术定位，改用 Canvas。`src/views` 中已无通用 `x/y` 赋值，显式坐标只经 `Canvas.place`。
- Python 负责布局语义，C 原生引擎仍消费最终绝对 bounds、逐节点 clip 并写入脏区，无需更改绘制协议。迁移后 Home、Menu、InputMethod、MessageBox 的状态栏所有权、焦点顺序、绑定与像素 golden 保持：初始 Home 仍为 `f0a977e6675e14fc52fe18e93670c0563898667c97b65b4420cb50f9c1f79163`，Home 恢复主菜单焦点仍为 `e962a17aa0b52dbcb47474a8ca4dd7e0c20ffdbd57c47894c3627569e093dd8f`。
- 新增 [test_firefly_layout_host.py](../tests/test_firefly_layout_host.py) 16 项，覆盖属性校验/失效、margin/padding/min/max/对齐/stretch、StackPanel、Grid Auto/像素/Star/跨行跨列与缩轨道保护、Canvas 移动只重绘旧新区域、对齐与 Grid 间距的延迟重排，以及五个现有页的迁移后几何。另修正 Grid `_measure` 漏算 spacing 与 Grid track 缩小可能留下越界 span 的两个问题。全量 23 套纯主机回归 234 项：233 通过、1 项因环境跳过、0 失败；`compileall` 和 `git diff --check` 通过（仅既有换行符提示）。
- COM4 仅部署 Python，[deploy-autolayout.log](../build/firefly-board-work/deploy-autolayout.log) 记录 67 个文件逐项 SHA 回读一致、旧包清理及 `DEPLOY_OK`，未重编或重烧 native 固件。完整 `machine.reset()` 后从新默认 UI 启动：[boot-autolayout.log](../build/firefly-board-work/boot-autolayout.log) 记录新路径预烘字库 3755 字形、Splash 261 ms、保持 1000 ms、可见下界 1003 ms、Home 首帧 340 ms、`RESULT PASS`、`HOME_LOOP retained`。
- 真板 [board_stress_autolayout.py](../build/firefly-board-work/board_stress_autolayout.py) 经 raw REPL 驱动真实 ST7789、原生 C `NativeRenderer`、`EspCalcKeyboard` 包装的原始键和合成时间；逐轮检查 Home 的两层 StackPanel、Menu 状态栏/表单、MessageBox 五行的 Grid/两按钮 cell、InputMethod 的 StackPanel/Canvas 几何与 Canvas 光标随输入的移动，确认控件无通用 `x/y`。40 轮 / 400 次泵通过，总泵耗时 88,720,890 µs、平均 221,802 µs，281 次整帧与 122 次局部写入，80 次纯时钟更新仍只写 `(272,0,48,24)`；末帧仍为 `e962a17a…e093dd8f`。离场稳定在 1 View、13 控件、155 属性订阅、1 tick、0 hook、1 焦点作用域（一次性编辑器令牌最终 41 为预期）；预热后可用堆恒为 7,024,080 B（spread 0）。证据 [reset_and_capture_autolayout.py](../build/firefly-board-work/reset_and_capture_autolayout.py)、[stress-autolayout.log](../build/firefly-board-work/stress-autolayout.log)。
- 压测后再次完整重置，COM4 已释放，板恢复自动布局后的默认新 UI；RTC 电压低标志未改，时钟仍回退 `--:--`。实板验证是串口/raw REPL 注入及显示写缓冲 SHA 核对，不是人工矩阵按压或外部相机验屏。

### 状态栏对齐与 EXE 激活核验（2026-12-26）

- 更新后的 Figma `StatusBar` 主组件及 InputMethod/Menu/MessageBox 实例中，时钟仍为 EspCalc Sans Regular16、41×23、垂直居中；右侧状态项共用一个自动布局槽：`Ln1` 25 px，中/英文 Bold14 各 16×16，Shift/Alpha 图标各 16×16，槽内间距 2，槽与时钟间距 4，右侧留白 4。此前实现把行号和指示组用散落的外边距拼接，行号比设计稿左移 3 px，时钟框左移 1 px；`bold14` 的 baked glyph 有 3 px 顶部 bearing，直接放进 y=4 槽又使 16 px 标记的可见字形偏下。
- [status_bar.py](../src/views/status_bar.py) 现将行号、语言标记与图标收进同一个 `_status_slot` 横向 StackPanel，右组右下间距由布局统一管理；语言标记确定为 `bold14`、16×16、水平 center、顶部 3 px 保证金，时钟固定 41×23 框并从右内边距锚定。主机真实 C 预览中，全指示状态下右组起点 174、槽宽 97、时钟框 x=275；中、英文标记的槽及字形水平范围与 Figma 一致，时钟右缘 315 与 Figma 对齐。中文 baked bitmap 比 Figma 轮廓少最底一行，英文及图标位置吻合；这是嵌入字形栅格的差别，没有用改 golden 的方式掩盖布局差。空白指示槽仍保留在时钟之前，时钟只更新自己的 `(272,0,48,24)` 脏矩形。
- [test_status_bar_clock_host.py](../tests/test_status_bar_clock_host.py) 新增并扩展为 7 项：固定 Regular16 几何，覆盖全部实时页、冒号闪烁/回退、空状态槽，以及中英文槽的居中几何。受影响的 Home/Menu/InputMethod 真实整帧 golden 已按新渲染结果刷新；自动布局、主题及旧编辑器断言同步。
- **EXE 排查结论**：源码路径与旧引擎语义一致，未发现需要修改的产品缺陷：`EspCalcKeyboard` 将 role `exe` 映射到 `KeyKind.EXE`，`InputService` 原样分发，`FocusManager` 对 DOWN 的 EXE 激活当前接受该键的聚焦控件：Button 原本已支持；用户随后澄清失灵的是聚焦的 TextField，因此 [fields.py](../src/firefly/controls/fields.py) 为启用状态的 TextField 新增 `activates_on_exe()`，复用现有 `activate(now)` 进入编辑。禁用字段和 UP 不激活，无 action 的控件不执行可见动作。主机与真板通过串口注入 raw tuple 都验证了实际激活链；尚未从物理矩阵人手复现所报告的失败。新增 [test_firefly_exe_host.py](../tests/test_firefly_exe_host.py) 3 项，从 `MatrixKeyboard` 形状的 raw tuple 出发，经真实 `EspCalcKeyboard`、`EspCalcApp` 和 C 渲染路径验证 Home 主菜单按钮、Menu 消息按钮、对话框确认/取消按钮及 EXE 释放沿。HOME 初始焦点「计算器」以及「快应用 / 设置」仍是动作占位：按下会记录 action，但当前没有对应页面，不会出现可见跳转；这与「主菜单」和消息框按钮可用是两回事。
- 主机最终复跑 24 套共 239 项：238 通过、1 项因环境跳过（TTF 运行时有平台条件）、0 失败；`compileall` 与 `git diff --check` 通过（仅既有 CRLF 提示）。**COM4 仅部署 Python**（[deploy-exe-status.log](../build/firefly-board-work/deploy-exe-status.log)，67 文件逐项 SHA 回读一致，未重编/重烧固件）。[boot-exe-status.log](../build/firefly-board-work/boot-exe-status.log) 的干净 `machine.reset()` 启动：预烘字库 3755 字形、Splash 256 ms、保持 1000 ms、可见下界 1004 ms、Home 首帧 338 ms、`RESULT PASS`、`HOME_LOOP retained`。
- [live_exe_status_e2e.py](../build/firefly-board-work/live_exe_status_e2e.py) 经现有串口桥临时替换扫描器，在运行中的默认 main 上只注入 DOWN/UP 角色（不是人手按压）：EXE 命中初始计算器占位并记录 `calculator`，DOWN+EXE 进入主菜单，DOWN+EXE 打开消息框，随后 EXE 确认并返回、再开框、DOWN 到取消、EXE 取消返回，最后 BACK 恢复主菜单按钮。10 项等待断言全部通过，桥退出后软重启正常（[live-exe-status-step6.log](../build/firefly-board-work/live-exe-status-step6.log)）。
- [board_status_align_diag.py](../build/firefly-board-work/board_status_align_diag.py) 在真 ST7789/真实 `NativeRenderer` 路径驱动输入锁存：普通编辑为 `Ln1`，Alpha 后出现英文标记、Shift 后同时有 Shift/Alpha 图标，Alpha+7 切换为中文标记；真实面板写入均完成，布局读回为：`Ln1` 槽(210,0,61,24) → (192,0,79,24)，「英」/「中」16×16 都在 (219,3,16,16)，时钟始终 (275,0,41,23)；英文/中文状态另存主机预览 [editor-english-aligned.png](../build/firefly-board-work/editor-english-aligned.png) 与 [editor-chinese-after-fix.png](../build/firefly-board-work/editor-chinese-after-fix.png)。
- [board_stress_exe_status.py](../build/firefly-board-work/board_stress_exe_status.py) 在真板以真实 ST7789/C 引擎重复 40 轮/400 泵的页面切换、编辑、保存取消/确认、返回及 80 次纯时钟刷新：总 89,931,491 µs、平均 224,828 µs，402 次呈现（281 整帧、122 局部）；仅时钟更新仍只写 `(272,0,48,24)`。对齐后新增一个空状态槽令基线为 14 控件/168 订阅，每轮离场稳定为 1 View/14 控件/168 订阅/1 tick/0 hook/1 作用域，预热后可用堆恒 7,025,552 B（spread 0）。末帧 SHA-256 `36c9be34cc15d082f3f2a1b7d0b1288b0dd79eac04589b4c520da47493778224` 与当前主机 golden 一致（[stress-exe-status-transcript.log](../build/firefly-board-work/stress-exe-status-transcript.log)）。压测后再次干净重置，板回到默认新 UI，COM4 释放；RTC 电压低仍回退 `--:--`，未改硬件或 RTC 驱动。

### Button、CheckBox、Switch 与 MenuView 设计同步（2026-12-26）

- 依据当前 Figma `EspCalc`：Button 组件集 `#31:972`（Style Default/Primary × Icon None/Left/Right/Both × State Rest/Focused/Disabled，共 24 个）、CheckBox `#41:1638`（Default/Selected × 三种状态，共 6 个）、Switch `#41:1894`（Default/Selected × Icon None/Left × 三种状态，共 12 个）以及 UI 实例 MenuView `#30:283`。核对图保存在 [buttons](../design/ui/references/figma-buttons-2026-12-26.png)、[CheckBox](../design/ui/references/figma-checkbox.png)、[Switch](../design/ui/references/figma-switch.png) 和 [MenuView](../design/ui/references/figma-menu-2026-12-26.png)。
- [basic.py](../src/firefly/controls/basic.py) 的 Button 补齐 `icon='both'`：`glyph` 是左图标，新增尾部参数 `trailing_glyph='arrow_right'` 指定右图标，Figma 的 Both 组合是 `settings` + `arrow_right`；场景编译不再把两个位置画成同一个图标。继续保留 Default/Primary、Rest/Focused/Disabled 和焦点外扩 3 px 的布局范围。设计稿中 Default/None/Disabled 的背景内容是唯一的 24 px 例外（y+2，其余 23 项为 28 px），原生绘制也按该实例还原，文字和图标位置不变。
- 新增 [CheckBox 与 Switch](../src/firefly/controls/basic.py)：`CheckBox(label='Label', selected=False, state='rest', action=None, ...)` 与 `Switch(label='Label', selected=False, state='rest', icon='none', glyph=None, action=None, ...)`，都接入通用尺寸、对齐、margin 和 Property 失效机制。启用并聚焦时状态为 `focused`，失焦回 `rest`；`disabled` 不可聚焦、不触发 action。激活会切换 `selected` 并传入时刻回调，`activates_on_exe()`/FocusManager 沿用现有输入路径。CheckBox 的状态是控件行内的 18×18 方形框：未选为描边，选中为主色填充加白色小对勾；Switch 的关闭轨道为描边加小圆点，开启为主色轨道加白色手柄，并支持左侧设置图标。
- CheckBox/Switch 的尺寸随内容增长，最小 180×28；被父 StackPanel stretch 到 304 时背景和标签扩展，Switch 的 42×24 轨道锚定右侧（`x + w - 44`，Figma 固定 180 时是 x+136、304 时是 x+260），不会停在行中间。禁用背景使用 on-surface 10% 叠色、内容 38%；禁用开启的 Switch 白色手柄保持不透明（Figma 的 `#FEF7FF` 特例）。12×10 的复选框对勾蒙版由 [build_ui_assets.py](../tools/build_ui_assets.py) 从导出的 Figma 图取样生成，写入 [assets.py](../src/firefly/core/assets.py) 的 `CHECK_MARK`。
- 原生协议新增 `KIND_CHECKBOX=9`、`KIND_SWITCH=10` 并复用按钮的 16 槽场景行；`ff_button_icon` 增加 `BOTH=3`，`ff_node` 尾部增加 `right_glyph_index`，按钮、复选框和开关行统一为 17 字段。`ff_theme` 尾部增加 `field_label`（#49454F）用于复选框未选描边，主题元组变为 12 项。同步更新 [scene.py](../src/firefly/native/scene.py)、[native 绑定](../src/firefly_native/firefly_native.c)、[C 引擎绘制](../src/firefly_native/firefly_engine.c) 和 [主机 ctypes 镜像](../tests/native_host.py)，旧节点字段顺序保持兼容。
- [MenuView](../src/views/menu.py) 同步当前实例的四行：TextField `Label` / `Text`（8,32,304,28）、测试消息按钮（8,68,304,28）、未选 CheckBox `Label`（8,104,304,28）、关闭 Switch `Label`（8,140,304,28）；表单范围到 136 px。保留真实返回页标题与动态时钟，不把 Figma 的 `Parent` 占位文案写死。默认字段标签从旧的 `测试` 改为设计稿的 `Label`，因此编辑页名称和相关对话框标题同步调整。
- 新增 [test_firefly_controls_host.py](../tests/test_firefly_controls_host.py) 11 项：覆盖 42 个场景变体、属性/回调/禁用/焦点行为，并用真实主机 C 渲染逐项核对背景、焦点环、24 px 例外、两个独立图标、对勾、开关轨道/手柄和 stretch 锚定；[test_firefly_app_host.py](../tests/test_firefly_app_host.py) 新增菜单 DOWN/OK 切换复选框和开关的集成测试。受 MenuView 新布局/标签影响的布局、StackPanel 与整帧 golden 已重算。最终 Firefly 主机回归 13 个文件 141 项全部通过，`compileall` 和 `git diff --check` 通过。可见预览为 [firefly_menu_preview.png](../build/firefly_menu_preview.png)。本次仅做设计读取、主机 Python/C 原生渲染与自动化验证，没有部署或实板复验。

### 控件更新部署与真板核验（2026-12-26）

- 按「下载一下」完成真实板更新：此次同时更新了原生固件与 Python UI，不是只同步脚本。同步前把板上原有 68 个应用文件（含预烘字体，1,430,908 B）备份到 [backup-before-controls](../build/firefly-controls-deploy/backup-before-controls/BACKUP_SHA256.txt)，回读校验 `BACKUP_OK`。
- 新增控件已编入 Espressif 固件：版本号从 `0.3.1-native-font` 提升为 `0.3.2-controls`，[firmware-native-controls.bin](../build/firefly-controls-deploy/firmware-native-controls.bin) 为 1,757,920 B，SHA-256 `52bb491972bad09dfb12643b19e50a8677646ce8524118aaa3dde359456b1fa9`。这是新版本原生引擎产物，包含 Button Both 的第二个图标字段、CheckBox/Switch 种类及 `field_label` 主题字段。
- [ota-controls.log](../build/firefly-controls-deploy/ota-controls.log) 记录经 USB REPL 把完整固件写入非活动 `ota_0`，430/430 块、整槽填充后 SHA-256 回读一致并切换启动槽（`OTA_PARTITION_VERIFIED`、`OTA_SWITCH_REQUESTED`、`OTA_STAGE_OK`）。[deploy-ui-controls.log](../build/firefly-controls-deploy/deploy-ui-controls.log) 记录同步 67 个 UI/引擎 Python 与预烘字体文件并逐项 SHA-256 回读一致（`files=67`、`DEPLOY_OK`），同时清理旧 `firefly_ui` 包；`/resources` 字体未改。
- 切槽后首次复位 [boot-controls-first.log](../build/firefly-controls-deploy/boot-controls-first.log) 显示 `OTA_BOOT confirmed`、真实显示 320×240、字库 5032 字形/预烘 3755 字形、`DISPLAY_READY`、Splash 259 ms/保持 1000 ms/可见下界 1003 ms、`HOME_INTERACTIVE 1`、`RESULT PASS`、`HOME_LOOP retained`。通过板端 `native.version()` 核对为 `0.3.2-controls`，证明运行的是新原生固件，而非旧槽内存中的引擎。
- [board_verify_controls.py](../build/firefly-controls-deploy/board_verify_controls.py) 在板上运行真实 `EspCalcApp`、`FocusManager`、原生 C `NativeRenderer`，以串口注入合成键事件驱动并逐帧核对 [verify-controls.log](../build/firefly-controls-deploy/verify-controls.log)：`BOARD_MENU_LAYOUT_OK rows=4 bounds=304x28`；DOWN→菜单项、CheckBox、Switch 的焦点切换、OK 切换后 `selected` 值与局部重绘区域均正确；CheckBox 开→关、Switch 开→关并返回均通过（`BOARD_KEYBOARD_ROUNDTRIP_OK`）。
- 真板生成的 Home、字段聚焦、消息按钮聚焦、CheckBox 聚焦/选中、Switch 聚焦/开/关，以及禁用 CheckBox 与禁用且选中的 Switch 等整帧 SHA-256，与主机真实 C 引擎生成的参考帧完全一致；其中 CheckBox 选中帧 `e56ae08fc0ab859ade52bf1aa5d220eddfcbb6b07c0e3301fa77f49d165ffe6f`，Switch 开启帧 `5046a9c698be688cc0a4d715220aed955d1c54842378f134aee06fbb7719b3f5`，禁用变体断言 `BOARD_DISABLED_VARIANTS_OK`、最终 `BOARD_CONTROLS_VERIFY_OK`。此验证是 raw REPL 合成键、记录型显示缓冲与真实 C 渲染的对照，不是物理矩阵人手按压或外部相机验屏；系统启动路径本身走真实 ST7789 驱动。
- 核验后再次干净 `machine.reset()`，最终 [boot-controls.log](../build/firefly-controls-deploy/boot-controls.log) 同样记录 `OTA_BOOT confirmed`、`RESULT PASS`、`HOME_LOOP retained`，板已恢复并停留在更新后的默认实时 UI。RTC 电压低标志未改，时钟仍回退 `--:--`。

### T9 模糊拼音不改写手选字母（2026-12-26）

- 按「输入英文时只允许增加引号间隔，不能改动正在输入的字母」修正 [t9_input.py](../src/firefly/input_method/t9_input.py) 的 `PinyinComposer.composition`：仅当选中的中文词读音与 `self.letters` 严格一致（忽略音节间的空格）时才插入读音分隔符 `’`；模糊纠错、前缀补全甚至更长的精确词候选都只作为建议，展示仍保留原来输入的 `letters`。例子：`nihao` 首选「你好」显示 `ni’hao`，但轮换到「鸟」仍显示 `nihao`；`niho` 显示 `niho`，候选仍是「鸟、你好」，可向右选「你好」并确认；`huanyin` 不再被补成 `huan’ying`。
- 这次只改展示派生，不动 `src/core/t9_fuzzy.py` 的分层搜索、排序、词库、缓存，也不改候选轮换和整词提交。`InputMethodSession` 已通过 `_sync_pinyin` 读取该属性，原生/宿主界面无需改绘制或协议。
- [test_t9_input_host.py](../tests/test_t9_input_host.py) 新增 5 项 `FuzzyCompositionDisplayTests`：真实默认词库上的单编辑纠错/前缀补全不再改写字母、候选循环始终只允许原字母或分隔符、精确与模糊候选混排时切换不改写、长词补全不扩写输入、以及真实 `InputMethodSession` 多击输入 `niho` → 右选「你好」→ 确认提交并保持展示的端到端逻辑回归。最终主机验证：T9 输入 23 项、T9 输入/模糊/词库共 52 项全部通过；Firefly 主机套件 141 项仍全部通过；`compileall` 与差异格式检查通过。
- 本次未重新下载到开发板，也未做实机复验；板端仍运行上一轮部署，联网/主机验证不能表述为硬件已更新。

### T9 模糊候选的引号投影修订（2026-12-26）

- 上一节的“仅读音严格一致才加引号”是首版口径；用户随后澄清：例如输入 `nh`、候选读音为 `ni hui`，应显示 `n’h`。修订后 [t9_input.py](../src/firefly/input_method/t9_input.py) 的 `PinyinComposer.composition` 对任意多音节、纯小写读音调用 `_with_syllable_separators(letters, syllables)`，候选只作为界线参考，仅允许在原字母之间插入 `PINYIN_JOIN`（`’`）。不改变检索、排序、候选轮换或最终整词提交。
- 对齐使用正向追踪的后缀 Levenshtein 距离，优先选择能立刻露出下一个匹配字母的最优缺口，再把读音的音节累计边界投影到输入列。它避免把尾部多出的读音音节错投到前面的字母：真实词库中 `niho` 选「鸟」显示 `niho`、选「你好」显示 `ni’ho`；`huanyin` 的「欢迎您」「欢迎光临」显示 `huan’yin`，`huanyng` → `huan’yng`、`huanyingx` → `huan’yingx`、`zenm` → `zen’m`、`nih` → `ni’h`、`huanying` 的更长候选统一 `huan’ying`。单音节候选和落在两端的边界不加引号，原样显示字母。
- 默认模糊检索仍不召回缩写 `nh`（内置词库中也没有「你会」这一词），此次不扩检索范围；测试以同样的 `ni hui` 读音注入排名候选，验证 `nh` 在直接 helper 和真实 `PinyinComposer` 中均只显示 `n’h`，两个候选切换也保持同一原字母串。真实词库和完整 `InputMethodSession` 路径均有回归。
- [test_t9_input_host.py](../tests/test_t9_input_host.py) 的 `FuzzyCompositionDisplayTests` 8 项会逐候选断言去掉引号后的字符串严格等于手选输入。本次主机回归：T9 输入 26 项、T9 输入/模糊/词库三套件 55 项、Firefly 主机套件 13 个文件 141 项全部通过；`compileall` 和 `git diff --check` 通过。设计口径与算法记录同步到 [t9-fuzzy.md](../docs/design/t9-fuzzy.md) §7。
- 上述主机修订刚完成时尚未重新部署开发板；随后已按用户「下载一下」同步并做真板核验，见下一节。

### T9 引号投影修订部署与实板核验（2026-12-26）

- 按用户「下载一下」，经 COM4 使用现有 `tools/deploy_ui.py --port COM4 --reset` 把当前 [src](../src) 应用树同步到板。[deploy-ui-t9.log](../build/t9-quote-deploy/deploy-ui-t9.log) 记录 67 个文件、1,445,165 B 上传后逐项 SHA-256 回读一致（`DEPLOY_HASH_VERIFIED files=67`、`DEPLOY_OK RESET_REQUESTED`）；其中 `/firefly/input_method/t9_input.py` 为 14,182 B、SHA-256 `8651dd0518d22111894c3a69163d5f20c4b532ac2a7bf3e396b6a84413d54a7a`。此次只更新文件系统中的应用 Python 及原有预烘字体资产，未重编或重烧固件；[preflight-board.txt](../build/t9-quote-deploy/preflight-board.txt) 记录上传前运行固件仍是 `0.3.2-controls`、RUNNING/BOOT 均为 `ota_0`。
- 上传前把板上原来的 T9 输入模块单独备份到 [backup-before-upload](../build/t9-quote-deploy/backup-before-upload/t9_input.py)（9,601 B，SHA-256 `459fa55f0f5920267085b45962ac1426558e9767a02677e59dd9085f39648402`），与本地修订版哈希不同；回读证据在 [backup-board.log](../build/t9-quote-deploy/backup-board.log)。
- 上传校验后执行软复位，并另行发起完整 `machine.reset()` 捕获运行日志。[boot-t9.log](../build/t9-quote-deploy/boot-t9.log) 记录 `OTA_BOOT confirmed`、预烘字库 3755 字形、真实显示 320×240、Splash 可见下界约 1,003 ms、`HOME_INTERACTIVE 1`、`RESULT PASS`、`HOME_LOOP retained`；说明默认应用能从更新后的文件系统正常启动并继续实时输入循环。
- [board_verify_t9.py](../build/t9-quote-deploy/board_verify_t9.py) 在真板 MicroPython / 真实 Flash 词库上运行，[board-t9-verify.log](../build/t9-quote-deploy/board-t9-verify.log) 记录 `BOARD_T9_VERIFY_OK`（约 12.57 s）。在板上注入含「你会」`ni hui`、拟好 `ni hao` 的排名候选来复现用户例子：输入 `nh` 显示 `n’h`，切换两个候选仍为 `n’h`，原字母仍是 `nh`。
- 同一真板验收还核对默认排名检索和完整会话：`nihao` 首选「你好」显示 `ni’hao`，轮换到「鸟」原样显示 `nihao`，再到「丝毫」只显示 `ni’hao`；`niho` 的候选为「鸟、你好」，分别显示 `niho`、`ni’ho`；实际词库 `nih` → `ni’h`（18 个候选）、`zenm` → `zen’m`（10 个）、`huanyng` → `huan’yng`（2 个）、`huanying` 前缀候选 `huan’ying`（14 个）全部逐候选检查去掉 `’` 后严格等于原输入。真实 `InputMethodSession`/`T9Service` 的多击会话输入 `niho` → 右选「你好」（显示 `ni’ho`）→ 左/右切换 → OK 提交得到「你好」；检索排序、候选轮换和提交保持正常。
- 该验证是串口/raw REPL 的板上脚本与真实词库检查，不是人工矩阵按键或外部相机验屏；验证后再次完整复位，[boot-after-verify.log](../build/t9-quote-deploy/boot-after-verify.log) 显示 `HOME_INTERACTIVE 1`、`HOME_LOOP retained`，板已恢复在更新后的默认实时 UI。默认模糊检索仍不召回缩写 `nh`（内置词库也无「你会」）；保留此前说明，不将注入候选的 `n’h` 例子表述为默认词库会产出该候选。

## 启动先点亮预烘 Splash，再加载字体（2026-12-26）

- [src/main.py](../src/main.py) 默认启动先挂载存储和显示，再调用 `DeviceShell.show_splash()` 将现有 Splash 帧送入 GRAM 并点亮背光；随后才按原顺序执行 TTF（内部 Flash trimmed → SD full 回退）和 `regular16` 预烘表安装。Splash 的标题、状态、品牌字与 logo 全部来自已内置的 baked 素材，不依赖这两步字体加载，外观不变。
- `hold_splash()` 的起点仍是 `show_splash()` 设置背光后的 `_visible_start`，因此字体加载已计入同一个至少 1000 ms 的可见窗口，不再在加载后另等完整 1000 ms：例如加载 320 ms，只需补 680 ms；若加载累计 1300 ms，则直接进入主页且 `RESULT PASS`。原有 `SPLASH_HELD_BEFORE_NEXT_RENDER_MS`、`SPLASH_VISIBLE_LOWER_BOUND_MS` 及 `SPLASH_TOTAL_UNTIL_NEXT_FRAME_MS` 指标保持原义。
- 新增即时串口输出 `SPLASH_FONT_LOADED ms=<n>`，并写入计时日志 `SPLASH_FONT_LOAD_MS <n>`；`shell.timings["splash_font_load_ms"]` 保存同值。原有字体回退、Splash/Home 页面、RTC 和实时输入循环均未改。
- [tests/test_firefly_device_host.py](../tests/test_firefly_device_host.py) 新增 `StartupFontTimingTests`：验证帧和背光先于两次字体安装；加载 120+200 ms 时 Splash 与 Home 像素不变、只补 680 次 1 ms sleep、共 1000 ms；加载 800+500 ms 时无额外等待、下界 1300 ms 仍通过；禁用 Python 字体 runtime 和预烘表时，纯 baked Splash 帧仍与参考一致。相关 18 个主机测试模块共 176 tests 全过；本轮只做主机验证，未上传或实测新固件启动时序。

## T9 拼音匹配移到后台工作线程与预热（2026-12-26）

- **问题与分工**：旧路径在 UI 的按键处理里同步打开词库/检索，真板首次 `default_pinyin_search()` 约 2.70 s，随后 `nih`/`zenm`/`huanyng`/`huanying` 等查询可占 UI 约 0.3–0.7 s。默认 MicroPython 运行时现在由 [t9_input.py](../src/firefly/input_method/t9_input.py) 的 `PinyinComposer` 启动唯一的 daemon worker，词库初始化、默认排名检索和结果组装都只在 worker 中发生；UI 线程只读取已发布结果。CPython/显式注入的同步 provider 语义保持不变。
- **跨核心但共享 GIL**：本地 MicroPython 分支只把 `_thread` 新任务从 core1 固定到 core0，UI 的 `mp_task` 仍在 core1；MicroPython 的全局解释器锁仍只有一个，因此不是两个 Python 逻辑同时真并行，而是 worker 分片执行、UI 在让出窗口内轮询/重绘。固件差异和构建见 [firmware.md](firmware.md) 的“T9 工作线程固定到核心0”。
- **只发布最新一代**：`PinyinComposer` 的 `append/replace/backspace/clear/close` 使旧请求代次失效；worker 在词库载入、前缀/近邻扫描、记录解码与组装时检查取消点，旧结果即使到达也不会由 `poll()` 发布。`T9Service` 增加 `pending/poll/dispose`，`InputMethodSession` 的 tick 轮询结果，等待期间不让光标/候选的中间态被普通编辑键抢先提交，组件离场时关闭 composer/worker。
- **协作式让出**：[src/core/t9.py](../src/core/t9.py) 的 `T9Lexicon` 支持可选 `yield_callback`，初始化偏移表/索引时按 4 KiB 分块读并让出；`load_lexicon` 保持原三参数构造兼容。检索 API 新增可选 `cancel`，[src/core/t9_fuzzy.py](../src/core/t9_fuzzy.py) 把取消检查传过精确、前缀、posting 与候选解码路径；不传回调/取消参数时结果、排序、缓存语义不变。worker pacer 每约 `_WORKER_SLICE_MS=2` ms 调 `_WORKER_PAUSE_MS=0` 的 `time.sleep_ms(0)`：在 MicroPython 上释放 GIL 并 `taskYIELD()`，不附加 1 ms timer 延时。
- **Home 后在后台预热**：实时设备路径在 `present_home()`、启动判定与标准耗时统计之后调用 `start_default_pinyin_prewarm()`；`PinyinComposer(auto)` 先完成不可避免的模块 import，再由空闲 worker 分片加载共享词库。`acquire_default_pinyin_composer()` 让首个默认 `T9Service` 直接接管这个已启动的 composer，不再起第二个 loader；显式 `search` 或显式 `pinyin` 不抢占预热对象。`main.run()` 的 `finally` 调 `stop_default_pinyin_prewarm()` 清理未领取的 worker。启动日志在 `RESULT PASS` 之后才出现 `T9_PREWARM_STARTED`，Home 首帧与 Splash 的 1000 ms 下界口径未改。
- **主机验证**：新增 [test_t9_async_host.py](../tests/test_t9_async_host.py) 13 项，覆盖默认加载只在 worker、旧代作废/关闭阻止迟到结果、失败恢复、等待期间编辑器保持响应及 OK 只提交已发布候选、dispose、host 不预热、首个服务接管、未领取清理、2 ms 分片后零延时让出；[test_t9_fuzzy.py](../tests/test_t9_fuzzy.py) 增加取消检查；[test_t9_lexicon.py](../tests/test_t9_lexicon.py) 增加 2 项，验证中英文加载传入回调时的分块/校验让出次数、结果与无回调一致且拒绝非法回调。最终按独立进程运行 T9 四套件 19+13+26+13=71 项及 Firefly/字体/主题/键盘/Flash 默认等 21 套件共 271 项全部通过；合并同进程时既有 `/sd/resources/t9/zh.t9` 全局路径污染不属于本次回归。
- **实板证据与边界**：[deploy-ui-warm2.log](../build/t9-async-deploy/deploy-ui-warm2.log) 记录上传 67 文件/逐项 SHA 回读/复位；[boot-before-probe-retry.log](../build/t9-async-deploy/boot-before-probe-retry.log) 中 `HOME_LOOP retained` 前依次有 `RESULT PASS` 与 `T9_PREWARM_STARTED`。预热后从 raw REPL 停止主循环（因此 `_PREWARMED_COMPOSER` 已被 finally 清掉）再查 [boot-warm-state.log](../build/t9-async-deploy/boot-warm-state.log)：`_DEFAULT_SEARCH` 与共享词库已就绪，词库统计 3 次读调用/678,584 逻辑字节；同一缓存交给后续 composer 初始化 10 ms、worker 就绪 2 ms，诊断中断后的后续热查询 `zenm`/`huanyng`/`huanying` 总时延 302/343/555 ms、最大观察间隙 14/7/19 ms。raw REPL 的 Ctrl-C/清理会改变堆并触发一次约 222 ms 的 GC，故该诊断首词不用于宣称自然首次编辑时延。
- **残余停顿**：[auto-gc-pause0-prewarmed.log](../build/t9-async-deploy/auto-gc-pause0-prewarmed.log) 的较早真板探针显示，正常自动 GC 下预热完成后的四词总时延 414/286/318/576 ms、最大间隙 15/16/7/20 ms；预热本身后台约 3.46 s，期间仍观察到最大约 207 ms 的 GC 停顿（关闭 GC 的对照探针把预载间隙降至约 61 ms）。因此本轮处理的是同步占住 UI 的问题，不把零延时 `taskYIELD` 说成无停顿，也没有永久关闭 GC；本次未用人工键盘/相机测真实按键到像素的端到端时延。
### Button 文字框对齐与 MessageBoxView 左侧取消图标（2026-12-26）

- 重新核对 Figma Button `#31:972` 的 24 个变体及其嵌套 Text：None 为 `x+8..x+w-8` 居中，Left 为 `x+32..x+w-8` 左对齐，Right 为 `x+8..x+w-32` 右对齐，Both 为 `x+32..x+w-32` 居中；三种状态和两种样式不改变这套对齐。旧原生实现把 Left/Right 的标签在图标后的剩余空间内居中，导致 Left 偏右、Right 偏左。
- [firefly_engine.c](../src/firefly_native/firefly_engine.c) 的 `paint_button` 现在按变体 Text 框调用 `draw_text_run` 的 START/END/CENTER 对齐，不再手算整行居中；图标位置、颜色、禁用态 24 px 例外和布局尺寸均未改。真实 C 渲染回归覆盖 2 种宽度 × 2 种样式 × 4 种图标 × 3 种状态共 48 例，以字形蒙版预测标签的可见像素边界并逐例核对实际渲染；旧实现会失败。
- [message_box.py](../src/views/message_box.py) 的取消按钮改为 `icon='left'`、`glyph='cancel'`，与当前 Figma MessageBoxView `#35:3292` 的左侧 X 加左对齐「取消」一致；确认按钮仍是右侧对勾的 Primary 按钮，尺寸、焦点与回调行为未改。StackPanel 布局测试同时固定取消/确认的图标侧别和字形。
- 原生 Button 对齐变化影响 Home 上带图标的主菜单/设置按钮标签位置；对应整帧参考及旧 Button 相关 golden 已刷新，Splash、编辑器等未受影响。相关 14 个主机测试模块（13 个 Firefly 套件加状态栏时钟）共 152 项全部通过；主题套件的整帧 golden 已同步并单独运行过，其后工作区另有并行主题修改，因此不以主题套件作为本次最终验证计数。`compileall` 与 `git diff --check` 通过。本次仅完成源码、原生 C 与主机渲染验证，未重新部署或实板复验。
