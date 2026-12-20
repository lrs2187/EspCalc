# Firefly v0.3：SD 完整 TTF、共用 SPI 与 Flash 常用字预烘

> 实测日期：2026-12-20 · ESP32-S3-WROOM-1-N16R8（16 MB Flash、8 MB PSRAM）· MicroPython v1.29.0-dirty
> **历史版本报告（v0.3.0）**：下列 `0.3.0-native-font` 测量不是当前修复版的新 Home 数据；当前为 `0.3.1-native-font`，见 [v0.3.1 修复与最新实板回归](firefly-v0.3.1-icon-fix.md)。结论限于主机测试、真实板端自动哈希/串口输出和耗时样本，没有屏幕照片或逐字目视验收。

## 1. 结果与边界

- **共用 SPI 已实测**：SD 卡与 ST7789 共用 GPIO18 SCK、GPIO6 MOSI；MicroPython 的 `machine.SDCard(slot=2, width=1, miso=48, mosi=6, sck=18, cs=9)` 先占用 SPI3，再由 native `SharedSPI` 在同一主机加第二个设备驱动屏幕。实板已多次在屏幕帧传输与 SD 文件读回之间复用，详见 §2。
- **完整 TTF 已流式上板**：`/sd/fonts/EspCalcSans-Regular.ttf` 10,742,764 B，板端读到 34,328 个字形；主机与板的同一份 Regular 文件 SHA-256 为 `474f39bfa52d2f4c2a30cf95f83bf9de6688f6befb0050bc36329d094236bc92`。上板使用整文件哈希回读确认；不是把整个 TTF 读入内存。
- **完整 TTF 的普通文字流程正确**：预烘层部署前，全 TTF 的三行数据冷缓存整帧耗时 **1.571 s**；热缓存下七次整帧渲染为 **30.409–35.343 ms**，哈希一致，且再进入整帧时 C TTF 统计和物理 SD 读计数完全不变。热缓存来自 Python 已栅格化字形表；冷帧才逐个偏移读取 glyf 并生成 8×8 覆盖遮罩。安装预烘层后同一类混合数据另测为冷 **1.426 s**、热 **28.622 ms**，两次数据不同，不能混为同一组结果。
- **小字常用汉字的存储与运行时分层**：`/firefly_ui/regular14.bin` 为 **414,601 B**（约 0.40 MiB），含 GB2312 一级汉字全部 **3,755** 个的 14 px 四比特覆盖遮罩；持久文件在板上内部文件系统（Flash），启动时一次读入约 0.4 MiB 的 RAM `bytes`，之后查表/展开不再读文件、不做轮廓栅格化、不调用 C TTF。合成整帧冷缓存约 **29.7 ms**、热缓存七次中位数 **16.426 ms**，像素哈希与主机相同。
- **没有把字库优化扩大成整机加速结论**：这些耗时是 raw REPL 内 CPU ticks 的 `render_tree` 整帧 CPU 时间，未含 SPI 上传、按键事件或显示可见延迟。含 regular24/32 或未收录字符的混合帧冷缓存仍需约 **1.43 s**；预烘只覆盖 regular14 的 3,755 个一级汉字，不覆盖其他字号、二级汉字、标点、形状字符或彩色 emoji。最终冷启动 Home 仍约 334 ms，本次启动样本没有证明启动提速或 60 fps。

## 2. 共用总线的硬件与代码证据

硬件定义见[引脚图](../hardware/pinout.md)和[板卡说明](../hardware/board.md)。实现保持屏与卡同一 SPI3 主机、不同 CS；没有在每帧里重新初始化 SD，也没有调用会释放整条总线的旧 `machine.SPI` 路径。

