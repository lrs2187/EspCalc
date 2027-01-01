#!/usr/bin/env python3
"""Bake small pre-rendered glyph masks for the Firefly UI from the real fonts.

Run on the desktop only.  The resulting src/firefly/core/assets.py is pure data
(no TTF parser is needed on the MicroPython board).  Re-run after adding text
or changing source fonts.  Originals remain in fonts/ with their licences.
"""
from pathlib import Path
import hashlib
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'


def rgb565(r, g, b):
    # Local copy so bootstrapping works before _assets.py exists.
    return (((r * 31 + 127) // 255) << 11) | (((g * 63 + 127) // 255) << 5) | ((b * 31 + 127) // 255)

SANS_REGULAR = ROOT / 'resources' / 'fonts' / 'EspCalcSans' / 'EspCalcSans-Regular.ttf'
SANS_BOLD = ROOT / 'resources' / 'fonts' / 'EspCalcSans' / 'EspCalcSans-Bold.ttf'
# The 2026-12-20 Figma components all use FluentSystemIcons-Resizable at its
# native 20 px optical drawing for app/button/field icons (and 16 px for the
# status bar).  Keep the old fixed font path only as provenance for the
# baked masks that the deterministic asset tests inspect.
ICON_FONT = ROOT / 'resources' / 'fonts' / 'FluentSystemIcons' / 'FluentSystemIcons-Regular.ttf'
ICON_SIZE = 20
ICON_SUPERSAMPLE = 4
# Figma's 2026-12-20 StatusBar uses the variable optical-size family at its
# native 16 px (back arrow, Shift and Alpha indicators).  It is separate from
# the fixed-size 20 px app-button icons above.
ICON_RESIZABLE = ROOT / 'resources' / 'fonts' / 'FluentSystemIcons' / 'FluentSystemIcons-Resizable.ttf'
STATUS_ICON_SIZE = 16
STATUS_ICONS = {'arrow_left': 0xE109, 'shift': 0xEA16, 'alpha': 0xF312,
                'has_up': 0xE43D, 'has_down': 0xE437}
# The 20 px outline glyphs have sub-pixel stems.  FreeType's raw 1x coverage
# leaves the settings gear with no fully opaque pixel at all; on a light
# RGB565 surface its strokes turn pale grey.  Measure coverage at 4x, then
# stretch only the AA alpha range (zero ends stay zero, solid stays solid).
# Glyph outlines, 20 px box, advances and positions do not change.
ICON_ALPHA_FLOOR = 20
ICON_ALPHA_CEIL = 185
LOGO = ROOT / 'src' / 'assets' / 'logo-256.png'
OUT = SRC / 'firefly' / 'core' / 'assets.py'

ASCII = ''.join(chr(i) for i in range(32, 127))
# Chinese covers current UI labels and the interactive desktop hints.  This is
# deliberately a small glyph cache, not an attempt to bake all 33k codepoints.
HAN14 = '计算清空返回退出提示焦点运行画面启动中已可用按钮默认主要聚焦禁用操作确定取消无正在就绪欢迎使器快应菜单设置页输入法英测试消息龙跳天门虎卧凤阁你好你会你还你和你很拟合霓虹题浅深色由于屏幕准原因不保证显示理想关于版固件本前端背光等级按调整'
# Characters from the Figma InputMethod / MessageBox / Menu screens.
HAN_SAMPLE = '龙跳天门虎卧凤阁你好你会你还你和你很拟合霓虹测试消息取消’'
# Generic MessageBox copy for discard and save-and-exit confirmations
# (regular20 header, regular14 message, regular16 button labels).
# Generic discard-confirmation dialog (regular14 message, regular16 buttons,
# regular20 header): keep the copy in one place so all three sizes bake it.
DIALOG_CHARS = '是否放弃修改继续编辑当前尚未确定，返回将丢失这些。？保存并退出清空文本全部内容取消输©：丢弃历史记录并'
# Calculator result-line error copy from src/calc/errors.py; the result uses
# regular16, so keep every message in its baked fallback subset.
CALC_ERROR_CHARS = '语法错误除数不能为零数值溢出未定义计算错误'
FONTS = [
    ('regular14', 14, 20, 1, ASCII + HAN14 + DIALOG_CHARS + '·×÷←→'),
    # 2026-12-20 Figma: body/welcome/button labels now use EspCalc Sans 16.
    ('regular16', 16, 23, 0, ASCII + HAN14 + HAN_SAMPLE + DIALOG_CHARS + CALC_ERROR_CHARS + '·×÷←→'),
    # MessageBox Header uses Regular 20 on a 29 px line.
    ('regular20', 20, 29, 0, ASCII + DIALOG_CHARS + '·×'),
    # Only bake 24/32 px glyphs actually used by the two product screens.
    ('regular24', 24, 33, 2, ''.join(sorted(set('启动中...')))),
    ('regular32', 32, 42, 2, ''.join(sorted(set('ESP32-S3 Calc0123456789')))),
]
# Figma InputMethod status slot: 中 / 英 are EspCalc Sans Bold 14.  Only the
# two baked glyphs are needed; this does not switch the UI's body text weight.
BOLD_FONTS = [('bold14', 14, 20, 0, '中英')]


def raster(font, ch):
    bbox = font.getbbox(ch)
    left, top, right, bottom = bbox
    w, h = right - left, bottom - top
    if w <= 0 or h <= 0:
        return 0, 0, 0, 0, int(round(font.getlength(ch))), b''
    im = Image.new('L', (w, h), 0)
    ImageDraw.Draw(im).text((-left, -top), ch, font=font, fill=255)
    mask = im.tobytes()
    return w, h, left, top, int(round(font.getlength(ch))), mask


def make_fonts():
    out = {}
    metrics = {}
    for name, size, line_height, bias, charset, source in [
            (name, size, line_height, bias, charset, SANS_REGULAR)
            for name, size, line_height, bias, charset in FONTS] + [
            (name, size, line_height, bias, charset, SANS_BOLD)
            for name, size, line_height, bias, charset in BOLD_FONTS]:
        font = ImageFont.truetype(str(source), size)
        glyphs = {}
        for ch in sorted(set(charset)):
            glyphs[ch] = raster(font, ch)
        out[name] = glyphs
        metrics[name] = (line_height, bias)
    # Private, zero-ink placeholder used when the status-bar colon blinks.
    # It must share the colon's advance so the digits never shift by a pixel.
    # U+2060 (word joiner) is an internal layout token, never document text.
    # Both clock sizes blink by replacing the colon, so both need the token.
    for name in ('regular14', 'regular16'):
        colon_advance = out[name][':'][4]
        assert '\u2060' not in out[name]
        out[name]['\u2060'] = (0, 0, 0, 0, colon_advance, b'')
    # 20 px Fluent icon face used at runtime for quick-app manifest icons.
    # It has no baked masks; metrics only provide line height/bias.
    metrics['icon20'] = (20, 0)
    return out, metrics


# Figma UI components (2026-12-20): Resizable Regular 20 symbols.  The
# friendly keys are the stable names used by buttons/fields/screens.  The
# menu key remains 'apps_list' even though the new drawing is a list/menu.
UI_ICONS = {
    'arrow_right': 0xE44E,  # Fluent arrow_right used by Figma buttons
    'calculator': 0xE2FE,
    'apps_list': 0xE075,   # main menu
    'apps': 0xE06F,        # quick apps
    'settings': 0xEF27,    # gear, also the default TextField icon
    'theme': 0xE5CB,       # Settings row leading icon (half-filled circle)
    'backlight': 0xEA84,   # Backlight row leading icon (Fluent brightness)
    'info': 0xE9E4,        # About row leading icon (information circle)
    'cancel': 0xE671,      # MessageBox right icon (cross)
    'check': 0xE424,       # MessageBox right icon (tick)
}


def make_icons():
    font = ImageFont.truetype(str(ICON_RESIZABLE), ICON_SIZE)
    return {name: raster_icon(font, chr(codepoint))
            for name, codepoint in UI_ICONS.items()}


def make_status_icons():
    """16 px optical-size Fluent glyphs used by the new StatusBar."""
    font = ImageFont.truetype(str(ICON_RESIZABLE), STATUS_ICON_SIZE)
    return {name: raster(font, chr(codepoint))
            for name, codepoint in STATUS_ICONS.items()}


def raster_icon(font, ch):
    """Return a crisp 20 px icon mask without changing its glyph geometry."""
    left, top, right, bottom = font.getbbox(ch)
    w, h = right - left, bottom - top
    advance = int(round(font.getlength(ch)))
    if w <= 0 or h <= 0:
        return 0, 0, left, top, advance, b''
    scale = ICON_SUPERSAMPLE
    # Measure the resampled coverage from the same Resizable 20 px outlines.
    hi_font = ImageFont.truetype(str(ICON_RESIZABLE), ICON_SIZE * scale)
    hi = Image.new('L', (w * scale, h * scale), 0)
    ImageDraw.Draw(hi).text((-left * scale, -top * scale), ch,
                             font=hi_font, fill=255)
    coverage = hi.resize((w, h), Image.Resampling.BOX).tobytes()
    floor, ceil = ICON_ALPHA_FLOOR, ICON_ALPHA_CEIL
    span = ceil - floor
    alpha = bytearray(len(coverage))
    for i, value in enumerate(coverage):
        if value <= floor:
            continue
        if value >= ceil:
            alpha[i] = 255
        else:
            alpha[i] = ((value - floor) * 255 + span // 2) // span
    return w, h, left, top, advance, bytes(alpha)


def make_logo():
    im = Image.open(LOGO).convert('RGBA')
    logo = im.resize((32, 32), Image.Resampling.BOX)
    rgb = bytearray()
    alpha = bytearray()
    for r, g, b, a in logo.getdata():
        c = rgb565(r, g, b)
        rgb.extend((c >> 8, c & 255))
        alpha.append(a)
    return (32, 32, bytes(rgb), bytes(alpha))


def make_check_mark():
    """Bake the CheckBox check_small asset from the exported Figma component.

    Figma draws the white 12 x 9.5 px vector at logical (12, 9) inside the
    Selected pill.  Measure its coverage over primary (#6750A4) in the 4x
    export so the 12 x 10 px RGB565 mask keeps the original antialiasing.
    """
    im = Image.open(ROOT / 'design' / 'ui' / 'references' / 'figma-checkbox.png').convert('RGBA')
    ox, oy = 36, 36 + 144  # Rest / Selected variant origin in the 4x export.
    coverage = bytearray()
    for j in range(10):
        for i in range(12):
            total = 0.0
            for dy in range(4):
                for dx in range(4):
                    green = im.getpixel((ox + 48 + i * 4 + dx, oy + 36 + j * 4 + dy))[1]
                    total += max(0.0, min(1.0, (green - 80) / 175.0)) / 16.0
            coverage.append(int(round(total * 255.0)))
    return (12, 10, 0, 0, 12, bytes(coverage))


def _round_coverage(px, py, cx, cy, half_w, half_h, radius):
    """Same pixel-centre SDF as Surface._round_coverage (builder stays standalone)."""
    dx = abs(px + 0.5 - cx) - (half_w - radius)
    dy = abs(py + 0.5 - cy) - (half_h - radius)
    if dx > 0.0 and dy > 0.0:
        dist = (dx * dx + dy * dy) ** 0.5 - radius
    else:
        dist = max(dx, dy) - radius
    coverage = 0.5 - dist
    if coverage <= 0.0:
        return 0.0
    return 1.0 if coverage >= 1.0 else coverage


def make_pill_masks():
    """Precompute common pill coverages to avoid per-pixel sqrt on MicroPython."""
    fills = {}
    for w, h in [(180, 28), (304, 28)]:
        cx, cy, hw, hh, r = w / 2.0, h / 2.0, w / 2.0, h / 2.0, min(w, h) / 2.0
        mask = bytearray(w * h)
        for y in range(h):
            for x in range(w):
                cov = _round_coverage(x, y, cx, cy, hw, hh, r)
                mask[y * w + x] = int(255 * cov + 0.5)
        fills[(w, h)] = bytes(mask)
    rings = {}
    for w, h, thickness in [(180, 28, 1), (186, 34, 2),
                            (304, 28, 1), (310, 34, 2)]:
        cx, cy, hw, hh = w / 2.0, h / 2.0, w / 2.0, h / 2.0
        rr = min(hw, hh)
        iw, ih, ir = hw - thickness, hh - thickness, max(0.0, rr - thickness)
        mask = bytearray(w * h)
        for y in range(h):
            for x in range(w):
                cov = _round_coverage(x, y, cx, cy, hw, hh, rr) - _round_coverage(x, y, cx, cy, iw, ih, ir)
                if cov > 0.0:
                    mask[y * w + x] = int(255 * cov + 0.5)
        rings[(w, h, thickness)] = bytes(mask)
    fill_rows = {}
    for key, mask in fills.items():
        w, h = key
        rows = []
        for yy in range(h):
            row = mask[yy * w:(yy + 1) * w]
            start = row.find(b'\xff')
            if start < 0:
                start = end = 0
            else:
                end = row.rfind(b'\xff') + 1
            partials = tuple((xx, row[xx]) for xx in range(w) if row[xx] not in (0, 255))
            rows.append((start, end, partials))
        fill_rows[key] = tuple(rows)
    ring_points = {}
    for key, mask in rings.items():
        ring_points[key] = tuple((i, p) for i, p in enumerate(mask) if p)
    return fills, rings, fill_rows, ring_points


def main():
    fonts, metrics = make_fonts()
    icons = make_icons()
    icons.update(make_status_icons())
    logo = make_logo()
    check_mark = make_check_mark()
    pill_masks, ring_masks, fill_rows, ring_points = make_pill_masks()
    for name, glyph in icons.items():
        if not any(glyph[5]):
            raise RuntimeError('%s mask is empty; check the icon font/codepoint' % name)
    lines = [
        '# -*- coding: utf-8 -*-',
        '# AUTO-GENERATED by tools/build_ui_assets.py. Do not edit by hand.',
        '# Sources: EspCalc Sans Regular/Bold (SIL OFL 1.1) and Fluent System Icons',
        '# Regular (MIT; see resources/fonts/FluentSystemIcons/FluentSystemIcons-LICENSE.txt).  Only raster',
        '# masks used by Firefly UI are stored.',
        '# Glyph tuple: (width, height, x_offset, y_offset, advance, coverage).',
        'FONT_METRICS = %r' % (metrics,),
        'FONTS = {',
    ]
    for name in fonts:
        lines.append('    %r: {' % name)
        for ch, g in fonts[name].items():
            lines.append('        %r: %r,' % (ch, g))
        lines.append('    },')
    lines.append('}')
    lines.append('ICONS = %r' % icons)
    lines.append('IMAGES = {%r: %r}' % ('logo', logo))
    lines.append('CHECK_MARK = %r' % (check_mark,))
    lines.append('PILL_MASKS = %r' % (pill_masks,))
    lines.append('RING_MASKS = %r' % (ring_masks,))
    lines.append('PILL_ROWS = %r' % (fill_rows,))
    lines.append('RING_POINTS = %r' % (ring_points,))
    text = '\n'.join(lines) + '\n'
    OUT.write_text(text, encoding='utf-8')
    print('Wrote %s (%d bytes)' % (OUT, len(text.encode('utf-8'))))
    for name in fonts:
        masks = sum(g[0] * g[1] for g in fonts[name].values())
        print('  %s: %d glyphs, %d mask pixels' % (name, len(fonts[name]), masks))
    for name, glyph in icons.items():
        print('  icon %s: %r' % (name, glyph[:5]))
    print('  logo32:', len(logo[2]), 'RGB bytes,', sum(1 for a in logo[3] if a), 'non-transparent pixels')
    for key, mask in pill_masks.items():
        print('  fill mask %r: %d coverage bytes' % (key, len(mask)))
    for key, mask in ring_masks.items():
        print('  ring mask %r: %d coverage bytes' % (key, len(mask)))
        print('    sparse edge points:', len(ring_points[key]))


if __name__ == '__main__':
    main()
