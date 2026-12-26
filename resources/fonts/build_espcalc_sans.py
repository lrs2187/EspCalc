#!/usr/bin/env python3
"""Build the static EspCalc Sans font family from the vendored Noto sources.

Noto Sans (latin-greek-cyrillic) supplies every codepoint it covers. The
remaining codepoints, including Han characters and full-width punctuation,
come from Noto Sans SC. The SC variable source is first pinned to the three
requested weights. Its shared-codepoint cmap entries are then removed before
merging, so the result needs no locl rule to choose the Latin outlines.

This is a derivative font build; it is not an official Noto release.
"""
from __future__ import annotations

import argparse
import calendar
import gc
import hashlib
import tempfile
import time
from pathlib import Path

from fontTools import subset
from fontTools.merge import Merger, Options as MergeOptions
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parent
DEFAULT_SOURCES = ROOT / "sources"
DEFAULT_OUTPUT = ROOT / "EspCalcSans"

WEIGHTS = (("Regular", 400), ("Medium", 500), ("Bold", 700))

# Inputs are unmodified upstream files placed in ./sources.
SOURCE_SHA256 = {
    "NotoSans-Regular.ttf": "f3961a9cde016d41a4879aecda1474d3a36d6bf54fa0e4643de029cc2248b0e8",
    "NotoSans-Medium.ttf": "220e74546aee1b9a17cd50025dd917a064d0224e653f562287446c2328e4160b",
    "NotoSans-Bold.ttf": "87cb2d84472a7d66da659ee47b6cdb9552326e8c128245231f191b6ac72529d9",
    "NotoSansSC-VF.ttf": "a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da",
}

FONT_REVISION = 1.0
# Fixed for a reproducible output; 1904-01-01 is the OpenType epoch.
MODIFIED_UTC = (2026, 12, 19, 10, 0, 0)
OPENTYPE_EPOCH_OFFSET = 2082844800