- `src/core/storage.py` 的 `mount_sd` 用 MicroPython `machine.SDCard(slot=2, width=1, miso=48, mosi=6, sck=18, cs=9, freq=4_000_000)` 建卡并挂载 `/sd`；`release_sd` 负责卸挂、deinit。
- `native/firefly_native/firefly_native.c` 的 `SharedSPI` 在 ESP-IDF `SPI3_HOST` 上 `spi_bus_add_device`，默认 10 MHz、mode0、无独立 CS（CS 由 ST7789 管）。`write` 最多按 2048 B 分块轮询发送，`stats()` 返回调用次数和字节数；`deinit()` 只移除屏幕设备，不释放 SD 的总线。主机 C 核没有引入 ESP-IDF 依赖。
- `src/core/st7789.py` 接受已有 `bus` 对象，仍负责 DC/RST/CS 与窗口命令；`src/main.py` 先确认 OTA，再挂卡、构造 `SharedSPI(10 MHz)`、用共享总线初始化屏幕。挂卡或共享显示初始化失败时会分别打印 `SD_STORAGE_UNAVAILABLE` 或 `DISPLAY_SHARED_SPI_FAILED`，清理已创建的资源；缺卡时屏幕回退到原有私有 SPI 路径，界面仍可启动并继续使用不需要 SD 的字体层。
- **实板总线探针**（`build/v03_work/spi_bus_probe.py`）通过：4 MHz 挂 SD 后创建 `SharedSPI`；ST7789 初始化产生 31 次、62 B 总线写；连续三张 153,600 B 整屏帧总线增量均为 **80 次调用、153,611 B**，同时 64 KiB SD 数据读回逐字节一致；再在显示仍使用共享总线时写入并读回 16 KiB 文件也一致。该探针属于本地工作日志，未作为固定自检跟踪。
- **实际启动**：最终日志打印 `SD_STORAGE_READY ... capacity_bytes=3904897024 sector_bytes=512` 与 `DISPLAY_READY landscape=320x240 spi_hz=10000000 bus=shared`，随后 Splash/Home 正常出帧，无异常。RTC 的电压低标志仍走既有 `--:--` fallback，不是本次字库回归。

## 3. 三层字形解析与数据规模

权重固定为 EspCalcSans Regular；Medium/Bold 和 Fluent 图标 TTF 不在本次运行时文本路径。解析顺序在 `src/firefly_ui/fonts.py` 的 `resolve_glyph`：

1. **旧离线烘焙子集** `src/firefly_ui/_assets.py` 优先，保证既有 Splash/Home/图标黄金不改变。
2. **片上 Flash 预烘表**只接管 `regular14` 中旧子集没有、但属于 3,755 个一级汉字的字符；`_assets` 已含的字符不会重复走这里。
3. **SD 完整 TTF** 接管其余所有字体/字号/码位；缺卡、缺字或坏资产按层报告并回退，不静默画错字。

| 资产/实现 | 规模与格式 | 说明 |
| --- | --- | --- |
| `src/firefly_ui/regular14.bin` | 414,601 B：32 B 头 + 3,755×14 B 索引 + 361,999 B 掩码；CRC32 `132465920`；SHA-256 `d455a1d89ec5c83f4306400983476be8ddc209c4d62ccf713e284e38b613775f` | `FFP1` v1，小端；按码位排序。每字 advance=14、宽 14–15、高 7–15；覆盖值量化到 4 bit nibble，高 nibble 在前，解码乘 17，最大量化误差 8/255。 |
| `/sd/fonts/EspCalcSans-Regular.ttf` | 10,742,764 B；34,328 glyph；upem 1000 | 完整字库放 SD；不是启动时加载整个文件。设计稿三套 TTF 合计约 32.2 MB，不适合塞进 OTA 槽。 |
| `native/firefly_native/firefly_ttf.c/.h` | 平台独立 C11，偏移读取回调 | 解析 sfnt/head/hhea/maxp/hmtx/loca/cmap4与12/glyf 简单+复合轮廓；8×8 非零环绕超采样；24 槽 LRU。主机穷举 34,328 字轮廓通过。 |
| `firefly_native.TTFFont` | Python stream + C 有界缓冲 | 绑定层不暴露裸指针给 Python；默认按 4096 B 块重载，字体栅格器拿单 glyph 偏移。主机无缓冲 ctypes 计数与板端物理读次数含义不同，故分别报告。 |
| `FontRuntime`（`fonts.py`） | 默认上限 2 MiB / 4096 项 | 按 `(weight, px, codepoint)` 保存带真实 advance 的完整掩码；第二帧优先字典命中，热帧不调用 C TTF。 |
| `PrebakedFont`（`prebaked.py`） | 一次性读 414,601 B 到内存；正/负查询缓存 | 启动校验头、边界、排序与 CRC；`lookup(cp)` 二分索引并解 nibble。负缓存记住“表中没有”，避免标点等每帧重复二分。 |

