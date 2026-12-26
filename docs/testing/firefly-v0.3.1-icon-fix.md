# Firefly v0.3.1：图标与新版 Home 修复记录（Flash 资产迁入前快照）

> **历史范围**：本文是 Flash 资源迁移前的 v0.3.1 图标/TTF/新版 Home 修复与实板报告；固件版本仍为当前版，但当时 UI 为 22 文件/891,133 B、VFS 0.96 MiB、字体/T9 尚默认从 SD 读。之后已写八件片内资源并更新 Python 默认读 Flash（当前 UI 22 文件/892,664 B、VFS 6.488 MiB），见 [Flash 资产迁移报告](firefly-v0.3.1-flash-assets.md)；下文旧 VFS/路径/耗时不作为当前默认值。
>
> 2026-12-20。当时板端 `0.3.1-native-font`，`ota_0` 已确认；板最后软复位留在正常 Home。状态栏按用户要求暂不改，仍是旧 20 px 版本；本轮只同步新版 Home 的欢迎语、四个按钮、图标与正文。

## 1. 真机「快应用」为什么糊；不是字号太小

- Home 的快应用图标来自 [`src/firefly_ui/_assets.py`](../../src/firefly_ui/_assets.py) 的静态烘焙 mask，不走 SD TTF。旧生成器把只有 20 px 母版的 `FluentSystemIcons-Resizable.ttf` 强缩到 16 px；不是官方 16 px 光学尺寸，斜菱形、设置内圈等细节被挤糊/缺笔。用户放大图对应该烘焙资产缺陷，不是 TFT、字号太小或动态 TTF 导致。
- 审计时另发现真实 C TTF 缺陷：[`src/firefly_native/firefly_ttf.c`](../../src/firefly_native/firefly_ttf.c) 的 `flatten_contour` 追加 on-curve 点后漏 `p0 = p1`，圆角/孔轮廓会生成伪弦与斜细线。已修并加 Pillow/FreeType 对照。它不解释当前静态 Home 图标，但会影响今后动态字体的带孔字形。

## 2. 修复：统一官方固定字号 Regular 20 px

将官方固定字号 `resources/fonts/FluentSystemIcons/FluentSystemIcons-Regular.ttf`（2,574,604 B，UPM 500）加入仓内，与 Resizable 并存。[`tools/build_ui_assets.py`](../../tools/build_ui_assets.py) 的 `ICON_FONT` 改指固定 Regular，以 20 px 直接光栅，不再强缩。最终五个图标框均 20×20：

| 名称 | 官方字形 | 码位 | mask |
| --- | --- | --- | --- |
| arrow_right | ic_fluent_arrow_right_20_regular | U+F181 | 20×17 |
| calculator | ic_fluent_calculator_20_regular | U+F20A | 20×18 |
| apps | ic_fluent_apps_20_regular | U+F133 | 20×18 |
| apps_list | ic_fluent_apps_list_20_regular | U+F8CB | 20×18，三条线清楚 |
| settings | ic_fluent_settings_20_regular | U+F6A9 | 20×19 |

码位是私有使用区的离线选字，不是界面文字。其它字体、图片、胶囊/圆环资产逐项比较未变。

## 3. 同步最新 Figma Home（状态栏除外）

- 欢迎语改 `regular16`，x8 y32 w304 h23；按钮 y=63/99/135/171，x8 w304 h28。Home 内容 y24、gap8。
- 按钮水平 padding8、gap4、垂直居中、两弹性 spacer，图标框 20。普通 none 居中；left 图标框 x+8、文字 x+36+spacer；right 文字 x+8+spacer、图标框 x+w-28。图标框 y+4、文字 y+3，helper 自己加字形 yoff，只加一次。纯 Python 与 C engine 同步。
- `_assets.py` 新增 `regular16`：ASCII、欢迎/按钮用字及标点，共 113 字形、13,538 非零遮罩像素。旧 regular14/24/32 不变。字体映射加 regular16；完整 TTF 就绪日志 `sizes=14,16,24,32`。
- 新 320×240 RGB565 哈希（pure=C）：rest `da5887363a1b384c7b20b2e0179f1850aad1902ba7929339f9a9483efeac4c7d`；初始聚焦 `3143b6f41bd2d693ef46700263465963b93378cf91c97dab7536314db560cdcd`；home-apps `43d091019789a9ff5194ad96b05b5b5ee4f042b11332c187fc2594c8d47f1a2b`；home-menu `d1d94a46327a239395db9c542e8120da83c2098881e133257634cf35c79a517a`；home-settings `012165748320f516f145338dee3aea549c379e6ea9eb3e908b9ee67dfe7d3b37`。574×230 全变体 grid `97b764285c137c26510e470fc11dd518fdc6138cc1135526bc3d11e389841971`。
- 仓内旧 Figma 导出参考已过时，整帧和按钮网格旧像素门明确 skip，改由新哈希、布局断言和实板回归守门。

## 4. 许可与 VFS 0.9 MiB 是什么

