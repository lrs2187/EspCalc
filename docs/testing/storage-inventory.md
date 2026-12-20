# EspCalc 实板存储占用清单（2026-12-20 初版）

> **后续更新（同日）**：本页 §1–6 保留的是向 SD 补齐字体之前的只读快照。随后经用户明确要求，已把完整 Medium/Bold 加到 `/sd/fonts/` 并复核原有 Regular；SD 已用变为 **34,275,328 B（32.6875 MiB，0.8797%）**、空闲 **942,858 块 / 3,861,946,368 B**，内部 VFS 不变。三份完整 TTF 的大小/哈希/回读与数学字体容量分析见 [SD 完整三字重部署报告](sd-full-fonts.md)；下文不再把“SD 只有 Regular”当作当前状态。

> 范围：COM4 实板只读扫描。固件 `0.3.1-native-font`，`RUNNING=BOOT=ota_0`，当前 Home 为图标清晰度修正后的版本。数据来自板端 `os.statvfs()`、`os.ilistdir()`/`os.stat()` 与 `esp32.Partition.info()`；**本次只清点，没有删除、移动或上传任何板上文件**。
> 脚本与原始输出（主机忽略目录）：`build/storage_audit/inventory_board.py`、`build/storage_audit/board-inventory-raw.log`。

## 1. 速览

| 区域 | 文件系统/口径 | 总量 | 已用 | 剩余 | 已用比例 |
| --- | --- | ---: | ---: | ---: | ---: |
| 内部 Flash 的 VFS FAT | `statvfs('/')`，4096 B 块 | 11,599,872 B = 11.0625 MiB | **6,803,456 B = 6.48828125 MiB** | **4,796,416 B = 4.57421875 MiB** | **58.65%** |
| SD 卡 FAT | `statvfs('/sd')`，4096 B 块 | 3,896,221,696 B ≈ 3.6286 GiB | **12,800,000 B = 12.20703125 MiB** | **3,883,421,696 B ≈ 3.6167 GiB** | **0.329%** |

- 内部 VFS 有 **32 个普通文件，文件大小合计 6,595,094 B**；`statvfs` 已用块与文件大小之和的残差为 **208,362 B**，计入 FAT/目录/簇分配等文件系统开销。
- SD FAT 有 **7 个普通文件，文件大小合计 12,757,357 B**；残差 **42,643 B**。板上没有发现 `espcalc_sd_selftest.bin` 等测试残留。
- SD 的大头是保留作回退的完整 Regular TTF（10.24 MiB，占 SD 文件字节的 84.2%）；VFS 的大头是 8 件 `/resources/`（占 VFS 普通文件字节的 86.45%）。两边不是同一存储，分开统计。

## 2. 内部 16 MiB Flash 的分区账目

| 起始地址 | 区域 | 大小（B） | 内容/状态 |
| --- | --- | ---: | --- |
| `0x000000` | 启动保留区 | 36,864 | bootloader 与分区表预留（`0x0000–0x8FFF`） |
| `0x009000` | `nvs` | 16,384 | 数据分区 |
| `0x00D000` | `otadata` | 8,192 | OTA 选槽元数据 |
| `0x00F000` | `phy_init` | 4,096 | 射频校准数据分区 |
| `0x010000` | `ota_0` | 2,555,904 | **当前运行固件**；按烧录记录应用 raw 图像 1,748,544 B，槽内余 807,360 B |
| `0x280000` | `ota_1` | 2,555,904 | 较早的未运行开发镜像；按记录 raw 1,748,352 B，槽内余 807,552 B |
| `0x4F0000` | `vfs` | 11,599,872 | 内部 Flash FAT，即下文 `/`；已用块 6,803,456 B |
|  | **合计** | **16,777,216** | **16 MiB**，分区连续铺满整片 Flash |

说明：OTA 槽按固定容量分配，不能把槽内剩余 0.8 MB 当普通可写文件区；实际可用文件空间是 VFS 的剩余块。`ota_1` 不是空槽，而是较早的开发镜像；它是未来 OTA 可写的非活动槽，不能当作空余文件空间，也不能当然视为稳定回退版本（稳定版备份在主机侧）。完整 TTF 10.7 MB 不在内部 Flash，T9 的 SD 副本也不计入 VFS。

## 3. 内部 VFS：`/`

`os.statvfs('/') = (4096, 4096, 2832, 1171, 1171, 0, 0, 0, 0, 255)`：4096 B/块，总 2832 块，空闲 1171 块；块已用 `2832 - 1171 = 1661` 块 = 6,803,456 B，空闲 4,796,416 B。`ilistdir('/')` 会枚举挂载到 `/sd` 的 SD 文件，下面已将 SD 的 7 个文件剔除，不重复计入 VFS。

### 3.1 分类汇总

