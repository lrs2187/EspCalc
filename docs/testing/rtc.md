# RTC 实测：PCF8563

> 实测日期：2026-12-19 · 板卡：EspCalc（ESP32-S3-WROOM-1-N16R8） · 板端：MicroPython v1.29.0-dirty
> 自检脚本：[`tests/test_rtc.py`](../../tests/test_rtc.py) · [实测总览](README.md) · [文档索引](../README.md) · [项目概述](../../README.md)

## 连接与有效日历走时

连接：I2C0，100 kHz，SDA=IO4、SCL=IO5，PCF8563 的 7 位地址 `0x51`。U4 的 pin8 接 RTC 供电、pin4 接 GND、pin5=SDA、pin6=SCL；R1/R2 为 4.7 kΩ 上拉到 3V3。最终 `tests/test_rtc.py` 在有效日历上的实跑输出：

```text
RTC_TEST PCF8563 address=0x51 SDA=IO4 SCL=IO5
RTC_IDLE sda=1 scl=1 internal_pullups=1
RTC_SCAN found=['0x51']
RTC_REGS 00 00 26 35 12 19 26 32 26
RTC_STATUS status1=0x00 status2=0x00 stop=0 voltage_low=0
RTC_TIME_BEFORE year=26 century_bit=0 month=12 day=19 weekday=6 time=12:35:26
RTC_TIME_AFTER  year=26 century_bit=0 month=12 day=19 weekday=6 time=12:35:28
RTC_TICK host_ms=2300 rtc_delta_s=2
RESULT PASS RTC_ACK_READ_TIME_STILL_TICKING delta_s=2
```

主机命令退出码 0。正式脚本包括总线扫描、9 个寄存器读取、状态检查、读时/等待 2.3 秒/再读时和秒差检查。

## 从无 ACK 到通信恢复

- 早期正式脚本多次为 `RTC_SCAN found=[]`、`RESULT FAIL RTC_NO_ACK`，期间调整频率、切换总线实例及交换 SDA/SCL 引脚均无效。供电、接地和上拉电压最初都没有提供明确故障证据。
- 后来用户目视发现 U4 相邻 pin5/pin6 疑似连锡（一度也怀疑 pin3/pin4）。I2C 空闲时两线被外部上拉为高，不能证明没有短接；只把 SCL 拉低时 SDA 也被拖低，反向亦然。这解释了“空闲两脚都高、地址却完全无 ACK”。用户随后实际清理焊桥。
- 返修后双向独立性诊断全部通过：空闲高阻 `sda=1 scl=1`；只拉低 SCL 时 `sda_read=1`；只拉低 SDA 时 `scl_read=1`；释放恢复 `RTC_LINES_SEPARATED`。随即 `scan()` 首次找到 `'0x51'`。这确认根因是相邻引脚桥连；没有证据表明控制器、地址或 4.7 kΩ 上拉设计有错。
- 这个排查说明：静态测到上拉高电平不能排除总线短接，双向拉低独立性测试能区分。相关临时诊断脚本均已清理，正式自检不依赖它们。

## 掉电后的未初始化状态与自动处理

- 总线恢复后，最初原始寄存器为 `08 80 97 94 90 B7 96 89 DE`，`stop=0 voltage_low=1`（秒寄存器 bit7=VL=1），其中日/年字段不是有效 BCD，初版测试解读时抛 `ValueError: invalid RTC BCD/time`。这不是 I2C 丢包或地址问题；本板没有备用电池，主电源移除后 RTC 数据不可信。
- 正式 `tests/test_rtc.py` 已改好：先按 PCF8563 字段掩码去除非数据位并逐位校验 BCD（每个 nibble≤9，再做日历范围检查）。秒 `&0x7F`、分 `&0x7F`、时 `&0x3F`、日 `&0x3F`、周 `&0x07`、月 `&0x1F`、世纪取月寄存器 bit7、年原值。不能拿原始字节与期望值直接全等比较。
- 若 VL=1 或解码判定 BCD 无效，脚本将 reg0x00 清为 0，向 reg0x02 起写 7 个字节，把诊断时间设为 **2026-12-19 12:34:56，weekday=6**，再读 9 个寄存器并按掩码解码校验完全等于目标，随后进入走时测试。该操作会清除 VL/STOP，重新启动时钟。若原本已有有效日历，脚本保留它，不清日历；仅当 STOP 被置位时清 STOP 令时钟运行。
- 硬件实跑初始化后的读回：`RTC_REGS_AFTER_INIT 00 40 56 34 52 59 56 52 26`，`stop=0 voltage_low=0`；其中部分未用位读回非零，但按上述掩码解码为 `year=26 month=12 day=19 weekday=6 time=12:34:56`，肉眼可见秒随后正常进位并走时。

为验证更新后脚本的自动初始化分支，诊断时用一次性脚本故意把日期寄存器写成无效 `0x37`（VL=0），再运行正式自检。关键输出：

