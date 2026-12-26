# EspCalc 外设实测总览

> **归档提示（2026-12-26）**：下文 §7.14 以及更早的“最新实板”、旧 Runtime/整帧引擎路径和旧包链接均为历史证据。当前实现、主机测试与实板记录统一见 [Firefly 新架构](../firefly.md)。

> 实测日期：2026-12-20 · 开发板：EspCalc / ESP32-S3-WROOM-1-N16R8（16 MB Flash、8 MB Octal PSRAM）
> 最新实板（2026-12-20 §7.14）：运行镜像仍是 §7.13 重编的 `0.3.1-native-font` 固件（`ota_0`，`firmware-native-ttf-fix.bin` raw 1,752,160 B、SHA-256 `a3f78e79…2cc68`；padded 1,753,088 B、SHA-256 `b16e47bf…0974d7`，修复裁剪 mask stride）；**§7.14 未改 C/未重烧**，其上 Python/预烘 UI **33 文件/1,340,549 B** 与 Flash 新 `zh.t9` 40,059 条/1,711,088 B 已部署回读。硬复位后 `verify-board-editor-fuzzy.log` 真实 Runtime+原生/白盒 **26 golden 检查点 PASS**（EXE 有候选上屏/无候选换行、手选精确与模糊欢迎、晚安、20行 KEY8/14整页/跟随/边界、Ln、原生 backend/预烘/23键），再硬复位 `final-reset-capture.log` 恢复 live；备份 `ui-before-editor-fuzzy` 34 文件/1,317,546 B。主机 **13 套 233 项（230 通过、3 旧 Figma 参考跳过）**。详见 [Firefly UI §7.14](../design/firefly-ui.md#statusbar-theme-current)。
> 串口：运行态 COM4（USB Serial/JTAG）；主机侧使用 ESP-IDF v5.5.2 的 Python 虚拟环境（含 pyserial）

本目录保存板级 bring-up 的实测方法、原始输出与未覆盖边界，并记录 Firefly UI 原生/板端回归入口。最新板载（§7.14）已经可真实操作：Splash→Home→测试 Menu→通用 InputMethod/MessageBox，新 Button/TextField/InputSelect、Navigator/KEY9、候选/保存/放弃/清空确认、光标、真实 TextKeyboard+PinyinComposer+默认 T9FuzzySearch（[§7.14](../design/firefly-ui.md#statusbar-theme-current)）。默认英文、非 Alpha 数字直出；ALPHA 中文与英文同样多击选字母（同键 ≤500 ms 回绕、换键/超时下一字母），Shift 大写、Alpha+7 切中英文并清组字。中文候选由真实 `zh.t9` 精确→前向前缀→一位拼写近邻，最多20条可绘；OK/EXE 有候选插入并清组字，无候选 EXE 换行/OK 保存询问；KEY8/14 整页并携带光标，其它编辑自动最小滚动；Ln 显示绝对视觉行；草稿上限128视觉行/6行视口；DEL逐拼音字母退格、Back先清组字、AC清空保留模式。仍非完整产品：计算器/快应用/设置占位；无英文预测、学习、换位/整句语义、选区/软键盘/长按连发；词库40,059仍非完备；不能把自动脚本当人手实按或照片。
>
> **最新实板提示（2026-12-20 §7.14）**：沿用 §7.13 修复 TTF mask 的固件，运行 §7.14 Python/预烘 UI 33 文件/1,340,549 B 与新片上中文词库，实板 26 golden PASS 后再次硬复位 live；证据 `build/ui-deploy-work/verify-board-editor-fuzzy.log`、`final-reset-capture.log`、`deploy-flash-assets-editor-fuzzy.log`。备份 `ui-before-editor-fuzzy` 为 34 文件/1,317,546 B。**§7.14 未重烧固件**（仍 §7.13 OTA 新镜像），更新了 Flash 词库/清单和 Python UI；板测为 raw REPL 自动注入物理 `KEY_ROLES`/白盒 Runtime，不是人工实按。较早 §7.13 的 32 文件/1,316,897 B/23 检查点及 §7.10/§7.11 为历史。

## 结论

| 项目 | 结果 | 证据摘要 | 详细报告 |
| --- | --- | --- | --- |
| 2.8 英寸 ST7789 屏幕 | **通过（四色测试卡经用户目视确认）** | 写入 76,800 像素 / 153,600 字节；左上红、右上绿、左下蓝、右下白全部正确，需用 `INVOFF`。 | [屏幕实测](display.md) |
| microSD（TF-01A） | **通过（自动逐字节校验）** | 400 kHz 初始化、4 MHz 写入 64 KiB，卸载并释放总线后重新创建对象、重挂、读回逐字节一致，临时文件已删除。 | [microSD 实测](sd.md) |
| PCF8563 RTC | **通过：ACK、读时、走时与自动初始化** | 清理 pin5/pin6 连锡后 7 位地址 `0x51` 应答；实测秒差 2 秒。VL/无效 BCD 时自动写入固定诊断时间并回读，可重跑。 | [RTC 实测](rtc.md) |
| 9×6 键盘矩阵（50 键） | **通过：50/50 个键跨轮实测检出并释放** | 空闲 100 次扫描零误触；KEY3–KEY52 各至少一次在正确的 ROW/COL 输出按下和松开，覆盖全部 9 行、6 列。仅单键依次测试。 | [键盘矩阵实测](keyboard.md) |
| Wi‑Fi 扫描 | **通过（仅扫描与射频初始化）** | 一次扫描约 2.50 秒，收到 16 条记录、13 个不重复的有名称 SSID；MAC 读取正常，测试后恢复 WLAN 关闭。 | [Wi‑Fi 与 BLE 实测](wireless.md#wi-fi-扫描) |
| Wi‑Fi 实际联网 | **通过本轮短时验证：百度端点 11/11 次 HTTP 200，延迟波动大** | 2.4 GHz STA 关联、DHCP、DNS、TCP:80 与 HTTP 均实测；每次收到 18,141 字节，响应总耗时约 0.18–5.74 秒。此前 `example.com` 曾 8 次中 2 次失败。 | [Wi‑Fi 与 BLE 实测](wireless.md#wi-fi-实际联网) |
| 蓝牙 / BLE | **部分验证：可启动并接受广播调用，未验证空中接收或连接** | NimBLE 已编入；读到地址 `58:e6:c5:74:4f:2a`、MTU 256，`gap_advertise` 调用成功。没有外部设备观察广播或 GATT 收发。 | [Wi‑Fi 与 BLE 实测](wireless.md#ble-广播调用) |

关键边界：屏幕通过依据是四色卡目视，不是完整显示驱动或刷新性能；SD 只验证 4 MHz/64 KiB round-trip；RTC 只验证通信、寄存器、走时和掉电恢复，未测精度或备用电池续航；键盘是跨轮并集且没有验证多键鬼影；Wi‑Fi 的 11/11 不能扩大为全网、长期或 TLS 稳定，BLE 自检不等于蓝牙应用可用。各项细节和原始输出在分册中保留。

## 运行测试

[`board_runner.py`](../../tests/board_runner.py) 只通过 USB raw REPL 运行脚本，不把文件写入开发板。脚本成功结束返回 0；板端未捕获异常返回 1 并将 traceback 写到主机的 stderr；超时返回 124。raw REPL 的 stdout 和 stderr 各自以 `0x04` 结束，两个结束符都必须读取。

```powershell
$py = "E:/ESP/Espressif/tools/python_env/idf5.5_py3.14_env/Scripts/python.exe"
& $py tests/board_runner.py --port COM4 --timeout 20 tests/test_display.py
& $py tests/board_runner.py --port COM4 --timeout 45 tests/test_sd.py
& $py tests/board_runner.py --port COM4 --timeout 30 tests/test_rtc.py
& $py tests/board_runner.py --port COM4 --timeout 150 tests/test_keyboard.py
& $py tests/board_runner.py --port COM4 --timeout 25 tests/test_wifi.py
& $py tests/board_runner.py --port COM4 --timeout 25 tests/test_ble.py
```

实际联网自检需要可用的 2.4 GHz 热点，凭证不写入项目文件，只在主机进程环境中临时提供，再由 runner 注入内存中的板端源码。运行前把占位符换成自己的测试凭证（下面是 PowerShell 示例，不要把真实密码保存到仓库）：

```powershell
$env:ESP_WIFI_SSID = '<2.4-GHz-test-SSID>'
$env:ESP_WIFI_PASSWORD = '<test-password>'
& $py tests/board_runner.py --port COM4 --timeout 60 `
  --define-from-env WIFI_SSID=ESP_WIFI_SSID `
  --define-from-env WIFI_PASSWORD=ESP_WIFI_PASSWORD `
  tests/test_wifi_link.py
```

`--define-from-env NAME=ENVVAR` 可重复使用：runner 从主机环境变量读取值，在发送给 raw REPL 的内存源码前加上 `NAME = <值>`，不创建含凭证的临时脚本，也不写板载文件。脚本输出不打印 SSID、密码或注入值。用完可清除当前会话的这两个环境变量。

显示测试需要人看图；`test_display.py` 打印的 `VISUAL_CONFIRMATION_REQUIRED` 不能当作自动视觉通过。RTC 自检找不到器件或走时异常时会主动抛出异常并返回 1。键盘测试是交互式的：主机 `--timeout` 应大于脚本的 120 秒捕获窗口，推荐 150 秒；请按报告中的 KEY 位号/行列提示逐键短接或按键。

## 界面与原生绘制专项

### 当前板端：新 StatusBar 与原子配色（2026-12-20，已实板验证）

- **部署**：固件仍 `0.3.1-native-font`、RUNNING/BOOT `ota_0`。仅用 `tools/deploy_ui.py --port COM4` 上传 Python UI **23 文件/914,568 B**，逐文件 SHA-256 回读 `DEPLOY_HASH_VERIFIED files=23`、`DEPLOY_OK RESET_REQUESTED`（本地 `build/statusbar-work/deploy-statusbar.log`）；未重烧固件、未改写片上 `/resources/` 八资源、未切槽。写板前旧 UI 备份 24 文件/893,454 B 到 `build/statusbar-work/ui-v0.3.1-before-statusbar`，逐文件哈希在 `BACKUP_SHA256.txt`（`backup-before-statusbar.log`）。
- **界面与配色**：StatusBar 按 Figma 主组件 `34:218`/Home `30:226` 改为 24 px 浅色带（`surface_container_highest`），Home 左侧 regular14 页名 `主页`、右侧 regular14 时钟 `19:42`；局部刷新改右侧 48×24。`StatusBar` 同时提供可选返回组、输入法状态指示器及大号 regular16 时钟供后续页面复用。原始 sRGB 原子集中在 `palette.py`，`Theme`/`LIGHT_SCHEME` 角色解析并量化，Home/Splash/StatusBar 与 Python/C 渲染取活动主题角色。详见 [Firefly UI §4.3/§4.4/§7.7](../design/firefly-ui.md#statusbar-theme-current)；当前仍无主题切换界面。
- **实板回归**：`machine.reset()` 硬件复位后在 COM4 跑 `tests/test_native_render.py`，退出 0，`NATIVE_BACKEND_ACTIVE True`、native/布局 parity PASS、Splash/Home/初始交互焦点/时钟显隐五黄金及 `home-apps` 焦点切换 PASS，`RESULT PASS FIREFLY_NATIVE_LAYOUT_RENDER_PARITY_AND_5_GOLDEN_SURFACES`（`build/statusbar-work/verify-statusbar-native.log`）。测后再硬件复位，`boot-statusbar-hardreset.log` 确认 OTA confirmed、Flash 裁剪 Regular/预烘与 SD 就绪、`bus=shared`、Splash RESULT PASS、Home live 并留板。板上 RTC voltage-low 标志仍致 `HOME_CLOCK source=fallback text=--:--`：未验证真实走时、运行中冒号闪烁/分钟刷新耗时，也没有拍照式视觉验收；启动软重启曾出现 SD/SPI 外设残留，最终证据均来自硬件复位。

### 上一里程碑（新 StatusBar 之前）：Flash 资源默认，图标/TTF/新版 Home 修复

- **该里程碑默认与资源（历史快照）**：固件仍 `0.3.1-native-font`、RUNNING/BOOT `ota_0`；当时最近一次只更新 Python UI 至22文件 **892,805 B**（逐件回读，日志 `build/v03_work/deploy-icon-sharpening.log`）。此前写内部 VFS `/resources/` 八件 **5,701,640 B** 后未再改。清晰度修正只改 `_assets.py` 五图标 mask（现 375,544 B / SHA `6b92…814f`）的 4× 覆盖估计与对比度端点拉伸，图标仍20px、几何相同，文本及其它资产不变。裁剪 Regular/Medium/Bold 为 1,227,840/1,227,120/1,226,496 B（各5,032 glyph，覆盖Basic Latin/希腊/符号/GB2312一级等），精简 Fluent图标 TTF 2,084 B，T9三件同原内容。默认 `TTFFont` 读 `/resources/fonts/EspCalcSans-Regular.ttf`，`source=flash_trimmed`；缺 Flash 才回退 SD 完整字体。当时 VFS `statvfs` used **6,803,456 B=6.48828125 MiB (58.65%)**、free **4,796,416 B=4.57421875 MiB**；原 SD T9与旧预烘表保留。随后只向 SD `/sd/fonts/` 补齐完整三字重并逐份SHA核对（共32,213,328 B；见[三字重部署报告](sd-full-fonts.md)）；这不改变 VFS/默认字体路由。
- **该里程碑实板回归（历史）**：清晰度修正后 `test_native_render.py` 退出0（`build/v03_work/verify-icon-sharpening-native.log`）：五黄金与主机新值精确一致——Home `da476a…26a7`、初始 `505129…caa4`、焦点 apps `7cc0d…5dc2`，Splash/时钟不变；`verify-icon-sharp-asset.log` 直读板端 `_assets.py` 375,544 B、SHA `6b92…814f`，五图标全色/非零/最大值与主机相同；VFS `used 6,803,456/free 4,796,416 B` 未增。此前迁移阶段 `test_prebaked_onboard.py`（旧纯Flash `fdc388…` 与混合 `2165bc…` 哈希保持，TTF/IO热后冻结，SD回退/恢复）、`test_t9_onboard.py`（默认 Flash，全部查询/边界通过）、`test_flash_assets_onboard.py`（三字重/图标与原字库逐mask SHA、希腊符号样本跑 Python runtime）全部退出0，日志 `build/flash_work/verify-flash-*.log`；主机最新为真实 C 13 +其余90通过、3跳过（合计103）。
- **该里程碑当次样本（历史）**：T9 Flash 打开 zh.full/en.full/zh.initial 1.367/1.429/0.779 s，热中位0.934/0.555/0.403 ms；对比旧SD打开约2.97/3.05/1.08 s约2.17/2.14/1.39×，热查询不保证更快。纯预烘五字冷32.5 ms；混合17 TTF字形冷730,150 µs、单次热119,280 µs，GC尖峰存在，不能宣称整页流畅。Medium/Bold与图标TF目前只做原生解析校验，该里程碑 UI 字面路由仍只装 Regular、Home 仍画烘焙图标（新 StatusBar 部署已新增静态 bold14 中/英与 regular14 页/输/入/法/英子集，见上文当前段）。详见 [Flash 资产迁移报告](firefly-v0.3.1-flash-assets.md)。

**以下是 Flash 资产迁入前的图标/TTF/Home 验证快照（非当前 UI 字节数/VFS 用量）。**

- **中间里程碑镜像/UI**：

- **最终镜像/UI**：`0.3.1-native-font`，RUNNING/BOOT `ota_0`；仅应用1,748,544 B raw SHA-256 `85b21f2409fcee5fde383279792b04d6afc86ed958d835f0dd6d99cb3ce4db82`，写非运行槽整槽回读padding SHA `cdfa240d…eb5218`一致后切槽。中间版部署22文件891,133 B，`DEPLOY_HASH_VERIFIED files=22`，`deploy-v0.3.1-final.log`；当时最终软复位 `boot-v0.3.1-left-running.log` `OTA_BOOT confirmed`、TTF sizes14,16,24,32、PREBAKED3755/414601、bus=shared、Splash20ms/upload129ms、RESULT PASS，板已留live。
- **真实板端自动回归**：`tests/test_native_render.py` 退出0（`verify-v0.3.1-final-native.log`），版本0.3.1；五黄金全等主机，Splash `3b1c…`、Home rest `da5887363a1b384c7b20b2e0179f1850aad1902ba7929339f9a9483efeac4c7d`、interactive `3143b6…`、时钟显/隐 `ee7524…`/`5afa20…`；Down后home-apps `43d091019789a9ff5194ad96b05b5b5ee4f042b11332c187fc2594c8d47f1a2b`，NATIVE_FOCUS PASS、counters render8 layout1。`tests/test_prebaked_onboard.py`退出0（`verify-v0.3.1-final-prebaked.log`）：纯Flash冷33.312ms旧SHA`fdc388…`不变且TTF/IO冻结；混合帧新SHA `2165bc2274c80115eb4d7058b8f9d20cbd96982a1a453bf8e183f6c19b1f8382`，17个TTF字形冷1.506861s、热单次36.223ms；纯Flash热七样本15.188–92.599ms含GC尖峰、中位17.767ms。仅回归/边界，不是流畅承诺。
- **主机与文档**：真实 C engine 13 OK；其余85 OK，3 skipped。旧Figma导出的整帧/按钮网格像素门因用户改稿而skip；新Home/字体/图标/展平回归见[`v0.3.1 修复报告`](firefly-v0.3.1-icon-fix.md)。固定 Fluent 字体与 MIT 许可入库；中间版 VFS 为0.9609375 MiB=1,007,616 B（普通文件891,782 B+元数据约115,834 B），不是RAM。该账目为 Flash 迁入前快照；当前6.488 MiB账目见上文迁移报告。证据均在本地忽略build目录与报告；未提交git。

### v0.3.0 历史板端（完整 TTF、Flash 预烘与共用 SPI）

- **v0.3.0 当时固件与配套 UI（历史）**：板载 `0.3.0-native-font`，RUNNING/BOOT `ota_0`；外部仅应用镜像 1,748,656 B、SHA-256 `26b722fb2ce2a1cca0957f576e7df8764934569bb4af0b675d9a93cdbae2b857`。`tools/deploy_ui.py --port COM4` 上传 21 文件、824,539 B（含 `/firefly_ui/regular14.bin`），逐文件回读通过；完整 Regular TTF 10,742,764 B 另存 SD `/sd/fonts/` 并整文件哈希确认。板端 SDCard 4 MHz 与 `SharedSPI` 10 MHz 共用 SPI3 的实板探针通过，最终启动 `OTA_BOOT confirmed`、`TTF_FONT_READY ... glyphs=34328 sizes=14,24,32`、`PREBAKED_FONT_READY ... glyphs=3755 bytes=414601 packed_bytes=361999`、`DISPLAY_READY ... bus=shared`。
- **真实板端自动回归**：最终执行 [`tests/test_prebaked_onboard.py`](../../tests/test_prebaked_onboard.py)（`board_runner.py --timeout 90`）成功。Flash-only `汉语言文学` regular14 整帧哈希 `fdc388a10f1e9a65b4e3f803d8c1bafdee5389ba71f73d47e1c554154f1e25cb`；混合帧哈希 `60f345aabf6b95e4299c3c1b6e0fd0cbb4ad7a655b85306a854ebcc91996da48`；均为 320×240 RGB565、153,600 B，并与真实主机 C 后端一致。完整 TTF 路径先前在同一板实测的 19 字形帧哈希 `eae860b6c338cd9d9fa51f3099ef2872d58128fd0a21564be9db2d46ada3f30f` 也通过。
- **冷热与计数**：Flash-only 冷整帧 29.737 ms，热七次 `14.287,17.044,17.181,15.973,13.817,16.426,16.713` ms（中位数16.426、范围13.817–17.181）；C `TTFFont.stats()/io_stats()` 与 Python TTF runtime 计数全程不变，Flash 层 `misses=5,hits=40`，说明五字冷查找后全由内存字典提供，零字形 SD 读取。全 TTF 路径的混合帧冷 1,426.582 ms、热 28.622 ms，冷 17 个 TTF 字形 C 统计 `(17,0,0,17,17,0,17,9631,281,6020)`，物理块读 `(124,253952)`；热一帧 C 与物理 IO 冻结、runtime 命中17、未命中仍17。预烘部署前三行全 TTF 帧冷1,571,448 µs、热七次中位数34.946 ms，属另一组字形/数据，不混为同一哈希。
- **v0.3.0 边界与回退**：以上是 raw REPL 的整帧 CPU ticks（当前修复版实板数值见 §v0.3.1），不含 SPI 屏幕上传/可见延迟，不是 Home 通用帧率或每帧低延迟保证；一个早期探索样本出现过约92 ms GC 波动。预烘只覆盖 regular14 的3,755个一级汉字，其他字号、二级汉字、标点等仍由SD TTF；缺TTF时Flash常用小字仍精确渲染，未覆盖的 regular14 `渲` 抛明确错误。最终干净启动探针：native0.3.0-native-font、stats(2,0)、pb0/0、runtime未命中0、空闲堆7,296,064 B；再次软复位回运行态。无屏幕照片或实板穷举所有码位，回退备份与完整数据见[v0.3 报告](firefly-v0.3-fonts.md)。

### v0.2 历史板端（主机引擎、目标构建与实板验证均已执行；非当前固件版本）

- **主机真实 C 引擎**：在 PATH 放入 C 编译器（本机为 `E:\ESP\msys64\mingw64\bin`）并设 `FIREFLY_CC=gcc` 后运行 `python tests/test_native_engine_host.py`，CPython 3.14.7 下 **13 项通过**（约 0.4 s）。`tests/native_host.py` 把平台无关的 `firefly_engine.c` 编成忽略目录 `build/native-host/` 下的共享库，再通过 ctypes 后端注入公开 UI API；覆盖五个黄金 Surface 与布局签名、整帧/显式布局计数、焦点重绘、裁剪、align/justify 与 Spacer flex、嵌套布局、场景编译错误、旧原语一致性。它不经过 MicroPython 绑定参数解包，不是实板运行。
- **纯 Python 参考回归**：当前 CPython 3.14.7 下 `test_ui_host.py` 为 `Ran 33 tests … OK (skipped=4)`：通过的 29 项覆盖 RGB565、布局、Button 18 变体、Runtime、资产、黄金、StatusBar 分组和小窗；4 项是缺少 Pillow/Figma 导出时的可选对照。`test_keyboard_host.py` **10 项通过**，`test_rtc_decoder.py` **7 项通过**，均为标准库主机测试。新增原生用例曾追出并修复纯 Python 缩放图像回退的越界裁剪缺陷，详见 [Firefly UI §6–§7](../design/firefly-ui.md#verification)。
- **真实 MicroPython 绑定与实板回归**：2026-12-19 晚，v0.2 仅应用镜像写入空闲 `ota_1` 并独立回读一致，经首次切槽 ABORTED 后重试 `set_boot` 成功，启动日志 `OTA_BOOT confirmed`，运行和下次启动均为 `ota_1`。配套 UI 上传 **17 文件、390,993 B**，逐文件 SHA-256 回读通过。随后在 COM4 实际运行 `tests/test_native_render.py`（45 s 超时）退出码 0：`NATIVE_BACKEND_ACTIVE True`、`NATIVE_PARITY PASS`、`NATIVE_LAYOUT_PARITY PASS nodes=8`、`NATIVE_FOCUS PASS key=home-apps`、五个 `NATIVE_GOLDEN` 与主机黄金完全相同，结果为 `RESULT PASS FIREFLY_NATIVE_LAYOUT_RENDER_PARITY_AND_5_GOLDEN_SURFACES`。真实启动已产生两次整帧，测试另加 6 次 render、1 次 layout，故最终 `NATIVE_COUNTERS render_calls=8 layout_calls=1`；不要把这个累计值当作脚本独立运行的初始值。日志未出现异常；没有屏幕照片或人工目视签字。
- **固件构建与实板启动**：既有 ESP32-S3 构建目录已编译/链接 `firefly_engine.c`/`firefly_native.c`（Ninja 退出码 0）；写入的仅应用镜像 1,731,632 B、SHA-256 `1acb398004a3a790070ee3e57f83d62dcadc06941ba0e7db993961cb6b2d01d6`，见[固件说明](../firmware.md#firefly-native-v020)。真实启动打印 `ESPCALC_FIREFLY_BOOT 1`、`OTA_BOOT confirmed`、`DISPLAY_READY landscape=320x240 spi_hz=10000000`、`SPLASH_RENDERED ms=15`、`HOME_INTERACTIVE 1 HOME_INITIAL_FOCUS home-calculator` 和 `SPLASH_LOG RESULT PASS SPLASH_VISIBLE_MS>=1000`。该启动因 RTC `voltage-low` 显示 `--:--`（fallback），没有复验真实冒号闪烁/分钟刷新。
- **v0.2 实测耗时（raw REPL 的 CPU ticks，非 SPI 上传或屏幕延迟）**：Splash 编译+整帧 n=7 中位数 **13.327 ms**（12.235–15.635）；Home rest 编译+整帧中位数 **261.257 ms**（259.073–265.370），其中只编译约 11.306 ms、预编译后 C `native.render` 中位数 **255.681 ms**、单独 `native.layout` 1.848 ms；interactive 焦点变更整帧中位数 **320.739 ms**；48×20 时钟小窗全渲染中位数 **0.787 ms**。v0.1 历史 Splash 108 ms → v0.2 自动日志 15 ms，但 Home 从旧日志 329 ms 到本次 330 ms 仍同量级，**Home 未观察到整体提速**，距流畅帧率仍远。未改 C 栅格算法做优化。完整样本数、范围、备份与限制见[上板记录](firefly-v0.2-onboard.md)。

### v0.1.0 实板历史（仅原语加速）

- **当时的主机 CPython**：`test_ui_host.py` 最终 **33 项通过**（之后当前环境中有 4 项可选对照 skip）；`test_keyboard_host.py` **10 项通过**：50 键映射、25 ms 去抖与首键锁存到全松、ST7789 局部窗命令与越界；`test_rtc_decoder.py` **7 项通过**：字段掩码、BCD/日历范围与异常分支。主机测试不驱动开发板，也不等于物理键盘/屏幕验收。
- **当时的实板 native 原语回归**：`firefly_native 0.1.0-feasibility` 只加速五个绘制原语；原 `tests/test_native_render.py` 输出 `RESULT PASS FIREFLY_NATIVE_PARITY_AND_5_GOLDEN_SURFACES`。Splash、Home rest、interactive Home 初始帧和 48×20 时钟（17:35 冒号显/隐）共五个 RGB565 哈希与主机黄金相同。当前同名脚本已改成上文的 v0.2 断言，所以这条旧输出是历史记录，不再由当前脚本产生。
- **当时的性能样本**：v0.1 自动启动日志 Splash 渲染 108 ms，背光开启到下一帧提交下界 **1332 ms**（约束 ≥1000 ms），初始 17:52 由 RTC 给出；随后每秒交替冒号显隐，局部时钟窗渲染约 7–8 ms、提交约 2–3 ms，不输入跨分钟更新到 17:53；整帧 Home 切换约 0.25–0.33 s。这些来自 Python 整帧 + native 原语，**不能当作 v0.2 仓内 C 布局/绘制的性能**。详见 [Firefly UI §7.2、§9、§10](../design/firefly-ui.md#verification)。这里也不是把早期 `test_display.py` 的纯色卡目视改写为自动视觉验收。

## 报告、脚本与结果判读

| 报告 | 对象 | 正式自检脚本 |
| --- | --- | --- |
| [屏幕实测](display.md) | ST7789 上电初始化、`INVOFF` 修正、四色目视确认及边界 | [`test_display.py`](../../tests/test_display.py) |
| [microSD 实测](sd.md) | SPI3/slot=2、挂载、64 KiB 写读、对象重建与 `deinit()` 经验 | [`test_sd.py`](../../tests/test_sd.py) |
| [RTC 实测](rtc.md) | 无 ACK 的焊桥排查、有效时间走时、VL/无效 BCD 自动恢复与边界 | [`test_rtc.py`](../../tests/test_rtc.py) |
| [键盘矩阵实测](keyboard.md) | 扫描/25 ms 去抖、KEY1–52 与行列映射、分轮 50/50 覆盖与判读 | [`test_keyboard.py`](../../tests/test_keyboard.py) |
| [Wi‑Fi 与 BLE 实测](wireless.md) | 芯片/固件能力、Wi‑Fi 扫描、实际联网 11/11 与旧端点对比、BLE 广播调用 | [`test_wifi.py`](../../tests/test_wifi.py)、[`test_wifi_link.py`](../../tests/test_wifi_link.py)、[`test_ble.py`](../../tests/test_ble.py) |
| [实板存储占用清单：内部 VFS 与 SD 卡（初版只读实测）](storage-inventory.md) | 较早（新 UI 部署前）`ota_0`/v0.3.1 的只读快照：Flash 分区总账；VFS 6,803,456 B 已用、初版 SD 12,800,000 B 已用（只含 Regular）的分类与逐文件清单；说明回退资产、系统开销和未删除/未烧录边界。 | 只读 `os.statvfs`/`os.ilistdir` 探针，见报告 §6；无持久化改动 |
| [SD 完整 EspCalc Sans 三字重与 VFS 数学字体容量](sd-full-fonts.md) | 在原清单之后显式补齐 Medium/Bold；三份完整TTF来源/大小/SHA/回读；SD 已用34,275,328 B、余942,858块；VFS 4.57 MiB 可放何种数学字体及格式/授权/排版边界。 | [`deploy_sd_fonts.py`](../../tools/deploy_sd_fonts.py)（默认只写 `/sd/fonts`，已有精确哈希跳过，最终独立回读）；日志在 `build/sd_full_fonts/` |
| [Firefly 20 px 图标清晰度修正（旧状态栏里程碑快照）](firefly-icon-sharpness.md) | 20px 原始 coverage 偏灰的量化和 4×采样对比度改善、只改五图标 alpha 不动字号框/文本/布局、新黄金与实板 asset SHA、VFS 不变 | [`build_ui_assets.py`](../../tools/build_ui_assets.py)、[`test_ui_host.py`](../../tests/test_ui_host.py)、[`test_native_render.py`](../../tests/test_native_render.py) |
| [Flash 裁剪字体、图标与 T9 迁入片上 VFS（迁移账目；居后更新见当前说明）](firefly-v0.3.1-flash-assets.md) | 八资源SHA、FontTools裁剪/精简、三字重/图标原生对照、Flash优先/SD后备、VFS6.49MiB、全实板回归与耗时边界 | [`test_flash_assets_onboard.py`](../../tests/test_flash_assets_onboard.py)、[`test_flash_resource_defaults.py`](../../tests/test_flash_resource_defaults.py)、[`build_flash_fonts.py`](../../tools/build_flash_fonts.py)、[`deploy_flash_assets.py`](../../tools/deploy_flash_assets.py) |
| [T9 中英文词库原型与数字 7 切换规划（历史 SD 实测）](firefly-t9-lexicon.md) | F9L1 资产/许可、查询/LRU、早期SD实测、当时Flash对照、规划与未接入边界 | [`test_t9_lexicon.py`](../../tests/test_t9_lexicon.py)（主机）、[`test_t9_onboard.py`](../../tests/test_t9_onboard.py)（实板只读）；[`deploy_t9.py`](../../tools/deploy_t9.py)（分块上传/整文件 SHA 回读） |
| [v0.3 完整 TTF／预烘字体／共用 SPI（历史）](firefly-v0.3-fonts.md) | 当时真机三层字库、冷热耗时、内存/计数、回退边界 | [`test_native_ttf.py`](../../tests/test_native_ttf.py)、[`test_font_runtime.py`](../../tests/test_font_runtime.py)、[`test_prebaked_font.py`](../../tests/test_prebaked_font.py)（主机），[`test_prebaked_onboard.py`](../../tests/test_prebaked_onboard.py)（实板） |
| [v0.2 实板上板记录](firefly-v0.2-onboard.md) | native 整帧五黄金、焦点/布局、耗时与回滚 | [`test_native_render.py`](../../tests/test_native_render.py) |

- [`board_runner.py`](../../tests/board_runner.py)：主机侧 pyserial raw-REPL 测试运行器；可选 `--define-from-env` 从主机环境注入测试值。
- `test_display.py`、`test_sd.py`、`test_rtc.py` 是各自非交互自检；`test_keyboard.py` 需要人在 120 秒窗口内按键；`test_wifi.py` / `test_ble.py` 是无线电调用自检，`test_wifi_link.py` 才真正关联热点并访问 HTTP。
- 所有正式测试为自包含 MicroPython 脚本，通过内存传给板端，不需要复制到开发板文件系统。含凭证的临时探针均已清理，正式文件不含 SSID 或密码。

## 后续与边界

- 硬件 bring-up 只代表板级能力可用。后续已实现 [Firefly UI](../design/firefly-ui.md) 的声明式界面、三层字体与 C 原生整帧渲染。**最新板载 §7.14**：同 §7.13 `0.3.1-native-font` 修复 TTF 裁剪 mask 固件（§7.14 未重烧），其上 33 文件/1,340,549 B Python UI + Flash 新中文词库 40,059 条；主机 13 套 233（230 pass、3 skip），实板 26 golden PASS 后恢复 live；Splash→Home→测试 Menu→通用 InputMethod/MessageBox 可实际导航，含 Button/TextField/InputSelect/24 px StatusBar/原子→语义配色/RTC 回退。键盘 23/50 键绑定（新增 KEY8 page_up、KEY14 page_down；其它27键未绑定），状态指示默认隐藏只显激活项；中文多击手选字母后默认精确→前缀→一位近邻召回并过滤可绘，最多20条；OK/EXE 接受候选、无候选 EXE 换行，整页携光标并自动跟随，Ln 显示视觉行，128行草稿；词库已补欢迎/晚安等但非完备，无换位/整句语义/学习。`尼` 错乱根因 C 裁剪后 mask stride，已紧 packed修复并有原生 mask 摘要实板证据。没有照片/机械手实录、完整产品功能、性能或稳定性承诺。较早硬件/字体记录保留历史边界。
- 电池电量 ADC 与充电实测暂缓（电源插头焊盘损坏，待修订 PCB）；不要把本页的供电正常等同于电池管理已验证，见[硬件组成与现状](../hardware/board.md)。
- 新增测试时请把原始输出、日期、固件与条件写入相应分册，并同步本总览和[文档索引](../README.md)。
