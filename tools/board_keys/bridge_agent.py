# --- EspCalc Board Keys: RAM-only device agent -------------------------------
# Concatenated after bridge_state.py and uploaded over the raw REPL.  It never
# writes flash/NVS files: _save_log is replaced by print-only, MatrixKeyboard
# is replaced BEFORE main.run(live=True) creates it, and the only filesystem
# action is unmounting a stale in-RAM /sd mount left by the interrupted run.
import sys
import time
import gc
import os

try:
    import uselect as _kg_select
except ImportError:
    try:
        import select as _kg_select
    except ImportError:
        _kg_select = None

try:
    import machine as _kg_machine
except ImportError:
    _kg_machine = None

import main as _kg_main
import core.keyboard as _kg_keyboard

_KG_WATCHDOG_MS = 15000
_KG_POLLIN = 1
_KG_POLLERR = 8
_KG_POLLHUP = 16
if _kg_select is not None:
    _KG_POLLIN = getattr(_kg_select, "POLLIN", 1)
    _KG_POLLERR = getattr(_kg_select, "POLLERR", 8)
    _KG_POLLHUP = getattr(_kg_select, "POLLHUP", 16)

# Build role -> (KEYn, cell) and the full physical KEYn -> cell table from the
# live firmware keyboard module.  Unbound keys are real matrix positions whose
# KEY_ROLES lookup is None; main.py itself prints HOME_KEY_IGNORED for them.
_KG_KEYMAP = {}
_KG_POSITIONS = {}
for _kg_cell in range(len(_kg_keyboard.ROWS) * len(_kg_keyboard.COLS)):
    _kg_key = _kg_keyboard.matrix_key(_kg_cell)
    if _kg_key is None:
        continue
    if _kg_key in _KG_POSITIONS:
        raise RuntimeError("duplicate matrix key " + str(_kg_key))
    _KG_POSITIONS[_kg_key] = _kg_cell
    _kg_role = _kg_keyboard.KEY_ROLES.get(_kg_key)
    if _kg_role is not None:
        if _kg_role in _KG_KEYMAP:
            raise RuntimeError("duplicate key role " + str(_kg_role))
        _KG_KEYMAP[_kg_role] = (_kg_key, _kg_cell)
_KG_KEYMAP_TEXT = ",".join(
    "KEY%d:%s" % (_KG_KEYMAP[_r][0], _r) for _r in sorted(_KG_KEYMAP, key=lambda r: _KG_KEYMAP[r][0]))
_KG_PHYSICAL_TEXT = ",".join(
    "KEY%d:%d" % (_k, _KG_POSITIONS[_k]) for _k in sorted(_KG_POSITIONS))


class _KGQuit(Exception):
    """Raised from poll() so _run_home_live finally/keyboard.close() runs."""


