#!/usr/bin/env python3
r"""Write the trimmed fonts and T9 lexicons to the board internal Flash VFS.

Requires the ESP-IDF Python environment (pyserial) and a board at the normal
raw REPL (default COM4).  This changes ONLY /resources/{fonts,icons,t9} on
the internal VFS; it does not rewrite firmware, /sd, or application files.

Inputs:
  build/flash_bundle/fonts/*      made by tools/build_flash_fonts.py
  resources/t9/{zh,en}.t9 + manifests (checked in)
User action before first real upload: run tools/build_flash_fonts.py.
"""
from pathlib import Path
import argparse
import base64
import hashlib
import json
import time

from deploy_ui import RawRepl

ROOT = Path(__file__).resolve().parents[1]
FONT_DIR = ROOT / "build/flash_bundle/fonts"
T9_DIR = ROOT / "resources/t9"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def build_plan():
    """Return (name, local path, remote path, data, expected sha256), checking all inputs."""
    font_manifest = json.loads((FONT_DIR / "fonts_manifest.json").read_text(encoding="utf-8"))
    entries = {entry["file"]: entry for entry in font_manifest["assets"]}
    plan = []
    for name in ("EspCalcSans-Regular.ttf", "EspCalcSans-Medium.ttf", "EspCalcSans-Bold.ttf"):
        local = FONT_DIR / name
        data = local.read_bytes()
        expected = entries[name]
        if len(data) != expected["bytes"] or sha256(data) != expected["sha256"]:
            raise RuntimeError("generated font does not match fonts_manifest: %s" % name)
        plan.append((name, local, "/resources/fonts/" + name, data, expected["sha256"]))
    icon = "FluentSystemIcons-Regular.ttf"
    data = (FONT_DIR / icon).read_bytes()
    expected = entries[icon]
    if len(data) != expected["bytes"] or sha256(data) != expected["sha256"]:
        raise RuntimeError("generated icon font does not match fonts_manifest")
    plan.append(("icons/" + icon, FONT_DIR / icon, "/resources/icons/" + icon, data, expected["sha256"]))
    local = FONT_DIR / "fonts_manifest.json"
    data = local.read_bytes()
    plan.append(("fonts/manifest.json", local, "/resources/fonts/manifest.json", data, sha256(data)))
    t9_manifest = json.loads((T9_DIR / "manifest.json").read_text(encoding="utf-8"))
    for lang in ("zh", "en"):
        expected = t9_manifest["datasets"][lang]
        local = T9_DIR / expected["file"]
        data = local.read_bytes()
        if len(data) != expected["bytes"] or sha256(data) != expected["sha256"]:
            raise RuntimeError("T9 asset does not match checked-in manifest: %s" % local)
        plan.append(("t9/" + expected["file"], local, "/resources/t9/" + expected["file"], data, expected["sha256"]))
    local = T9_DIR / "manifest.json"
    data = local.read_bytes()
    plan.append(("t9/manifest.json", local, "/resources/t9/manifest.json", data, sha256(data)))
    return plan


def board_sha(repl, remote):
    code = ("import os,binascii\n"
            "p=" + repr(remote) + "\n"
            "try:\n n=os.stat(p)[6]\nexcept OSError:\n print('MISSING')\nelse:\n"
            " try:\n  import hashlib\n except ImportError:\n  import uhashlib as hashlib\n"
            " h=hashlib.sha256()\n f=open(p,'rb')\n while True:\n  b=f.read(4096)\n  if not b: break\n  h.update(b)\n f.close()\n"
            " print('PRESENT',n,binascii.hexlify(h.digest()).decode())\n")
    return repl.execute(code, timeout=180).strip().splitlines()[-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", default="COM4")
    parser.add_argument("--chunk", type=int, default=32768)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.chunk < 256 or args.chunk % 4:
        parser.error("--chunk must be a multiple of 4 and at least 256")
    plan = build_plan()
    total = sum(len(data) for _, _, _, data, _ in plan)
    for name, local, remote, data, digest in plan:
        print("FLASH_ASSET_PLAN name=%s bytes=%d -> %s sha256=%s" % (name, len(data), remote, digest), flush=True)
    print("FLASH_ASSET_TOTAL files=%d bytes=%d" % (len(plan), total), flush=True)
    if args.dry_run:
        print("FLASH_ASSET_DRY_RUN")
        return 0
    started = time.monotonic()
    with RawRepl(args.port) as repl:
        print("FLASH_VFS_BEFORE %s" % repl.execute("import os\nprint(os.statvfs('/'))").strip(), flush=True)
        root_list = repl.execute("import os\nprint(os.listdir('/'))").strip()
        print("FLASH_ROOT_BEFORE %s" % root_list, flush=True)
        dirs = ["/resources", "/resources/fonts", "/resources/icons", "/resources/t9"]
        code = "import os\nfor p in " + repr(tuple(dirs)) + ":\n try: os.mkdir(p)\n except OSError: pass\n"
        repl.execute(code)
        for name, local, remote, data, digest in plan:
            expected = digest
            state = board_sha(repl, remote)
            if state == "PRESENT %d %s" % (len(data), digest):
                print("FLASH_ASSET_ALREADY_OK name=%s sha256_exact=True" % name, flush=True)
                continue
            if state.startswith("PRESENT"):
                print("FLASH_ASSET_REPLACE name=%s previous=%s" % (name, state), flush=True)
            repl.execute("import binascii\nf=open(%r,'wb')\n" % remote)
            for offset in range(0, len(data), args.chunk):
                piece = data[offset:offset + args.chunk]
                encoded = base64.b64encode(piece).decode("ascii")
                repl.execute("f.write(binascii.a2b_base64(b'%s'))" % encoded, timeout=30)
            repl.execute("f.close()\ndel f", timeout=15)
            actual = board_sha(repl, remote)
            if actual != "PRESENT %d %s" % (len(data), digest):
                raise RuntimeError("read-back mismatch for %s: %s (wanted %d %s)" % (remote, actual, len(data), digest))
            print("FLASH_ASSET_OK name=%s bytes=%d sha256_exact=True seconds=%.1f" % (name, len(data), time.monotonic() - started), flush=True)
        print("FLASH_VFS_AFTER %s" % repl.execute("import os\nprint(os.statvfs('/'))").strip(), flush=True)
        print("FLASH_RESOURCES_AFTER %s" % repl.execute("import os\nprint(os.listdir('/resources'),os.listdir('/resources/fonts'),os.listdir('/resources/icons'),os.listdir('/resources/t9'))").strip(), flush=True)
    print("FLASH_ASSETS_DEPLOY_OK files=%d bytes=%d seconds=%.1f" % (len(plan), total, time.monotonic() - started), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())