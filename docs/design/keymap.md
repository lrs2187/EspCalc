# Figma 按键面标、PCB 位号与逻辑角色（2027-01-01 当前稿）

> 状态：**当前 Figma 键面与已绑定的 50 个逻辑角色**。50 个键实例的主标／辅助标均已填写，`src/core/keyboard.py` 的 `KEY_ROLES`、`src/firefly/constants.py` 的 `KeyKind` 与 `src/firefly/platform/espcalc.py` 的 `_ROLE_TO_KIND` 均为 50 项。逻辑角色只表示键的身份；页面消费、SHIFT/ALPHA 层输出和计算器功能另行实现（见第 5 节）。
> 取证：2027-01-01 只读查询 Figma 文件 `EspCalc` → 页面 `Board`（`#0:1`）→ 键盘框 `Keyboard`（`#1:91`）；未修改 Figma 工程。PCB `KEY3`～`KEY52`、`ROW/COL` 的对应沿用 2026-12-19 实物布局比对与[键盘矩阵实测](../testing/keyboard.md)，未改动。
> [文档索引](../README.md) · [输入设计基线](input.md) · [键盘矩阵实测](../testing/keyboard.md) · [Firefly UI 原型](firefly-ui.md) · [布局图原件](../assets/keyboard-pcb-layout.png)
>
> 历史：2026-12-19 首次记录时系统键帽、18 个符号键空位和底行占位均为旧稿；2026-12-31 实体键盘换帽（Back→KEY10、OK→KEY13、设置=KEY7、菜单=KEY9）；2027-01-01 将 Figma 当前稿的全部面标同步入文档与 50 键逻辑映射。旧稿的 `KEY9:back`、`KEY10:ok`、空符号键等描述不再代表当前状态。

## 1. 层语义与抄录约定

`Keyboard` 框内共 **50 个 `PcbButton` 实例**：系统键 12 个、符号键 18 个、主键盘 20 个。

- **Content / 主标**：键面中央的主要字符或图标。`KEY_ROLES` 的角色名取自主标（如 `KEY41:mul`、`KEY51:format`）。
- **ALPHA 内容**：Figma 辅助槽中的 ALPHA 层内容。1～9 数字键的字母组挂在名为 `LT` 的槽，底行 0／./×10■ 的 `X/Y/Z` 挂在名为 `RT2` 的槽；本文按设计语义称 ALPHA，不改写图层名。
- **SHIFT 内容**：其余 `LT` 辅助槽中的符号或功能名，例如 `%`、`Abs`、`nPr`、`nCr`、`π`、`∠`、`i`、`拆解`、`≈`、`e`、`log`、`ln`、反三角等。
- 主标或辅助标只是图例，不等于在所有模式下都输出该内容；`SHIFT`/`ALPHA` 的层选择由消费页面解析。
- 下表按纯文本抄录稿件文字；上下标、斜体等排版以 Figma 为准。`×` 为 U+00D7，`÷` 为 U+00F7，`π` 为 U+03C0，`∠` 为 U+2220，`≈` 为 U+2248；`-` 为 ASCII 连字符，`.` 为 ASCII 句点。

## 2. 当前稿一眼看全

