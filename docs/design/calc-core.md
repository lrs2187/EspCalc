# 计算核心（线性模式）

`src/calc/` 是与 Firefly/UI 无关的纯 Python 计算内核，可在主机 CPython 和 MicroPython 上运行。当前范围是线性表达式：`+ - × ÷`、括号、一元正负号、`Ans`；精度为 IEEE-754 double，显示按 16 位有效数字。MathIO 是后续前端，计划复用同一套原子、AST、求值器和格式化器；核心不依赖界面。

## 分层

```
atoms.py     表达式原子列表（数字每一位、小数点、运算符、括号、Ans）
editor.py    原子编辑规则与光标（不做语法检查）
parser.py    tokenize -> AST，节点记录原子下标区间
evaluator.py AST 求值
formatting.py 结果格式化
session.py   EDIT/RESULT 状态机、Ans、历史
```

解析在 EXE 时才发生；编辑中的缓冲区可以暂时不合法。`parser` 不边解析边求值，因此将来 MathIO 盒子编辑器可以生成同一份 AST/原子列表。

## Calculator 接入 API（`src/calc/session.py`）

- 属性：`text`（表达式字符串）、`cursor`（原子下标，0..len）、`mode`（`MODE_EDIT`/`MODE_RESULT`）、`ans`（最近一次成功结果，初始 `None`）、`result_text`（结果或错误文案，`None` 表示无输出）、`error`（`CalcError` 或 `None`）、`history`（`HistoryEntry` 列表，最新在末尾）。
- 输入：`insert_digit(ch)`、`insert_dot()`、`insert_operator(op)`、`insert_lparen()`、`insert_rparen()`、`backspace()`。
- 光标：`move_left()`、`move_right()`、`home()`、`end()`。
- 求值：`evaluate()`，成功返回 float 并进入 `RESULT`；失败返回 `None`，表达式保留、进入 `EDIT`、`error` 带错误原子位置、`result_text` 为中文错误文案。`RESULT` 下再次 `evaluate()` 直接返回当前结果且不重复记历史。
- 清空：`clear()`（AC）清缓冲、输出和历史浏览状态，保留 `ans` 与 `history`。
- 历史：`history_prev()`（↑）、`history_next()`（↓），返回 `bool` 表示是否移动成功。浏览时显示历史表达式并可直接继续编辑；未编辑的当前缓冲区作为草稿，向下越过最新一条时恢复。任何实际编辑、求值或 `clear()` 结束浏览，纯光标移动不会。

`HistoryEntry.atoms` 是成功求值时的原子元组快照（不可变），`.value` 为结果，`.text` 为表达式文本。将来 MathIO 回显可直接读取原子。

## 编辑规则（`editor.py`）

- 每个数字位、小数点、运算符、括号各是一个原子；`Ans` 是单个原子。
- 数字/`.`/括号在光标处插入。起始或运算符后按 `.` 自动插入 `0.`；同一数字内只允许一个小数点（当前光标所在数字左右连续数字中已有 `.` 则忽略）。
- 二元运算符在光标处插入：按 `+ × ÷` 时若光标左侧是运算符，会整段替换左侧连续运算符；按 `-` 时左邻已是 `-` 忽略，否则插入，因此 `-` 可作为一元负号（如 `2×-3`）。`insert_operator` 只应传 `OPERATORS` 中的符号。
- `backspace()`（DEL）删除光标左侧一个原子。
- 取消/回退键位：`←/→` 按原子移动；`home/end` 对应 PageUp/PageDown 到首尾。

## 结果态（RESULT）转换（`session.py`）

- 数字/`.`/`(`：开始新表达式（清空缓冲与输出，`ans` 保留）；`)` 同样开新表达式。
- 运算符：以 `Ans` 原子开头接该运算符（如 `Ans+`），留在 `EDIT`，`ans` 作为后续求值输入。
- `←/→/DEL/Home/End`：回到上条表达式编辑，光标先放在末尾再执行该动作（DEL 因此删掉最后一个原子）。
- `↑/↓`：浏览历史；`AC`：清空；`EXE`：幂等返回当前结果。

## 求值与错误

