#!/usr/bin/env python3
"""Copy the checked-in sample quick apps (resources/apps/*) to /sd/apps/."""
from pathlib import Path
import argparse
import base64

from deploy_ui import RawRepl

ROOT = Path(__file__).resolve().parents[1]
APPS_DIR = ROOT / "resources/apps"


def build_plan(source=APPS_DIR):
    """Return (local path, remote path, bytes) for every sample app file."""
    source = Path(source)
    if not source.is_dir():
        raise RuntimeError("sample apps directory is missing: %s" % source)
    plan = []
    for app_dir in sorted(p for p in source.iterdir() if p.is_dir()):
        manifest = app_dir / "manifest.json"
        if not manifest.is_file():
            raise RuntimeError("sample app has no manifest.json: %s" % app_dir)
        for path in sorted(app_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(app_dir)
            if "__pycache__" in rel.parts or path.suffix == ".pyc":
                continue
            remote = "/sd/apps/" + app_dir.name + "/" + "/".join(rel.parts)
            plan.append((path, remote, path.read_bytes()))
    if not plan:
        raise RuntimeError("no sample apps found in %s" % source)
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="COM4")
    parser.add_argument("--chunk", type=int, default=4096)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    plan = build_plan()
    for local, remote, data in plan:
        print("QUICKAPP_PLAN %s bytes=%d -> %s" % (local.relative_to(ROOT), len(data), remote))
    print("QUICKAPP_TOTAL files=%d bytes=%d" % (len(plan), sum(len(d) for _, _, d in plan)))
    if args.dry_run:
        print("QUICKAPP_DRY_RUN")
        return 0
    dirs = sorted({remote.rsplit("/", 1)[0] for _, remote, _ in plan})
    with RawRepl(args.port) as repl:
        setup = "import os\nfor p in " + repr(("/sd/apps",) + tuple(dirs)) + ":\n try: os.mkdir(p)\n except OSError: pass\n"
        repl.execute(setup)
        for local, remote, data in plan:
            repl.execute("import binascii\nf=open(%r,'wb')\n" % remote)
            for offset in range(0, len(data), args.chunk):
                piece = data[offset:offset + args.chunk]
                encoded = base64.b64encode(piece).decode("ascii")
                repl.execute("f.write(binascii.a2b_base64(b'%s'))" % encoded, timeout=30)
            repl.execute("f.close()\ndel f", timeout=15)
            print("QUICKAPP_OK %s bytes=%d" % (remote, len(data)), flush=True)
        listing = repl.execute("import os\nprint(os.listdir('/sd/apps'))").strip()
        print("QUICKAPP_SD_APPS %s" % listing)
    print("QUICKAPP_DEPLOY_OK files=%d" % len(plan))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
