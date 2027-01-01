#!/usr/bin/env python3
"""Deploy the flat src/ application tree to EspCalc's MicroPython filesystem.

Uses the active USB Serial/JTAG raw REPL (default COM4).  Python source
src/**/*.py and the whitelisted onboard prebaked mask asset are uploaded:
src/main.py -> /main.py, src/firefly -> /firefly, etc.  Existing unrelated
files such as /boot.py and /splash_timing.log are not deleted.  Retired
firefly_ui and mini_apps trees are removed during deployment, and files that
no longer exist under the managed firefly/views trees are pruned.  Requires the
ESP-IDF venv's pyserial; no mpremote/esptool dependency.  Uploaded hashes
are read back and checked.  --reset only requests a MicroPython soft reset;
it does not perform a hardware reset or switch OTA boot slots.
"""
from pathlib import Path
import argparse
import base64
import hashlib
import time

import serial

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
CHUNK = 3072
STALE_PACKAGES = ('firefly_ui', 'mini_apps')
MANAGED_PACKAGES = ('firefly', 'views')
# Binary UI data shipped on internal Flash with the Python package.  The full
# SD TTF is a separate copied-by-hand asset, deliberately not uploaded here.
BINARY_ASSETS = ('firefly/core/regular16.bin',)


def read_until(ser, marker, timeout):
    end = time.monotonic() + timeout
    out = bytearray()
    while marker not in out and time.monotonic() < end:
        data = ser.read(ser.in_waiting or 1)
        if data:
            out += data
        else:
            time.sleep(0.01)
    return bytes(out)


def drain(ser, seconds):
    end = time.monotonic() + seconds
    out = bytearray()
    while time.monotonic() < end:
        data = ser.read(ser.in_waiting or 1)
        if data:
            out += data
        else:
            time.sleep(0.01)
    return bytes(out)


class RawRepl:
    def __init__(self, port, baud=115200):
        self.ser = serial.Serial(port, baud, timeout=0.1, write_timeout=10)

    def __enter__(self):
        time.sleep(0.2)
        # A too-fast Ctrl-C/Ctrl-B/Ctrl-A burst can land in the traceback or
        # friendly line editor and leave the board echoing edited lines rather
        # than accepting raw code.  Interrupt, let each REPL transition drain,
        # then check the raw header before returning.
        self.ser.reset_input_buffer()
        self.ser.write(b'\r\n')
        drain(self.ser, 0.5)
        self.ser.write(b'\x03')
        drain(self.ser, 1.0)
        self.ser.write(b'\x02')
        time.sleep(0.2)
        drain(self.ser, 0.6)
        self.ser.write(b'\x03\x03')
        time.sleep(0.2)
        self.ser.reset_input_buffer()
        self.ser.write(b'\x01')
        time.sleep(0.3)
        intro = drain(self.ser, 1.0)
        if b'raw REPL' not in intro:
            raise RuntimeError('raw REPL did not open: %r' % intro[:200])
        return self

    def execute(self, code, timeout=15):
        self.ser.write(code.encode('utf-8') if isinstance(code, str) else code)
        self.ser.write(b'\x04')
        end = time.monotonic() + timeout
        raw = bytearray()
        while raw.count(b'\x04') < 2 and time.monotonic() < end:
            data = self.ser.read(self.ser.in_waiting or 1)
            if data:
                raw += data
        if raw.count(b'\x04') < 2:
            raise RuntimeError('raw REPL timeout: %r' % bytes(raw[:300]))
        head, _, rest = bytes(raw).partition(b'\x04')
        stdout = head[2:] if head.startswith(b'OK') else b''
        stderr, _, tail = rest.partition(b'\x04')
        # Wait for raw prompt; may already be in tail.
        tail_bytes = bytearray(tail)
        while not tail_bytes.rstrip().endswith(b'>') and time.monotonic() < end:
            data = self.ser.read(self.ser.in_waiting or 1)
            if data:
                tail_bytes += data
            else:
                time.sleep(0.005)
        if not raw.startswith(b'OK'):
            raise RuntimeError('raw REPL rejected command: %r' % raw[:300])
        stdout = stdout.decode('utf-8', 'backslashreplace').replace('\r\n', '\n')
        stderr = stderr.decode('utf-8', 'backslashreplace').replace('\r\n', '\n')
        if stderr.strip():
            raise RuntimeError('board command failed: ' + stderr.strip())
        return stdout

    def close(self):
        try:
            self.ser.write(b'\x02')
            time.sleep(0.1)
        finally:
            self.ser.close()

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False