`tools/build_prebaked_han14.py` 用主机 Pillow/FreeType 从仓库的 Regular TTF 14 px 生成该资产；`--check` 已验证确定性输出、头、CRC 和字形范围。它是生成物，但作为板端必需资产保留跟踪；修改生成规则后须重新部署二进制。此处选择 GB2312 一级汉字集，不是按现代语料词频排序的 3000 字，也不是完整 CJK。

## 4. 主机验证

环境：CPython 3.14.7（Harness bundled），MinGW GCC 在 PATH，真实 C 源码经 ctypes 编译到被忽略的 `build/native-host/`；不上开发板。

- `tests/test_prebaked_font.py`：**5 项通过**（约 0.15 s）。覆盖资产 SHA/长度/头/CRC/边界、3,755 码位与 GB2312 一级集逐项相等、全字形解码尺寸/步进/4-bit 对齐、命中与未命中计数、坏文件/缺文件、旧烘焙优先、Flash-only 整帧零 TTF 调用、混合帧保真、缓存热路径和移除层后的回退。
- 聚焦组合：`tests.test_prebaked_font,test_font_runtime,test_native_ttf,test_native_engine_host,test_ui_host` 共 **67 项通过**（约 1.80 s）。此前 `test_font_runtime.py` 8 项、`test_native_ttf.py` 8 项及原 UI/引擎用例均通过。实际计数以本轮最终测试为准，见 §7。
- 真实 C TTF 与主机黄金：纯 SD TTF 的三行帧 `eae860b6c338cd9d9fa51f3099ef2872d58128fd0a21564be9db2d46ada3f30f`；安装 Flash 层后同样混合输入为 `60f345aabf6b95e4299c3c1b6e0fd0cbb4ad7a655b85306a854ebcc91996da48`；纯 Flash 五字帧为 `fdc388a10f1e9a65b4e3f803d8c1bafdee5389ba71f73d47e1c554154f1e25cb`。三帧均为 320×240 RGB565、153,600 B。像素差异来自 regular14 字形的来源/量化规则不同，真实步进仍一致，不是回归。
- 全字形主机检查：三个权重/尺寸的表信息与代表性字形（A、空格、`中`、`永`、`.notdef`、无映射 emoji 等）通过；`validate_all()` 对 Regular 报告 **34,328** 个轮廓全解码、总点数 **3,349,857**、总轮廓 **377,928**、`failed_gid=0xffffffff`。这只证明解析/拓扑健壮性，不等同实板穷举每个字的性能。

## 5. 实际板端回归与耗时

最终自检为 [`tests/test_prebaked_onboard.py`](../../tests/test_prebaked_onboard.py)，由 `tests/board_runner.py --timeout 90` 通过 raw REPL 执行。它只读进程内已装配的真实 SD/TTF/Flash/显示相关 native 后端并重建受控冷缓存，不向板载文件写测试数据。输出保存在本地忽略日志 `build/v03_work/verify-prebaked-onboard.log`。

### 5.1 Flash-only 冷/热与计数

样例是 `Box(width=300,height=40,padding=4)` 中一个 `Text('汉语言文学', font='regular14')` 的 320×240 整帧。五个字均不在旧 `_assets` 子集中。