```text
系统键（12；Left / Right 夹在上下两排之间，不是第二排）
上排： [SHIFT ↑ KEY3] [ALPHA T KEY4]  [Up ^ KEY5]   [设置 ⚙ KEY7]  [PageUp ⇈ KEY8]
行间：                        [Left < KEY11] [Right > KEY6]
下排： [菜单 ≡ KEY9]  [返回 ↶ KEY10]  [Down v KEY12]  [确定 ✓ KEY13]  [PageDown ⇊ KEY14]

符号键（18；3 行 × 6 列，主标 | 辅助标）
 [Ans|PreAns KEY15] [VAR KEY16]   [f(x) KEY17]  [目录 KEY18]  [工具 KEY19]  [∫■■■|dx… KEY20]
 [x|° ′ ″ KEY21]   [分数|带分数 KEY22] [√◫|■√■ KEY23] [x■|x-1 KEY24] [x2|log KEY25] [log■□|ln KEY26]
 [(-)|e KEY27]     [sin|sin-1 KEY28] [cos|cos-1 KEY29] [tan|tan-1 KEY30] [(|= KEY31]  [)|, KEY32]

主键盘（20；主标 | 辅助标）
 [7 | 中英 KEY33] [8 | ABC KEY34] [9 | DEF KEY35] [DEL KEY36]      [AC KEY37]
 [4 | GHI KEY38]  [5 | JKL KEY39] [6 | MNO KEY40] [× | % KEY41]    [÷ | Abs KEY42]
 [1 | PQRS KEY43] [2 | TUV KEY44] [3 | WXYZ KEY45] [+ | nPr KEY46]  [- | nCr KEY47]
 [0 | π, X KEY48] [. | ∠, Y KEY49] [×10■ | i, Z KEY50] [格式 | 拆解 KEY51] [EXE | ≈ KEY52]
```

数字键 1～9 的辅标是 ALPHA 字母组（7 为中英切换）；0／./×10■ 同时有 SHIFT 符号与 ALPHA 字母；其余符号副标均属 SHIFT 槽。

## 3. 系统键（12）

Figma `System` 分组（`#1:205`）。上排从左到右为 `KEY3、KEY4、KEY5、KEY7、KEY8`；行间左 `KEY11`、右 `KEY6`；下排 `KEY9、KEY10、KEY12、KEY13、KEY14`。

| Figma 实例 | KEY | 电气 | 位置 `(x,y)` | 主标 / 图标 | 逻辑 role | 当前固件消费 |
| --- | --- | --- | --- | --- | --- | --- |
| `#1:186` | `KEY3` | `ROW_0/COL_0` | `(6,61)` | 实心向上箭头 + `SHIFT` | `shift` | 输入法/文本编辑 Shift 锁存 |
| `#1:92` | `KEY4` | `ROW_0/COL_1` | `(18,61)` | T 形图标 + `ALPHA` | `alpha` | 输入法/文本编辑 Alpha 锁存 |
| `#1:154` | `KEY5` | `ROW_0/COL_2` | `(36,64)` | 单向上折线（Up） | `up` | 焦点/光标/历史向上；计算器浏览上一条历史 |
| `#1:133` | `KEY7` | `ROW_0/COL_4` | `(54,61)` | 齿轮 + `设置` | `settings` | 无页面消费（占位） |
| `#1:140` | `KEY8` | `ROW_0/COL_5` | `(66,64)` | 双向上折线（PageUp） | `page_up` | 文本编辑器整页上滚；计算器光标到最前 |
| `#1:168` | `KEY11` | `ROW_1/COL_2` | `(28,71)` | 向左折线（Left） | `left` | 焦点/光标向左 |
| `#1:175` | `KEY6` | `ROW_0/COL_3` | `(44,71)` | 向右折线（Right） | `right` | 焦点/光标向右 |
| `#1:126` | `KEY9` | `ROW_1/COL_0` | `(6,75)` | 列表图标 + `菜单` | `menu` | 无页面消费（占位） |
| `#1:193` | `KEY10` | `ROW_1/COL_1` | `(18,75)` | 回转箭头 + `返回` | `back` | 导航返回/页面返回处理 |
| `#1:161` | `KEY12` | `ROW_1/COL_3` | `(36,78)` | 单向下折线（Down） | `down` | 焦点/光标/历史向下；计算器浏览下一条历史/恢复草稿 |
| `#1:200` | `KEY13` | `ROW_1/COL_4` | `(54,75)` | 圆圈内对勾 + `确定` | `ok` | 确认/激活 |
| `#1:147` | `KEY14` | `ROW_1/COL_5` | `(66,78)` | 双向下折线（PageDown） | `page_down` | 文本编辑器整页下滚；计算器光标到最后 |