def payload_files():
    files = []
    for path in sorted(SRC.rglob('*.py')):
        if '__pycache__' in path.parts:
            continue
        rel = path.relative_to(SRC).as_posix()
        files.append(('/' + rel, path))
    for rel in BINARY_ASSETS:
        path = SRC / rel
        if path.is_file():
            files.append(('/' + rel, path))
    return files


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(65536), b''):
            h.update(block)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', default='COM4')
    parser.add_argument('--reset', action='store_true', help='soft-reset after verified upload to boot /main.py')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    files = payload_files()
    total = sum(p.stat().st_size for _, p in files)
    print('DEPLOY_PLAN files=%d bytes=%d' % (len(files), total))
    for target, path in files:
        print('  src/%s -> %s (%d bytes)' % (path.relative_to(SRC).as_posix(), target, path.stat().st_size))
    if args.dry_run:
        return 0
    made_dirs = set()
    expected = {}
    with RawRepl(args.port) as repl:
        board = repl.execute("import os\nprint('BEFORE', os.listdir('/'))\nprint('VF', os.statvfs('/'))")
        print('BOARD_' + board.strip().replace('\n', '\nBOARD_'))
        for target, path in files:
            parent = target.rsplit('/', 1)[0] if '/' in target else ''
            if parent and parent not in made_dirs:
                code = "import os\ntry:\n os.mkdir(%r)\nexcept OSError:\n pass\n" % parent
                repl.execute(code)
                made_dirs.add(parent)
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            expected[target] = (len(data), digest)
            for index in range(0, len(data), CHUNK):
                piece = base64.b64encode(data[index:index + CHUNK])
                mode = 'wb' if index == 0 else 'ab'
                code = "import binascii\nf=open(%r,%r)\nf.write(binascii.a2b_base64(%r))\nf.close()\n" % (target, mode, piece.decode('ascii'))
                repl.execute(code)
            print('UPLOADED %s bytes=%d' % (target, len(data)))
        # Hash every target back from the board, so success is not just "sent".
        checks = ', '.join(repr(t) for t in expected)
        verify = "import os,binascii\ntry:\n import hashlib\nexcept ImportError:\n import uhashlib as hashlib\nfor p in (" + checks + "):\n h=hashlib.sha256()\n f=open(p,'rb')\n while True:\n  b=f.read(2048)\n  if not b:\n   break\n  h.update(b)\n f.close()\n print(p,os.stat(p)[6],binascii.hexlify(h.digest()).decode())\n"
        report = repl.execute(verify, timeout=30)
        seen = {}
        for line in report.strip().splitlines():
            parts = line.strip().split()
            if len(parts) == 3:
                seen[parts[0]] = (int(parts[1]), parts[2])
        bad = []
        for target, (size, digest) in expected.items():
            actual = seen.get(target)
            if actual != (size, digest):
                bad.append((target, actual, (size, digest)))
        if bad:
            raise RuntimeError('board read-back mismatch: %r' % bad)
        print('DEPLOY_HASH_VERIFIED files=%d' % len(expected))
        stale_code = [
            "import os",
            "def _prune(p):",
            " try:",
            "  for e in os.ilistdir(p):",
            "   c=p+'/'+e[0]",
            "   if e[1] & 0x4000: _prune(c)",
            "   else: os.remove(c)",
            "  os.rmdir(p)",
            " except OSError:",
            "  pass",
            "def _prune_stale(p, expected):",
            " try:",
            "  entries=list(os.ilistdir(p))",
            " except OSError:",
            "  return",
            " for e in entries:",
            "  c=p+'/'+e[0]",
            "  if e[1] & 0x4000:",
            "   _prune_stale(c, expected)",
            "   try: os.rmdir(c)",
            "   except OSError: pass",
            "  elif c not in expected:",
            "   try:",
            "    os.remove(c)",
            "    print('PRUNED_STALE '+c)",
            "   except OSError:",
            "    pass",
        ]
        for stale in STALE_PACKAGES:
            stale_code.extend(["if '/%s' not in %r: _prune('/%s')" % (stale, tuple(expected), stale),
                               "print('PRUNED %s')" % stale])
        stale_code.append("_expected=" + repr(tuple(expected)))
        for managed in MANAGED_PACKAGES:
            stale_code.append("_prune_stale('/%s', _expected)" % managed)
        print(repl.execute("\n".join(stale_code) + "\n").strip())
        print('AFTER ' + repl.execute("import os\nprint(os.listdir('/'))").strip())
        if args.reset:
            # Leave raw REPL, then Ctrl-D performs a MicroPython interpreter
            # soft reboot in the running OTA slot.  /main.py restarts; inspect
            # /splash_timing.log later (or watch the physical display).
            repl.ser.write(b'\x02')
            time.sleep(0.3)
            repl.ser.reset_input_buffer()
            repl.ser.write(b'\x04')
    print('DEPLOY_OK' + (' RESET_REQUESTED' if args.reset else ''))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
