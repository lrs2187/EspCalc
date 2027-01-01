# EspCalc MicroPython 固件

> **归档提示（2026-12-26）**：下面 §7.14 的“当前板载”与旧包路径属于 2026-12-20 的历史快照。当前 retained 默认入口、旧库退役及最终验证见 [Firefly 新架构](firefly.md)。

> **最新板载（2027-01-01 TTF 平滑修复）**：`ota_1` 运行含解析覆盖率光栅器的新固件；应用镜像 raw **1,770,160 B**，SHA-256 `266f8a547690213284ef801d20641a4a05068516cd5c31e2608a48a4fdfca4fc`（OTA padded 1,773,568 B，SHA-256 `765dd1d9ba2cf6a1561ae799192f6fcf57e8a8969633010f27d3e7dc07cd6f53`），整槽回读校验后 `set_boot` 切到 `ota_1`。显示配置仍 RGB565；`tools/deploy_ui.py --port COM4` 重新上传 83 文件 / 1,586,368 B 并逐项 SHA-256 回读一致（`build/ttf-fix/deploy-ui.log`）。启动日志 `build/ttf-fix/boot-after-ttf-smooth.log` 确认 `OTA_BOOT confirmed`、`SD_STORAGE_READY`、`DISPLAY_READY ... pixel_format=rgb565`、`FIREFLY_ICON_FONT ready=1`、`PREBAKED_FONT_READY ... glyphs=3755`、`RESULT PASS SPLASH_VISIBLE_MS>=1000`、`HOME_LOOP retained`。串口探针 `build/ttf-fix/board-probe.log` 与整帧导出确认运行槽为 `ota_1`、TTF 32 px `0` 的 mask 与主机逐字节一致、整帧与主机暗色主题参考逐像素一致；板端 `/sd/apps/counter/data/count.txt` 为 `0`。实现说明见 [README §2.3](design/README.md#23-快应用包与内核接口)。

> **前一次板载快照（2027-01-01 TTF 修复前）**：`ota_0` 运行 `firefly_native.version() == 0.4.0-rgb666`，应用镜像 `micropython.bin` raw **1,769,984 B**，SHA-256 `20ce973d44bdeff273e8f461ddff800ab1e60b89913af5948061cf997e3c596d`（OTA padded 1,773,568 B，SHA-256 `54caa5eaa9c051af66053fc35cb2b030bca3f301f1e3faf2827d103ad263af75`）；仅写非运行的 `ota_1`，整槽回读校验后 `set_boot` 切到 `ota_0`。配套 Python UI 以 `tools/deploy_ui.py --port COM4 --reset` 上传 **73 文件**，逐文件 SHA-256 回读一致（`regular16.bin` 512,353 B）。干净启动日志确认 `OTA_BOOT confirmed`、`DISPLAY_READY ... pixel_format=rgb666`、`SPLASH_RENDERED ms=353`、`RESULT PASS SPLASH_VISIBLE_MS>=1000`、`HOME_INTERACTIVE 1`、`HOME_LOOP retained`；RTC 仍因既有 VL 显示 `--:--`，未做拍照验收色相。**实测 RGB666 观感不理想，2027-01-01 已按用户选择只回退显示格式**：`src/main.py::DISPLAY_PIXEL_FORMAT` 改回 `'rgb565'`，重新部署 Python UI 73 文件并逐项回读一致；硬件复位日志（`build/rgb666-work/boot-after-rgb565.log`）确认 `DISPLAY_READY ... pixel_format=rgb565`、`SPLASH_RENDERED ms=246`、`RESULT PASS SPLASH_VISIBLE_MS>=1000`、`HOME_INTERACTIVE 1`、`HOME_LOOP retained`，板子现运行 `ota_0` 的 `0.4.0-rgb666` 固件 + RGB565 输出（COLMOD 0x55），主题配色未改。固件新增 `render_nodes_clip_rgb666`，ST7789 初始化 COLMOD 0x66，渲染引擎为 18-bit RGB666（每通道高 6 位、3 字节/像素，320×240 帧 230,400 B）；当前配置 `src/main.py::DISPLAY_PIXEL_FORMAT='rgb565'`（已回退）；设为 `'rgb666'` 并重新部署 Python 可重试 18-bit 路径（新固件同时保留 565 导出与默认行为）。本轮构建日志、上板脚本、串口日志与恢复镜像在本地忽略目录 `build/rgb666-work/`（含构建前固件备份 `firmware-before-rgb666.bin`、1,758,368 B / `08caa1fe…b35379ef87`）；旧 Python UI/固件组合的回退需同时匹配两端版本。2027-01-01 后续部署设置页第二版（主题页说明/英文标签、关于页与 `views/settings_views/` 包）上传 **76 文件**并逐项回读一致（`build/deploy-about-2027b.log`），板端裁剪旧 `/views/about.py`、`/views/theme.py`；启动抓取（`boot-after-rgb565.log`）再次确认 `RESET_CAPTURE_RGB565_UI_OK` 与 RGB565 Home。最新部署（含关于页滚动、`views/common/`/`views/settings_views/` 重构、版本行文案与「前端」烘焙字形）为 **76 文件 / 1,549,005 B**，逐项 SHA 回读一致（`build/deploy-about-2027c.log`），板端清理旧的 `/views/input_method.py`、`/views/message_box.py`、`/views/status_bar.py` 平铺模块；干净启动抓取 `build/rgb666-work/boot-after-about-scroll.log` 确认 `OTA_BOOT confirmed`、`DISPLAY_READY ... pixel_format=rgb565`、`HOME_INTERACTIVE 1`、`HOME_LOOP retained`、`RESET_CAPTURE_RGB565_UI_OK`，依旧未改固件。

目标硬件：**ESP32-S3-WROOM-1-N16R8**（16 MB Flash、8 MB Octal PSRAM）。

- MicroPython：v1.29.0（提交 `0fd6c573ea815774668bbb16b8e197c8822368b2`）
- ESP-IDF：v5.5.2；目标编译器：Xtensa GCC 14.2.0
- 基础构建日期：2026-12-19；当前开发固件增量构建：2026-12-20（Asia/Shanghai）

> **历史板载（2026-12-20 §7.14，[Firefly UI §7.14](design/firefly-ui.md#statusbar-theme-current)）**：ESP32-S3 `ota_0` 当时运行的物理镜像仍是 §7.13 重编的 `0.3.1-native-font` `build/ui-deploy-work/firmware-native-ttf-fix.bin`：raw **1,752,160 B**，SHA-256 `a3f78e7994e372b081360437be207a7cdf7d80e828c6deda13f1a9150582cc68`；OTA padded **1,753,088 B**，SHA-256 `b16e47bfd9df7d6acb4a472ff15459a10b27052da553e2f8e27929633f0974d7`。它含 §7.9 TextField/InputSelect kind7/8、新 Button/主题与 §7.13 `firefly_ttf.c::rasterize()` 裁剪紧 packed 修复（原生 `尼` mask 210 B，SHA-256 `b868d498…1509c`）。**§7.14 未改 C、未重编译或重烧固件**；该轮只部署新 Python/预烘 UI **33 文件/1,340,549 B**（`_assets.py` 618,059 B 未改；`regular16.bin` 512,353 B），并通过 `deploy_flash_assets.py` 更新片上 Flash：新 `zh.t9` 40,059 条/1,711,088 B、manifest 6,488 B、英文词库和字体沿用；8 个 Flash 资产共 6,146,494 B 回读一致，VFS 剩 2,674,688 B。SD 中旧词库副本未同步，默认使用片上 Flash。硬复位日志 `boot-editor-fuzzy-hardreset.log` 确认 `OTA_BOOT confirmed`、TTF 5032 字、预烘 regular16 3755 字、HOME_INTERACTIVE、23 个绑定键（含 KEY8/14 page_up/down）、SD/shared display；实板 26 golden 检查点 PASS 后再次硬复位 live。§7.13 的 32 文件/1,316,897 B、23 检查点及更早 `firefly-native-controls.bin`（1,752,080 B，raw SHA-256 `db8c8fa8…9fc35`）均历史。详见[Firefly UI §7.14](design/firefly-ui.md#statusbar-theme-current)、[v0.3.1 报告](testing/firefly-v0.3.1-icon-fix.md)与[Flash 资产迁移报告](testing/firefly-v0.3.1-flash-assets.md)。

## 产物

| 文件 | 大小 | SHA-256 |
| --- | ---: | --- |
| `EspCalc_N16R8_micropython-v1.29.0.bin`（本地生成物） | 1,786,672 字节 | `7eeb277e311b25a55c7551be828fe5baf211f9956c70f33a386d33b47422b41b` |
| `EspCalc_N16R8_micropython-v1.29.0.uf2`（本地生成物） | 3,442,688 字节 | `1ef2810e14adc824168ecafb534a8971ebaf39e019164e0eb20fa96d89997d7b` |

`.bin` 是合并镜像，烧录偏移为 **0x0000**；`.uf2` 用于支持 UF2 拖放烧录的方式。

## 基础固件的构建配置与结果

- 专用板型 `ESPCalc_S3_N16R8` 已链接并打包成功：构建进程退出码 0，日志出现 `Project build complete`，无 `FAILED`/`ninja` 等错误。
- 生成的 `sdkconfig`：`CONFIG_ESPTOOLPY_FLASHSIZE_16MB=y`、`CONFIG_SPIRAM_MODE_OCT=y`、`CONFIG_SPIRAM_SPEED_80M=y`、`CONFIG_ESP_DEFAULT_CPU_FREQ_MHZ_240=y`。
- 用 `esptool image_info` 检查应用镜像：Chip ID 9（ESP32-S3）、Flash size 16 MB、Flash freq 80 MHz、Flash mode DIO，校验哈希有效。
- 分区表为 `partitions-8MiBplus-ota.csv`：`nvs` 0x9000/16 KB、`otadata` 0xd000/8 KB、`phy_init` 0xf000/4 KB、`ota_0` 0x10000/2496 KB、`ota_1` 0x280000/2496 KB。应用镜像大小 1,721,136 字节，每个 OTA 槽剩余 834,768 字节（33%）；末尾未分区的空间留给 MicroPython 文件系统使用。
- 原始构建目录：`E:\ESP\MicroPython\ports\esp32\build-ESPCalc_S3_N16R8`；构建日志：`E:\ESP\MicroPython\build-v5.5.2-espcalc-n16r8.log`。

## 为 Windows 构建做的本地修正

这些修改位于 `E:\ESP\MicroPython`，不是上游 v1.29.0 原样代码：

- `py/makeqstrdefs.py`：在 Windows 下用 GCC 响应文件传递较长的预处理参数。
- `py/mkrules.cmake`：Windows 下把 qstr 预处理参数写入文件，并调用 Python 预处理助手。
- 新增 `py/qstrdefs_preprocess.py`：在 cmd.exe 不支持上游 POSIX 管道且命令行过长时生成 `qstrdefs.preprocessed.h`。
- 新增 `ports/esp32/boards/ESPCalc_S3_N16R8/`；仓库的 `firmware/board/ESPCalc_S3_N16R8/` 是它的副本。该板型继承上游 `ESP32_GENERIC_S3`，覆盖为 16 MB Flash，并显式启用 Octal PSRAM 与 240 MHz CPU。

## 实际烧录与运行验证（2026-12-19）

已把 `firmware/` 中的合并镜像实际烧录到连接的 ESP32-S3 开发板，并确认新固件启动成功。

- **烧录前实读硬件**：下载模式为 COM3（USB VID:PID `303A:1001`），`esptool v4.14.0` 报告 `ESP32-S3 (QFN56) (revision v0.2)`、内嵌 PSRAM 8 MB（AP_3v3）、晶振 40 MHz、MAC `58:e6:c5:74:4f:28`；`flash_id` 报告 16 MB Flash、Manufacturer `0x46`、Device `0x4018`，与 N16R8 规格相符。
- **擦除并写入**：`erase_flash` 成功；以 460800 波特率从 `0x0000` 写入合并镜像 1,786,672 字节，用时 9.0 秒，esptool 报告 `Hash of data verified.` 并正常重启。原始记录当时保存在本地 `firmware/flash-esptool.log`（日志按规则不纳入版本控制）。
- **重启后实机运行**：设备以运行态重新枚举为 COM4（USB VID:PID `303A:4001`）；串口返回 MicroPython 提示符，raw REPL 实际查询得到：
  - `os.uname().release == '1.29.0'`，`os.uname().version` 为 `v1.29.0-dirty on 2026-12-19`，`machine` 为 `EspCalc ESP32-S3-WROOM-1-N16R8 with ESP32-S3`；`sys.implementation._build == 'ESPCalc_S3_N16R8'`。
  - `esp.flash_size() == 16777216`（16 MB），`esp.flash_user_start() == 2097152`（0x200000）。
  - `gc.mem_free() == 8319136`，`gc.mem_alloc() == 2400`，即 MicroPython 堆已有约 8.3 MB 可分配空间；内置文件系统已就绪，根目录只有默认 `boot.py`，`os.statvfs('/')` 报告块大小 4096、总块数 2832（约 11.06 MiB），可用块数 2829。

该次烧录阶段验证的是烧录、启动、REPL、Flash 容量、MicroPython 堆和文件系统；后续外设实测结果见[外设实测总览](testing/README.md)（屏幕、SD、RTC、键盘、Wi‑Fi 和 BLE 初测），不能用烧录成功替代这些外设验证。本次只使用 `.bin` 合并镜像，未使用 `.uf2`。

<a id="firefly-native-v031"></a>
## Firefly v0.3.1（版本标识与历史基线；当前运行镜像见文首 §7.14，沿用 §7.13 C 核）

`firefly_native.version()` 返回 `0.3.1-native-font`。相对 v0.3.0，C engine 修复了带孔轮廓展平并加入新版 Home 的图标框与标签定位；绑定/字体读取结构当时未改，SD、Flash 分区未变。后续 Python 默认读片上裁剪字体/T9 的迁移及 §7.13 TTF mask 修复没有改 resource 布局。**以下是 v0.3.1 最初基线的历史记录（不是当前镜像）**：当时外部构建应用镜像 **1,748,544 B (0x1aae40)**，raw SHA-256 `85b21f2409fcee5fde383279792b04d6afc86ed958d835f0dd6d99cb3ce4db82`；本地归档 `build/v03_work/firmware-v0.3.1-final.bin`，构建日志 `build/v03_work/build-v0.3.1-figma-home.log`，Ninja 退出 0。当前镜像与哈希见文首 §7.14（§7.13 C 镜像未变，§7.14 仅更新 Python UI 与 Flash 词库）。

- **修复**：`flatten_contour` 追加 on-curve 点后补 `p0 = p1`，避免带圆角孔轮廓收尾时生成伪弦；真实 C 与 FreeType 对照新增在 `tests/test_native_ttf.py`。Home 烘焙图标不再从仅有20px母版的 Resizable 强缩16：改为官方固定字号 `resources/fonts/FluentSystemIcons/FluentSystemIcons-Regular.ttf` 的 Regular 20 px 光学字形，TTF 动态路径与烘焙路径是两套不同机制。随后针对 1× 细描边仍发灰，将图标 mask 改为 4× 超采样 BOX 覆盖率并以 20/185 端点做对比度拉伸；只改五个 `ICONS` 的 alpha，框/advance/布局/文字都不变，详见[清晰度修正报告](testing/firefly-icon-sharpness.md)。Fluent 为 MIT，许可正文已随字体加入。
- **新版 Home 与资产**：欢迎及正文 regular16，欢迎框 x8 y32 w304 h23，按钮 y=63/99/135/171、x8 w304 h28；按钮图标框20、padding8/gap4/垂直居中/弹性 spacer，Python renderer/C `paint_button` 一致。`_assets.py` 清晰度修正后为 **375,544 B**，SHA-256 `6b92e06fefd16e21c80c5129f67e68fce1074fb42ff575c7ed99bcacc363814f`；修正前 375,403 B / `b585df62…` 已备份。该清晰度里程碑时 regular16 113字形，旧 regular14/24/32、文本与二进制预烘表未动；`_assets.py` 375,544 B 是旧状态栏版本的板上快照。图标/字体生成输入及许可随仓跟踪，Resizable 当时保留但非 Home 图标生成源。**当前部署**已新增 regular14 的 `页/输/入/法/英`、bold14 的 `中/英` 与 16 px 状态图标（Resizable 原生尺寸直接光栅），`_assets.py` 更新为 **383,447 B（SHA-256 `4980e771…fe7e`）**并随新 UI 上传回读；`regular14.bin` 仍为 414,601 B 未改。新 StatusBar 的 bold14/16 px 图标是静态烘焙子集，TTF 运行时仍只装 Regular，详见 [Firefly UI §7.7](design/firefly-ui.md#statusbar-theme-current)。
- **部署与实板（§7.7 历史状态栏里程碑，非当前 UI）**：2026-12-20 新 StatusBar/配色体系配套 UI 用 `tools/deploy_ui.py --port COM4 --reset` 上传 **23 文件、914,568 B**，`DEPLOY_HASH_VERIFIED files=23`、`DEPLOY_OK RESET_REQUESTED`（日志 `build/statusbar-work/deploy-statusbar.log`）；只发 Python UI 与预烘表，不含固件、SD 字体或 Flash 资源。上传后 `machine.reset()` 硬件复位，干净启动日志 `build/statusbar-work/boot-statusbar-hardreset.log`：`OTA_BOOT confirmed`、TTF 从 `/resources/fonts/EspCalcSans-Regular.ttf`（1,227,840 B、5032 glyph、sizes=14,16,24,32、`source=flash_trimmed`）、`PREBAKED_FONT_READY …3755 bytes=414601`、`SD_STORAGE_READY`、`DISPLAY_READY … bus=shared`、SPLASH_RENDER_MS 17、upload 128、next 349、boot-to-next 4082、RESULT PASS、HOME_INTERACTIVE 1、HOME_KEYBOARD READY。COM4 实板 `tests/test_native_render.py` 退出0（`build/statusbar-work/verify-statusbar-native.log`）：`NATIVE_VERSION 0.3.1-native-font`、`NATIVE_BACKEND_ACTIVE True`、native 原语与布局 parity、五项 `NATIVE_GOLDEN` 精确匹配新主机值（home `001bea47…71bc`、interactive `97a88549…ebd17`、clock `3db3c9af…facd`、clock-blink `05a59d3f…523b`、splash不变）、`NATIVE_FOCUS PASS key=home-apps render_calls=8 layout_calls=1`、RESULT PASS。测后再次硬件复位并核对干净启动至 HOME_KEYBOARD READY，板留 live Home。RTC 既有 VL 使时钟回退 `--:--`；只测启动样本，不推广为整机流畅。
- **旧状态栏里程碑的部署与实板（历史）**：先上传图标/新 Home UI 的中间版 22 文件、891,133 B；接入 Flash 资源默认、并完成图标清晰度修正后，该版 `tools/deploy_ui.py --port COM4` 为 **22 文件、892,805 B**，`DEPLOY_HASH_VERIFIED files=22`（`build/v03_work/deploy-icon-sharpening.log`）。八件 Flash 资源另由 `tools/deploy_flash_assets.py` 写入，共 5,701,640 B、逐个 SHA 一致；前端裁剪三字重/图标与 T9 见 [Flash 资产迁移报告](testing/firefly-v0.3.1-flash-assets.md)。当前启动 `TTF_FONT_READY … file=/resources/fonts/EspCalcSans-Regular.ttf bytes=1227840 glyphs=5032 sizes=14,16,24,32`、`source=flash_trimmed`、`PREBAKED_FONT_READY …3755`、`DISPLAY_READY bus=shared`、Splash 20 ms、上传 128 ms、RESULT PASS。实板 native/T9/资源脚本全过；清晰度修正后 native 黄金精确匹配新主机值、`ONBOARD_ASSET_BYTES 375544` 且板端 SHA 相符，详见专项报告。旧 SD 完整字体仍在，可显式或缺失回退。RTC 继续因既存 VL 显示 `--:--`，不把耗时样本包装为通用流畅保证。
- **VFS（当前新 UI 上传前的片上资源实测）**：迁移前 `statvfs('/')` 为 used 1,007,616 B（0.9609375 MiB）/ free 10,592,256 B，24 个普通文件 891,782 B，其余约115,834 B 是 FAT 元数据/分配开销。写入八资源后 used **6,803,456 B = 6.48828125 MiB（58.65%）**、free **4,796,416 B = 4.57421875 MiB**，用量增量 5,795,840 B = 资产 5,701,640 B + 元数据 94,200 B。它是 16 MiB Flash 中 `0x4f0000` 到末尾的 MicroPython VFS，不是 RAM 或整片可用 Flash。本轮替换 UI 文件后未重测 used/free，不把旧数字冒充新账目。
- **回退**：写板本轮新 UI 前备份 `build/statusbar-work/ui-v0.3.1-before-statusbar`（24 文件/893,454 B，`BACKUP_OK files=24 bytes=893454`，逐文件 SHA-256 存于 `BACKUP_SHA256.txt`，日志 `build/statusbar-work/backup-before-statusbar.log`），可恢复旧 20 px 深色状态栏的配套 Python UI，不要求改固件或 Flash 资源。更早保留 `build/v03_work/ui-v0.3.1-before-icon-sharpening`（修正前 24 文件；板端备份 893,313 B，`BACKUP_OK files=24 bytes=893313`）、`ui-v0.3.1-before-flash-assets`（Flash 写入前 24 文件 891,782 B）、`ui-v0.3.0-before-iconfix/`（24文件839,428 B）、`ui-v0.3-before-fonts/`、`ui-v0.2-backup/`、`firmware-v0.2-app.bin` 与 `build/v02_flash/`。Flash 资源迁移不需要回滚固件；仅恢复旧 Python UI 不要求改 SD，旧 UI 仍以 SD 作为字体/T9 来源。跨固件须固件+匹配UI一起恢复；没有自动回退、没有发布OTA/合并整片包。清晰度修正后板由 `capture_boot.py 24 build/v03_work/boot-icon-sharpening-left-running.log` 复位并留在 live。

详细数据与证据索引：[Firefly UI §7.14 当前 EXE 接收/整页 Ln/扩词与模糊召回部署和实板回归；§7.13 为底层固件历史里程碑](design/firefly-ui.md#statusbar-theme-current)、[§7.7 新 StatusBar 与配色体系（历史里程碑）](design/firefly-ui.md#statusbar-theme-current)、[20 px 图标清晰度修正报告（旧状态栏里程碑）](testing/firefly-icon-sharpness.md)、[Flash 资产迁移报告](testing/firefly-v0.3.1-flash-assets.md)、[Firefly v0.3.1 修复报告（迁入 Flash 前快照）](testing/firefly-v0.3.1-icon-fix.md)。

<a id="firefly-native-v030"></a>
## Firefly v0.3.0（历史：完整 TTF、片上预烘与共用 SPI）

**以下为 v0.3.0 当时记录，非当前板载。** MicroPython 模块 `firefly_native.version()` 返回 `0.3.0-native-font`。它保留 v0.2 的平台无关 C 布局/整帧引擎与旧原语，新增 [`firefly_ttf.c`](../src/firefly_native/firefly_ttf.c) 的 TTF 偏移读取、cmap format 4/12、loca/hmtx/glyf 简单/复合轮廓、8×8 AA nonzero 栅格和 24 项 LRU；[`firefly_native.c`](../src/firefly_native/firefly_native.c) 导出 `TTFFont` 与 `SharedSPI`。Python `font_runtime` 以原烘焙资产为第一层，`regular14.bin` 的 3,755 个片上预烘小字为第二层，其余走 SD 完整 Regular TTF；第三层不覆盖复杂 shaping/kerning、彩色 emoji 或可变字体。

- **v0.3.0 当时制品与构建（历史）**：外部 `E:\ESP\MicroPython\ports\esp32\build-ESPCalc_S3_N16R8\micropython.bin` 是仅应用镜像 1,748,656 B，SHA-256 `26b722fb2ce2a1cca0957f576e7df8764934569bb4af0b675d9a93cdbae2b857`，本地忽略副本 `build/v03_work/firmware-v0.3-ttf-zero-read.bin`。构建使用现有 BOARD/USER_C_MODULES CMake 缓存增量重建；Windows 需在 PATH 提供 Unix `touch`（本次用 `E:\ESP\msys64\usr\bin`）以及 Xtensa 工具链。外部绑定两个编译对象对 `ESP_PLATFORM` 的差异以 `__has_include("sdkconfig.h")` + `CONFIG_IDF_TARGET_ESP32S3` 处理，ELF 和板端均确认导出新类型。最终镜像没有复制进 `firmware/` 或发布 OTA/合并镜像。
- **上板路径**：开发中只写非运行 OTA 槽，板端 raw REPL 写槽后整槽回读并 `set_boot`；最终在 `ota_0` 确认启动。日志含 `OTA_BOOT confirmed`、`TTF_FONT_READY weight=regular file=/sd/fonts/EspCalcSans-Regular.ttf bytes=10742764 glyphs=34328 sizes=14,24,32`、`FIREFLY_FONT_RUNTIME faces=1 cache_limit_bytes=2097152`、`PREBAKED_FONT_READY ... glyphs=3755 bytes=414601 packed_bytes=361999`、`SD_STORAGE_READY`、`DISPLAY_READY landscape=320x240 spi_hz=10000000 bus=shared` 与 `RESULT PASS SPLASH_VISIBLE_MS>=1000`。启动样本 Splash 19 ms、Home 下一帧 334 ms；耗时随启动与串口采样变化，不拿它作改善或回归承诺。
- **配套部署**：`tools/deploy_ui.py --port COM4` 21 文件、824,539 B，包括新 `fonts.py`、`prebaked.py` 与 `regular14.bin`，逐文件回读通过；完整 Regular TTF 10,742,764 B 另传 SD `/sd/fonts/` 并整文件 SHA-256 核对。`build_prebaked_han14.py`（历史生成器，当前已由 `tools/build_prebaked_han16.py` 取代） 用 Pillow 从 Regular14 生成该内部Flash资产，`--check` 可重算校验；运行时 [`PrebakedFont`](../src/firefly_ui/prebaked.py) 将414,601 B一次读入RAM再查表，不是XIP。预烘二进制由 `.gitignore` 例外保留跟踪。
- **实板结果与边界**：[v0.3 报告](testing/firefly-v0.3-fonts.md)记录 TTF-only 19 字形帧冷 1.571 s、热七次中位数 34.946 ms；预烘后的纯 Flash 五字帧冷 29.737 ms、热七次中位数 16.426 ms且 C 字体与块 IO 计数冻结；含 17 个 TTF 字形的混合帧冷仍 1.426 s、热 28.622 ms。纯 Flash 热门字不说明其他字号、二级汉字、标点或 Home 流畅；没有照片验收、屏幕上传耗时统计或长期压力结论。当前实机 RTC 仍 VL 回退为 `--:--`，本次没有复验实时冒号闪烁。
- **回退**：两 OTA 槽共享内部文件系统，切换旧固件前须恢复匹配 UI；不混配无 `TTFFont/SharedSPI` 的旧固件与新 Python。本次没有擦除或自动回退。保留的本地忽略恢复素材：`build/v03_work/firmware-v0.2-app.bin`、`ui-v0.2-backup/`（19 文件/391,642 B）、`ui-v0.3-before-fonts/`（20 文件/395,086 B）、`build/v02_flash/ota0-before.bin` 与 otadata 备份，以及早期 v0.3 镜像。

<a id="firefly-native-v020"></a>
## Firefly native 布局/渲染版 v0.2.0（历史：曾写入 ota_1 并实板确认）

当前工作树的重构把布局和整帧绘制移入平台无关的 [C 引擎](../src/firefly_native/firefly_engine.c)，[MicroPython 绑定](../src/firefly_native/firefly_native.c)的 `version()` 为 `0.2.0-native-ui`。引擎提供 `ff_layout/ff_paint/ff_render`：Python 声明树编译为紧凑场景，native 一次调用完成布局与整帧 RGB565 绘制；旧五个原语仍导出。主机真实 C 引擎与参考路径的一致性见 [Firefly UI §7.1](design/firefly-ui.md#verification)（13 项通过、五个黄金精确相等）。

- **目标构建结果（2026-12-19）**：在既有外部 `build-ESPCalc_S3_N16R8` 构建目录执行增量 Ninja，退出码 0；`firefly_engine.c` 与 `firefly_native.c` 均已编译并链接进 ELF，符号表可查 `ff_layout`、`ff_render`、`firefly_native_module`。日志：`E:\ESP\MicroPython\build-firefly-native-v020.log`。Xtensa/ESP-IDF 编译、链接暴露了绑定调用低层原语缺少声明的问题；已在 `firefly_engine.h` 补全原型与 `stddef.h`，最终构建无错误。
- **写入的 v0.2 二进制**是外部构建目录 `E:\ESP\MicroPython\ports\esp32\build-ESPCalc_S3_N16R8\micropython.bin`：**仅 MicroPython 应用镜像**，1,731,632 字节（`0x1a6c30`），SHA-256 `1acb398004a3a790070ee3e57f83d62dcadc06941ba0e7db993961cb6b2d01d6`。构建输出 `binary size 0x1a6c30 bytes. Smallest app partition is 0x270000 bytes. 0xc93d0 bytes (32%) free.` 2026-12-19 晚它被写入空闲 `ota_1`（0x280000），独立回读哈希与产物一致，并在新固件确认后由 `deploy_ui.py` 上传 17 文件、390,993 B 的配套 Python UI（逐文件回读 SHA-256）。该镜像未复制到本仓库 `firmware/` 或 `firmware/SHA256SUMS.txt`，没有生成新合并整片镜像或 OTA 包；外部文件仍可搜索到模块版本 `0.2.0-native-ui`。
- **真实板端验证**：下载模式（COM3）通过 esptool 4.14.0 把应用镜像写入未使用的 `ota_1`；首次用 otatool 切换并复位后仍运行旧 v0.1，只读回查 `ota_1` 记录 ABORTED，确切原因未定位。用板端 `esp32.Partition('ota_1').set_boot()` 重试并复位后启动日志为 `OTA_BOOT confirmed`，运行/下次启动均为 `ota_1`，对应 otadata 记录 VALID；旧 `ota_0` v0.1、原始 otadata 与旧 UI 文件保留在本地忽略目录 `build/v02_flash/`。真实 MicroPython 上运行 `tests/test_native_render.py` 退出码 0：版本/后端、旧原语、C 布局对纯 Python、焦点/home-apps 与五个 RGB565 黄金哈希全部通过；见[上板记录](testing/firefly-v0.2-onboard.md)。没有新屏幕照片，验收依据是实际帧缓冲哈希、启动/回归串口输出与模块计数。
- **配套与回退边界**：启动确认后板端已运行 v0.2 固件和 v0.2 UI；`--reset` 只软重启 MicroPython，不切 OTA 槽。不要混用旧固件与新 UI：v0.1 `firefly_native` 没有整帧 `layout/render/stats` API，只上传新 Python 到旧固件不可作为 v0.2 验证。两槽共享文件系统，切回旧 `ota_0` 前还须从 `build/v02_flash/ui-v0.1-backup/` 恢复匹配的旧 UI（18 文件、384,162 B）；这些备份不进 Git，未自动执行回退。
- **耗时不等于流畅帧率**：自动启动样本 `SPLASH_RENDER_MS=15`（旧 v0.1 日志 108 ms）、`SPLASH_NEXT_RENDER_MS=330`；板载 raw REPL 中 Home rest 整帧中位数 261 ms、interactive 焦点后整帧约 321 ms，其中 C `native.render` 自身约 256 ms，Python 场景编译约 11 ms。没有优化 Home 栅格瓶颈/DMA/双缓冲。这次启动因 RTC VL 标志显示 `--:--`，未复验真实 RTC 冒号闪烁；无照片验收。详见[上板记录 §5](testing/firefly-v0.2-onboard.md)。


<a id="firefly-native"></a>
## Firefly 原生渲染版 v0.1.0

基础应用之上以 `USER_C_MODULES` 增量链接 [src/firefly_native](../src/firefly_native/)；模块名 `firefly_native`，`version()` 返回 `0.1.0-feasibility`，源码见 `firefly_native.c`。它只加速 RGB565 的清屏、矩形、遮罩、胶囊填充/圆环，不替代 MicroPython 的板级/无线功能。构建命令、环境与路径见 [Firefly UI §8.2](design/firefly-ui.md#deploy-board)。

| 文件 | 用途 | 大小 | SHA-256 |
| --- | --- | ---: | --- |
| `EspCalc_N16R8_micropython-v1.29.0-firefly-v0.1.0.bin`（本地生成物） | 带 native 模块的合并镜像，设计用于偏移 0x0000 整片写入 | 1,790,656 字节 | `5c6234e1cbaa6d1ebdaf6a30001ddd8fc28b566870c7ee8aa6c1a7f49a85d60f` |
| `EspCalc_N16R8_firefly-v0.1.0-app.bin`（本地生成物） | 仅应用镜像，写 OTA 槽或确认过的应用更新；不能当整片镜像从 0 写入 | 1,725,120 字节 | `7d7504c9235ed6eafcd6ecc54b83ccdebe3c70a79d7929eab5b0fcb3c91c315e` |

- 本地构建目录 `E:\ESP\MicroPython\ports\esp32\build-ESPCalc_S3_N16R8` 的 `micropython.bin` 为最终应用镜像（1,725,120 B，哈希同上表），`firmware.bin` 为 1,790,656 B 的合并镜像。二进制、编译缓存不进 Git；`firmware/SHA256SUMS.txt` 保留四条本地产物哈希供本地校验。
- **源码与二进制分开**：镜像只含固件和 native C 模块，不含 `/main.py`、`/firefly_ui` 等 Python UI。最终动态 RTC 时钟版 UI 由 `tools/deploy_ui.py` 上传 15 文件、370,391 B 并逐文件回读校验，见 [Firefly UI](design/firefly-ui.md#deploy-board)。后续纯 Python UI 更新仍走该部署路径，不需重烧镜像。
- **真实更新与启动证据**：本次通过 MicroPython `esp32.Partition` 把 hardened 应用写入选定 OTA 槽并设置启动；真实 reset 后确认运行 `ota_0`，`OTA_BOOT confirmed`、`BACKEND_NATIVE True`，还原位后仍为 `ota_0`。应用包含 `mark_app_valid_cancel_rollback` 的启动确认。OTA 写镜像的实际应用哈希与最终构建一致；这一轮没有再用 esptool 串口整片烧写合并 Firefly 镜像。新的合并镜像可供以后需要整片恢复时使用，偏移/参数沿用基础固件：`--chip esp32s3 -p COMx -b 460800 write_flash --flash_mode dio --flash_freq 80m --flash_size 16MB 0x0 .\firmware\EspCalc_N16R8_micropython-v1.29.0-firefly-v0.1.0.bin`；首次整片效果未在板上再次实测，须与已在硬件上验证的 OTA 路径区分。
- 更早的 OTA 测试曾遇到启用回滚的新应用在确认前复位后回到旧槽；最终启动路径已在 `src/main.py` 调用确认接口并实读 `ota_0`。REPL 的 Ctrl-D 只做 MicroPython 软重启，不会切换 OTA 槽。

### 基础固件重新烧录（串口整片）

先确认开发板当前下载串口号（上面实测为 COM3，重新枚举后可能变化），再运行（此命令只写基础镜像）：

```powershell
python -m esptool --chip esp32s3 -p COMx -b 460800 write_flash --flash_mode dio --flash_freq 80m --flash_size 16MB 0x0 .\firmware\EspCalc_N16R8_micropython-v1.29.0.bin
```

若使用 UF2：先让 ESP32-S3 进入 USB 下载模式，再把 `.uf2` 文件复制到出现的移动磁盘；本次没有采用该方式。

## T9 工作线程固定到核心0（2026-12-26）

- 运行时源码位于仓库外的 `E:\ESP\MicroPython`，保留此前 Windows/qstr 与 `ESPCalc_S3_N16R8` 本地改动；本轮只新增一处调度差异：`ports/esp32/mpthreadport.c` 在 `#if MICROPY_PY_THREAD` 后定义 `MP_THREAD_WORKER_COREID (0)`，`mp_thread_create_ex` 的 `xTaskCreatePinnedToCore` 最后参数从主任务的 `MP_TASK_COREID`（1）改为 worker 的 0。主 `mp_task` 仍在 core1。MicroPython 只启用一个共享 GIL，worker 仍周期性释放它；它不是双解释器并行执行。
- 增量构建输出 `E:\ESP\MicroPython\ports\esp32\build-ESPCalc_S3_N16R8\micropython.bin` 为 1,757,920 B，SHA-256 `D2F916B3CE5CAFC0C2A761716B05AF7107C2C126DE553223031DD80B3AA7E742`，归档 [firmware-native-t9.bin](../build/t9_work/firmware-native-t9.bin) 同哈希；构建前旧运行镜像备份 [firmware-before-t9.bin](../build/t9_work/firmware-before-t9.bin) SHA-256 `52BB491972BAD09DFB12643B19E50A8677646CE8524118AAA3DDE359456B1FA9`。本地 Ninja 构建的 `mpthreadport.c.obj`、链接日志和反汇编见 [build-native-t9.log](../build/t9_work/build-native-t9.log)、[build-native-t9-image.log](../build/t9_work/build-native-t9-image.log)、[mpthreadport.disasm.txt](../build/t9_work/mpthreadport.disasm.txt)。
- 新固件部署后，本轮 T9 的 warm1/warm2 更新只经 `tools/deploy_ui.py` 上传 Python，未再次改写固件槽。要复现第二核心行为必须使用含上述 pin 改动的固件；仓库内纯 Python 异步/取消/预热测试不依赖该外部源码树。
