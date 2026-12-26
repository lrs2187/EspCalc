#!/usr/bin/env python3
"""Validate EspCalc Sans coverage, provenance, shaping, and browser acceptance.

This is deliberately stricter than opening the fonts in one renderer:
  * all three hashes and static name/metric tables are checked;
  * EVERY mapped glyph outline and advance is compared with its declared source;
  * HarfBuzz confirms mixed-script shaping, ligatures, kerning and static weights;
  * the OpenType Sanitizer (OTS) must accept each font.
"""
from __future__ import annotations

import argparse
import gc
import hashlib
import sys
import tempfile
from pathlib import Path

import uharfbuzz as hb
from fontTools.ttLib import TTFont
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.varLib.instancer import instantiateVariableFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_espcalc_sans as build  # noqa: E402

EXPECTED = {
    "Regular": {
        "sha256": "474f39bfa52d2f4c2a30cf95f83bf9de6688f6befb0050bc36329d094236bc92",
        "bytes": 10742764,
        "weight": 400,
        "legacy_family": "EspCalc Sans",
        "legacy_subfamily": "Regular",
        "mac_style": 0x0000,
        "fs_selection": 0x00C0,
    },
    "Medium": {
        "sha256": "bb1fe4c1144347c388e92ed1a733364cd48a2cc400caa22f404de5b1f30147d2",
        "bytes": 10735748,
        "weight": 500,
        "legacy_family": "EspCalc Sans Medium",
        "legacy_subfamily": "Regular",
        "mac_style": 0x0000,
        "fs_selection": 0x00C0,
    },
    "Bold": {
        "sha256": "735e0883882f2bb31c450dc3ef17485e4a955526d624478299be131973c6b118",
        "bytes": 10734816,
        "weight": 700,
        "legacy_family": "EspCalc Sans",
        "legacy_subfamily": "Bold",
        "mac_style": 0x0001,
        "fs_selection": 0x00A0,
    },
}
GLYPH_COUNT = 34328
CMAP_COUNT = 33326
LATIN_COUNT = 2965
SC_ONLY_COUNT = 30361
SAMPLES = [
    "EspCalc 计算器 12×34=408",
    "函数计算，文本输入，日常阅读。",
    "中英混排，一套家族完成。",
    "EspCalc 中英混排 0123456789",
    "12 × 34 = 408    √2 ≈ 1.414",
    "±π∞√≥≤≠≈°′″µΩ ÷→←↑↓•·…",
    "中文，。！？：；（）【】《》“”‘’、",
    "AVATAR To Wa office affine flow",
    "壹贰叁肆伍陆柒捌玖拾 零一二三四五六七八九十百千万亿",
    "ΑΒΓΔαβγδ Ωω  Привет мир",
]
EXPECTED_SHA_SOURCE = "a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def loaded_static_sc(variable_path: Path, weight: int):
    """Instantiate SC, then save/reload it as the build does.

    Saving glyf compiles the variable instance's fractional coordinates to integer
    font units. Comparing the merged binary with this reloaded static is therefore
    an exact check, not a rounding guess.
    """
    scratch = tempfile.TemporaryDirectory(prefix="espcalc-sans-validate-")
    raw = instantiateVariableFont(TTFont(variable_path), {"wght": weight}, inplace=False, optimize=True)
    static_path = Path(scratch.name) / f"NotoSansSC-{weight}.ttf"
    raw.save(static_path)
    raw.close()
    return TTFont(static_path), scratch


def signature(glyphs, name: str):
    pen = DecomposingRecordingPen(glyphs)
    glyphs[name].draw(pen)
    return tuple(pen.value)


def check_metadata_and_files(fonts: Path, sources: Path) -> None:
    for name, expected in build.SOURCE_SHA256.items():
        require(digest(sources / name) == expected, f"source hash changed: {name}")
    for style, info in EXPECTED.items():
        path = fonts / f"EspCalcSans-{style}.ttf"
        require(path.is_file(), f"missing {path}")
        require(path.stat().st_size == info["bytes"], f"{style}: byte size")
        require(digest(path) == info["sha256"], f"{style}: output SHA-256")
        print(f"FILE OK {path.name} bytes={info['bytes']} sha256={info['sha256']}", flush=True)