```text
RTC_REGS 00 40 52 36 52 77 56 52 26
RTC_STATUS status1=0x00 status2=0x40 stop=0 voltage_low=0
RTC_INIT_NEEDED voltage_low=0 invalid_bcd=1
RTC_REGS_AFTER_INIT 00 40 56 34 52 59 56 52 26
RTC_STATUS_AFTER_INIT stop=0 voltage_low=0
RTC_INITIALIZED year=26 century_bit=0 month=12 day=19 weekday=6 time=12:34:56
RTC_TIME_BEFORE year=26 century_bit=0 month=12 day=19 weekday=6 time=12:34:56
RTC_TIME_AFTER  year=26 century_bit=0 month=12 day=19 weekday=6 time=12:34:58
RTC_TICK host_ms=2300 rtc_delta_s=2
RESULT PASS RTC_ACK_READ_TIME_STILL_TICKING delta_s=2
```

随后在脚本自动设置的有效日历上再次运行也通过（就是前面 12:35:26→12:35:28 的结果）。真实的 VL=1 冷态在第一次手动初始化前已实际读到；更新后脚本的无效 BCD 自动初始化分支已经硬件实跑，VL=1 触发分支采用同一套写入/回读/走时操作。一次性注入脚本已删除，正式自检无需任何外部预初始化。

## 边界

诊断时间不是联网校时，只是确定且可解码的固定测试时间；有效日历会被保留，所以本次重跑看到的是先前诊断时间继续走时。未测30.7 ppm级别的晶振精度、长期漂移、备用电池保持能力或整月进位；本次只证明通信、读写、BCD解码、秒/分进位与恢复后走时。没有备用电池时断电后再次运行自检会自动回到固定诊断时间。

## 供界面读取的 24 小时解码（后续集成）

- [Firefly UI](../design/firefly-ui.md) 的板端入口另用只读驱动 [`src/core/rtc.py`](../../src/core/rtc.py) 读同样 9 个寄存器，生成 `RTCReading` 并经 `.hhmm()` 注入状态栏；它不清 STOP/VL、不写时钟，也不拥有刷新循环。主循环每 250 ms 读取：读取成功还提供 RTC 秒，偶秒显示冒号、奇秒隐藏；当前新 StatusBar 按 Figma 使用紧凑 regular14 时钟，只重绘右侧 `STATUS_CLOCK_REGION_X=272` 起的 48×24 时钟窗；分钟变更时同步更新视图并刷新该窗，直到方向键导航才整帧重绘。当前版本于 2026-12-20 已上传实板，但板载 RTC VL 仍使实读走 `--:--` fallback，只验证了该窗的原生显/隐与 fallback 黄金，未复验运行中实时闪烁/分钟更新；见 [Firefly UI §7.7](../design/firefly-ui.md#statusbar-theme-current)。
- 后续实机多次读到 `00 40 50 31 57 59 56 52 26` 一类形态，秒字段从 0x50 递增，字段有效位分别是 17 时 31 分 50 秒，但部分字段外保留位为 1。只读驱动取秒/分 `&0x7F`、时 `&0x3F`、日 `&0x3F`、周 `&0x07`、月 `&0x1F`，仍校验 BCD nibble 与日历范围；**当前只解释 24 小时布局**，不把 bit6 自动转换成 12 小时，也不凭字段外位宣称总线或芯片异常。小时低字段非法（例如 `0x40|0x24`）仍判无效。宿主机的 7 项解码测试包含该实机样例与非法值，不替代真实 I2C 测试。
- 最终加宽时分间距的动态版本实际软复位自动启动：Splash 后通过该驱动读到 17:52:04，屏幕以 `17 : 52` 分组，随后每秒只切换冒号；不输入约一分钟后自动更新为 17:53:00，同时日志仍为 `source=rtc colon=1`。**v0.1.0 历史实板结果**：当时 native 原语渲染版的时钟显/隐 48×20 窗口与 Home 等五个 RGB565 黄金哈希均与主机一致，原始时序和哈希见 [Firefly UI §7.2](../design/firefly-ui.md#verification)。这些实板证据属于 v0.1.0，不属于 v0.2 native 布局/渲染重构。**v0.2 板端结果（2026-12-19 晚）**：真实 MicroPython 的固定 17:35 时钟显/隐 48×20 帧哈希均与主机一致，板载渲染中位数为 0.787 ms；但当前自动启动实读 RTC 因 VL=1 进入 `--:--` fallback，没有在 v0.2 上复验由真实 RTC 秒驱动的冒号闪烁、分钟更新或显示提交耗时，见[上板记录](firefly-v0.2-onboard.md)。更早的紧凑字距原型曾显示 17:34→17:35，得到历史哈希 `d9e4c32b574fc4dc27d5c98c2c182f0f42f892378f26e2f36cc392b466fa357e`，该值不属于当前版式。随后独立重跑正式 `tests/test_rtc.py` 仍 PASS。时间是之前测试保留下来的有效日历，不是联网校时；读取失败时 UI 降级显示紧凑的 `--:--`（当前 regular14 右对齐；早期快照曾为 `-- : --`），没有日期、时区、校准或长期漂移结论。
