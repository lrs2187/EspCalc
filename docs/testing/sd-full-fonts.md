# SD 卡完整 EspCalc Sans 三字重部署与数学字体容量评估（2026-12-20）

> 范围：实板 COM4，固件仍 `0.3.1-native-font`、`ota_0`；本次只向 SD `/sd/fonts/` 补齐完整 Medium 与 Bold，并复核原有 Regular。没有修改内部 VFS、固件、Python UI 或运行时的字体选择。部署完成后已软复位，板回到正常 Splash → Home。
> 原始日志（主机忽略目录）：`build/sd_full_fonts/deploy-sd-full-fonts.log`、`build/sd_full_fonts/boot-after-sd-fonts.log`。

## 1. 结果

SD `/sd/fonts/` 现在有完整 EspCalc Sans 三份 TTF，逐份从板端读回整文件大小和 SHA-256，与仓库 `resources/fonts/EspCalcSans/` 源文件完全一致。

| 文件 | 字节 | SHA-256（源文件与实板回读相同） | 传输 |
| --- | ---: | --- | --- |
| `/sd/fonts/EspCalcSans-Regular.ttf` | 10,742,764 | `474f39bfa52d2f4c2a30cf95f83bf9de6688f6befb0050bc36329d094236bc92` | 板上已有完整文件，整文件 SHA 相符后跳过重写 |
| `/sd/fonts/EspCalcSans-Medium.ttf` | 10,735,748 | `bb1fe4c1144347c388e92ed1a733364cd48a2cc400caa22f404de5b1f30147d2` | 新上传并回读相符 |
| `/sd/fonts/EspCalcSans-Bold.ttf` | 10,734,816 | `735e0883882f2bb31c450dc3ef17485e4a955526d624478299be131973c6b118` | 新上传并回读相符 |
| **合计** | **32,213,328** | 约 **30.721 MiB** | 实际写入 2 份，跳过 1 份 |

每个字重都是完整的 34,328 glyph 字体，并非 Flash 上的裁剪子集。新增的是 Medium 与 Bold 两份文件（21,470,564 B）；原 `/sd/fonts/EspCalcSans-Regular.ttf` 保留原文件、未重写，没有重复复制或删除。此次也没有改 SD 上 `/sd/resources/t9/`、系统目录或 `/sd/hello.txt`。

## 2. 实板容量前后

SD FAT 块大小为 4096 B。部署前值来自[实板存储清点](storage-inventory.md)；部署后由上传脚本 `statvfs('/sd')` 直接返回，启动程序 `SD_STORAGE_READY` 的剩余容量与之吻合。

| 时点 | `statvfs('/sd')` 空闲块 | 已用 | 剩余 | 已用比例 |
| --- | ---: | ---: | ---: | ---: |
| 部署前 | 948,101 | 12,800,000 B = 12.2070 MiB | 3,883,421,696 B | 0.329% |
| 部署后 | **942,858** | **34,275,328 B = 32.6875 MiB** | **3,861,946,368 B ≈ 3.5967 GiB** | **0.8797%** |

部署后普通文件 9 个、大小合计 34,227,921 B：三份完整字重 32,213,328 B、SD T9 三件 2,014,455 B、Windows 卷元数据与 `hello.txt` 138 B。`statvfs` 已用 34,275,328 B 与文件字节和之差 47,407 B 为 FAT/目录/簇分配开销。块账：总 951,226 块，已用 8,368 块，空闲 942,858 块；文件级字节与块级 `statvfs` 是两种口径。

上传结束后软复位日志 `build/sd_full_fonts/boot-after-sd-fonts.log`：`OTA_BOOT confirmed`、`FIREFLY_FONT_RUNTIME ... source=flash_trimmed`、`SD_STORAGE_READY ... free_bytes=3861946368`、`DISPLAY_READY ... bus=shared`、`RESULT PASS`、`HOME_KEYBOARD READY`。RTC 仍因既存 voltage-low 标志显示 `--:--`；此次不改 RTC。

## 3. 写入与原始证据

新增工具 [`tools/deploy_sd_fonts.py`](../../tools/deploy_sd_fonts.py) 只写 `/sd/fonts/` 的三份 EspCalc Sans：先对已存在文件做板端 `uhashlib.sha256` 整文件读取和长度比较，精确一致才跳过；否则写入并独立回读；完成后再对三份做最终一次独立回读。它不写内部 Flash，也不自动复位。