```text
PREBAKE_ONBOARD_PURE_COLD us=29737 sha256=fdc388a10f1e9a65b4e3f803d8c1bafdee5389ba71f73d47e1c554154f1e25cb bytes=153600 hits=0 misses=5 cached=5 c=(0, 0, 0, 0, 0, 0, 0, 0, 25, 380) io=(3, 6144) runtime=(0, 0) native=(12, 0)
PREBAKE_ONBOARD_PURE_WARM_US 14287,17044,17181,15973,13817,16426,16713
PREBAKE_ONBOARD_PURE_AFTER hits 40 misses 5 cached 5 c (0, 0, 0, 0, 0, 0, 0, 0, 25, 380) io (3, 6144) runtime (0, 0) native (19, 0) free 5461552
```

- 冷帧 29.737 ms；热帧七次：13.817、14.287、15.973、16.426、16.713、17.044、17.181 ms，中位数 **16.426 ms**、范围 **13.817–17.181 ms**。这些是本次通过脚本的样本，不是延迟分布保证；早期一次独立运行曾出现一个约 92 ms 的 GC 波动，因此不能承诺每帧低于 16.7 ms（包括 SPI）。
- C `TTFFont.stats()` 与 `io_stats()` 从启动打开字体后的初值到最后完全不变；`runtime=(hits, misses)` 仍为 `(0,0)`。Flash 层 `misses=5` 首次查询、`hits=0`；外层 `measure_text('汉语言文学','regular14')=70` 后又命中五个，七帧每帧五个全部字典命中，最终 `hits=40, misses=5`。未发生任何 TTF 字形栅格化或字形级 SD 读取。
- `c` 的 25 次读/380 B 与 `io=(3,6144)` 是构造/打开 TTF 表目录时的块加载；打开行为由 `install_ttf_fonts()` 完成，不属于 Flash-only 帧的字形路径。

### 5.2 混合帧、布局和 TTF 热缓存

同一 `Box(300×160, padding8, gap2, vertical)` 三行：`永字算法你好世界` regular24、`完整字库ABC永` regular32、`你好，EspCalc。` regular14。重新装 TTF/预烘层让两个 Python 缓存为空；随后渲染。

```text
PREBAKE_ONBOARD_MIXED_COLD us=1426582 sha256=60f345aabf6b95e4299c3c1b6e0fd0cbb4ad7a655b85306a854ebcc91996da48 bytes=153600 c=(17, 0, 0, 17, 17, 0, 17, 9631, 281, 6020) io=(124, 253952) runtime=(0, 17, 0, 0) pb=40/9 native=(20, 0) free=4981616
PREBAKE_ONBOARD_MIXED_WARM_US 28622
PREBAKE_ONBOARD_MIXED_AFTER runtime=(17, 17, 0, 0) pb=44/9 native=(21, 0) free=6066784
PREBAKE_ONBOARD_LAYOUT [(8, 8, 192, 33), (8, 43, 221, 42), (8, 87, 106, 20)] measure24 24 measure14 14
```

- 冷混合帧 **1,426.582 ms**，SHA 与主机一致。C 逻辑统计是 10 元组 `(glyph_calls, glyph_missing, cache_hits, glyph_misses, rasterized, glyph_errors, cache_entries, cache_bytes, read_calls, read_bytes)`：本次 `glyph_calls=17`、未命中/栅格化17、错误0、条目17、缓存字节9,631、逻辑偏移读281次/6,020 B。板端块缓冲下物理 `io=(124,253952)`；两个计数层次不要混比。
- Python runtime `misses=17, hits=0, missing=0, io_errors=0`；预烘层 `你好` 两字来自 Flash，两个中文标点不在表而作为负缓存记住，`pb.misses` 从5到9；旧烘焙的 ASCII 字形仍由第一层服务。`native.render` +1、独立 layout +0。
- 下一帧 **28.622 ms**、SHA 相同；C stats 与 `io_stats()` 逐项冻结，`rt.hits=17, misses=17`，`pb.hits=44, misses=9`。显式 `layout_tree` 返回相同真实步进位置 `[(8,8,192,33),(8,43,221,42),(8,87,106,20)]`，仍不增加 TTF 统计。这证明热缓存是完整字形查找，而不是少画或固定位图。
- 混合帧并非 Home 截图；它的冷帧主要时间是仍走完整 TTF 的 17 个字形的 SD/偏移栅格成本，说明预烘只对常用小字生效。热帧整屏固定 C 渲染亦占约 29 ms，不能从纯 Flash 热帧中位数推所有页面达到 60 fps。

