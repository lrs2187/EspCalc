# ESP32-S3-WROOM-1-N16R8（U2）引脚图

> 依据所给引脚图整理，并用 LCEDA 当前原理图网表逐脚核对。相关：[硬件组成](board.md) · [文档索引](../README.md)

说明：

- 物理引脚号不是 GPIO 编号；脚名中的 IOx 即 GPIOx。
- × 表示悬空（NC，原图打叉，网表中无连接网络）。
- 41 脚为模组底部 GND 散热焊盘。
- 模组型号：ESP32-S3-WROOM-1-N16R8。

## 一、引脚排列图

左侧：网络名 / 脚号 / 脚名；右侧：脚号 / 脚名 / 网络名。

```text
                       ┌───── GND 41 ─────┐
GND          1  GND  ──┤                  ├── 40  GND   GND
3V3          2  3V3  ──┤                  ├── 39  IO1   ROW_7
RESET        3  EN   ──┤                  ├── 38  IO2   BAT_ADC
RTC_SDA      4  IO4  ──┤                  ├── 37  TXD0  TXD0
RTC_SCL      5  IO5  ──┤                  ├── 36  RXD0  RXD0
TFT_MOSI     6  IO6  ──┤                  ├── 35  IO42  COL_3
TFT_RST      7  IO7  ──┤                  ├── 34  IO41  ROW_8
COL_4        8  IO15 ──┤                  ├── 33  IO40  COL_2
TFT_CS       9  IO16 ──┤                  ├── 32  IO39  COL_1
TFT_DC      10  IO17 ──┤                  ├── 31  IO38  COL_0
TFT_SCK     11  IO18 ──┤                  ├── 30  IO37  ×
TFT_BLK     12  IO8  ──┤                  ├── 29  IO36  ×
USB_DN      13  IO19 ──┤                  ├── 28  IO35  ×
USB_DP      14  IO20 ──┤                  ├── 27  IO0   BOOT
                       └──────────────────┘

底部（自左向右：15 → 26）
        15       16       17       18       19       20       21       22       23       24       25       26
        IO3      IO46     IO9      IO10     IO11     IO12     IO13     IO14     IO21     IO47     IO48     IO45
        NC       COL_5    SD_CS    ROW_0    ROW_1    ROW_2    ROW_3    ROW_4    ROW_5    ROW_6    SD_MISO  NC

```

（左侧 1–14 自上而下；底部 15–26 自左向右；右侧 40–27 自上而下。）

## 二、按物理引脚号速查

| 物理引脚 | 模组脚名 | 原理图网络/状态 | 备注 |
|---------:|----------|-----------------|------|
|  1 | GND  | GND | |
|  2 | 3V3  | 3V3 | 去耦 C18 10uF、C17 100nF |
|  3 | EN   | RESET | |
|  4 | IO4  | RTC_SDA | |
|  5 | IO5  | RTC_SCL | |
|  6 | IO6  | TFT_MOSI | |
|  7 | IO7  | TFT_RST | |
|  8 | IO15 | COL_4 | |
|  9 | IO16 | TFT_CS | |
| 10 | IO17 | TFT_DC | |
| 11 | IO18 | TFT_SCK | |
| 12 | IO8  | TFT_BLK | |
| 13 | IO19 | USB_DN | |
| 14 | IO20 | USB_DP | |
| 15 | IO3  | NC（×，悬空） | |
| 16 | IO46 | COL_5 | |
| 17 | IO9  | SD_CS | |
| 18 | IO10 | ROW_0 | |
| 19 | IO11 | ROW_1 | |
| 20 | IO12 | ROW_2 | |
| 21 | IO13 | ROW_3 | |
| 22 | IO14 | ROW_4 | |
| 23 | IO21 | ROW_5 | |
| 24 | IO47 | ROW_6 | |
| 25 | IO48 | SD_MISO | |
| 26 | IO45 | NC（×，悬空） | |
| 27 | IO0  | BOOT | |
| 28 | IO35 | NC（×，悬空） | |
| 29 | IO36 | NC（×，悬空） | |
| 30 | IO37 | NC（×，悬空） | |
| 31 | IO38 | COL_0 | |
| 32 | IO39 | COL_1 | |
| 33 | IO40 | COL_2 | |
| 34 | IO41 | ROW_8 | |
| 35 | IO42 | COL_3 | |
| 36 | RXD0 | RXD0 | |
| 37 | TXD0 | TXD0 | |
| 38 | IO2  | BAT_ADC | |
| 39 | IO1  | ROW_7 | |
| 40 | GND  | GND | |
| 41 | GND  | GND | 底部 GND 散热焊盘（EPAD） |

## 三、按功能归类

以下按原理图网络与已验证的固件角色归类；具体固件实现/实测状态见[外设实测总览](../testing/README.md)。

```text
供电/地/复位
  3V3 = 2 脚（3V3）
  GND = 1、40、41 脚
  RESET = 3 脚（EN）
  3V3 对 GND 并联去耦电容：C18 10uF、C17 100nF

启动、USB、串口与电池检测
  BOOT = 27 脚（IO0）
  USB_DN = 13 脚（IO19）；USB_DP = 14 脚（IO20）
  TXD0 = 37 脚（TXD0）；RXD0 = 36 脚（RXD0）
  BAT_ADC = 38 脚（IO2）

RTC（I2C）
  RTC_SDA = 4 脚（IO4）；RTC_SCL = 5 脚（IO5）

TFT
  TFT_MOSI = 6 脚（IO6）
  TFT_RST  = 7 脚（IO7）
  TFT_CS   = 9 脚（IO16）
  TFT_DC   = 10 脚（IO17）
  TFT_SCK  = 11 脚（IO18）
  TFT_BLK  = 12 脚（IO8）

SD 卡
  SD_CS   = 17 脚（IO9）
  SD_MISO = 25 脚（IO48）
  注：SD 的 SCK/MOSI 未单独起网络名；原理图网表与硬件文档确认，SD 与屏幕共用 TFT_SCK/TFT_MOSI。

键盘矩阵
  COL_0 = 31 脚（IO38）；COL_1 = 32 脚（IO39）；COL_2 = 33 脚（IO40）
  COL_3 = 35 脚（IO42）；COL_4 = 8 脚（IO15）；COL_5 = 16 脚（IO46）
  ROW_0 = 18 脚（IO10）；ROW_1 = 19 脚（IO11）；ROW_2 = 20 脚（IO12）
  ROW_3 = 21 脚（IO13）；ROW_4 = 22 脚（IO14）；ROW_5 = 23 脚（IO21）
  ROW_6 = 24 脚（IO47）；ROW_7 = 39 脚（IO1）；ROW_8 = 34 脚（IO41）

悬空（NC，共 5 个）
  15 脚 IO3、26 脚 IO45、28 脚 IO35、29 脚 IO36、30 脚 IO37
```

---

相关：[硬件组成](board.md) · [外设实测总览](../testing/README.md) · [文档索引](../README.md) · [返回项目概述](../../README.md)