- `SD_FONT_EXISTING_UNAVAILABLE ... EspCalcSans-Medium.ttf ... ENOENT` 与 Bold 的相同记录证明当时这两份尚未在板上；它们不是部分文件。
- Regular：`SD_FONT_ALREADY_EXACT name=EspCalcSans-Regular.ttf bytes=10742764 sha256=474f39bf…236bc92`。
- Medium：`SD_FONT_READBACK ... bytes=10735748 sha256=bb1fe4c1…0147d2`。
- Bold：`SD_FONT_READBACK ... bytes=10734816 sha256=735e0883…c6b118`。
- 最终独立回读三次 `SD_FONT_FINAL ... exact=True`；脚本收据 `SD_FONTS_DEPLOY_OK files=3 bytes=32213328 uploaded=2 skipped=1 seconds=798.2`，进程退出码 0。
- 前后容量见上表；`.log` 保存全部进度、读回哈希和 `statvfs` 元组。时间包含三次整文件哈希读回和串口 raw REPL 上传，不等同于纯写速率。

可重建的上传命令（保持板端 live UI 时也可进入 raw REPL；完成后用原有可信启动探针软复位，不要同时开串口监视器）：

```powershell
$py = 'E:/ESP/Espressif/tools/python_env/idf5.5_py3.14_env/Scripts/python.exe'
& $py tools/deploy_sd_fonts.py --dry-run
& $py tools/deploy_sd_fonts.py --port COM4
# 上传完成、没有其它串口程序占用时，复位并读启动日志：
& $py build/v02_flash/capture_boot.py 24 build/sd_full_fonts/boot-after-sd-fonts.log
```

## 4. 还能否在内部 VFS 再放数学字体？

**有约 4.57 MiB 的单文件容量空间，但能否用还取决于字体格式、授权和排版支持；本次没有添加任何数学字体。** 向 SD 复制三份完整 EspCalc Sans 只改变 SD 使用量，不占用内部 VFS；VFS 仍是[清点报告](storage-inventory.md)的 `statvfs('/')=(4096,4096,2832,1171,1171,0,0,0,0,255)`：空闲 1,171 块 × 4,096 B = **4,796,416 B = 4.57421875 MiB**。

- 新文件按块取整 `ceil(bytes / 4096) × 4096`，还要留目录/FS 元数据块余量；因此 4.57 MiB 只是未扣新目录开销的上限，不是应把文件做成正好 4,796,416 B。保守预留一个块，给字体数据的余量约 **4,792,320 B**；写入后必须以真实 `statvfs('/')` 复核。
- 量级示例：Windows 自带 `C:/Windows/Fonts/cambria.ttc` 为 **1,792,664 B**（1.7096 MiB），若按单文件原样写入需 438 个 4 KiB 块（分配 1,794,048 B），账面约剩 **733 块 = 3,002,368 B = 2.8633 MiB**。这是容量估算，**不是已写入的证明**；未复制或安装该字体。
- 该 `cambria.ttc` 是含 `Cambria` 与 `Cambria Math` 两个 face 的 TrueType Collection，不是单 face TTF；当前 `ff_ttf_open` 只接受 `0x00010000`/`true` 的单 sfnt，并要求 `glyf`/`loca`，会拒绝 TTC 头及 CFF/OTTO。即便先按授权抽成单个 `.ttf`，当前 Firefly 只做简单横排轮廓，不解析 OpenType MATH 表，也没有上下标、分式、伸缩括号、根号等数学排版。容量够不等于可直接显示公式。
- Cambria Math 是 Windows 系统字体，不应直接当作可再分发的项目资产；若以后要实装，应选授权允许随项目分发、格式为当前引擎可读的独立数学字体，再更新运行时字体重路由与实板测试。当前运行时仍仅安装 `/resources/fonts/` 的裁剪 Regular，SD 上三份完整字重是保留的全量后备，不是自动加载的第二/第三 UI 字体。

## 5. 边界

本次完成了用户要求的 SD 完整三字重拷贝与逐份 SHA 核对；未重烧固件、未改 UI/字体 runtime、未重新测 SD 吞吐、未改 RTC/显示，也未 git commit。报告写的是 2026-12-20 本次实板读取快照；后续再写 SD 或启动日志只应作为新的快照。