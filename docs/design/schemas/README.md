# Figma M3 色彩 Schema 快照

这里归档从 Figma **Material 3 Design Kit (Community)** 的 `M3` 变量集合读出的完整色彩 schema。五份值同时已内嵌进 [`src/firefly/themes`](../../../src/firefly/themes/__init__.py) 的五套运行时主题；这些 JSON 是可读来源与逐项核对夹具，Python 运行时不读取、也不依赖它们。

## 文件

| 文件 | Figma mode | `defaultMode` | `colors` | `add-ons` | 运行时主题类 |
| --- | --- | --- | ---: | --- | --- |
| [`light.json`](material3/light.json) | Light | `true` | 49 | `section-background` #F5F5F5 | [`LightTheme`](../../../src/firefly/themes/light.py) (`light`) |
| [`dark.json`](material3/dark.json) | Dark | `false` | 49 | `section-background` #000000 | [`DarkTheme`](../../../src/firefly/themes/dark.py) (`dark`) |
| [`dark-hc.json`](material3/dark-hc.json) | Dark High Contrast | `false` | 49 | `section-background` #000000 | [`DarkHCTheme`](../../../src/firefly/themes/dark_hc.py) (`dark-hc`) |
| [`blue-lt.json`](material3/blue-lt.json) | Blue LT | `false` | 49 | `section-background` #F5F5F5 | [`BlueLTTheme`](../../../src/firefly/themes/blue_lt.py) (`blue-lt`) |
| [`blue-dt.json`](material3/blue-dt.json) | Blue DT | `false` | 49 | `section-background` #000000 | [`BlueDTTheme`](../../../src/firefly/themes/blue_dt.py) (`blue-dt`) |

五份快照来自同一文件、集合和读取时刻（UTC `2026-12-27T13:11:09.593Z`，北京时间 21:11:09）；Light 是 `M3` 集合的默认 mode。每份文件独立、自包含，不引用其他文件或 Figma 的内部识别码。

## JSON 结构

```json
{
  "schemaVersion": 1,
  "theme": "light",
  "source": {
    "file": "Material 3 Design Kit (Community)",
    "collection": "M3",
    "mode": "Light",
    "defaultMode": true,
    "capturedAt": "2026-12-27T13:11:09.593Z"
  },
  "colors": {
    "primary": "#6750A4",
    "on-primary": "#FFFFFF"
  },
  "add-ons": {
    "section-background": "#F5F5F5"
  }
}
```

上面只是结构节选；实际的 `colors` 含完整 49 项，且保持 Figma 的变量顺序。

- `schemaVersion` 固定为 `1`；`theme` 与文件名一致，`source` 标明可追溯的 Figma 文件和 mode。
- `colors` 对应 `M3` 的 49 个 `Schemes/*` 颜色变量。键取 Figma 变量叶名，空格换成 `-`、全小写；例如 `Schemes/On Surface` → `on-surface`，`Schemes/Primary` → `primary`，`Schemes/On Primary` → `on-primary`。这些是完整的 M3 色彩角色（包括 container、fixed、inverse、surface 系列）；控件当前只消费其中 11 个，其余同样保存在主题类中并可查询。
- 所有归档颜色均为不透明 RGBA（alpha = 1）。值是已解析的 8-bit sRGB，用大写 `#RRGGBB` 表示；每个通道是 `round(0–1 浮点值 × 255)`，没有变量别名、透明度浮点或 RGB565。
- `add-ons` 保留该 kit 中单独的 `Add-ons/Section background` 颜色，不把它混入 M3 的 `Schemes` 或主题角色。

## 范围与未保存项

`M3` 有 197 个颜色变量：49 个 `Schemes/*`、147 个 `State Layers/*`（49 个角色 × Opacity-08/-10/-16）和 1 个 `Add-ons/Section background`。本次快照保留 49 个 Schemes 角色和那 1 个独立 Add-ons 颜色；**147 个 State Layers 均未保存**，等实际用到某个状态层时再单独归档。`State opacities`、字体、字号、形状、UI 尺寸和设备等其他变量集合也不在这份色彩 schema 的范围内。

## 与运行时主题的关系

[`src/firefly/themes`](../../../src/firefly/themes/__init__.py) 中的五个模块各自把上表对应 JSON 的内容直接写入主题类：`DEFAULT_SCHEME` 是完整有序的 49 个角色 → 大写 `#RRGGBB`，`ADD_ONS` 保存独立的 `section-background`，`SCHEMA_VERSION`、`FIGMA_FILE`、`FIGMA_COLLECTION`、`FIGMA_MODE`、`IS_DEFAULT_MODE`、`CAPTURED_AT` 保留来源信息。`ThemeBase` 在导入构造时把这些 hex 色解析为 8-bit sRGB 和 RGB565；`THEMES` 注册 `light`、`dark`、`dark-hc`、`blue-lt`、`blue-dt`，默认活动主题仍是 `light`。主题选择页按 Light、Dark、Dark High Contrast、Blue LT、Blue DT 的顺序展示，五套主题均可切换并持久化，重启后恢复；`Dark High Contrast` 紧排在 `Dark` 下方。C ABI 与控件当前读取的 11 个 canonical 角色不变。

测试 [test_theme_schema_host.py](../../../tests/test_theme_schema_host.py) 逐项核对五份 JSON 的结构、角色顺序、关键锚点、完整色值摘要，以及每个内置主题的 `DEFAULT_SCHEME`、元数据、add-ons、解析出的 sRGB/RGB565 与归档完全一致；[test_theme_host.py](../../../tests/test_theme_host.py) 覆盖 hex 校验、旧命名原子被拒绝、坏定义、注册表与各主题实际渲染，包括 Dark High Contrast 的 Figma 取色及其与 Dark 的差异。

这份快照与主题类不会自动跟随 Figma 更新；如需更新，先从 Figma 变量重新读取五套值，再同步更新 JSON 与对应主题类的数据、元数据和测试摘要。日常可单独运行：

```powershell
.venv\Scripts\python.exe tests\test_theme_schema_host.py
```
