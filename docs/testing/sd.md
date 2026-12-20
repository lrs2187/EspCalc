# microSD 实测：TF-01A

> 实测日期：2026-12-19 · 板卡：EspCalc（ESP32-S3-WROOM-1-N16R8） · 板端：MicroPython v1.29.0-dirty
> 自检脚本：[`tests/test_sd.py`](../../tests/test_sd.py) · [实测总览](README.md) · [文档索引](../README.md) · [项目概述](../../README.md)

## 硬件连接

- 使用 `machine.SDCard(slot=2, width=1, ...)`，即 SPI3 的 SD 专用通道；CS=IO9、MISO=IO48、MOSI=IO6、SCK=IO18。`slot=2` 与 SD 的 CMD/CLK/DAT0 引脚映射一致，不是 SDMMC 的 slot 0/1。

## 实测结果与经验

- 400 kHz 初始化成功：`info()` 返回 `(3904897024, 512)`，即逻辑容量 3,904,897,024 字节、扇区 512 字节。`statvfs` 块大小 4096、共 951,226 块、开始时空闲 951,221 块（FAT 文件系统层约 3.9 GB）。
- 挂载根目录原有 `System Volume Information` 与 `hello.txt`；测试没有改动它们。只新建自己的 `espcalc_sd_selftest.bin`，测试末删除。
- 在 4 MHz 下写入 65,536 字节的确定性测试数据，关闭文件后 `os.umount`、`sd.deinit()`、释放旧对象；用新的 `SDCard` 对象重挂，再读取 65,536 字节与原数据逐字节比较相等。两次实跑写入约 65–71 KiB/s、读取约 242 KiB/s（包含文件系统开销，不是裸 SPI 极限）。
- **关键发现：同一总线要重新创建 `SDCard` 前，必须显式 `sd.deinit()` 并让旧对象被回收。** 仅卸载文件系统并把变量置 `None`，实测再次构造会报 `OSError: (-259, ESP_ERR_INVALID_STATE)`；加入显式 `deinit()` 后重初始化成功。自检脚本已包含该清理。

## 边界

- 本次只证明 4 MHz 自检通过，未测 10/20/40 MHz 上限、插拔卡、热插拔、损坏/写保护卡，也未对整卡容量做遍历校验。
