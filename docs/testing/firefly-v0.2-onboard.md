# Firefly v0.2 实板上板记录（2026-12-19）

> 对象：EspCalc ESP32-S3-WROOM-1-N16R8；MicroPython v1.29.0-dirty；`firefly_native 0.2.0-native-ui`。
> 结论：v0.2 已从下载模式写入未使用的 `ota_1`，配套 Python UI 上传校验通过，重启后实际由新绑定渲染 Splash 与 Home。真实板端回归与五个黄金哈希通过。耗时结论见第 5 节：Splash 样本比 v0.1 快，但 Home 整帧仍约 0.26–0.33 秒，不能宣称通用流畅帧率。

## 1. 固件写入与确认

- 下载模式端口 COM3（USB VID:PID `303A:1001`）；运行态 COM4（`303A:4001`）。工具为 ESP-IDF venv 中的 esptool 4.14.0 和官方 `otatool.py`。
- 唯一待写镜像仍是外部构建目录 `E:\ESP\MicroPython\ports\esp32\build-ESPCalc_S3_N16R8\micropython.bin`：仅 MicroPython 应用镜像，1,731,632 B，SHA-256 `1acb398004a3a790070ee3e57f83d62dcadc06941ba0e7db993961cb6b2d01d6`。`image_info` 校验哈希有效，`0.2.0-native-ui` 可搜索到。该镜像没有复制进仓库 `firmware/`，也没有发布新 OTA 包。
- 分区表：`ota_0` 位于 0x10000（0x270000 B），`ota_1` 位于 0x280000（同大小）。写入前 `ota_0` 是旧 v0.1.0 的运行槽；先回读旧槽和原始 otadata 到本地忽略目录 `build/v02_flash/`，再把 v0.2 只写到空闲的 `ota_1`。esptool 报告 `Hash of data verified`；随后独立回读 `ota_1` 整块，SHA-256 与构建产物完全一致。
- 用官方 `otatool switch_ota_partition --slot 1` 更新 otadata。第一次重启后运行态返回的模块版本仍是 `0.1.0-feasibility`，RUNNING/BOOT 都是 `ota_0`；只读回查 otadata 显示 `ota_1` 的记录为 ABORTED。**首次未启动到新槽的确切原因没有定位**，不把推测写成结论。
- 通过板端 `esp32.Partition('ota_1').set_boot()` 重新指定 `ota_1`，正常重试软复位后启动日志打印 `OTA_BOOT confirmed`，运行/下次启动均为 `ota_1`（partition 索引 17），otadata 中 seq 4 的记录为 VALID。初次启动确认接口原本就存在于旧 `/main.py`；重试后新固件正常确认，说明目标镜像可运行，但未证明首轮 ABORTED 的机制。
- **可恢复边界**：旧 `ota_0` v0.1 固件、原始 otadata 和旧 UI 文件均在本地 `build/v02_flash/` 保留，不再作为启动槽。板载文件系统是两槽共享的，旧 Python UI 已被新 UI 覆盖，所以只切回 `ota_0` 并不够；需先把 `build/v02_flash/ui-v0.1-backup/` 的旧文件恢复，再设置启动到 `ota_0`。这些备份被 Git 忽略，不是仓库发布物。

## 2. 配套 Python UI 部署

- 在新固件已确认运行后，用带 pyserial 的 ESP-IDF Python 执行 `tools/deploy_ui.py --port COM4`（不上传 C 模块、不切槽）。结果：`DEPLOY_PLAN files=17 bytes=390993`、`DEPLOY_HASH_VERIFIED files=17`、`DEPLOY_OK`；每个文件以串口读回校验 SHA-256，未报告旧原型模块待清理。
- 17 个文件中新增 `firefly_ui/native_scene.py`，同时更新 renderer 等 v0.2 源码。部署前备份旧板载 UI：18 文件、384,162 B，本地 `build/v02_flash/ui-v0.1-backup/`，含旧 renderer、`main.py`、`splash_timing.log` 和 SHA-256 清单。
- 后续只改 Python UI 仍用 `deploy_ui.py`；改 native C 绑定则必须先更新固件。`--reset` 只做 MicroPython 软重启，不切 OTA 槽。

## 3. 真机自动启动

上传完成后通过 pyserial 捕获真实软复位及重启后的串口输出（本地 `build/v02_flash/boot-v0.2-ui.log`）。关键记录：

```text
ESPCALC_FIREFLY_BOOT 1
OTA_BOOT confirmed
DISPLAY_READY landscape=320x240 spi_hz=10000000
SPLASH_RENDERED ms=15
SPLASH_VISIBLE min_ms=1000 upload_ms=125
HOME_CLOCK source=fallback text=--:-- seconds=None colon=1
HOME_INTERACTIVE 1 HOME_INITIAL_FOCUS home-calculator
SPLASH_RENDER_MS=15 SPLASH_UPLOAD_MS=125 HELD_BEFORE_NEXT_RENDER_MS=1000
SPLASH_NEXT_RENDER_MS=330 SPLASH_VISIBLE_LOWER_BOUND_MS=1332
SPLASH_NEXT_FRAME_SHOWN_MS=125 SPLASH_TOTAL_TO_NEXT_FRAME_MS=1457
SPLASH_BOOT_TO_NEXT_FRAME_MS=2126 SPLASH_LOG RESULT PASS SPLASH_VISIBLE_MS>=1000
HOME_KEYBOARD READY debounce_ms=25 rows=9 cols=6 ...
```