- Fluent System Icons 为 MIT，Copyright (c) 2020 Microsoft Corporation。已读用户给的 `E:\Projects\Misc\fluentui-system-icons\LICENSE` 并复制为 [`resources/fonts/FluentSystemIcons/FluentSystemIcons-LICENSE.txt`](../../resources/fonts/FluentSystemIcons/FluentSystemIcons-LICENSE.txt)。Regular SHA-256 `a69c1ba05e2e904b70ac0afceda4dd308c18ee267f8a0a6c990dad49fcc6c24b`；许可 SHA-256 `9be360c19bf5502c7927a6ca365a7504b620b408cdf6e3e2413fa63a325bd381`。先前文档称没独立许可是过时，已改。
- 约 0.9 MiB 是片上 Flash 的 MicroPython VFS 已用空间，不是 RAM/SD/固件代码。修复前 `statvfs('/')`：total 11,599,872 B=11.0625 MiB，used 954,368 B=0.91015625 MiB≈8.23%，free 10,645,504 B。当时 24 个内部普通文件字节和 839,428 B：regular14.bin 414,601；_assets.py 322,929；其余代码/启动/日志101,898。已用比文件和多114,940 B，是 FAT 分配块/目录等元数据。vfs 分区从0x4F0000到Flash尾，不是全16MiB可用；另有 bootloader/表/ota槽等。完整10.7MB TTF和T9约2MB在SD，不计入。
- v0.3.1 最终部署后清点：部署22文件891,133 B+boot.py139 B+/splash_timing.log510 B=891,782 B。_assets.py 375,403 B（比旧+52,474 B，主要新 regular16）；regular14.bin 仍414,601 B。`statvfs('/')`块4096 B，f_blocks2832，f_bfree2586：已用246块=1,007,616 B=0.9609375 MiB≈0.96 MiB（8.69%），free10,592,256 B。已用减文件和约115,834 B是元数据/块开销。最终 _assets.py SHA-256 `b585df62fe3de38f98c6e627cb20b035cbc67175f5d32350a04dcb967ff18ff9`；regular14.bin 仍 `d455a1d89ec5c83f4306400983476be8ddc209c4d62ccf713e284e38b613775f`。

## 5. 上板、验证与边界

- 最终仅应用镜像1,748,544 B(0x1aae40)，raw SHA-256 `85b21f2409fcee5fde383279792b04d6afc86ed958d835f0dd6d99cb3ce4db82`；本地 build/v03_work/firmware-v0.3.1-final.bin；build-v0.3.1-figma-home.log 退出0。raw REPL 写非运行 ota_0（当时运行 ota_1 的早期v0.3.1），整槽填充后回读SHA-256 `cdfa240df88992f3ceabb7d8d5d4ea603a04a0fd7d913eeaeffdd8d8ebeb5218`一致并切槽；flash-v0.3.1-final.log。
- 部署 DISPLAY `DEPLOY_PLAN files=22 bytes=891133`，`DEPLOY_HASH_VERIFIED files=22`，`DEPLOY_OK`；deploy-v0.3.1-final.log。完整TTF仍SD原文件10,742,764 B未重传。最终 boot-v0.3.1-left-running.log：OTA_BOOT confirmed；TTF_FONT_READY...glyphs=34328 sizes=14,16,24,32；PREBAKED_FONT_READY...glyphs=3755 bytes=414601；SD/DISPLAY bus=shared；SPLASH_RENDER_MS20、UPLOAD129、NEXT346、BOOT_TO_NEXT_FRAME4084、RESULT PASS、HOME_KEYBOARD READY。单次启动样本，不是速度承诺；RTC 仍因既存 voltage-low 走 --:--。板最后已留在live UI。
- 实板 `tests/test_native_render.py` 退出0（verify-v0.3.1-final-native.log）：0.3.1；原语/布局parity；五黄金全等主机（Splash、Home rest/interactive、时钟显/隐）；Down后home-apps `43d091...`，NATIVE_FOCUS PASS，最终 counters render8 layout1。改图标、字体、位置后真实C整帧/RGB565验证通过，不是人工照片验收。
- 实板 `tests/test_prebaked_onboard.py` 退出0（verify-v0.3.1-final-prebaked.log）：Flash-only五字SHA `fdc388...`不变，C/IO冻结；混合帧SHA `2165bc2274c80115eb4d7058b8f9d20cbd96982a1a453bf8e183f6c19b1f8382`，17 TTF字形冷1.506861s、热单次36.223ms；Flash五字冷33.312ms，热七样本15.188–92.599ms含GC尖峰、中位17.767ms。仅回归/边界，不包装成优化；无SD与未覆盖字形回退通过。
- 主机最终：`python tests/test_native_engine_host.py` 13 OK；`python -m unittest tests.test_ui_host tests.test_font_runtime tests.test_native_ttf tests.test_keyboard_host tests.test_rtc_decoder tests.test_prebaked_font tests.test_t9_lexicon` 85 OK, 3 skipped（两个旧Figma参考像素门和一个可选Pillow条件）。共98，日志 build/v03_work/host-final-native-engine.log、host-final-remaining.log。test_native_ttf新增真实C对照：fixed Fluent apps_16 U+F132 在128px，98×96，与FreeType MAE约1.748/255、IoU .9928、无旧伪弦。

## 6. 回退与未变范围

保留 v0.3.0 前备份 build/v03_work/ui-v0.3.0-before-iconfix/（24文件839,428 B）、v0.2 的 ui-v0.2-backup/ 与 firmware-v0.2-app.bin、v0.3 旧固件归档；本轮未擦旧槽。最终写 ota_0，ota_1 是较早 v0.3.1 开发版，不能单称 v0.2 稳定固件。跨版本回退须恢复配套固件与 UI，SD TTF可保留。未提交git，build证据不入库。状态栏重排、计算器、新输入UI仍未做。