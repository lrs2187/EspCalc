# EspCalc Sans · v1.000

为 EspCalc 的 Figma 设计稿与后续 UI 规范合并的中英文字体家族。它把 **Noto Sans** 的拉丁、希腊、西里尔字形与 **Noto Sans SC** 的汉字及全角字形放进同一套字体，提供三个可直接安装的静态 TrueType 文件：Regular (400)、Medium (500)、Bold (700)。

![EspCalc Sans 字体样张：标题、三档字重、中英混排与数值符号](EspCalcSans-Specimen.png)

## 直接使用

- 当前 Windows 用户已经安装三档字体：文件在 `%LOCALAPPDATA%\Microsoft\Windows\Fonts\EspCalcSans-*.ttf`，并写入 `HKCU\Software\Microsoft\Windows NT\CurrentVersion\Fonts`。WPF 枚举到排版家族 **EspCalc Sans**，包含 Normal(400)、Medium(500)、Bold(700) 三个字重；GDI 传统列表另外会把 Medium 列为兼容家族 `EspCalc Sans Medium`，这是非 RIBBI 中等字重的正常命名方式。
- **Figma 桌面版**：字体家族选 `EspCalc Sans`，字重选 `Regular`、`Medium` 或 `Bold`。如果安装时 Figma 已打开，请完全退出并重新打开，让它重读 Windows 字体列表。已实际完成的是字体安装、注册和 Windows 枚举；没有打开 Figma 文档替用户改稿，也没有在 Figma 内做截图验收。
- 其他机器/协作者：安装 `EspCalcSans/` 里的三个 TTF 即可；若用 Figma 网页版并需访问本机字体，按 Figma 的本地字体/桌面应用流程操作，或直接上传 TTF 到支持自定义字体的设计工具。随字体分发时必须保留 `EspCalcSans/OFL.txt`。
- 需要发给协作者时，把上表三个 TTF、本 README、`EspCalcSans/OFL.txt` 与样张打成一个 ZIP 即可；打包归档按根目录规则被 Git 忽略，可在当前工作区重新生成，不随源码仓库分发。
- 这是给设计稿使用的完整 TTF，不是给 ESP32 固件直接内嵌的位图资产。每档约 10.7 MB；板端仍按原计划预渲染所需字形。

### 交付文件

| 文件 | 字重 | 字节数 | SHA-256 |
|---|---:|---:|---|
| [EspCalcSans-Regular.ttf](EspCalcSans/EspCalcSans-Regular.ttf) | 400 | 10,742,764 | `474f39bfa52d2f4c2a30cf95f83bf9de6688f6befb0050bc36329d094236bc92` |
| [EspCalcSans-Medium.ttf](EspCalcSans/EspCalcSans-Medium.ttf) | 500 | 10,735,748 | `bb1fe4c1144347c388e92ed1a733364cd48a2cc400caa22f404de5b1f30147d2` |
| [EspCalcSans-Bold.ttf](EspCalcSans/EspCalcSans-Bold.ttf) | 700 | 10,734,816 | `735e0883882f2bb31c450dc3ef17485e4a955526d624478299be131973c6b118` |

三档均为 UPM 1000、glyf 轮廓、静态字重。字体内部已改名为 EspCalc Sans / EspCalcSans-*，`name` 表包含两个上游版权声明、SIL OFL 1.1、各自商标说明及派生字体描述。许可证全文见 [EspCalcSans/OFL.txt](EspCalcSans/OFL.txt)。

## 来源与合并规则

| 来源 | 提供的字形 | 版本与许可 |
|---|---|---|
| Noto Sans，`notofonts/latin-greek-cyrillic` / Google Fonts | 拉丁、希腊、西里尔及共同的标点、数字、数学符号 | Regular / Medium / Bold 三个静态 TTF，Version 2.015；SIL OFL 1.1 |
| Noto Sans SC，Google Fonts | 汉字、全角标点及其余 SC 独有码位 | 官方 `NotoSansSC[wght].ttf` 可变字体，Version 2.004-H2；SIL OFL 1.1 |

上游输入原样保存在 [sources/](sources/)（带各自 OFL）。[build_espcalc_sans.py](build_espcalc_sans.py) 先校验四个输入文件的 SHA-256，再对每个目标字重执行：

1. 将 Noto Sans SC VF 在 `wght=400/500/700` 实例化为静态字重；保存时把轮廓坐标落到整数 font units。
2. 取 Noto Sans SC 的 cmap 减去 Noto Sans 已覆盖的码位。两者并集为 **33,326** 码位：Noto Sans 覆盖 **2,965**，Noto Sans SC 覆盖 **30,890**，其中 **529** 个共同码位按规则全部采用 Noto Sans 轮廓；SC 独有的 **30,361** 个码位保留。
3. 对 SC 静态实例按这 30,361 个码位做不损失布局表的子集，然后与对应的 Noto Sans 静态字重合并。最终 cmap 没有重复码位，不依赖 HarfBuzz 的 `locl` 选择拉丁字形；即便未做塑形的普通 cmap 渲染也会直接得到同一来源。
4. 改名为 EspCalc Sans，写入字体版本、厂商 ID、字重/样式位和固定修改时间，保存最终文件。没有重画、设计或替换任何上游轮廓。

因此，中英文混排时 `A`、`0`、希腊字母、`×`、`π` 等走独立 Noto Sans 的字形；`计`、汉字标点、全角符号等走 Noto Sans SC。共享码位有意由 Noto Sans 胜出，故它不会表现成“Noto Sans SC 自带的拉丁字母”。