四个方向键与原理图注释 `KEY5 UP / KEY6 RIGHT / KEY11 LEFT / KEY12 DOWN` 一致。

## 4. 符号键（18）与主键盘（20）

符号区 `Symbols`（`#2:65`）为 3 行 × 6 列小号键：x=6,18,30,42,54,66；y=84,93,102。主区 `Main`（`#3:169`）为 4 行 × 5 列大号键：x=5,20,35,50,65；y=111,122,133,144。下表每键精确抄录主标与辅助标（`—` 表示该槽无文字）。

| KEY | 电气 | Figma 实例 | 位置 `(x,y)` | 主标（Content） | 辅助标（槽） | 逻辑 role |
| --- | --- | --- | --- | --- | --- | --- |
| `KEY15` | `ROW_2/COL_0` | `#2:134` | `(6,84)` | `Ans` | `PreAns`（ALPHA） | `ans` |
| `KEY16` | `ROW_2/COL_1` | `#2:133` | `(18,84)` | `VAR` | — | `var` |
| `KEY17` | `ROW_2/COL_2` | `#2:132` | `(30,84)` | `f(x)` | — | `func` |
| `KEY18` | `ROW_2/COL_3` | `#2:131` | `(42,84)` | `目录` | — | `catalog` |
| `KEY19` | `ROW_2/COL_4` | `#2:130` | `(54,84)` | `工具` | — | `tools` |
| `KEY20` | `ROW_2/COL_5` | `#2:129` | `(66,84)` | `∫■■■` | `dx ------■ dy`（SHIFT，积分上下限样式） | `integral` |
| `KEY21` | `ROW_3/COL_0` | `#2:154` | `(6,93)` | `x` | `° ′ ″`（SHIFT） | `x` |
| `KEY22` | `ROW_3/COL_1` | `#2:153` | `(18,93)` | `■ / ■`（分数） | 带分数 `■ ■/■`（SHIFT） | `frac` |
| `KEY23` | `ROW_3/COL_2` | `#2:152` | `(30,93)` | `√■` | `■√■`（SHIFT） | `sqrt` |
| `KEY24` | `ROW_3/COL_3` | `#2:151` | `(42,93)` | `x■` | `x-1`（SHIFT） | `pow` |
| `KEY25` | `ROW_3/COL_4` | `#2:150` | `(54,93)` | `x2` | `log`（SHIFT） | `square` |
| `KEY26` | `ROW_3/COL_5` | `#2:149` | `(66,93)` | `log■□` | `ln`（SHIFT） | `log` |
| `KEY27` | `ROW_4/COL_0` | `#2:68` | `(6,102)` | `(-)` | `e`（SHIFT） | `neg` |
| `KEY28` | `ROW_4/COL_1` | `#2:69` | `(18,102)` | `sin` | `sin-1`（SHIFT） | `sin` |
| `KEY29` | `ROW_4/COL_2` | `#2:70` | `(30,102)` | `cos` | `cos-1`（SHIFT） | `cos` |
| `KEY30` | `ROW_4/COL_3` | `#2:71` | `(42,102)` | `tan` | `tan-1`（SHIFT） | `tan` |
| `KEY31` | `ROW_4/COL_4` | `#2:72` | `(54,102)` | `(` | `=`（SHIFT） | `lparen` |
| `KEY32` | `ROW_4/COL_5` | `#2:73` | `(66,102)` | `)` | `,`（SHIFT） | `rparen` |
| `KEY33` | `ROW_5/COL_0` | `#3:175` | `(5,111)` | `7` | `中英`（ALPHA；语言切换） | `digit7` |
| `KEY34` | `ROW_5/COL_1` | `#3:174` | `(20,111)` | `8` | `ABC`（ALPHA） | `digit8` |
| `KEY35` | `ROW_5/COL_2` | `#3:173` | `(35,111)` | `9` | `DEF`（ALPHA） | `digit9` |
| `KEY36` | `ROW_5/COL_3` | `#3:172` | `(50,111)` | `DEL` | — | `del` |
| `KEY37` | `ROW_5/COL_4` | `#3:171` | `(65,111)` | `AC` | — | `ac` |
| `KEY38` | `ROW_6/COL_0` | `#3:243` | `(5,122)` | `4` | `GHI`（ALPHA） | `digit4` |
| `KEY39` | `ROW_6/COL_1` | `#3:242` | `(20,122)` | `5` | `JKL`（ALPHA） | `digit5` |
| `KEY40` | `ROW_6/COL_2` | `#3:241` | `(35,122)` | `6` | `MNO`（ALPHA） | `digit6` |
| `KEY41` | `ROW_6/COL_3` | `#3:240` | `(50,122)` | `×` | `%`（SHIFT） | `mul` |
| `KEY42` | `ROW_6/COL_4` | `#3:239` | `(65,122)` | `÷` | `Abs`（SHIFT） | `div` |
| `KEY43` | `ROW_7/COL_0` | `#3:209` | `(5,133)` | `1` | `PQRS`（ALPHA） | `digit1` |
| `KEY44` | `ROW_7/COL_1` | `#3:208` | `(20,133)` | `2` | `TUV`（ALPHA） | `digit2` |
| `KEY45` | `ROW_7/COL_2` | `#3:207` | `(35,133)` | `3` | `WXYZ`（ALPHA） | `digit3` |
| `KEY46` | `ROW_7/COL_3` | `#3:206` | `(50,133)` | `+` | `nPr`（SHIFT） | `add` |
| `KEY47` | `ROW_7/COL_4` | `#3:205` | `(65,133)` | `-` | `nCr`（SHIFT） | `sub` |
| `KEY48` | `ROW_8/COL_0` | `#2:107` | `(5,144)` | `0` | `π`（SHIFT）；`X`（ALPHA） | `digit0` |
| `KEY49` | `ROW_8/COL_1` | `#2:112` | `(20,144)` | `.` | `∠`（SHIFT）；`Y`（ALPHA） | `dot` |
| `KEY50` | `ROW_8/COL_2` | `#2:116` | `(35,144)` | `×10■` | `i`（SHIFT）；`Z`（ALPHA） | `exp10` |
| `KEY51` | `ROW_8/COL_3` | `#2:120` | `(50,144)` | `格式` | `拆解`（SHIFT） | `format` |
| `KEY52` | `ROW_8/COL_4` | `#2:124` | `(65,144)` | `EXE` | `≈`（SHIFT） | `exe` |

