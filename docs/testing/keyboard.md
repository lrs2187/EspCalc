# 键盘矩阵实测：9×6，50 键

> 实测日期：2026-12-19 · 板卡：EspCalc（ESP32-S3-WROOM-1-N16R8） · 板端：MicroPython v1.29.0-dirty
> 自检脚本：[`tests/test_keyboard.py`](../../tests/test_keyboard.py) · [实测总览](README.md) · [文档索引](../README.md) · [项目概述](../../README.md)

连接由[引脚图与速查](../hardware/pinout.md)和 LCEDA 原理图网表双方核对。行 `ROW_0`…`ROW_8` 分别接 IO10、IO11、IO12、IO13、IO14、IO21、IO47、IO1、IO41；列 `COL_0`…`COL_5` 分别接 IO38、IO39、IO40、IO42、IO15、IO46。GPIO46 是输入型引脚，只作为列输入；电池 ADC（IO2）和电源电路全程未触碰。

LCEDA 网表位号与扫描脚本的编码完全一致：**KEY1=RESET、KEY2=BOOT**（均接 GND 到各自复位线），其余 **KEY3…KEY52 是 50 个矩阵键**。矩阵物理上是 9×6=54 格，但 `ROW_5`…`ROW_8` 的 `COL_5` 四处不装开关，因此正好 50 键：

| 行（GPIO） | COL_0 (38) | COL_1 (39) | COL_2 (40) | COL_3 (42) | COL_4 (15) | COL_5 (46) |
| --- | --- | --- | --- | --- | --- | --- |
| ROW_0 (10) | KEY3 | KEY4 | KEY5 UP | KEY6 RIGHT | KEY7 | KEY8 |
| ROW_1 (11) | KEY9 | KEY10 | KEY11 LEFT | KEY12 DOWN | KEY13 | KEY14 |
| ROW_2 (12) | KEY15 | KEY16 | KEY17 | KEY18 | KEY19 | KEY20 |
| ROW_3 (13) | KEY21 | KEY22 | KEY23 | KEY24 | KEY25 | KEY26 |
| ROW_4 (14) | KEY27 | KEY28 | KEY29 | KEY30 | KEY31 | KEY32 |
| ROW_5 (21) | KEY33 | KEY34 | KEY35 | KEY36 | KEY37 | — |
| ROW_6 (47) | KEY38 | KEY39 | KEY40 | KEY41 | KEY42 | — |
| ROW_7 (1) | KEY43 | KEY44 | KEY45 | KEY46 | KEY47 | — |
| ROW_8 (41) | KEY48 | KEY49 | KEY50 | KEY51 | KEY52 | — |

表中 UP/RIGHT/LEFT/DOWN 是原理图已有 Comment；其他 Comment 为空，不代表最终逻辑键码分配。

## 扫描方法与判读

- `test_keyboard.py` 是板端自包含的 MicroPython 脚本，由 `board_runner.py` 通过 USB raw REPL 执行，不向板载文件系统写文件。开始把 9 行、6 列全部设为输入上拉，要求空闲全为 1；随后逐行把当前行输出拉低、等 100 µs、读取 6 列哪些为 0，并立即把该行恢复为输入上拉。每次只驱动一行，GPIO46 从不驱动。
- 先做 100 次空载完整扫描，必须 54 位全 0，同时记录每轮耗时。之后进入交互窗口，一次按一个键，按下和松开都要跨过 25 ms 连续稳定判定，才打印 `KEY_DOWN` / `KEY_UP`。每行输出含原理图 `KEYx`、`ROW_r/COL_c` 和两个 GPIO。
- 捕获默认 `CAPTURE_MS=120000`。若同一轮已经看到全部 50 个键且最后稳定状态为松开，会提前结束；窗口内一个键也没按会打印 `RESULT FAIL KEYBOARD_NO_KEY_PRESSES` 并返回 1。`RESULT PASS KEYBOARD_SCAN_OBSERVED` 只表示本轮有合法按键检出；必须同时读 `KEYBOARD_COVERAGE`、`KEYBOARD_MISSING_KEYS` 和 `KEYBOARD_CELL_COUNTS`，部分覆盖时 `full_50_key_coverage=0`，不能把退出码 0 当作 50 键全覆盖。
- 脚本是裸矩阵扫描与基础去抖，不包含逻辑键码映射、长按/连发、多键冲突策略或正式事件层。没有二极管，同时按多键可能鬼影，本次全部为单键依次测试。