| 类别 | 文件数 | 字节 | 约占普通文件字节 | 说明 |
| --- | ---: | ---: | ---: | --- |
| `/resources/` 运行时资源 | 8 | 5,701,640 | 86.453% | 裁剪文本 TTF、图标 TTF、Flash T9 及两个 manifest |
| 预烘/烘焙 UI 数据 | 2 | 790,145 | 11.981% | `regular14.bin` 414,601 B；`_assets.py` 375,544 B |
| 其余 Python 源码 | 21 | 102,799 | 1.559% | `boot.py`、`main.py`、`core/`、`firefly_ui/` 非数据模块、`mini_apps/` |
| 启动耗时日志 | 1 | 510 | 0.008% | `/splash_timing.log` |
| **普通文件小计** | **32** | **6,595,094** | **100%** | 不含目录项本身 |
| 文件系统开销（残差） | — | 208,362 | — | `statvfs` 已用 6,803,456 − 文件字节 6,595,094 |
| **statvfs 已用** | — | **6,803,456** | — | 占 11,599,872 B 的 **58.651%** |

`_assets.py` 虽以 `.py` 结尾，但它是生成的字形、图标、图片和 pill/ring mask 数据表，归入烘焙数据；`regular14.bin` 是 3,755 个 GB2312 一级汉字的 regular14 预烘表。二者都是当前 UI 实际路径，不是旧日志或临时文件。

### 3.2 `/resources/` 的 8 件资产：5,701,640 B

| 文件 | 字节 | 作用 |
| --- | ---: | --- |
| `/resources/fonts/EspCalcSans-Regular.ttf` | 1,227,840 | 裁剪 Regular；当前 Flash 文本默认字体 |
| `/resources/fonts/EspCalcSans-Medium.ttf` | 1,227,120 | 裁剪 Medium；留作后续字重/实板解析校验 |
| `/resources/fonts/EspCalcSans-Bold.ttf` | 1,226,496 | 裁剪 Bold；留作后续字重/实板解析校验 |
| `/resources/fonts/manifest.json` | 3,645 | 裁剪来源、覆盖、大小与 SHA 元数据 |
| `/resources/icons/FluentSystemIcons-Regular.ttf` | 2,084 | 精简 Fluent 图标字体，5 个映射字形；当前 Home 仍画烘焙图标，未运行此 TTF |
| `/resources/t9/zh.t9` | 1,269,978 | 中文全拼/首字母 T9 资产，30,000 词 |
| `/resources/t9/en.t9` | 741,733 | 英文 T9 资产，20,000 词 |
| `/resources/t9/manifest.json` | 2,744 | T9 格式、码表、来源/许可元数据 |
| **合计** | **5,701,640** | 三份裁剪 TTF 共 3,681,456 B；T9 数据两本共 2,011,711 B |

### 3.3 VFS 逐文件清单（32 文件）

| 文件 | 字节 | 文件 | 字节 |
| --- | ---: | --- | ---: |
| `/boot.py` | 139 | `/main.py` | 13,846 |
| `/splash_timing.log` | 510 | `/core/__init__.py` | 77 |
| `/core/keyboard.py` | 5,442 | `/core/rtc.py` | 4,239 |
| `/core/st7789.py` | 5,446 | `/core/storage.py` | 1,644 |
| `/core/t9.py` | 14,742 | `/firefly_ui/__init__.py` | 1,252 |
| `/firefly_ui/_assets.py` | 375,544 | `/firefly_ui/fonts.py` | 10,369 |
| `/firefly_ui/native_scene.py` | 5,856 | `/firefly_ui/nodes.py` | 3,067 |
| `/firefly_ui/prebaked.py` | 4,536 | `/firefly_ui/regular14.bin` | 414,601 |
| `/firefly_ui/renderer.py` | 14,985 | `/firefly_ui/runtime.py` | 4,097 |
| `/firefly_ui/status_bar.py` | 2,843 | `/firefly_ui/surface.py` | 6,364 |
| `/firefly_ui/theme.py` | 779 | `/mini_apps/__init__.py` | 72 |
| `/mini_apps/home.py` | 2,076 | `/mini_apps/splash.py` | 928 |
| `/resources/fonts/EspCalcSans-Bold.ttf` | 1,226,496 | `/resources/fonts/EspCalcSans-Medium.ttf` | 1,227,120 |
| `/resources/fonts/EspCalcSans-Regular.ttf` | 1,227,840 | `/resources/fonts/manifest.json` | 3,645 |
| `/resources/icons/FluentSystemIcons-Regular.ttf` | 2,084 | `/resources/t9/en.t9` | 741,733 |
| `/resources/t9/manifest.json` | 2,744 | `/resources/t9/zh.t9` | 1,269,978 |

核对：逐文件求和 **6,595,094 B**，共32项。VFS 命名空间含根目录及 `/core`、`/firefly_ui`、`/mini_apps`、`/resources` 与其3个子目录，共8个目录（不含挂载的 SD 命名空间）；目录占用已包含在 statvfs 使用块里，未另列出。

## 4. SD 卡：`/sd`

