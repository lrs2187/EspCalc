#!/usr/bin/env python3
"""Render a specimen with Pillow/FreeType using only the built static TTFs."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, features
from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent
FONT_DIR = HERE / "EspCalcSans"
OUTPUT = HERE / "EspCalcSans-Specimen.png"

BG = "#0B1116"
CARD = "#121D26"
CARD_ALT = "#14212B"
STROKE = "#223442"
TEXT = "#F2F0E6"
MUTED = "#9BAAB3"
DIM = "#718794"
ACCENT = "#FFB547"
RULE = "#2A3B48"

W, H = 1440, 1380
M = 76

cmap_cache = {}
font_cache = {}


def cmap_for(style: str) -> set[int]:
    if style not in cmap_cache:
        font = TTFont(FONT_DIR / f"EspCalcSans-{style}.ttf", lazy=True)
        cmap_cache[style] = set(font.getBestCmap())
        font.close()
    return cmap_cache[style]


def get_font(style: str, size: int) -> ImageFont.FreeTypeFont:
    key = (style, size)
    if key not in font_cache:
        kwargs = {}
        if features.check("raqm"):
            kwargs["layout_engine"] = ImageFont.Layout.RAQM
        font_cache[key] = ImageFont.truetype(str(FONT_DIR / f"EspCalcSans-{style}.ttf"), size, **kwargs)
    return font_cache[key]


def label(draw: ImageDraw.ImageDraw, xy, text: str, style: str, size: int, fill: str, anchor="ls"):
    missing = [f"U+{ord(ch):04X}" for ch in text if ord(ch) not in cmap_for(style)]
    if missing:
        raise RuntimeError(f"specimen asks for missing glyphs in {style}: {missing} for {text!r}")
    draw.text(xy, text, font=get_font(style, size), fill=fill, anchor=anchor)


def tracked(draw: ImageDraw.ImageDraw, x: int, baseline: int, text: str, style: str, size: int, fill: str, spacing: float):
    """Small tracked heading; each glyph is checked against the actual cmap."""
    for ch in text:
        if ord(ch) not in cmap_for(style):
            raise RuntimeError(f"missing {ch!r} in {style}")
        label(draw, (x, baseline), ch, style, size, fill)
        x += draw.textlength(ch, font=get_font(style, size)) + spacing
    return x


def make_specimen() -> Image.Image:
    image = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(image)

    # Top rule / metadata.
    tracked(draw, M, 70, "TYPE SPECIMEN  /  ESPCALC", "Medium", 21, ACCENT, 2.2)
    label(draw, (W - M, 70), "ESPCALC SANS   v1.000", "Medium", 20, DIM, "rs")

    # Display title and the bilingual lockup.
    title = "EspCalc Sans"
    label(draw, (M - 4, 231), title, "Bold", 132, TEXT)
    title_right = M - 4 + draw.textlength(title, font=get_font("Bold", 132))
    lockup = "Aa 计"
    lockup_left = W - M - draw.textlength(lockup, font=get_font("Bold", 108))
    label(draw, (W - M, 231), lockup, "Bold", 108, ACCENT, "rs")
    if not title_right + 60 < lockup_left:
        raise RuntimeError(f"title collision: title ends {title_right}, lockup begins {lockup_left}")
    draw.line((M, 272, W - M, 272), fill=RULE, width=2)

    # Statement and provenance subtitle.
    label(draw, (M, 321), "一个家族，写尽中英文。", "Medium", 44, TEXT)
    label(
        draw,
        (M, 376),
        "为 EspCalc 合并：拉丁、希腊、西里尔取自 Noto Sans，汉字与全角标点取自 Noto Sans SC。",
        "Regular",
        29,
        MUTED,
    )

    # Section heading.
    tracked(draw, M, 450, "WEIGHT RANGE  /  三档字重", "Medium", 23, ACCENT, 1.0)
    label(draw, (W - M, 450), "静态 TTF   ·   1000 UPM   ·   SIL OFL 1.1", "Regular", 22, DIM, "rs")

    rows = [
        (
            "Regular", "400", "函数计算，文本输入，日常阅读。",
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ  ·  abcdefghijklmnopqrstuvwxyz  ·  0123456789",
        ),
        (
            "Medium", "500", "EspCalc 中英混排 0123456789",
            "中文标签与英文混排共用一套字体；不同字重清晰区分菜单、正文与提示。",
        ),
        (
            "Bold", "700", "12 × 34 = 408   √2 ≈ 1.414",
            "± × ÷ √ π ∞ ≈ ≠ ≤ ≥ ° µ Ω → ← ↑ ↓    ·    关键结果醒目，层级明确。",
        ),
    ]

    y0, row_h, gap = 484, 180, 14
    for i, (style, weight, sample, detail) in enumerate(rows):
        top = y0 + i * (row_h + gap)
        bottom = top + row_h
        fill = CARD if i % 2 == 0 else CARD_ALT
        draw.rounded_rectangle((M, top, W - M, bottom), radius=18, fill=fill, outline=STROKE, width=2)
        # Colored weight marker and two-line label.
        draw.ellipse((108, top + 65, 122, top + 79), fill=ACCENT)
        label(draw, (140, top + 82), style, "Medium", 42, TEXT)
        label(draw, (140, top + 128), f"{weight}  /  " + {"Regular": "正文 · 阅读", "Medium": "菜单 · 标签", "Bold": "标题 · 结果"}[style], "Regular", 23, DIM)
        draw.line((344, top + 31, 344, bottom - 31), fill=RULE, width=2)
        # The three large examples and a smaller line showing each weight's role.
        sample_size = 56 if style != "Bold" else 58
        label(draw, (380, top + 83), sample, style, sample_size, TEXT)
        label(draw, (380, top + 146), detail, "Regular", 24, MUTED)

    # Two small reference panels.
    panel_top, panel_bottom = 1101, 1261
    left_right = 772
    gap_panel = 18
    for box in [(M, panel_top, left_right, panel_bottom), (left_right + gap_panel, panel_top, W - M, panel_bottom)]:
        draw.rounded_rectangle(box, radius=16, fill=CARD, outline=STROKE, width=2)

    lx = M + 32
    tracked(draw, lx, panel_top + 36, "GLYPH SOURCES  /  来源分工", "Medium", 22, ACCENT, 0.7)
    label(draw, (lx, panel_top + 86), "Noto Sans  →  拉丁、希腊、西里尔与共用符号", "Regular", 27, TEXT)
    label(draw, (lx, panel_top + 125), "Noto Sans SC  →  汉字、全角标点及其余符号", "Regular", 27, TEXT)

    rx = left_right + gap_panel + 32
    tracked(draw, rx, panel_top + 36, "NUMERALS & SYMBOLS  /  数字与符号", "Medium", 22, ACCENT, 0.7)
    label(draw, (rx, panel_top + 86), "0123456789   + − × ÷ = ± ≈ ≠", "Medium", 33, TEXT)
    label(draw, (rx, panel_top + 129), "√ π ∞ ≤ ≥ ° µ Ω → ← ↑ ↓", "Regular", 33, MUTED)

    # Compact license/version footer.
    label(draw, (M, 1328), "SIL OPEN FONT LICENSE 1.1   ·   v1.000   ·   ESPCALC SANS", "Medium", 21, MUTED)
    label(draw, (W - M, 1328), "Derived from Noto Sans 2.015 + Noto Sans SC 2.004-H2", "Regular", 21, DIM, "rs")

    return image


def main() -> int:
    image = make_specimen()
    image.save(OUTPUT, optimize=True)
    print(f"FREETYPE OK Pillow {Image.__version__}; RAQM={features.check('raqm')}; fonts rendered from {FONT_DIR}")
    print(f"WROTE {OUTPUT} {image.size[0]}x{image.size[1]} bytes={OUTPUT.stat().st_size}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