class _KGSerialKeyboard:
    """MatrixKeyboard lookalike fed by the USB-CDC stdin poller."""

    def __init__(self, debounce_ms=None, settle_us=None):
        self.debounce_ms = _kg_keyboard.DEBOUNCE_MS
        self.settle_us = 0
        self.state = BridgeState(_KG_KEYMAP, _KG_POSITIONS)
        self._closed = False
        self._stdin = sys.stdin
        self._poller = None
        self._line = bytearray()
        self._overflow = False
        self._input_closed = False
        self._last_rx_ms = time.ticks_ms()
        if _kg_select is None:
            print("KG_FATAL stage=stdin-poll error=select unavailable")
            raise RuntimeError("serial keyboard needs uselect/select")
        try:
            self._poller = _kg_select.poll()
            self._poller.register(self._stdin, _KG_POLLIN)
        except Exception as exc:
            print("KG_FATAL stage=stdin-poll error=%s: %s" % (type(exc).__name__, exc))
            raise RuntimeError("serial keyboard stdin poll unavailable")
        print("KG_READY v=%d input=poll keys=%d keymap=%s physical=%s" % (
            PROTOCOL_VERSION, len(_KG_KEYMAP), _KG_KEYMAP_TEXT, _KG_PHYSICAL_TEXT))

    def _reply_error(self, reason):
        print("KG_ERR reason=%s" % reason)

    def _watchdog(self, reason):
        self._closed = True
        if _kg_machine is not None:
            if reason != "host-eof":
                print("KG_WATCHDOG reason=%s idle_ms=%d" % (reason, _KG_WATCHDOG_MS))
            _kg_machine.soft_reset()
        else:
            print("KG_FATAL stage=watchdog error=machine unavailable")
        raise RuntimeError("serial bridge watchdog: " + reason)

    def _handle_text(self, text):
        self._last_rx_ms = time.ticks_ms()
        result = self.state.handle_line(text)
        replies = result["replies"]
        for _i in range(len(replies)):
            print(replies[_i])
        if result["quit"]:
            self._closed = True
            raise _KGQuit()
        return result["events"]

    def _feed(self, data):
        # MicroPython's USB-CDC sys.stdin.read(1) returns a one-character str,
        # while host fakes and some ports return bytes.  Normalize both to bytes
        # before indexing: bytearray.append() only accepts an int byte value.
        if isinstance(data, str):
            data = data.encode()
        events = []
        for _i in range(len(data)):
            b = data[_i]
            if b == 10:  # newline terminates a host command
                if self._overflow:
                    self._reply_error("line-too-long")
                elif len(self._line) > 0:
                    try:
                        text = bytes(self._line).decode()
                    except Exception:
                        self._reply_error("bad-encoding")
                        text = None
                    if text is not None:
                        got = self._handle_text(text)
                        for _j in range(len(got)):
                            events.append(got[_j])
                self._line = bytearray()
                self._overflow = False
            elif b == 13:
                continue
            elif len(self._line) >= MAX_HOST_LINE + 2:
                self._overflow = True
            else:
                self._line.append(b)
        return events

    def _read_ready(self):
        events = []
        while not self._input_closed:
            try:
                ready = self._poller.poll(0)
            except Exception as exc:
                print("KG_FATAL stage=stdin-poll error=%s: %s" % (type(exc).__name__, exc))
                raise RuntimeError("serial bridge stdin poll failed")
            if not ready:
                break
            got_any = False
            for _item in ready:
                flags = _item[1]
                if flags & _KG_POLLIN:
                    ch = self._stdin.read(1)
                    if ch:
                        got_any = True
                        got = self._feed(ch)
                        for _j in range(len(got)):
                            events.append(got[_j])
                    else:
                        self._input_closed = True
                elif flags & (_KG_POLLERR | _KG_POLLHUP):
                    self._input_closed = True
            if not got_any:
                break
        return events

    def poll(self, now_ms=None):
        """Non-blocking; returns (kind, cell, KEYn, role) tuples for main.py."""
        if self._closed:
            return []
        events = self._read_ready()
        if self._closed:
            return events
        now = time.ticks_ms()
        if self._input_closed:
            self._watchdog("host-eof")
        if time.ticks_diff(now, self._last_rx_ms) > _KG_WATCHDOG_MS:
            self._watchdog("idle")
        return events

    def close(self):
        self._closed = True


def _kg_print_only_save_log(lines):
    for _line in lines:
        print(_line)


_kg_main._save_log = _kg_print_only_save_log
_kg_main.MatrixKeyboard = _KGSerialKeyboard

# A previously interrupted normal run can leave the SD VFS mounted in RAM.
# Unmount it only in memory so main.run() can mount it again; no flash writes.
try:
    _kg_was_mounted = False
    try:
        os.stat("/sd")
        _kg_was_mounted = True
    except OSError:
        _kg_was_mounted = False
    if _kg_was_mounted:
        try:
            os.umount("/sd")
            print("KG_PREFLIGHT old_sd_mounted=1 unmounted=1")
        except Exception as _exc:
            print("KG_PREFLIGHT old_sd_mounted=1 unmounted=0 error=%s: %s" % (type(_exc).__name__, _exc))
    else:
        print("KG_PREFLIGHT old_sd_mounted=0")
    gc.collect()
except Exception as _exc:
    print("KG_PREFLIGHT error=%s: %s" % (type(_exc).__name__, _exc))

print("KG_BRIDGE starting RAM-only bridge (no flash writes)")
try:
    _kg_main.run(live=True)
    print("KG_FATAL stage=run error=run returned unexpectedly")
except _KGQuit:
    print("KG_STOPPED reason=quit")
except Exception as _exc:
    print("KG_FATAL stage=run error=%s: %s" % (type(_exc).__name__, _exc))
    raise