## 5. 逻辑角色与实现边界（2027-01-01）

- **50/50 已绑定**：`KEY3`～`KEY52` 全部在 `src/core/keyboard.py` 的 `KEY_ROLES` 中有唯一角色；`HOME_LOGICAL_KEYS` 是这 50 个角色的恒等映射；`KeyKind` 有 50 个同名常量，`EspCalcKeyboard._ROLE_TO_KIND` 为 50 项一一对应。`Row/Col` GPIO、去抖、单键锁存逻辑未改。
- **角色取主标**：各键的 ALPHA/SHIFT 图例不改写基础角色。例如 `KEY48` 即使 ALPHA 图例是 `X`，其 role 仍是 `digit0`；`KEY41` 的 SHIFT `%`、`KEY46/47` 的 `nPr/nCr`、`KEY51` 的 `拆解` 等副标行为尚未实现。
- **ALPHA 下 `X`/`Y`/`Z`**：2027-01-01 用户确认 `KEY48/49/50` 的 ALPHA 图例是变量。当前固定角色仍为 `digit0/dot/exp10`，变量系统与 ALPHA 层输出尚未实现。
- **页面消费**：现有输入法/文本编辑只消费 `shift/alpha/方向键/翻页键/del/ac/digit*/ok/exe/back` 等原有语义；导航消费 `back` 等。新增的计算器页面（`src/views/calculator.py`，2027-01-01 第一版）消费 `digit0..9/dot/add/sub/mul/div/neg/lparen/rparen/ans/del/ac/left/right/page_up/page_down/up/down/exe/ok`；其中 `page_up/page_down` 通过页面的 `handle_page_key` 钩子接管到首/尾，其余页面未实现该钩子时仍按原 4 次方向键处理。`shift/alpha/settings/menu/var/func/catalog/tools/integral/x/frac/sqrt/pow/square/log/sin/cos/tan/exp10/format` 在计算器中仍为占位（忽略且不改变状态）；不消费该角色的页面会忽略它，不存在按角色名猜测输出的行为。
- **输入法相关**：ALPHA 多击字母组按稿件：`1 PQRS / 2 TUV / 3 WXYZ / 4 GHI / 5 JKL / 6 MNO / 8 ABC / 9 DEF`；`KEY33`（主键盘 7）在 ALPHA 下切换中/英文，不是字母；`0` 仍直出数字。详见 [输入设计](input.md) 与 [Firefly UI](firefly-ui.md)。
- **未实现**：SHIFT/ALPHA 符号副标（`%`、`Abs`、`nPr`、`nCr`、`π`、`∠`、`i`、`e`、反三角、`log/ln`、`拆解`、`≈`、`=`、`,` 等）、变量 `X/Y/Z`、长按/连发/组合键、设置页与菜单页入口动作，以及计算器的科学函数/幂/变量/MathIO（第一版线性四则运算见 [计算核心](calc-core.md)）。`KEY7`（设置）与 `KEY9`（菜单）已绑定角色，但没有页面按键消费，仍是占位。

