#!/usr/bin/env python3
"""Run a MicroPython source file on EspCalc over its USB Serial/JTAG REPL.

Uses only pyserial (already in the ESP-IDF Python environment). No files are
written to the board: the source is executed through the raw REPL.
"""
import argparse
import os
import pathlib
import sys
import time

import serial


def read_for(ser, duration):
    end = time.monotonic() + duration
    out = bytearray()
    while time.monotonic() < end:
        n = ser.in_waiting
        if n:
            out += ser.read(n)
        else:
            time.sleep(0.02)
    return bytes(out)


def read_until(ser, marker, timeout):
    end = time.monotonic() + timeout
    out = bytearray()
    while marker not in out and time.monotonic() < end:
        n = ser.in_waiting
        if n:
            out += ser.read(n)
        else:
            time.sleep(0.02)
    return bytes(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('script', nargs='?', help='MicroPython source file to execute')
    parser.add_argument('--code', help='Inline MicroPython source (alternative to script)')
    parser.add_argument('--define-from-env', action='append', default=[], metavar='NAME=ENVVAR',
                        help='prepend NAME = value to the in-memory board source, reading the value from host env ENVVAR (repeatable; never written to disk)')
    parser.add_argument('--port', default='COM4')
    parser.add_argument('--baud', type=int, default=115200)
    parser.add_argument('--timeout', type=float, default=30.0)
    args = parser.parse_args()
    if (args.script is None) == (args.code is None):
        parser.error('give exactly one of script or --code')
    if args.script is not None:
        code = pathlib.Path(args.script).read_bytes()
    else:
        code = args.code.encode('utf-8')

    # Secrets may be supplied from the host environment and prefixed only in
    # the bytes sent over raw REPL. Neither the script file nor the board
    # filesystem contains them.
    prelude = bytearray()
    for spec in args.define_from_env:
        name, sep, env_name = spec.partition('=')
        if not sep or not name.isidentifier() or not env_name:
            parser.error('--define-from-env expects NAME=ENVVAR')
        if env_name not in os.environ:
            parser.error('host environment variable not set: %s' % env_name)
        prelude += ('%s = %r\n' % (name, os.environ[env_name])).encode('utf-8')
    code = bytes(prelude) + code

    ser = serial.Serial(args.port, args.baud, timeout=0.1, write_timeout=5)
    try:
        time.sleep(0.2)
        # Stop a previously running script and make sure we are not in raw mode.
        ser.write(b'\x03\x02\x03')
        time.sleep(0.3)
        ser.reset_input_buffer()
        ser.write(b'\x01')
        intro = read_until(ser, b'>', 4.0)
        if b'raw REPL' not in intro:
            raise RuntimeError('raw REPL did not open; got %r' % intro[:300])
        ser.write(code + b'\x04')
        response = read_until(ser, b'\x04', args.timeout)
        if b'\x04' not in response:
            ser.write(b'\x03')
            time.sleep(0.2)
            tail = read_for(ser, 0.2)
            print(response.decode('utf-8', 'backslashreplace'), end='')
            print(tail.decode('utf-8', 'backslashreplace'), end='')
            print('\n[board_runner: timeout after %.1fs]' % args.timeout, file=sys.stderr)
            return 124
        # Raw REPL has two terminators: stdout, then stderr. In particular, an
        # uncaught board exception arrives only in the second section. Missing
        # it would make a failed board script look like exit status zero.
        # read_until may already have read beyond the first terminator (and
        # even the whole stderr section) in one USB packet, so reuse any
        # buffered bytes instead of waiting for a terminator already consumed.
        after_stdout = response.split(b'\x04', 1)[1]
        if b'\x04' in after_stdout:
            stderr_raw = after_stdout
        else:
            stderr_raw = after_stdout + read_until(ser, b'\x04', 5.0)
        if b'\x04' not in stderr_raw:
            print('[board_runner: missing stderr terminator from raw REPL]', file=sys.stderr)
            return 2
        # Drain the trailing raw-REPL prompt, then return to friendly REPL.
        tail = read_for(ser, 0.08)
        ser.write(b'\x02')
        time.sleep(0.15)
        read_for(ser, 0.08)
    finally:
        ser.close()

    if not response.startswith(b'OK'):
        print(response.decode('utf-8', 'backslashreplace'), file=sys.stderr)
        print('[board_runner: raw REPL did not acknowledge execution]', file=sys.stderr)
        return 2
    stdout = response[2:].split(b'\x04', 1)[0].decode('utf-8', 'backslashreplace').replace('\r\n', '\n')
    stderr = stderr_raw.split(b'\x04', 1)[0].decode('utf-8', 'backslashreplace').replace('\r\n', '\n')
    # Keep the banner/leading newlines useful for humans; ensure final newline.
    sys.stdout.write(stdout)
    if stdout and not stdout.endswith('\n'):
        sys.stdout.write('\n')
    sys.stdout.flush()
    if stderr:
        sys.stderr.write(stderr)
        if not stderr.endswith('\n'):
            sys.stderr.write('\n')
        sys.stderr.flush()
    if 'Traceback (most recent call last):' in stdout or 'Traceback (most recent call last):' in stderr:
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