### 5.3 独立历史 TTF-only 样本（预烘部署前）

预烘前在同一真机用 SD Regular 运行三行帧，主机/板端哈希 `eae860...3f30f` 完全一致，19 个字形（regular24/32 全由 TTF，regular14 当时也由 TTF）。冷帧 **1,571,448 µs**；热帧七样本 `[34946, 30409, 35343, 31424, 35189, 32871, 35291]` µs，中位数 **34.946 ms**、范围30.409–35.343 ms。冷帧 C 调用19、外层 runtime未命中19、物理读138次/282,624 B；热帧 C与物理IO冻结、runtime命中133、未命中仍19。这与此轮混合帧是不同字形来源和不同哈希，不能混为同一组测量；它证明了任意未被预烘覆盖的字符仍由完整 TTF 正确接管。

### 5.4 回退路径

- **完整 TTF 缺失但 Flash 层在**：通过板端把 TTF 基目录改成不存在路径，得到 `TTF_FONT_UNAVAILABLE weight=regular ... OSError: [Errno 2] ENOENT`、`available False`；随后纯 Flash 五字整帧仍与 `fdc388...` 逐字节一致。旧烘焙的 regular24 仍能测量；不在预烘表且非旧子集的 regular14 `渲` 明确抛 `ValueError ... baked subset only`，不输出空白或方框假装成功。
- **Flash 层移除但完整 TTF 在**：主机测试证明 `永` regular14 回退到 TTF，且前三个轮廓度量与 Flash 一致；旧烘焙 `A`、`中` 和旧 UI 不受影响。真实启动若内 Flash 资产缺失，代码会打印 `PREBAKED_FONT_UNAVAILABLE` 并继续用旧烘焙/TTF；主机覆盖坏 CRC、缺文件、关闭幂等，板端未拔除或破坏内部资产做破坏性试验。
- **初始缺少 SD TTF**：既有回归确认旧离线 UI 可启动/渲染；真正缺字时报 `baked subset only`，不会假装覆盖全部中文。
- **恢复**：板端最终重新软复位后确认两个字体层恢复为启动装配、缓存为空、`native.stats()=(2,0)`，并留下运行态；没有为了回退破坏或清空任何槽。

## 6. 构建、部署与回退资产

- 开发固件外部构建目录：`E:\ESP\MicroPython\ports\esp32\build-ESPCalc_S3_N16R8`。最终仅应用镜像 1,748,656 B，SHA-256 `26b722fb2ce2a1cca0957f576e7df8764934569bb4af0b675d9a93cdbae2b857`；对应本地副本 `build/v03_work/firmware-v0.3-ttf-zero-read.bin`。它包含平台独立 `firefly_ttf.c`、`TTFFont` 与 `SharedSPI`，热字形先查 C LRU，不先查 cmap/hmtx；绑定版本为 `0.3.0-native-font`。外部构建缓存和镜像均被忽略，没有复制到仓库 `firmware/` 或发布 OTA 包。
- 以板端 raw REPL 将镜像补齐到槽大小后写入**非运行槽**、整槽回读哈希并 `set_boot`；开发过程中 v0.2/v0.3 多次在 `ota_0`/`ota_1` 间切换验证，最终 RUNNING 与 BOOT 都是 `ota_0`。首次 v0.2 切换曾回旧槽、重试确认；v0.3 最终启动日志 `OTA_BOOT confirmed`。不要因为镜像名字或旧记录把另一槽当固定 v0.2：共享文件系统中的 Python UI 和固件必须匹配。
- 最终部署命令 `tools/deploy_ui.py --port COM4`：**21 文件、824,539 B**，包括 `fonts.py`、`prebaked.py`、`native_scene.py`、`main.py` 与新二进制资产；逐文件哈希回读 `DEPLOY_HASH_VERIFIED files=21`、`DEPLOY_OK`。缺 `src/firefly_ui/regular14.bin` 时先运行 `tools/build_prebaked_han14.py`。
- 完整 Regular TTF 必须另行存在 SD `/sd/fonts/EspCalcSans-Regular.ttf`；`deploy_ui.py` 不自动生成或复制这个 SD 字体资产。本次上传约 10.7 MB 的普通文件到 SD 并整文件读回一致；未上传 Medium/Bold。
- 本地恢复素材（均忽略、不在版本库）：`build/v03_work/ui-v0.2-backup/`（19 个旧文件/391,642 B）、`firmware-v0.2-app.bin`、`build/v02_flash/ota0-before.bin` 与 otadata 备份、`ui-v0.3-before-fonts/`（20 文件/395,086 B）及早期 v0.3 镜像。回退旧固件是独立恢复动作：先写回/切换匹配槽，再恢复匹配 UI；本次没有自动回退或擦除用户数据。

