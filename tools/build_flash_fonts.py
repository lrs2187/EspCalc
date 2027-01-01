#!/usr/bin/env python3
r"""Build the compact TrueType assets proposed for the EspCalc Flash VFS.

Desktop-only and deterministic.  Reads the checked-in OFL EspCalc Sans fonts
and Microsoft Fluent System Icons Regular (MIT), writes trimmed fonts under
build/flash_bundle/fonts/, and records sizes, hashes and coverage in
fonts_manifest.json.  This tool does not touch the board.

Text coverage is Basic Latin + Latin-1 + common BMP symbols/punctuation +
all 3755 GB2312 level-1 Han characters.  It intentionally excludes other
scripts, emoji/colour glyphs and GSUB/GPOS shaping; the native Firefly TTF
reader only needs the retained glyf metrics/outline tables.  Hinting bytecode
is removed because ff_ttf does its own supersampled outline rasterization.

Requires fontTools (tools/requirements-flash-fonts.txt), e.g. on this host:
    $env:PYTHONPATH="build/font-tools"; C:\Python314\python.exe tools\build_flash_fonts.py
"""
from pathlib import Path
import argparse
import hashlib
import json
import logging
import time

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
TEXT_DIR = ROOT / "resources/fonts/EspCalcSans"
ICON_SOURCE = ROOT / "resources/fonts/FluentSystemIcons/FluentSystemIcons-Regular.ttf"
DEFAULT_OUT = ROOT / "build/flash_bundle/fonts"
TEXT_WEIGHTS = ("Regular", "Medium", "Bold")
ICON_GLYPHS = {
    "arrow_right": 0xF181, "calculator": 0xF20A, "apps": 0xF133,
    "apps_list": 0xF8CB, "settings": 0xF6A9,
    "clock": 0xF2DD, "timer": 0xED88, "note_add": 0xF56E,
}
# Quick-app manifests reference any Fluent Regular icon by its BMP Private Use
# Area codepoint (0xE000..0xF8FF), so the Flash icon face keeps that whole
# mapped range instead of only the legacy named UI glyphs above.
ICON_RANGES = ((0xE000, 0xF8FF),)
# name, first inclusive, last inclusive.  The counts in the manifest are the
# intersection with the source font cmap, not the nominal range widths.
RANGES = (
    ("basic_latin", 0x0020, 0x007E),
    ("latin1_supplement", 0x00A0, 0x00FF),
    ("greek", 0x0370, 0x03FF),
    ("general_punctuation", 0x2000, 0x206F),
    ("superscripts_subscripts", 0x2070, 0x209F),
    ("currency_symbols", 0x20A0, 0x20CF),
    ("letterlike_symbols", 0x2100, 0x214F),
    ("arrows", 0x2190, 0x21FF),
    ("mathematical_operators", 0x2200, 0x22FF),
    ("miscellaneous_technical", 0x2300, 0x23FF),
    ("box_drawing", 0x2500, 0x257F),
    ("block_elements", 0x2580, 0x259F),
    ("geometric_shapes", 0x25A0, 0x25FF),
    ("miscellaneous_symbols", 0x2600, 0x26FF),
    ("dingbats", 0x2700, 0x27BF),
    ("cjk_symbols_punctuation", 0x3000, 0x303F),
    ("halfwidth_fullwidth", 0xFF00, 0xFFEF),
)


def gb2312_level1():
    chars = []
    for row in range(0xB0, 0xD8):
        for cell in range(0xA1, 0xFF):
            try:
                chars.append(bytes((row, cell)).decode("gb2312"))
            except UnicodeDecodeError:
                pass
    assert len(chars) == 3755 and len(set(chars)) == 3755
    return chars


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def subset_one(source, destination, requested, label):
    started = time.monotonic()
    font = TTFont(str(source), recalcTimestamp=False)
    original_cmap = font.getBestCmap()
    original_info = (font["head"].unitsPerEm, font["hhea"].ascent,
                     font["hhea"].descent, font["hhea"].lineGap)
    expected = set(original_cmap).intersection(requested)
    options = subset.Options()
    options.layout_features = []
    options.layout_scripts = []
    options.hinting = False
    options.notdef_outline = True
    options.recalc_timestamp = False
    options.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14]
    options.name_languages = ["*"]
    subsetter = subset.Subsetter(options=options)
    subsetter.populate(unicodes=sorted(requested))
    subsetter.subset(font)
    for tag in ("BASE", "GDEF", "GPOS", "GSUB"):
        if tag in font:
            del font[tag]
    cmap = font.getBestCmap()
    assert set(cmap) == expected, (label, len(cmap), len(expected))
    info = (font["head"].unitsPerEm, font["hhea"].ascent,
            font["hhea"].descent, font["hhea"].lineGap)
    assert info == original_info, (label, info, original_info)
    for table in ("cmap", "glyf", "head", "hhea", "hmtx", "loca", "maxp"):
        assert table in font, (label, table)
    destination.parent.mkdir(parents=True, exist_ok=True)
    font.save(str(destination), reorderTables=True)
    glyphs = font["maxp"].numGlyphs
    font.close()
    data = destination.read_bytes()
    print("FLASH_FONT_BUILT role=%s bytes=%d glyphs=%d mapped=%d sha256=%s seconds=%.2f" % (
        label, len(data), glyphs, len(cmap), sha256(data), time.monotonic() - started), flush=True)
    return {"role": label, "file": destination.name, "bytes": len(data), "sha256": sha256(data),
            "glyphs": glyphs, "mapped": len(cmap), "units_per_em": info[0]}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--weights", nargs="+", choices=TEXT_WEIGHTS, default=list(TEXT_WEIGHTS))
    args = parser.parse_args()
    out = args.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    logging.getLogger("fontTools").setLevel(logging.ERROR)
    requested = set()
    for _, first, last in RANGES:
        requested.update(range(first, last + 1))
    requested.update(ord(ch) for ch in gb2312_level1())
    assets = []
    for weight in args.weights:
        source = TEXT_DIR / ("EspCalcSans-%s.ttf" % weight)
        target = out / source.name
        entry = subset_one(source, target, requested, "text-" + weight.lower())
        entry["source"] = "resources/fonts/EspCalcSans/" + source.name
        entry["source_sha256"] = sha256(source.read_bytes())
        assets.append(entry)
    icon_codes = set(ICON_GLYPHS.values())
    for first, last in ICON_RANGES:
        icon_codes.update(range(first, last + 1))
    entry = subset_one(ICON_SOURCE, out / ICON_SOURCE.name, icon_codes, "icons")
    entry["source"] = "resources/fonts/FluentSystemIcons/" + ICON_SOURCE.name
    entry["source_sha256"] = sha256(ICON_SOURCE.read_bytes())
    entry["glyph_names"] = ICON_GLYPHS
    entry["codepoint_ranges"] = [list(item) for item in ICON_RANGES]
    assets.append(entry)
    manifest = {
        "schema": 1,
        "description": "Generated trimmed fonts for EspCalc internal Flash VFS; not deployed by this tool",
        "text_weights": list(args.weights),
        "coverage": {"ranges": [list(item) for item in RANGES],
                     "gb2312_level1": 3755, "requested_unique": len(requested)},
        "icon_glyphs": ICON_GLYPHS,
        "icon_codepoint_ranges": [list(item) for item in ICON_RANGES],
        "assets": assets,
    }
    (out / "fonts_manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("FLASH_FONTS_OK files=%d bytes=%d out=%s" % (len(assets), sum(a["bytes"] for a in assets), out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
