# Firefly 20 px 图标清晰度修正（实板已部署）

日期：2026-12-20。结论：图标一直是官方固定字号 Fluent Regular 的 **20 px** 字形；发虚来自 1× 灰度光栅中描边大量停在半透明覆盖值，并非字号被悄悄缩成 16 px。此次只重做五个烘焙图标的覆盖率曲线，几何、字号、布局、文字和八个 Flash 资源都不变。固件仍是 `0.3.1-native-font`、`ota_0`，未重烧。

## 1. 根因：20 px 轮廓只有亚像素宽，原生覆盖率未拉满

当前 Home 的图标不是运行时 `TTFFont` 绘制，而是启动场景时使用的 `src/firefly_ui/_assets.py` 静态 mask。旧版已改用官方 `resources/fonts/FluentSystemIcons/FluentSystemIcons-Regular.ttf` 的五个 20 px 光学字形；每项元组的前五项 `(20,17,0,3,20)`（右箭头）、`(20,18,0,2,20)`（计算器/快应用/主菜单）、`(20,19,0,1,20)`（设置）表示 20 px 字形框与 advance，并无 16 px 强缩。

问题出在 Pillow/FreeType 在 1× 直接生成轮廓的 coverage：细斜线、圆弧、齿轮外沿的宽度接近或小于 1 像素，大量像素只有部分 alpha；再与浅色底混合就显得发灰、毛糙。旧图标的设置齿轮最大 alpha 只有 243/255，整颗没有任何全不透明像素；计算器、快应用、列表也只有少量全色像素。这是栅格对比度问题，不是屏幕上传丢行、RGB565 换色或 TTF 解析错误。

## 2. 修改：仅图标做 4× 覆盖估计和覆盖率拉伸

`tools/build_ui_assets.py` 增加 `raster_icon`，`make_icons` 仍用原 20 px 字体求字形框、advance 和输入码点，然后：

1. 以 4× 尺寸（80 px）绘制同一字形，共 16 倍采样面积；
2. 用 `BOX` 等比缩回原 `w×h` 得到更稳定的覆盖率；
3. 仅对图标灰度 mask 做线性端点映射：`v<=20 → 0`，`v>=185 → 255`，中间保留连续抗锯齿。不是二值阈值：设置齿轮阈值 128 会断线，本方案不会；
4. 仍存为原 `w×h` 的 8-bit alpha mask。文字 `raster`、所有字形与图片等其它资产未改；`renderer.py`、native C 引擎、Flash TTF、T9、字体 manifest 都没有改。

最终 `src/firefly_ui/_assets.py`：375,544 B（磁盘 CRLF 文本），SHA-256 `6b92e06fefd16e21c80c5129f67e68fce1074fb42ff575c7ed99bcacc363814f`；旧版 375,403 B、SHA-256 `b585df62fe3de38f98c6e627cb20b035cbc67175f5d32350a04dcb967ff18ff9` 已备份到 `build/v03_work/_assets-before-icon-sharpening.py`。

### 2.1 修改前后逐图标数据

`全色像素`：alpha=255 的像素数；`平均 alpha`：只统计 alpha>0 的笔划像素（满值 255），越高表示实心描边越多；`非零` 包含抗锯齿边缘，因此数量略变不代表框变大。

| 图标 | 字形框/advance（前后相同） | 全色像素 前→后 | 平均 alpha 前→后 | 非零像素 前→后 | 最大 alpha 前→后 |
|---|---|---|---|---|---|
| `arrow_right` | 20×17 / 20 | 14→14 | 125.5→178.6 | 71→62 | 255→255 |
| `calculator` | 20×18 / 20 | 40→88 | 192.9→238.5 | 112→100 | 255→255 |
| `apps` | 20×18 / 20 | 37→56 | 185.0→203.8 | 108→111 | 255→255 |
| `apps_list` | 20×18 / 20 | 24→54 | 195.6→242.0 | 78→66 | 255→255 |
| `settings` | 20×19 / 20 | 0→36 | 105.5→164.9 | 148→134 | 243→255 |

前后数据由 `build/v03_work/check_sharpened_assets.py` 直接比较两个模块得出；`FONT_METRICS`、`FONTS`、`IMAGES`、`PILL_MASKS`、`RING_MASKS`、`PILL_ROWS`、`RING_POINTS` 全部逐值相等，仅 `ICONS` 五个 mask 的 alpha 改变。每个新 mask 都同时保留 0 与 255 之间的抗锯齿值。原始预览证据（本地忽略目录）：`build/v03_work/home-v031-icons20-1x.png`、`-2x.png` 为修正后；`home-before-sharpening-*.png` 为修正前；`icon-levels-grid.png` 为候选曲线对照；实机显示本身未做屏幕摄影验收。

## 3. 主机回归与更新范围