## 7. 最终复跑与证据索引

- **主机最终复跑（2026-12-20）**：`build_prebaked_han14.py --check` 输出 `VERIFIED ...regular14.bin d455a1...3775f`；真实 C 用例 `test_native_ttf.py` 8 项、`test_font_runtime.py` 8 项、`test_prebaked_font.py` 5 项、`test_native_engine_host.py`（按脚本直接运行）13 项、`test_ui_host.py` 33 项、`test_keyboard_host.py` 10 项、`test_rtc_decoder.py` 7 项，共 **84 项通过**（约 1.9 s 的各模块总耗时，无失败）。`test_native_engine_host.py` 依赖同目录 `native_host`，按既有说明直接运行该文件；不把模块包名方式当成该脚本已验证的入口。板端最终脚本则由 `board_runner.py --timeout 90` 退出成功并打印 `PREBAKE_ONBOARD_FALLBACK_PASS ...`、`PREBAKE_ONBOARD_DONE glyphs 3755 px 14 bytes 414601 ...`。
- 最终冷启动日志 `build/v03_work/boot-v0.3-final.log`：`OTA_BOOT confirmed`、`TTF_FONT_READY ... bytes=10742764 glyphs=34328 sizes=14,24,32`、`FIREFLY_FONT_RUNTIME faces=1 cache_limit_bytes=2097152`、`PREBAKED_FONT_READY ... bytes=414601 packed_bytes=361999`、共享总线启动、`SPLASH_RENDER_MS 19`、`SPLASH_NEXT_RENDER_MS 334`、`SPLASH_BOOT_TO_NEXT_FRAME_MS 4074`、`RESULT PASS`、键盘就绪。启动时间包含字体打开、SD 共享链路、RTC fallback 和串口采样，样本波动，不拿它对比上一版宣称改善或回归。
- 启动后只读探针 `build/v03_work/probe-v0.3-final.log`：`0.3.0-native-font`、RUNNING/BOOT `ota_0`、`native.stats()=(2,0)`、pb `glyph_count3755,size414601,hits0,misses0`、runtime `available True,entries0,hits0,misses0`、TTF打开初值 `(0,...,0,25,380)`、`gc.mem_free()=7,296,064`。随后再次软复位回运行态；上述 `gc.mem_free` 是特定探针时点的量，不等于组件精确 RAM 占用。
- 固件构建日志 `build/v03_work/build-ttf-binding.log` 等、绑定启动日志 `boot-v0.3-ttf-ui.log`、预烘全过程日志 `verify-prebaked-onboard.log` 都在本地忽略目录。报告只固化通过后的数据；未做屏幕照片、长期压力、所有码位实板穷举、Medium/Bold 运行时、彩色 emoji、复杂 shaping/kerning、可变字体或热插拔 SD。