- 文法：`expr := term (('+'|'-') term)*`；`term := factor (('×'|'÷') factor)*`；`factor := ('+'|'-') factor | primary`；`primary := number | 'Ans' | '(' expr ')'`。无隐式乘法：`2(3)`、`2Ans` 为语法错误。
- EXE 时仅在表达式末尾自动补未闭合的 `)`（不修改缓冲区）。
- 错误种类（`errors.py`）：`KIND_SYNTAX` 语法错误、`KIND_DIV_ZERO` 除数不能为零（如 `1÷0`、`1÷(2-2)`，位置为 `÷`）、`KIND_OVERFLOW` 数值溢出、`KIND_UNDEFINED` `Ans` 未定义。`CalcError.position` 为出错的原子下标，输入错误后继续按数字等可修复。
- 除以 0 检查右值为 `0.0`；求值中 `OverflowError` 或非有限结果报告溢出。字面量超过 double 范围也报告溢出（位置为数字起点）。

## 格式化（`formatting.py`）

- `DISPLAY_DIGITS = 16`：按 16 位有效数字四舍五入，去掉尾随零；`-0.0` 显示 `0`；`0.1+0.2` 显示 `0.3`。
- 绝对值指数在 `-9..15`（即 `1e-9 <= |x| < 1e16`）用固定记法；范围外用大写 `E` 科学计数并带指数符号，如 `1E-10`、`1E+16`。
- `format_result(value)` 只接受有限 float，用于结果行；错误文案来自 `MESSAGES`。

## 计算器页面（第一版，`src/views/calculator.py`）

- 入口：Home 的「计算器」推入 `CalculatorView`。布局按 Figma `CalculatorView` `#56:632`：320×240，顶部 24 px 状态栏，内容区 320×216；表达式 `regular16` 左对齐单行（视口相对内容区 (8,8)、304×177，超宽时水平滚动保持光标可见），光标为 1×18 的主色竖线；结果 `regular16` 右对齐（相对内容区 (8,185)、304×23）。错误时结果行显示中文错误文案，表达式保留可改。
- 状态栏指标：除既有 Shift/Alpha 外显示 `has_up`（U+E43D）与 `has_down`（U+E437）。指标始终显示，但当前不可用时以 38% 不透明度着色（`on-surface-variant` 叠在 `surface-variant` 上，alpha=97/255），可用时为 100% 的 `on-surface-variant`。`has_up` 在 `Calculator.can_history_prev()` 为真时可用；`has_down` 仅在正在浏览历史且 `Calculator.can_history_next()` 为真时可用（包括可向下返回草稿）；初始空历史两者均 38%。
- 已接入主标键：`digit0..9`→`insert_digit`、`dot`→`insert_dot`、`add/sub/mul/div` 与 `neg`（一元负号）→`insert_operator`、`lparen/rparen`→`insert_lparen/insert_rparen`、`ans`→`insert_ans`、`del`→`backspace`、`ac`→`clear`、`left/right`→`move_left/move_right`、`page_up/page_down`→`home/end`、`up/down`→`history_prev/history_next`、`exe` 与 `ok`→`evaluate`。`page_up/page_down` 由页面的 `handle_page_key` 钩子消费；未实现该钩子的页面仍按原有 4 次方向键语义处理。
- 第一版占位键（页面忽略、不改变状态）：`shift`、`alpha`、`settings`、`menu`、`var`、`func`、`catalog`、`tools`、`integral`、`x`、`frac`、`sqrt`、`pow`、`square`、`log`、`sin`、`cos`、`tan`、`exp10`、`format`。见 [keymap.md](keymap.md)。
- 返回键（`handle_back`）：无历史时直接返回主页；有历史时弹出消息框「丢弃历史记录？」「返回主页将丢弃这些记录。」，默认焦点在「取消」，确认「丢弃并返回」后返回主页，取消则保留当前页。历史只保存在 `Calculator` 内存中，页面销毁即丢弃，不持久化。
- 幂、函数、隐式乘法、SHIFT/ALPHA 副标、变量与 MathIO 盒子编辑器未实现；MathIO 是长期目标，只需替换/新增前端并复用本内核。

## 测试

```powershell
.venv/Scripts/python.exe -m unittest tests.test_calc_core_host
.venv/Scripts/python.exe tests/test_calculator_view_host.py -q
```

内核测试 49 项：格式边界、解析/AST、求值与错误位置、编辑器规则、状态机/Ans/历史。页面测试 10 项：Figma 布局/状态图标/颜色、全部已接入键、占位键、历史浏览与草稿恢复、长表达式滚动与裁剪、返回确认框，以及原始键盘事件到页面求值的端到端链路。