- 旧纯 UI/TTF 黄金值因 Home 图标像素变化需更新。新 Home rest `da476aad82aa0912c623be7ef54508467c9bd3016e25c2e06e7bf595400a26a7`；interactive 初始 `5051291fd2749ee43eba721508296b24a786aad4922a4213b8bc3e4645d5caa4`；焦点快应用 `7cc0d67b7b3d3657ef329e3a932f855cf5b8e662ed9fee5e664fa819a9dd5dc2`，主菜单 `793695b3476d0d0bb7e07698d867407680540601ea8773a81ea2514933a65290`，设置 `573ea80a00e81efe32cf0c7ed5323b351b7a035b5119afe53e9962d096e6feff`；574×230 `button_grid` 为 `f1c8a749033bc1bb6cfcea569849a2db697ba646bf60f24c2ce64f17a01eeafb`。Splash、时钟、纯文本/prebaked/TTF 样本与八个 Flash 资产未改，原哈希保持。
- `tests/test_ui_host.py` 更新上述黄金值，并新增 `test_baked_icons_keep_20px_geometry_with_solid_strokes`，锁定五个原几何、最大 alpha 255、各自全色像素数与仍保留的中间 alpha。`tests/test_native_render.py`、`tests/test_native_engine_host.py` 同步 Home 黄金。
- 最终主机：真实 C `tests/test_native_engine_host.py` 13 项通过（0.897 s，`build/v03_work/icon-sharp-host-engine.log`）；其余 UI/字体/原生 TTF/键盘/RTC/预烘/T9/Flash 默认测试 **90 项通过、3 项跳过**（1.563 s，`build/v03_work/icon-sharp-host-rest.log`）。合计 **103 项通过、3 跳过**；跳过仍是改稿前的旧 Figma 像素参考门。

## 4. 实板部署与回归

- 部署前备份 `build/v03_work/ui-v0.3.1-before-icon-sharpening/`：`BACKUP_OK files=24 bytes=893313`，日志 `build/v03_work/backup-before-icon-sharpening.log`。
- `tools/deploy_ui.py --port COM4` 仅上传 Python UI：22 文件、**892,805 B**，含 `/firefly_ui/_assets.py` 375,544 B；逐文件回读 `DEPLOY_HASH_VERIFIED files=22`、`DEPLOY_OK`，日志 `build/v03_work/deploy-icon-sharpening.log`。未上传固件或 `/resources/` 八件资产，未动 SD。
- 随后 `capture_boot.py 24 build/v03_work/boot-icon-sharpening.log` 软复位：`OTA_BOOT confirmed`；裁剪 Regular `/resources/fonts/…` 1,227,840 B / 5,032 glyph，`source=flash_trimmed`；`PREBAKED_FONT_READY …3755`；`DISPLAY_READY …bus=shared`；`SPLASH_RENDER_MS20`、上传 128 ms、Home 下一帧 344 ms、boot-to-next 4072 ms、`RESULT PASS`、键盘 READY。RTC 仍因既有 VL 标志显示 `--:--`，与图标无关。
- 板端 `tests/test_native_render.py` 全部通过（`build/v03_work/verify-icon-sharpening-native.log`）：native backend 真启用、原语/布局 parity、五黄金与主机新值精确一致（Home `da476a…26a7`、初始 `505129…caa4`、焦点 apps `7cc0d…5dc2`）；Splash/时钟哈希不变，`NATIVE_FOCUS PASS`、render_calls=8、layout_calls=1。
- 直读脚本 `build/v03_work/verify_icon_sharp_onboard.py`（日志 `build/v03_work/verify-icon-sharp-asset.log`）：`ONBOARD_ASSET_BYTES 375544`，板端 `/firefly_ui/_assets.py` SHA-256 为 `6b92…814f` 与主机一致；逐图标全色/非零/最大值均等于上表；Regular TTF 1,227,840 B、图标 TTF 2,084 B 仍在。
- `statvfs("/")` 仍 `(4096,4096,2832,1171,1171,…)`：used **6,803,456 B**、free **4,796,416 B**，新资产增长 141 B 落在原分配块内，VFS 块占用未增；日志 `build/v03_work/inventory-icon-sharpening.log`。

## 5. 边界

- 仍用 Regular outline 的 **20 px 光学字形**，不是把图标换成 24 px、实心 Filled 字重或运行时 TTF。此次仅改善 1× 小描边的对比度/实心度；受 320×240、1× 光栅和原稿细线风格限制，不能用这套曲线把 outline 变成粗体。如需更醒目，应另行选择官方 Filled 字形或更大图标框，并重新评审尺寸/布局。
- 当前应用仍绘制烘焙图标；`/resources/icons/FluentSystemIcons-Regular.ttf` 只保留为已验证的裁剪资源，未接入运行。原始实板验证是启动日志、asset SHA/字节、五图标 alpha 统计和整帧 RGB565 哈希，不是相机照片或主观用户验收。
- 同阶段更早的 [Flash 资产迁移报告](firefly-v0.3.1-flash-assets.md) 的 102 项、892,664 B、旧 Home 哈希是清晰度修正前的迁移快照；更早的 [v0.3.1 图标/新版 Home 报告](firefly-v0.3.1-icon-fix.md) 是迁入 Flash 前的历史。本次不涉及固件更新，最终复位日志 `build/v03_work/boot-icon-sharpening-left-running.log`。