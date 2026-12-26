#!/usr/bin/env python3
"""Copy the complete EspCalcSans Regular/Medium/Bold TTFs to the board SD card.

Run with the ESP-IDF Python environment (pyserial).  This writes only under
/sd/fonts by default; it does not change the internal VFS, firmware, or app.
Existing files are skipped only after a full SHA-256 readback matches.
"""
from pathlib import Path
import argparse
import base64
import hashlib
import sys
import time

TOOLS = Path(__file__).resolve().parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
from deploy_ui import RawRepl

ROOT = TOOLS.parent
SOURCE_DIR = ROOT / "resources" / "fonts" / "EspCalcSans"
WEIGHTS = ("Regular", "Medium", "Bold")
REMOTE_DIR = "/sd/fonts"


def sha256_file_on_board(repl, remote):
    code = ("import uhashlib,binascii\n"
            "f=open(%r,'rb')\n"
            "h=uhashlib.sha256()\n"
            "n=0\n"
            "while True:\n"
            "    b=f.read(4096)\n"
            "    if not b: break\n"
            "    h.update(b)\n"
            "    n += len(b)\n"
            "f.close()\n"
            "print('SD_FONT_HASH bytes=%%d sha256=%%s' %% (n,binascii.hexlify(h.digest()).decode()))\n") % remote
    return repl.execute(code, timeout=180).strip().splitlines()[-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="COM4")
    parser.add_argument("--chunk", type=int, default=32768)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.chunk < 256 or args.chunk % 4:
        parser.error("--chunk must be a multiple of 4 and at least 256")
    payload = []
    for weight in WEIGHTS:
        name = "EspCalcSans-" + weight + ".ttf"
        data = (SOURCE_DIR / name).read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        payload.append((name, data, digest))
        print("SD_FONT_PLAN name=%s bytes=%d remote=%s/%s sha256=%s" % (name, len(data), REMOTE_DIR, name, digest), flush=True)
    total = sum(len(data) for _, data, _ in payload)
    print("SD_FONT_PLAN_SUMMARY files=%d bytes=%d" % (len(payload), total), flush=True)
    if args.dry_run:
        print("SD_FONT_DRY_RUN")
        return
    started = time.monotonic()
    uploaded = 0
    with RawRepl(args.port) as repl:
        print("SD_FONT_STATVFS_BEFORE " + repl.execute("import os\nprint(os.statvfs('/sd'))\n").strip(), flush=True)
        repl.execute("import os\nfor p in ('/sd', %r):\n    try: os.mkdir(p)\n    except OSError: pass\nprint('SD_FONT_DIR_READY')\n" % REMOTE_DIR)
        for name, data, digest in payload:
            remote = REMOTE_DIR + "/" + name
            existing = None
            try:
                existing = sha256_file_on_board(repl, remote)
            except Exception as exc:
                # Missing file is expected on the first deployment; any other
                # error will surface again during the actual upload.
                print("SD_FONT_EXISTING_UNAVAILABLE name=%s reason=%s: %s" % (name, type(exc).__name__, str(exc)), flush=True)
            expected = "SD_FONT_HASH bytes=%d sha256=%s" % (len(data), digest)
            if existing == expected:
                print("SD_FONT_ALREADY_EXACT name=%s bytes=%d sha256=%s" % (name, len(data), digest), flush=True)
                continue
            print("SD_FONT_UPLOAD_START name=%s bytes=%d existing=%s" % (name, len(data), existing), flush=True)
            repl.execute("f=open(%r,'wb')\nprint('SD_FONT_OPEN')\n" % remote)
            for offset in range(0, len(data), args.chunk):
                piece = data[offset:offset + args.chunk]
                encoded = base64.b64encode(piece).decode("ascii")
                repl.execute("f.write(binascii.a2b_base64(b'%s'))\n" % encoded, timeout=30)
                done = offset + len(piece)
                if (offset // args.chunk + 1) % 16 == 0 or done == len(data):
                    print("SD_FONT_PROGRESS name=%s bytes=%d/%d seconds=%.1f" % (name, done, len(data), time.monotonic() - started), flush=True)
            repl.execute("f.close()\ndel f\nprint('SD_FONT_CLOSED')\n", timeout=15)
            uploaded += 1
            actual = sha256_file_on_board(repl, remote)
            print("SD_FONT_READBACK " + actual, flush=True)
            if actual != expected:
                raise RuntimeError("readback differs for %s: expected %s" % (name, expected))
        # Final independent pass over every expected file, including skipped ones.
        for name, data, digest in payload:
            remote = REMOTE_DIR + "/" + name
            actual = sha256_file_on_board(repl, remote)
            expected = "SD_FONT_HASH bytes=%d sha256=%s" % (len(data), digest)
            print("SD_FONT_FINAL name=%s exact=%s %s" % (name, actual == expected, actual), flush=True)
            if actual != expected:
                raise RuntimeError("final readback differs for %s" % name)
        print("SD_FONT_STATVFS_AFTER " + repl.execute("import os\nprint(os.statvfs('/sd'))\n").strip(), flush=True)
    print("SD_FONTS_DEPLOY_OK files=%d bytes=%d uploaded=%d skipped=%d seconds=%.1f" % (len(payload), total, uploaded, len(payload) - uploaded, time.monotonic() - started), flush=True)


if __name__ == "__main__":
    main()