未出现未捕获异常；启动后实读 `native.version()` 为 `0.2.0-native-ui`，`native.stats()` 为 `(2, 0)`：Splash 和 Home 各完成一次整帧 native 渲染，而整帧路径内部布局不增加独立的 `layout` 调用计数。此时没有有效的 RTC 日历：读取因 `RTCError: RTC voltage-low flag is set` 降级，状态栏显示 `-- : --`，因此这次自动启动没有观察到 v0.2 的真实 RTC 冒号闪烁/跨分钟局部刷新。v0.1 备份日志里已有同样的 fallback，不是此次固件更新引入。

## 4. 实板回归与一致性

通过 `tests/board_runner.py --port COM4 --timeout 45 tests/test_native_render.py` 在真实 MicroPython 运行时执行，退出码 0。日志确认：

- `NATIVE_VERSION 0.2.0-native-ui`、`NATIVE_BACKEND_ACTIVE True`；旧原语兼容回归 `NATIVE_PARITY PASS clipped_clear_fill_rect_draw_mask_pill_ring bytes=1702`。
- `NATIVE_LAYOUT_PARITY PASS nodes=8`：C布局矩形与纯 Python参考对齐；`NATIVE_FOCUS PASS key=home-apps`。
- 五个实算 RGB565 Surface 的 SHA-256 与主机黄金逐字相同：

| Surface | 字节数 | SHA-256 |
| --- | ---: | --- |
| Splash 320×240 | 153600 | `3b1c7736686d77aff13d8d3c0c97beaf5eb99067933fc7ee146ac77d446279f8` |
| Home rest 320×240（19:42） | 153600 | `ad45b41a6c1e14eeb42f15005cb8a7638b394f38138878884cc0cac52fc50fcb` |
| Home interactive 初始 320×240 | 153600 | `b966665941210de6e88d696e501b346d672a81d7affb3f98c7d98a35fb50a558` |
| 48×20 时钟，17:35 冒号显示 | 1920 | `ee75248f61e72139b96f3168220811b7d0ad0a6fbf96c947eda2ae338b14012c` |
| 48×20 时钟，17:35 冒号隐藏 | 1920 | `5afa20e567e06cb14133e8f73ba4d5213afd3be9496baaf8b4c78534df78b4e5` |

- 最终 `NATIVE_COUNTERS render_calls=8 layout_calls=1`，原文结果 `RESULT PASS FIREFLY_NATIVE_LAYOUT_RENDER_PARITY_AND_5_GOLDEN_SURFACES`。计数起点包含真实启动的两个整帧：测试本身新增 render 6 次、layout 1 次，所以最终为 8/1；从全新解释器直接跑脚本的适配器预检曾是从 0 到 6/1。

这证明真实 MicroPython 绑定、C 布局/绘制与 PNG 无关的 RGB565 输出均在实际 ESP32-S3 上工作；没有拍屏幕照片，也不是由用户对 v0.2 屏幕逐区目视确认。

## 5. 实板耗时样本

通过 `board_runner` 在 raw REPL 中使用板载 `time.ticks_us()`/`ticks_diff()` 计时，单位 ms。下表取自一次捕获的样本，均未包含 SPI 显示上传；不是屏幕端到端延迟或长期统计。

| 路径（320×240 除注明外） | 样本数 | 中位数 | 范围 |
| --- | ---: | ---: | ---: |
| Splash `render_tree`：编译+整帧 | 7 | 13.327 | 12.235–15.635 |
| Home rest `render_tree`：编译+整帧 | 7 | 261.257 | 259.073–265.370 |
| Home rest 只 `compile_scene` | 7 | 11.306 | 10.843–11.806 |
| Home 预编译场景直接 `native.render` | 9 | 255.681 | 255.583–255.825 |
| Home 预编译场景直接 `native.layout` | 9 | 1.848 | 0.499–1.864 |
| interactive Home 每次焦点变更后整帧 | 7 | 320.739 | 320.618–320.801 |
| `StatusBar('17:35')` 48×20 整窗渲染 | 15 | 0.787 | 0.761–1.012 |

- `native.layout` 的首次 0.499 ms 明显低于后续约 1.83–1.86 ms，样本太小，不能把首次值当稳定下界。显式 `layout_tree` 含 Python 编译场景，样本波动较大（4.0–17.2 ms），未作为稳定性能结论。
- 对 Home，Python 场景编译约 11 ms，耗时主体是 C `native.render` 内的整帧绘制（约 256 ms）；交互首轮后焦点整帧约 321 ms。启动日志的 `SPLASH_NEXT_RENDER_MS=330` 包含取时钟、构建 interactive 树、编译与绘制，和独立 Home rest 样本是不同负载。
- 与 v0.1.0 的历史样本相比：Splash 自动启动渲染 108 ms → v0.2 日志 15 ms；Home 下一帧旧 329 ms、本次 330 ms，仍处同一量级，**没有观察到 Home 整体提速**。这次没有优化 Home 的 C 栅格性能，也没有 DMA/双缓冲改动。
- 固定 `17:35` 的 48×20 时钟 CPU 渲染小于 1 ms 且哈希通过，但没有测量该次串口显示提交耗时；自动启动的 RTC fallback 意味着实时冒号闪烁与分钟刷新未在 v0.2 上重新演示。也没有重跑 v0.2 的物理键盘实按/占位 action；焦点样本是由 Runtime 软件处理逻辑键所得。

## 6. 复核材料

主机与板端脚本仍是 [Firefly UI §7](../design/firefly-ui.md#verification) 与 [测试总览](README.md) 所述文件。此次串口日志、原始槽/otadata 回读、旧 UI 备份、部署记录与临时 benchmark/capture 探针均在本地被 Git 忽略的 `build/v02_flash/`，不是干净 clone 可复现的仓库资产；关键数值和限制已保留在本报告与相关文档。