## 实际验证

运行 [validate_fonts.py](validate_fonts.py) 的最终结果：`RESULT PASS ESPCALC_SANS`。

| 检查 | 实测证据 |
|---|---|
| 文件与元数据 | 三个文件大小、SHA-256、family/style 名称、OS/2 字重 400/500/700、macStyle/fsSelection、无残留可变或垂直表均通过。 |
| 码位与来源 | 每档 cmap = 两来源 cmap 的精确并集，33,326/33,326；三档共比较 **99,978** 个“码位 → 轮廓 + advance”映射，全部与声明的 Noto Sans / Noto Sans SC 静态来源一致。拉丁 2,965 个 ×3；SC 独有 30,361 个 ×3。 |
| HarfBuzz 混排 | 三档分别对 10 组中英/符号/数字样本塑形，无 `.notdef`；`ffi` 触发一个 `uniFB03` 连字，关闭 liga 时为 3 个字形；`office` 为 4 个字形；`AV` 启用 kerning 后 advance 比关闭时小；0–9 为等宽数字，advance 均 572。 |
| 字重确实不同 | Latin `A` 的 advance：Regular 639 → Medium 655 → Bold 692；汉字 `计` 的轮廓边界也三档不同：`(46,-80,959,837)` / `(43,-84,963,841)` / `(38,-90,967,845)`。 |
| 浏览器级校验 | OpenType Sanitizer 9.2.0 对三档均返回 0、输出 `File sanitized successfully!`。每档另有 33 条 `WARNING: Layout: tags aren't arranged alphabetically.`；这是合并后布局标签顺序的良性告警，没有拒绝或删除任何表。 |
| FreeType 实际渲染 | 用 Pillow 13.0.0 的 FreeType 引擎（该构建无 RAQM，走普通塑形）从最终 TTF 直接渲染 [render_specimen.py](render_specimen.py)，人工查看 [样张 PNG](EspCalcSans-Specimen.png)：三档粗细可辨，中英/数学符号完整，无方框、缺字或裁切。HarfBuzz 的复杂排版检查另由上一行独立完成。 |
| Windows 安装 | 三个 TTF 拷贝到当前用户字体目录，逐文件 SHA-256 与交付源相同；`AddFontResourceW` 识别三档。GDI 列出 `EspCalc Sans` 与 `EspCalc Sans Medium`；WPF 排版家族 `EspCalc Sans` 枚举到 Normal(400)、Medium(500)、Bold(700)。 |

说明：SC 的最终轮廓比较以“实例化后先保存再重新读取”的静态字体为基准，与构建时 fontTools 写入 glyf 的整数坐标取整完全一致；没有用容差掩盖差异，也没有省略码位抽样。验证脚本每次都从 `sources/` 重新生成内存/临时静态实例做全量比对。

## 边界

- 覆盖以 cmap 为准：包括 Noto Sans SC 的 30,361 个独有码位与 Noto Sans 的 2,965 个码位，**不是完整 Unicode**。不保证阿拉伯文、印度系文字、彩色 emoji、竖排或所有小众语种的塑形。
- 只构建静态 400/500/700，不含可变字体轴、斜体或竖排度量；移除了 SC 的 `vhea/vmtx/STAT` 以完成横向合并。特殊竖排发布前需另做字体。
- 未在 Figma、Unity、Office 等每个宿主逐一验收；已做的是 FreeType 样张、HarfBuzz 塑形、OTS、Windows 安装枚举。个别应用更新字体列表需要重开。
- 这是派生字体，不是官方 Noto。按 SIL OFL 1.1 分发/修改时保留许可证与版权声明，不得用保留名称 `Source` 作为新字体主名；EspCalc Sans 已使用新的家族名。上游商标陈述只用于致谢/来源说明，不表示背书。

## 目录与复现

```text
resources/fonts/
├── EspCalcSans/                 # 最终可安装字体 + OFL.txt
├── FluentSystemIcons/           # Fluent 图标字体（Regular、Resizable）与 MIT 许可
├── EspCalcSans-Specimen.png     # 1440×1380 实际 FreeType 样张
├── sources/                     # 四个官方上游文件及各自 OFL
├── build_espcalc_sans.py        # fontTools 构建（约 142 秒）
├── validate_fonts.py            # 哈希/全码位来源/塑形/OTS 校验
├── render_specimen.py           # Pillow/FreeType 渲染样张
├── requirements.txt             # 固定依赖版本
└── README.md
```

本目录同时保存 Fluent System Icons 的两个原始 TTF 和许可正文；其文件名与许可归属见 `FluentSystemIcons/`。

在项目根目录用已经准备好依赖的 Python 环境运行（本机临时 venv 在交付后已清理，下面可换成任意 venv）：

```powershell
$env:PYTHONUTF8 = '1'
python -m pip install -r .\resources\fonts\requirements.txt
python .\resources\fonts\build_espcalc_sans.py
python .\resources\fonts\validate_fonts.py
python .\resources\fonts\render_specimen.py
```

`build_espcalc_sans.py` 支持 `--sources` 与 `--output`；`validate_fonts.py` 支持 `--fonts` 与 `--sources`。输入假设和固定 SHA-256 写在构建脚本顶部，同一 fontTools 版本及这些输入会得到上表的字节数与哈希。上游输入版本、来源地址和许可文本均已随项目保留。