COPYRIGHT = (
    "Copyright 2022 The Noto Project Authors "
    "(https://github.com/notofonts/latin-greek-cyrillic). "
    "Copyright 2014-2021 Adobe (http://www.adobe.com/), "
    "with Reserved Font Name 'Source'."
)
TRADEMARK = (
    "Noto is a trademark of Google LLC. "
    "Source is a trademark of Adobe in the United States and/or other countries."
)
LICENSE_SHORT = (
    "This Font Software is licensed under the SIL Open Font License, Version 1.1. "
    "This license is available with a FAQ at: https://scripts.sil.org/OFL"
)
DESCRIPTION = (
    "EspCalc Sans combines glyphs from Noto Sans 2.015 (Latin, Greek, Cyrillic "
    "and shared symbols) with Noto Sans SC 2.004-H2 (Han and remaining symbols), "
    "using static weight instances 400, 500 and 700. This is a renamed derivative "
    "font build for the EspCalc project, not an official Noto release."
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_sources(sources: Path) -> None:
    for name, expected in SOURCE_SHA256.items():
        path = sources / name
        if not path.is_file():
            raise FileNotFoundError(f"missing source font: {path}")
        actual = sha256(path)
        if actual != expected:
            raise RuntimeError(f"unexpected SHA-256 for {name}: {actual}")
        print(f"source OK  {name}  {actual}", flush=True)


def make_static_instance(variable: Path, weight: int, output: Path) -> None:
    font = TTFont(variable)
    fixed = instantiateVariableFont(font, {"wght": weight}, inplace=False, optimize=True)
    fixed.save(output)
    fixed.close()
    font.close()


def make_sc_fallback(cjk_static: Path, latin_codepoints: set[int], output: Path) -> tuple[int, int]:
    """Keep only SC's side of the codepoint split and save a temporary font."""
    font = TTFont(cjk_static)
    sc_codepoints = set(font.getBestCmap())
    wanted = sorted(sc_codepoints - latin_codepoints)

    options = subset.Options()
    options.notdef_glyph = True
    options.glyph_names = True
    options.layout_features = ["*"]
    options.layout_scripts = ["*"]
    options.name_IDs = ["*"]
    options.name_languages = ["*"]
    # The output is for horizontal use. The Latin source has no vertical tables,
    # and fontTools' merger cannot combine a missing vhea/vmtx with SC's copy.
    options.drop_tables += ["vhea", "vmtx", "STAT"]

    subsetter = subset.Subsetter(options=options)
    subsetter.populate(unicodes=wanted)
    subsetter.subset(font)
    remaining = set(font.getBestCmap())
    if remaining != set(wanted):
        raise RuntimeError(
            f"SC subset coverage mismatch: missing={len(set(wanted) - remaining)} "
            f"extra={len(remaining - set(wanted))}"
        )
    font.save(output)
    glyphs = font["maxp"].numGlyphs
    font.close()
    return len(wanted), glyphs


def finalize(raw: TTFont, style: str, weight: int, output: Path) -> None:
    """Rename the derivative and set consistent static style metadata."""
    ps_name = f"EspCalcSans-{style}"
    # Follow OpenType's legacy/typographic naming convention for non-RIBBI Medium.
    legacy_family = "EspCalc Sans Medium" if style == "Medium" else "EspCalc Sans"
    legacy_subfamily = "Bold" if style == "Bold" else "Regular"

    names = {
        0: COPYRIGHT,
        1: legacy_family,
        2: legacy_subfamily,
        3: f"1.000;ESPC;{ps_name}",
        4: f"EspCalc Sans {style}",
        5: "Version 1.000; EspCalc Sans derivative of Noto Sans 2.015 and Noto Sans SC 2.004-H2",
        6: ps_name,
        7: TRADEMARK,
        8: "EspCalc Project (derivative font assembly; original glyph designs by Noto contributors)",
        9: "EspCalc Sans assembly; original designs: Noto Sans by Monotype Design Team and contributors; Noto Sans SC by Adobe and Google Noto contributors.",
        10: DESCRIPTION,
        13: LICENSE_SHORT,
        14: "https://scripts.sil.org/OFL",
        16: "EspCalc Sans",
        17: style,
        21: "EspCalc Sans",
        22: style,
    }
    table = raw["name"]
    table.names = []
    for name_id, text in names.items():
        table.setName(text, name_id, 3, 1, 0x409)

    raw["head"].fontRevision = FONT_REVISION
    raw["head"].macStyle = 0x0001 if style == "Bold" else 0
    raw["head"].modified = calendar.timegm(MODIFIED_UTC) + OPENTYPE_EPOCH_OFFSET

    os2 = raw["OS/2"]
    os2.usWeightClass = weight
    os2.achVendID = "ESPC"
    # fsSelection bits: 5=BOLD, 6=REGULAR, 7=USE_TYPO_METRICS.
    # Match Noto Sans static convention: regular/medium are REGULAR; bold is BOLD.
    os2.fsSelection = 0x00A0 if style == "Bold" else 0x00C0
    os2.recalcAvgCharWidth(raw)

    raw.save(output)


def build_one(style: str, weight: int, sources: Path, scratch: Path, output_dir: Path) -> None:
    t0 = time.time()
    latin_path = sources / f"NotoSans-{style}.ttf"
    variable_path = sources / "NotoSansSC-VF.ttf"
    cjk_static = scratch / f"NotoSansSC-{style}.ttf"
    cjk_fallback = scratch / f"NotoSansSC-{style}-fallback.ttf"

    latin = TTFont(latin_path)
    latin_codepoints = set(latin.getBestCmap())
    latin.close()

    print(f"[{style}] instancing SC wght={weight} ...", flush=True)
    make_static_instance(variable_path, weight, cjk_static)

    print(f"[{style}] splitting codepoints and subsetting SC ...", flush=True)
    sc_count, sc_glyphs = make_sc_fallback(cjk_static, latin_codepoints, cjk_fallback)

    print(f"[{style}] merging ...", flush=True)
    latin = TTFont(latin_path)
    cjk = TTFont(cjk_fallback)
    raw = Merger(options=MergeOptions()).merge([latin, cjk])

    output = output_dir / f"EspCalcSans-{style}.ttf"
    print(f"[{style}] naming and saving {output.name} ...", flush=True)
    finalize(raw, style, weight, output)
    raw.close()
    cjk.close()
    latin.close()

    check = TTFont(output, lazy=True)
    glyphs = check["maxp"].numGlyphs
    mapped = len(check.getBestCmap())
    check.close()
    print(
        f"[{style}] OK glyphs={glyphs} cmap={mapped} latin_map={len(latin_codepoints)} "
        f"sc_fallback_map={sc_count} sc_subset_glyphs={sc_glyphs} "
        f"bytes={output.stat().st_size} seconds={time.time()-t0:.1f} "
        f"sha256={sha256(output)}",
        flush=True,
    )
    gc.collect()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, default=DEFAULT_SOURCES)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    sources = args.sources.resolve()
    output_dir = args.output.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    verify_sources(sources)
    started = time.time()
    with tempfile.TemporaryDirectory(prefix="espcalc-sans-build-") as temp:
        scratch = Path(temp)
        for style, weight in WEIGHTS:
            build_one(style, weight, sources, scratch, output_dir)
    print(f"All weights built in {time.time()-started:.1f}s -> {output_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