## 6. 取证来源与更新记录

- 2027-01-01：第一版计算器 `CalculatorView` 按 Figma `CalculatorView` `#56:632` 实现，消费上述线性内核主标键；`handle_page_key` 使 PageUp/PageDown 在计算器内到首/尾，其余页面保持 4 次方向键语义。状态栏 HasUp/HasDown 在不可用时 38% 不透明度。
- 2027-01-01：只读节点查询 `Keyboard` `#1:91` 下全部 50 个 `INSTANCE` 的 ID、绝对包围盒、`Content/LT/RT/RT2` 槽及 TEXT 原文。当前稿 50 键均有主标；Figma 节点本身没有 `KEYn` 或电气字段。
- 2026-12-19：用户提供带 `KEY3`～`KEY52` 位号的 PCB 布局图（保全为 [keyboard-pcb-layout.png](../assets/keyboard-pcb-layout.png)，526×706，SHA-256 `56f1e3ab8f8491f8f1e18ad8a6a5a469681513ac3f9258d8bb43e8aebcc91a43`）；将布局按键中心归一化到 Figma 72×96 坐标后作最近邻匹配，50 个最佳匹配互不重复、最大距离 4.52 单位；再与 LCEDA 网表 `KEYn→ROW/COL` 及原理图方向键注释交叉核对。
- 电气矩阵：`ROW_0..8` 对应 GPIO `(10,11,12,13,14,21,47,1,41)`，`COL_0..5` 对应 `(38,39,40,42,15,46)`；`KEY1` RESET、`KEY2` BOOT 不扫描；`ROW_5..8` 的 `COL_5` 四个交叉点无开关。
- 注意电气行与外观排不同：`ROW_0` 含上排 `KEY3/4/5/7/8` 与行间右 `KEY6`；`ROW_1` 含行间左 `KEY11` 与下排 `KEY9/10/12/13/14`。`KEY6`、`KEY11` 夹在上下排之间，不能按 `KEYn` 序当一排。
- 分组：`System` `#1:205`（12 实例）、`Symbols` `#2:65`（18 实例，3 个行组）、`Main` `#3:169`（20 实例，4 个行组）；均由 `PcbButton` 组件集 `#1:59` 实例化。Figma 改动后请重新同步本表。