def verify_one(style: str, path: Path, sources: Path) -> None:
    info = EXPECTED[style]
    weight = info["weight"]
    dst = TTFont(path)
    latin = TTFont(sources / f"NotoSans-{style}.ttf")
    sc, scratch = loaded_static_sc(sources / "NotoSansSC-VF.ttf", weight)

    # Family naming and static style metadata.
    name = dst["name"]
    expected_names = {
        1: info["legacy_family"], 2: info["legacy_subfamily"],
        4: f"EspCalc Sans {style}", 6: f"EspCalcSans-{style}",
        16: "EspCalc Sans", 17: style, 21: "EspCalc Sans", 22: style,
    }
    for name_id, expected in expected_names.items():
        require(name.getDebugName(name_id) == expected, f"{style}: nameID {name_id}")
    require("EspCalc Sans" in name.getDebugName(1), f"{style}: family not renamed")
    require("SIL Open Font License, Version 1.1" in name.getDebugName(13), f"{style}: license metadata")
    require("Copyright 2022 The Noto Project Authors" in name.getDebugName(0), f"{style}: Latin copyright")
    require("Copyright 2014-2021 Adobe" in name.getDebugName(0), f"{style}: SC copyright")
    require(dst["OS/2"].usWeightClass == weight, f"{style}: weight")
    require(dst["OS/2"].fsSelection == info["fs_selection"], f"{style}: fsSelection")
    require(dst["head"].macStyle == info["mac_style"], f"{style}: macStyle")
    require(dst["head"].fontRevision == 1.0, f"{style}: revision")
    require(dst["OS/2"].achVendID == "ESPC", f"{style}: vendor id")
    require(dst["maxp"].numGlyphs == GLYPH_COUNT, f"{style}: glyph count")
    forbidden = {"fvar", "gvar", "avar", "HVAR", "VVAR", "MVAR", "STAT", "vhea", "vmtx"}
    present_forbidden = forbidden.intersection(dst.keys())
    require(not present_forbidden, f"{style}: leftover variable/vertical tables {present_forbidden}")

    # Coverage is the exact union. For shared codepoints Latin wins.
    dcmap, lcmap, scmap = dst.getBestCmap(), latin.getBestCmap(), sc.getBestCmap()
    require(len(lcmap) == LATIN_COUNT and len(scmap) == 30890, f"{style}: source cmap counts")
    require(len(dcmap) == CMAP_COUNT, f"{style}: final cmap count")
    require(set(dcmap) == set(lcmap) | set(scmap), f"{style}: not exact source cmap union")
    # Shared codepoints must resolve to Latin outlines (internal glyph names may be uniquified by the merger).

    # Compare outlines and advance widths against the actual source fonts.
    dgs, lgs, sgs = dst.getGlyphSet(), latin.getGlyphSet(), sc.getGlyphSet()
    for cp, lname in lcmap.items():
        dname = dcmap[cp]
        require(dst["hmtx"][dname] == latin["hmtx"][lname], f"{style}: Latin advance changed U+{cp:04X}")
        require(signature(dgs, dname) == signature(lgs, lname), f"{style}: Latin outline changed U+{cp:04X}")
    sc_only = [cp for cp in scmap if cp not in lcmap]
    require(len(sc_only) == SC_ONLY_COUNT, f"{style}: wrong SC-only split count")
    for cp in sc_only:
        sname, dname = scmap[cp], dcmap[cp]
        require(dst["hmtx"][dname] == sc["hmtx"][sname], f"{style}: SC advance changed U+{cp:04X}")
        require(signature(dgs, dname) == signature(sgs, sname), f"{style}: SC outline changed U+{cp:04X}")
    print(
        f"OUTLINES OK {style}: Latin={len(lcmap)}/{len(lcmap)} SC-only={len(sc_only)}/{len(sc_only)} "
        f"matched outlines+advances; shared={len(set(lcmap).intersection(scmap))} resolved to Noto Sans",
        flush=True,
    )

    # HarfBuzz shaping checks, using GID -> fontTools glyph name for readable evidence.
    order = dst.getGlyphOrder()
    hbface = hb.Face(hb.Blob.from_file_path(str(path)))
    hbfont = hb.Font(hbface)
    def shape(text: str, features=None):
        buffer = hb.Buffer()
        buffer.add_str(text)
        buffer.guess_segment_properties()
        hb.shape(hbfont, buffer, features if features is not None else {"kern": True, "liga": True})
        names = [order[item.codepoint] for item in buffer.glyph_infos]
        advances = [pos.x_advance for pos in buffer.glyph_positions]
        require(all(0 < item.codepoint < len(order) for item in buffer.glyph_infos), f"{style}: GID out of range")
        return names, advances

    for sample in SAMPLES:
        names, advances = shape(sample)
        require(len(names) > 0 and all(name != ".notdef" for name in names), f"{style}: .notdef in shape of {sample!r}")
        require(len(names) == len(advances), f"{style}: shaping position count")
    lig_names, _ = shape("ffi")
    lig_names_raw, _ = shape("ffi", {"kern": True, "liga": False})
    require(len(lig_names) == 1 and len(lig_names_raw) == 3, f"{style}: Latin ffi ligature")
    office_names, _ = shape("office")
    require(len(office_names) == 4, f"{style}: office ligature (expected o + ffi + c + e)")
    kern_on = sum(shape("AV", {"kern": True, "liga": True})[1])
    kern_off = sum(shape("AV", {"kern": False, "liga": False})[1])
    require(kern_on < kern_off, f"{style}: AV kerning not applied")
    digit_advances = set(shape("0123456789")[1])
    require(len(digit_advances) == 1, f"{style}: decimal digits not tabular")
    a_advance = shape("A")[1][0]
    require(a_advance > 0, f"{style}: Latin advance")
    han_gid = dcmap[ord("计")]
    han = dst["glyf"][han_gid]
    bbox = (han.xMin, han.yMin, han.xMax, han.yMax)
    print(
        f"SHAPING OK {style}: samples={len(SAMPLES)} ffi->{lig_names[0]} office={len(office_names)} glyphs "
        f"AV_kerned={kern_on} unkerned={kern_off} tabular_digit_advance={next(iter(digit_advances))} "
        f"Latin_A_advance={a_advance} Han_ji_bbox={bbox}",
        flush=True,
    )
    globals().setdefault("_EVIDENCE", {})[style] = {"A": a_advance, "han_bbox": bbox}

    dst.close(); latin.close(); sc.close(); scratch.cleanup()
    gc.collect()


