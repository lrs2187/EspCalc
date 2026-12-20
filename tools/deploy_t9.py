#!/usr/bin/env python3
"""Upload the three checked-in T9 assets to /sd/resources/t9 and hash-read them back.

Use the ESP-IDF Python environment (pyserial).  This uploads data only; it does
not deploy Python code, reset the board, or modify internal Flash.
"""
from pathlib import Path
import argparse
import base64
import hashlib
import time

from deploy_ui import RawRepl

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ("manifest.json", "en.t9", "zh.t9")
REMOTE_DIR = "/sd/resources/t9"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="COM4")
    parser.add_argument("--chunk", type=int, default=32768)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.chunk < 256 or args.chunk % 4:
        parser.error("--chunk must be a multiple of 4 and at least 256")
    payload = []
    for name in ASSETS:
        data = (ROOT / "resources" / "t9" / name).read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        payload.append((name, data, digest))
        print("T9_ASSET_PLAN name=%s bytes=%d remote=%s/%s sha256=%s" % (name, len(data), REMOTE_DIR, name, digest), flush=True)
    if args.dry_run:
        print("T9_ASSET_DRY_RUN files=%d bytes=%d" % (len(payload), sum(len(data) for _, data, _ in payload)))
        return
    started = time.monotonic()
    with RawRepl(args.port) as repl:
        make_dirs = "import os\nfor p in ('/sd', '/sd/resources', %r):\n    try: os.mkdir(p)\n    except OSError: pass\n" % REMOTE_DIR
        repl.execute(make_dirs)
        for name, data, digest in payload:
            remote = REMOTE_DIR + "/" + name
            repl.execute("f=open(%r,'wb')" % remote)
            for offset in range(0, len(data), args.chunk):
                piece = data[offset:offset + args.chunk]
                encoded = base64.b64encode(piece).decode("ascii")
                repl.execute("f.write(binascii.a2b_base64(b'%s'))" % encoded, timeout=30)
            repl.execute("f.close()\ndel f", timeout=15)
            # uhashlib on MicroPython; avoid readinto/hexdigest-only CPython assumptions.
            # Concatenate values: the percent signs belong to the board-side print.
            verify = ("import uhashlib,binascii\n"
                      "h=uhashlib.sha256()\nn=0\n"
                      "f=open(" + repr(remote) + ",'rb')\n"
                      "while True:\n    b=f.read(4096)\n    if not b: break\n    h.update(b)\n    n+=len(b)\n"
                      "f.close()\n"
                      "print('T9_ON_SD name=" + name + " bytes=%d sha256=%s' % (n,binascii.hexlify(h.digest()).decode()))\n")
            out = repl.execute("import binascii\n" + verify, timeout=180).strip().splitlines()[-1]
            expected = "T9_ON_SD name=%s bytes=%d sha256=%s" % (name, len(data), digest)
            print(out, flush=True)
            if out != expected:
                raise RuntimeError("readback differs for %s: expected %s" % (name, expected))
            print("T9_ASSET_OK name=%s sha256_exact=True seconds=%.1f" % (name, time.monotonic() - started), flush=True)
    print("T9_DEPLOY_OK files=%d bytes=%d" % (len(payload), sum(len(data) for _, data, _ in payload)))


if __name__ == "__main__":
    main()