`os.statvfs('/sd') = (4096, 4096, 951226, 948101, 948101, 0, 0, 0, 0, 255)`：4096 B/块，FAT 可用总量 951,226 块 = 3,896,221,696 B，空闲 948,101 块 = 3,883,421,696 B；已用 3,125 块 = **12,800,000 B**。这是文件系统层可用容量；此前 `SDCard.info()` 报的原始逻辑容量 3,904,897,024 B，两者口径不同。

### 4.1 分类汇总

| 类别 | 文件数 | 字节 | 占 SD 普通文件字节 | 说明 |
| --- | ---: | ---: | ---: | --- |
| `/sd/fonts/` | 1 | 10,742,764 B = 10.245098 MiB | 84.208% | 完整 EspCalcSans-Regular.ttf；Flash 裁剪字体不可用时的回退 |
| `/sd/resources/t9/` | 3 | 2,014,455 B = 1.921134 MiB | 15.791% | 与 Flash 上同名 T9 三件的大小相同，保留作后备 |
| `/sd/System Volume Information/` | 2 | 88 | 0.001% | Windows 卷元数据：`IndexerVolumeGuid` 76 B、`WPSettings.dat` 12 B |
| `/sd/hello.txt` | 1 | 50 | <0.001% | 原卡已有小文件 |
| **普通文件小计** | **7** | **12,757,357** | **100%** | 不含文件系统开销 |
| 文件系统开销（残差） | — | 42,643 | — | `statvfs` 已用 12,800,000 − 文件字节 12,757,357 |
| **statvfs 已用** | — | **12,800,000** | — | 占 3,896,221,696 B 的 **0.329%** |

### 4.2 SD 逐文件清单（7 文件）

| 文件 | 字节 | 说明 |
| --- | ---: | --- |
| `/sd/fonts/EspCalcSans-Regular.ttf` | 10,742,764 | 完整 Regular TTF，34,328 glyph；SD 最大文件 |
| `/sd/resources/t9/zh.t9` | 1,269,978 | 中文 T9 后备文件 |
| `/sd/resources/t9/en.t9` | 741,733 | 英文 T9 后备文件 |
| `/sd/resources/t9/manifest.json` | 2,744 | T9 元数据 |
| `/sd/System Volume Information/IndexerVolumeGuid` | 76 | 原卡 Windows 索引卷标识 |
| `/sd/System Volume Information/WPSettings.dat` | 12 | 原卡 Windows 元数据 |
| `/sd/hello.txt` | 50 | 原卡已有文本 |
| **合计** | **12,757,357** | 另有42,643 B文件系统开销 |

SD 上只有完整的 **Regular** 一份字体，没有 Medium、Bold 或图标 TTF；这三个目前只在内部 Flash `/resources/`。SD T9 三件与 Flash 同名的三件字节数一致，属于内容后备；当前文本字体默认走 Flash，仅在 Flash 字体不可用时尝试回退到 SD；T9 默认也走 Flash，SD 三件是后备，并非运行时常驻 RAM 的额外副本。

## 5. 可整理项与本次边界

- **没有发现明显的内部 VFS 垃圾文件**：所有31个非日志文件都是当前 UI/驱动的 Python 源码、烘焙/预烘数据或 `/resources/` 运行时资源；`/splash_timing.log` 仅510 B且是最近启动的实测日志。`_assets.py`、`regular14.bin` 和 `/resources/` 都不是可随意删除的临时资产。
- **SD 的两个主要目录是大文件后备**：完整 Regular TTF（10,742,764 B）与 T9 三件（2,014,455 B）合计 12,757,219 B。若确定不再保留 SD 回退，它们是最大的可回收对象；本次没有删除，也不能在仍要保留回退时称为垃圾。`hello.txt` 与 `System Volume Information` 仅138 B，建议保留。
- **两个 OTA 槽都占着固件**：当前 `ota_0` 是最终 v0.3.1，`ota_1` 是较早开发镜像；它占固定分区的 2,555,904 B，单靠删文件不能回收。若重写/清理槽需走有备份和整槽回读的烧录流程，本次未改。主机侧旧备份不计入板上占用。
- 清点脚本只读取运行环境，不保存文件、不改分区、不部署/烧录。为恢复 live UI 的软复位会让正常启动的 `main.py` 重写 `/splash_timing.log`；复位后复查 `statvfs('/')`、`statvfs('/sd')` 与日志大小仍为表中数值（`build/storage_audit/post-reset-check.log`），最后再次软复位并确认启动到 Home。

## 6. 复现

```powershell
$py = 'E:/ESP/Espressif/tools/python_env/idf5.5_py3.14_env/Scripts/python.exe'
& $py tests/board_runner.py --port COM4 --timeout 90 build/storage_audit/inventory_board.py
```

脚本分别统计 `/` 与 `/sd` 的 `statvfs`、逐文件大小和目录；板端结果与主机算术复核见 `build/storage_audit/analyze_inventory.py`。占用是本次读取时的快照，日志大小/计数今后启动可能轻微变化。