def check_ots(fonts: Path) -> int:
    import ots
    total_warnings = 0
    allowed_warning = "WARNING: Layout: tags aren't arranged alphabetically."
    for style in EXPECTED:
        path = fonts / f"EspCalcSans-{style}.ttf"
        result = ots.sanitize(str(path), check=False, capture_output=True)
        stdout = result.stdout.decode("utf-8", "replace").strip()
        stderr = result.stderr.decode("utf-8", "replace").strip()
        require(result.returncode == 0, f"OTS rejected {style}: {stdout} {stderr[:1000]}")
        require("sanitized successfully" in stdout, f"OTS no success message for {style}: {stdout!r}")
        lines = [line.strip() for line in stderr.splitlines() if line.strip()]
        unexpected = [line for line in lines if line != allowed_warning]
        require(not unexpected, f"OTS unexpected diagnostics for {style}: {unexpected[:3]}")
        total_warnings += len(lines)
        print(f"OTS OK {style}: returncode=0; accepted; {len(lines)} benign layout-tag ordering warnings", flush=True)
    return total_warnings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fonts", type=Path, default=HERE / "EspCalcSans")
    parser.add_argument("--sources", type=Path, default=HERE / "sources")
    args = parser.parse_args()
    fonts = args.fonts.resolve()
    sources = args.sources.resolve()
    check_metadata_and_files(fonts, sources)
    for style in EXPECTED:
        verify_one(style, fonts / f"EspCalcSans-{style}.ttf", sources)
    evidence = globals()["_EVIDENCE"]
    require(len({evidence[s]["A"] for s in EXPECTED}) == 3, "three static weights do not have distinct Latin advances")
    require(len({evidence[s]["han_bbox"] for s in EXPECTED}) == 3, "three static weights do not have distinct Han outlines")
    print("WEIGHTS OK: distinct advances for Latin A and distinct Han outline bounds at 400/500/700")
    warnings = check_ots(fonts)
    print(
        f"RESULT PASS ESPCALC_SANS: 3 fonts; 33326/33326 cmap union; 99978/99978 source-matched "
        f"outlines+advances; mixed-script shaping; OTS accepted; benign warnings={warnings}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