## 实跑结果（2026-12-19）

多轮正式实跑的空闲基准一致：9 行和 6 列全为 1，`KEYBOARD_IDLE_SCANS n=100 nonzero=0 clear=1`；典型平均每轮 **1.888–1.914 ms**，最慢一次 **3.053–3.143 ms**（不同轮次波动），低于 5–10 ms 的扫描预算。每个捕获轮结束都为 `KEYBOARD_CAPTURE_END stable=0`，没有残留按住状态。

| 轮次 | 实际操作 | 实跑结果 |
| --- | --- | --- |
| 启动前空扫 | 无按键 30 秒捕获 | 0 次按下，按设计返回 `FAIL KEYBOARD_NO_KEY_PRESSES`；空闲 100 次空扫无假触发。 |
| 原始行列测试 | 依次触碰 3 组 | 检出 `ROW_0/COL_0`、`ROW_4/COL_1`、`ROW_8/COL_4`，各 1 次；回查网表分别是 KEY3、KEY28、KEY52。 |
| 按位号测试 | KEY5、KEY12、KEY19、KEY26、KEY27、KEY34、KEY40、KEY46 | 8 个唯一键全部命中，分别对应 (0,2)、(1,3)、(2,4)、(3,5)、(4,0)、(5,1)、(6,2)、(7,3)；KEY5 快速连续两次，合计 9 次，无错误行列。加上上轮已覆盖全部 9 行 6 列。 |
| 长窗口覆盖 | 依次按其余键 | 本轮 42 个唯一键、44 次按下，`stable=0`；KEY45 出现 3 次，其余均 1 次。本轮未出现 KEY21、23、24、33、43、49（其中 KEY19、KEY27 已在前轮实测），合并前几轮为 44/50。 |
| 定向复测 6 键 | KEY21、KEY23、KEY24、KEY33、KEY43、KEY49，稍按实约 0.2–0.3 秒 | **6 个全部检出**：21→(3,0)、23→(3,2)、24→(3,3)、33→(5,0)、43→(7,0)、49→(8,1)。本轮 6 个唯一键、8 次按下（KEY43、KEY49 各 2 次），`stable=0`。 |

合并所有轮次，**KEY3…KEY52 每一个都至少实测到一次按下和对应松开，覆盖 50/50 键**；无按键落在未装开关的四个格子上。这里的 50/50 是多个捕获轮次的并集，不是单次不间断 50 键遍历：脚本每次运行重新计数，本次没有一轮单独凑满 50 个后触发提前结束。最后六个键第一次长窗口未出现，稍用力并延长按压后全部正常；不能据此判定是漏按、接触时间不够还是接触电阻，但复测时行列稳定、松开正常，没有证据表明六条键路径断开。

典型输出（首轮两个键；`KEY_DOWN` 到 `KEY_UP` 的间隔包括实际按住时间及去抖）：

```text
KEYBOARD_IDLE_SCANS n=100 nonzero=0 clear=1
KEYBOARD_SCAN_TIME avg_us=1914 worst_us=3143
KEY_DOWN t_ms=3918 KEY3 ROW_0/COL_0(row_gpio=10,col_gpio=38)
KEY_UP t_ms=4322 KEY3 ROW_0/COL_0(row_gpio=10,col_gpio=38)
KEY_DOWN t_ms=5240 KEY4 ROW_0/COL_1(row_gpio=10,col_gpio=39)
KEY_UP t_ms=5559 KEY4 ROW_0/COL_1(row_gpio=10,col_gpio=39)
KEYBOARD_COVERAGE observed_unique_cells=42 of_54 observed_keys=42 of_50 total_presses=44 full_50_key_coverage=0
RESULT PASS KEYBOARD_SCAN_OBSERVED observed_unique_cells=42 total_presses=44
```

## 边界

50 键只在单键、逐次按下并正常松开的条件下验证；未验证同时按键、鬼影、按键寿命、接触电阻、极短轻触、抖动统计或上电时按住不放。已确认全部 GPIO 行列、基础 25 ms 去抖、50 个键位号和松键恢复，可进入逻辑键盘/事件层设计。
