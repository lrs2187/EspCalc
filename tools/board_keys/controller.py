"""Serial I/O and the host-side state machine for the EspCalc key bridge.

One controller owns at most one serial handle.  All serial writes and reads
happen on the caller's thread: GUI calls tick() from its Qt timer pump and calls
the public key methods from button/keyboard handlers.  Nothing here opens a real
port unless a controller instance is constructed with the default factory and a
caller explicitly invokes connect()/recover()/hard_reset().
"""
from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Callable, Mapping

from . import protocol
from .device_script import build_device_payload

DISCONNECTED = "disconnected"
CONNECTING = "connecting"
ACTIVE = "active"
DISCONNECTING = "disconnecting"
RECOVERING = "recovering"

STATE_LABELS = {
    DISCONNECTED: "Disconnected",
    CONNECTING: "Connecting...",
    ACTIVE: "Connected - bridge active",
    DISCONNECTING: "Disconnecting - restoring UI...",
    RECOVERING: "Recovering firmware UI...",
}

# Timings are in seconds of a monotonic clock.  The bridge replies travel
# behind the UI work of the same key press (the firmware runs one loop): real
# hardware was measured at render_ms=1893 for the first manual-pinyin key, so
# an ACK/heartbeat/heartbeat-backed quit timeout shorter than that falsely
# declares a perfectly healthy bridge dead.  Keep these comfortably above a
# slow LCD render while still bounding a genuinely lost reply to a few seconds.
OPEN_SETTLE = 0.2
INTERRUPT_SETTLE = 0.3
RAW_ENTER_TIMEOUT = 5.0
BOOT_READY_TIMEOUT = 25.0
ACK_TIMEOUT = 5.0
HEARTBEAT_INTERVAL = 0.9
HEARTBEAT_TIMEOUT = 8.0
QUIT_DRAIN_TIMEOUT = 4.0
RECOVERY_BOOT_TIMEOUT = 20.0
HARD_RESET_CLOSE_DELAY = 0.2
HARD_RESET_REOPEN_TIMEOUT = 12.0
HARD_RESET_REOPEN_INTERVAL = 0.25

HARD_RESET_CODE = b"import machine\nprint('KG_HARD_RESET_REQUESTED')\nmachine.reset()\n\x04"


@dataclass(frozen=True)
class Event:
    kind: str                 # "state" | "send" | "device"
    text: str
    data: dict = field(default_factory=dict)


@dataclass
class _Pending:
    seq: int
    op: str
    role: str | None
    sent_at: float
    timeout: float
    purpose: str = "key"
    key: int | None = None
    hold_generation: int = 0


class _StreamDecoder:
    """Split raw-REPL stdout bytes into complete lines and 0x04 markers."""

    def __init__(self) -> None:
        self._buf = bytearray()

    def reset(self) -> None:
        self._buf.clear()

    def feed(self, data: bytes) -> list[tuple[str, str]]:
        tokens: list[tuple[str, str]] = []
        for byte in data:
            if byte == 0x04:
                if self._buf:
                    tokens.append(("line", self._buf.decode("utf-8", "replace").rstrip("\r")))
                    self._buf.clear()
                tokens.append(("end", ""))
            elif byte == 0x0A:
                tokens.append(("line", self._buf.decode("utf-8", "replace").rstrip("\r")))
                self._buf.clear()
            elif byte == 0x0D or byte == 0x00:
                continue
            else:
                self._buf.append(byte)
                if len(self._buf) > 16384:
                    # Absurdly long line: flush it as a line rather than grow.
                    tokens.append(("line", self._buf.decode("utf-8", "replace")))
                    self._buf.clear()
        return tokens


def default_serial_factory(port: str, baud: int):
    """Open a real serial port only when the caller actually wants one."""
    import serial  # pyserial; imported lazily so offline tests need no hardware dep

    return serial.Serial(port=port, baudrate=baud, timeout=0, write_timeout=3)


def normal_ui_marker(line: str) -> str | None:
    """Return the marker name when a boot line proves the normal UI is back."""
    text = line.strip()
    if text.startswith("RESULT PASS SPLASH_VISIBLE_MS>="):
        return "RESULT PASS SPLASH_VISIBLE_MS"
    if text.startswith("HOME_KEYBOARD READY "):
        return "HOME_KEYBOARD READY"
    if text == "HOME_INTERACTIVE 1":
        return "HOME_INTERACTIVE 1"
    return None


class SerialController:
    """Handshake, key transport, heartbeat, cleanup and recovery state machine."""

    def __init__(self, *, event_sink: Callable[[Event], None] | None = None,
                 serial_factory: Callable[[str, int], object] | None = None,
                 clock: Callable[[], float] | None = None,
                 expected_keymap: Mapping[str, str] | None = None,
                 expected_physical: Mapping[int, int] | None = None) -> None:
        self._event_sink = event_sink
        self._factory = serial_factory or default_serial_factory
        self._clock = clock or time.monotonic
        self._expected_by_key: dict[int, str] | None = None
        if expected_keymap is not None:
            expected: dict[int, str] = {}
            for key, role in expected_keymap.items():
                if isinstance(key, str) and key.startswith("KEY"):
                    number = int(key[3:])
                else:
                    number = int(key)
                expected[number] = role
            self._expected_by_key = expected
        self._expected_physical: dict[int, int] | None = None
        if expected_physical is not None:
            self._expected_physical = {int(key): int(cell) for key, cell in expected_physical.items()}
        self._payload = build_device_payload()
        self._serial = None
        self.state = DISCONNECTED
        self.port: str | None = None
        self.baud: int | None = None
        self.ready: protocol.ReadyInfo | None = None
        self.held_role: str | None = None
        self.held_key: int | None = None
        self.rtt_ms: int | None = None
        self._seq = 0
        self._pending: dict[int, _Pending] = {}
        self._decoder = _StreamDecoder()
        self._awaiting_ok = False
        self._okbuf = bytearray()
        self._enter_buf = bytearray()
        self._phase: str | None = None
        self._phase_deadline: float | None = None
        self._next_ping_at: float = 0.0
        self._drain_ends = 0
        self._hard_reopen_deadline: float = 0.0
        self._next_reopen_at: float = 0.0
        self._reopen_attempts = 0
        # True when cleanup was triggered by a failure.  A recovered firmware UI
        # must not turn that failure into a green "restored" result.
        self._abort_failed = False
        # Monotonic stamp for intentional HOLD state.  A tap queues D + U back
        # to back; its transient down ACK must not make held_role look held
        # (and block the next rapid tap).  ACKs from an older hold/release must
        # not overwrite a newer hold intent either.
        self._hold_generation = 0

    # ------------------------------------------------------------------ events
    def _emit(self, kind: str, text: str, data: dict | None = None) -> None:
        sink = self._event_sink
        if sink is None:
            return
        try:
            sink(Event(kind=kind, text=text, data=data or {}))
        except Exception:
            # A broken log widget must never take down serial cleanup.
            pass

    def _log(self, text: str, level: str = "info") -> None:
        self._emit("send", text, {"level": level})

    def _log_device(self, line: str, level: str | None = None) -> None:
        if level is None:
            if line.startswith(("KG_FATAL", "KG_ERR", "Traceback", "  File ")) or line.startswith("RESULT FAIL"):
                level = "error"
            elif line.startswith("KG_READY"):
                level = "marker"
            elif line.startswith(("UI_KEY", "HOME_ACTION", "HOME_FOCUS", "HOME_INTERACTIVE")):
                level = "ui"
            elif line.startswith("HOME_KEY_IGNORED"):
                level = "ignored"
            else:
                level = "info"
        self._emit("device", line, {"level": level})

    def _transition(self, state: str, summary: str, level: str = "info") -> None:
        if state != self.state:
            self.state = state
            self._emit("state", summary, {"state": state, "summary": summary, "level": level})
        elif summary:
            self._log(summary, level)

    def _finish_disconnected(self, summary: str, level: str = "info") -> None:
        self._close_serial_quietly()
        self._pending.clear()
        self._hold_generation += 1
        self.held_role = None
        self.held_key = None
        self.ready = None
        self._phase = None
        self._phase_deadline = None
        self._awaiting_ok = False
        self._okbuf.clear()
        self._decoder.reset()
        self._enter_buf.clear()
        self.state = DISCONNECTED
        self._emit("state", summary, {"state": DISCONNECTED, "summary": summary, "level": level})

    # ------------------------------------------------------------- serial utils
    def _close_serial_quietly(self) -> None:
        handle = self._serial
        self._serial = None
        if handle is not None:
            try:
                handle.close()
            except Exception:
                pass

    def _reset_input_buffer(self) -> None:
        handle = self._serial
        if handle is None:
            return
        try:
            handle.reset_input_buffer()
        except Exception:
            pass

    @staticmethod
    def _friendly_open_error(port: str, exc: Exception) -> str:
        text = str(exc)
        low = text.lower()
        if ("access is denied" in low or "permission" in low or "busy" in low
                or "拒绝访问" in text or "占用了" in text):
            return ("Cannot open %s: it is in use by another program. Close that program, then retry. [%s: %s]"
                    % (port, type(exc).__name__, text))
        if ("file not found" in low or "cannot find" in low or "no such file" in low
                or "could not open port" in low or "not found" in low or "找不到" in text):
            return ("Cannot open %s: port not found. Check the USB cable, click Refresh, then retry. [%s: %s]"
                    % (port, type(exc).__name__, text))
        return "Cannot open %s: %s: %s" % (port, type(exc).__name__, text)

    def _handle_io_error(self, exc: Exception, now: float) -> None:
        """A read/write on an existing handle failed.  Never leave it open."""
        msg = "Serial I/O error on %s: %s: %s" % (self.port, type(exc).__name__, exc)
        phase = self._phase or ""
        if phase in ("h_boot_wait", "h_reopen", "h_wait_close"):
            self._log(msg, "fail")
            if phase == "h_boot_wait":
                self._close_serial_quietly()
                self._phase = "h_reopen"
                self._next_reopen_at = now + HARD_RESET_REOPEN_INTERVAL
                self._reopen_attempts += 1
                self._log("Serial connection dropped while booting; trying to reopen %s..." % self.port, "info")
                return
            self._finish_disconnected("Hard reset interrupted by a serial error on %s. Port released; click Hard reset again after checking the USB cable." % self.port, "fail")
            return
        self._log(msg, "fail")
        self._finish_disconnected("Port released after a serial error on %s. Check the USB cable and click Connect to try again." % self.port, "fail")

    def _write_raw(self, data: bytes, now: float) -> bool:
        handle = self._serial
        if handle is None:
            return False
        try:
            handle.write(data)
            return True
        except Exception as exc:
            self._handle_io_error(exc, now)
            return False

    def _next_seq(self) -> int:
        self._seq += 1
        if self._seq > 2147483647:
            self._seq = 1
        return self._seq

    def _send_command(self, op: str, role: str | None = None, *, now: float,
                      timeout: float = ACK_TIMEOUT, log: bool = True,
                      purpose: str = "key", key: int | None = None) -> int | None:
        if self._serial is None:
            return None
        seq = self._next_seq()
        if op == protocol.OP_DOWN:
            wire = protocol.encode_down(seq, role or "")
        elif op == protocol.OP_UP:
            wire = protocol.encode_up(seq, role or "")
        elif op == protocol.OP_KDOWN:
            wire = protocol.encode_kdown(seq, key)
        elif op == protocol.OP_KUP:
            wire = protocol.encode_kup(seq, key)
        elif op == protocol.OP_RELEASE:
            wire = protocol.encode_release(seq)
        elif op == protocol.OP_QUIT:
            wire = protocol.encode_quit(seq)
        elif op == protocol.OP_PING:
            wire = protocol.encode_ping(seq)
        else:
            raise ValueError("unknown op %r" % (op,))
        try:
            self._serial.write(wire.encode("ascii"))
        except Exception as exc:
            self._handle_io_error(exc, now)
            return None
        self._pending[seq] = _Pending(seq, op, role, now, timeout, purpose, key, self._hold_generation)
        if log:
            self._log(protocol.describe_tx(op, seq, role, key), "tx")
        return seq

    # ------------------------------------------------------------- public control
    def connect(self, port: str, baud: int) -> bool:
        if self.state != DISCONNECTED:
            self._log("Already %s; disconnect before connecting again." % self.state, "fail")
            return False
        if not port:
            self._log("Select a serial port first.", "fail")
            return False
        try:
            baud = int(baud)
            if baud <= 0:
                raise ValueError
        except (TypeError, ValueError):
            self._log("Invalid baud rate: %r" % (baud,), "fail")
            return False
        now = self._clock()
        self._abort_failed = False
        self.port = str(port)
        self.baud = baud
        self.ready = None
        self._hold_generation += 1
        self.held_role = None
        self.held_key = None
        self.rtt_ms = None
        self._seq = 0
        self._pending.clear()
        self._decoder.reset()
        self._enter_buf.clear()
        self._okbuf.clear()
        self._awaiting_ok = False
        self._drain_ends = 0
        self._transition(CONNECTING, "Connecting to %s at %d baud..." % (self.port, baud), "info")
        try:
            handle = self._factory(self.port, baud)
        except Exception as exc:
            self._serial = None
            self._phase = None
            self._transition(DISCONNECTED, self._friendly_open_error(self.port, exc), "fail")
            return False
        self._serial = handle
        self._phase = "c_settle"
        self._phase_deadline = now + OPEN_SETTLE
        return True

    def disconnect(self) -> bool:
        now = self._clock()
        if self.state == DISCONNECTED:
            self._log("Already disconnected.", "info")
            return False
        if self.state in (DISCONNECTING, RECOVERING):
            self._log("A port cleanup is already in progress; please wait.", "fail")
            return False
        if self.state == CONNECTING:
            self._log("Connection cancelled; restoring firmware UI...", "info")
            self._begin_abort(now, None)
            return True
        # ACTIVE: release any held role, ask the bridge to quit, then leave raw REPL.
        self._abort_failed = False
        self._hold_generation += 1
        self._transition(DISCONNECTING, "Disconnecting - stopping bridge and restoring the firmware UI...", "info")
        if self.held_key is not None:
            key = self.held_key
            self.held_key = None
            if self._send_command(protocol.OP_KUP, now=now, log=True, purpose="disconnect", key=key) is None:
                return True
        if self.held_role is not None:
            role = self.held_role
            self.held_role = None
            if self._send_command(protocol.OP_UP, role=role, now=now, log=True, purpose="disconnect") is None:
                return True
        if self._send_command(protocol.OP_QUIT, now=now, timeout=HEARTBEAT_TIMEOUT, log=True, purpose="quit") is None:
            return True
        self._phase = "d_quit"
        self._phase_deadline = None
        self._drain_ends = 0
        return True

    def recover(self, port: str | None = None, baud: int | None = None) -> bool:
        """Soft recovery while disconnected: Ctrl-C/Ctrl-B/Ctrl-C, then Ctrl-D."""
        if self.state != DISCONNECTED:
            self._log("Recover UI is only available while disconnected. Wait for the current operation first.", "fail")
            return False
        target = port or self.port
        if not target:
            self._log("Select a serial port before Recover UI.", "fail")
            return False
        rate = int(baud or self.baud or protocol.DEFAULT_BAUD)
        now = self._clock()
        try:
            handle = self._factory(str(target), rate)
        except Exception as exc:
            self._log(self._friendly_open_error(str(target), exc), "fail")
            return False
        self.port = str(target)
        self.baud = rate
        self._serial = handle
        self._abort_failed = False
        self.ready = None
        self._hold_generation += 1
        self.held_role = None
        self.held_key = None
        self.rtt_ms = None
        self._pending.clear()
        self._decoder.reset()
        self._enter_buf.clear()
        self._okbuf.clear()
        self._awaiting_ok = False
        self._transition(RECOVERING, "Recovery - sending Ctrl-C / Ctrl-D to restart normal firmware UI on %s..." % self.port, "info")
        self._phase = "abort_interrupt"
        self._phase_deadline = now + INTERRUPT_SETTLE
        if not self._write_raw(b"\x03\x02\x03", now):
            return True
        return True

    def hard_reset(self, port: str | None = None, baud: int | None = None) -> bool:
        """Enter raw REPL, call machine.reset(), close and reopen the USB CDC port."""
        if self.state != DISCONNECTED:
            self._log("Hard reset is only available while disconnected. Wait for the current operation first.", "fail")
            return False
        target = port or self.port
        if not target:
            self._log("Select a serial port before Hard reset.", "fail")
            return False
        rate = int(baud or self.baud or protocol.DEFAULT_BAUD)
        now = self._clock()
        try:
            handle = self._factory(str(target), rate)
        except Exception as exc:
            self._log(self._friendly_open_error(str(target), exc), "fail")
            return False
        self.port = str(target)
        self.baud = rate
        self._serial = handle
        self._abort_failed = False
        self.ready = None
        self._hold_generation += 1
        self.held_role = None
        self.held_key = None
        self.rtt_ms = None
        self._pending.clear()
        self._decoder.reset()
        self._enter_buf.clear()
        self._okbuf.clear()
        self._awaiting_ok = False
        self._transition(RECOVERING, "Hard reset - requesting machine.reset() on %s..." % self.port, "info")
        self._phase = "h_settle"
        self._phase_deadline = now + OPEN_SETTLE
        self._write_raw(b"\x03\x02\x03", now)
        return True

    def force_close(self) -> None:
        """Last-resort bounded close (e.g. window close deadline).  Always releases."""
        self._close_serial_quietly()
        self._pending.clear()
        self._hold_generation += 1
        self.held_role = None
        self.held_key = None
        self.ready = None
        self._phase = None
        self._phase_deadline = None
        self._awaiting_ok = False
        self._okbuf.clear()
        self._decoder.reset()
        self._enter_buf.clear()
        if self.state != DISCONNECTED:
            self.state = DISCONNECTED
            text = ("Serial port force-closed; the bridge watchdog will soft-reset the board UI. "
                    "Reconnect when the board is back.")
            self._emit("state", text, {"state": DISCONNECTED, "summary": text, "level": "fail"})

    # ------------------------------------------------------------- public key API
    def _held_label(self) -> str | None:
        if self.held_role is not None:
            return self.held_role
        if self.held_key is not None:
            return protocol.key_token(self.held_key)
        return None

    def _check_role(self, role) -> bool:
        if protocol.valid_role(role):
            return True
        self._log("Invalid key role: %r" % (role,), "fail")
        return False

    def _check_physical(self, key, *, bound_message: bool = True) -> bool:
        if not protocol.valid_key_number(key):
            self._log("Invalid physical key number: %r" % (key,), "fail")
            return False
        if self._expected_by_key is not None and key in self._expected_by_key and bound_message:
            self._log("%s is bound to role %s; use the role-based press for bound keys." % (protocol.key_token(key), self._expected_by_key[key]), "fail")
            return False
        if self._expected_physical is not None and key not in self._expected_physical:
            self._log("%s is not a populated physical key on this board." % protocol.key_token(key), "fail")
            return False
        return True

    def _apply_held_token(self, token: str | None) -> None:
        if token is None:
            return
        if token == "none":
            self.held_role = None
            self.held_key = None
        elif token.startswith("KEY") and token[3:].isdigit():
            self.held_role = None
            self.held_key = int(token[3:])
        else:
            self.held_key = None
            self.held_role = token

    def tap(self, role: str) -> bool:
        if self.state != ACTIVE:
            return False
        if not self._check_role(role):
            return False
        held = self._held_label()
        if held is not None:
            self._log("Tap ignored: %s is held. Release it before tapping another key." % held, "fail")
            return False
        now = self._clock()
        if self._send_command(protocol.OP_DOWN, role=role, now=now, log=True, purpose="tap") is None:
            return False
        if self._send_command(protocol.OP_UP, role=role, now=now, log=True, purpose="tap") is None:
            return False
        return True

    def hold_down(self, role: str) -> bool:
        if self.state != ACTIVE:
            return False
        if not self._check_role(role):
            return False
        held = self._held_label()
        if held is not None:
            if held == role:
                return False
            self._log("Hold ignored: %s is already held. Release it before pressing %s." % (held, role), "fail")
            return False
        now = self._clock()
        # New hold intent: only ACKs stamped with this generation may change
        # the mirrored held state.  A tap never changes it at all.
        self._hold_generation += 1
        self.held_role = role  # optimistic; an ACK with held=... makes it authoritative
        seq = self._send_command(protocol.OP_DOWN, role=role, now=now, log=True, purpose="hold")
        return seq is not None

    def tap_key(self, key: int) -> bool:
        """Tap an UNBOUND physical key.  Bound keys must use tap(role)."""
        if self.state != ACTIVE:
            return False
        if not self._check_physical(key):
            return False
        held = self._held_label()
        if held is not None:
            self._log("Tap ignored: %s is held. Release it before tapping another key." % held, "fail")
            return False
        now = self._clock()
        if self._send_command(protocol.OP_KDOWN, now=now, log=True, purpose="tap", key=int(key)) is None:
            return False
        if self._send_command(protocol.OP_KUP, now=now, log=True, purpose="tap", key=int(key)) is None:
            return False
        return True

    def hold_key_down(self, key: int) -> bool:
        """Press and keep down an UNBOUND physical key (firmware sees role None)."""
        if self.state != ACTIVE:
            return False
        if not self._check_physical(key):
            return False
        held = self._held_label()
        if held is not None:
            if held == protocol.key_token(key):
                return False
            self._log("Hold ignored: %s is already held. Release it before pressing %s." % (held, protocol.key_token(key)), "fail")
            return False
        now = self._clock()
        self._hold_generation += 1
        self.held_key = int(key)  # optimistic; an ACK with held=KEYn is authoritative
        seq = self._send_command(protocol.OP_KDOWN, now=now, log=True, purpose="hold", key=int(key))
        return seq is not None

    def hold_up(self) -> bool:
        if self.state != ACTIVE:
            self.held_role = None
            self.held_key = None
            return False
        role = self.held_role
        key = self.held_key
        if role is None and key is None:
            return False
        self._hold_generation += 1
        self.held_role = None
        self.held_key = None
        if key is not None:
            seq = self._send_command(protocol.OP_KUP, now=self._clock(), log=True, purpose="hold", key=key)
        else:
            seq = self._send_command(protocol.OP_UP, role=role, now=self._clock(), log=True, purpose="hold")
        return seq is not None

    def release_all(self) -> bool:
        if self.state != ACTIVE:
            return False
        self._hold_generation += 1
        self.held_role = None
        self.held_key = None
        seq = self._send_command(protocol.OP_RELEASE, now=self._clock(), log=True, purpose="release")
        return seq is not None

    # ---------------------------------------------------------------------- tick
    def tick(self) -> None:
        """Advance timers and pump available serial input.  Never blocks on the port."""
        if self._serial is None:
            # While waiting for the USB CDC device to re-enumerate there is no
            # handle, but the reopen retry timer must still run.
            if self._phase == "h_reopen":
                self._check_phase_timers(self._clock())
            return
        now = self._clock()
        self._pump_rx(now)
        if self._serial is None:
            return
        self._check_phase_timers(now)
        if self._serial is None:
            return
        self._check_pending(now)
        if self._serial is None:
            return
        self._maybe_heartbeat(now)

    def _pump_rx(self, now: float) -> None:
        if self._serial is None or self._phase == "h_wait_close":
            return
        try:
            waiting = int(self._serial.in_waiting or 0)
            data = self._serial.read(waiting) if waiting > 0 else b""
        except Exception as exc:
            self._handle_io_error(exc, now)
            return
        if data:
            self._on_serial_data(bytes(data), now)

    def _on_serial_data(self, data: bytes, now: float) -> None:
        phase = self._phase
        if phase in ("c_enter", "h_enter"):
            self._enter_buf.extend(data)
            self._check_raw_prompt(now)
            return
        if phase == "h_wait_close":
            return
        if self._awaiting_ok:
            self._okbuf.extend(data)
            if len(self._okbuf) < 2:
                return
            head = bytes(self._okbuf)
            self._okbuf.clear()
            self._awaiting_ok = False
            data = head[2:] if head[:2] == b"OK" else head
        tokens = self._decoder.feed(data)
        for kind, text in tokens:
            self._handle_token(kind, text, now)
            if self._serial is None:
                break

    def _check_raw_prompt(self, now: float) -> None:
        buf = bytes(self._enter_buf)
        low = buf.lower()
        if b">" not in buf or b"raw repl" not in low:
            return
        self._enter_buf.clear()
        if self._phase == "c_enter":
            self._begin_upload(now)
        elif self._phase == "h_enter":
            self._send_hard_reset(now)

    def _begin_upload(self, now: float) -> None:
        self._log("Raw REPL ready; uploading the RAM-only bridge script (%d bytes)..." % len(self._payload), "info")
        self._decoder.reset()
        self._okbuf.clear()
        self._awaiting_ok = True
        self._phase = "c_loading"
        self._phase_deadline = now + BOOT_READY_TIMEOUT
        self._write_raw(self._payload + b"\x04", now)

    def _send_hard_reset(self, now: float) -> None:
        self._log("Raw REPL ready; requesting hard reset via machine.reset()...", "info")
        self._phase = "h_wait_close"
        self._phase_deadline = now + HARD_RESET_CLOSE_DELAY
        self._hard_reopen_deadline = now + HARD_RESET_CLOSE_DELAY + HARD_RESET_REOPEN_TIMEOUT
        self._write_raw(HARD_RESET_CODE, now)

    def _try_reopen(self, now: float) -> None:
        try:
            handle = self._factory(self.port, self.baud)
        except Exception:
            self._next_reopen_at = now + HARD_RESET_REOPEN_INTERVAL
            self._reopen_attempts += 1
            return
        self._serial = handle
        self._decoder.reset()
        self._awaiting_ok = False
        self._okbuf.clear()
        self._enter_buf.clear()
        self._phase = "h_boot_wait"
        self._phase_deadline = now + RECOVERY_BOOT_TIMEOUT
        self._log("Serial port reopened (attempt %d); waiting for normal firmware UI boot markers..." % (self._reopen_attempts + 1), "info")

    def _begin_abort(self, now: float, failure_text: str | None, failed: bool | None = None) -> None:
        """Interrupt whatever is running, then soft-reboot to the normal UI.

        ``failed`` records failures that were already logged elsewhere; when
        omitted, an error message marks the cleanup as a failure.
        """
        if failed is None:
            failed = failure_text is not None
        if failed:
            self._abort_failed = True
        if failure_text:
            self._log(failure_text, "fail")
        self._pending.clear()
        self.held_role = None
        self.held_key = None
        if self._serial is None:
            self._finish_disconnected("Port released.", "info")
            return
        if self.state not in (DISCONNECTING, RECOVERING):
            self._transition(DISCONNECTING, "Recovering firmware UI after interrupted operation...", "info")
        self._phase = "abort_interrupt"
        self._phase_deadline = now + INTERRUPT_SETTLE
        self._write_raw(b"\x03\x02\x03", now)

    def _begin_ctrl_b(self, now: float) -> None:
        self._phase = "d_ctrl_b"
        self._phase_deadline = now + INTERRUPT_SETTLE
        self._log("Bridge stopped; leaving raw REPL with Ctrl-B...", "info")
        self._write_raw(b"\x02", now)

    def _check_phase_timers(self, now: float) -> None:
        phase = self._phase
        if phase is None or (self._serial is None and phase != "h_reopen"):
            return
        deadline = self._phase_deadline if self._phase_deadline is not None else 0.0
        if phase == "c_settle":
            if now >= deadline:
                if self._write_raw(b"\x03\x02\x03", now):
                    self._phase = "c_interrupt"
                    self._phase_deadline = now + INTERRUPT_SETTLE
        elif phase == "c_interrupt":
            if now >= deadline:
                self._reset_input_buffer()
                self._enter_buf.clear()
                if self._write_raw(b"\x01", now):
                    self._phase = "c_enter"
                    self._phase_deadline = now + RAW_ENTER_TIMEOUT
        elif phase == "c_enter":
            if now >= deadline:
                self._begin_abort(now, "Timed out after %.0f s waiting for the raw REPL prompt on %s. Check that EspCalc firmware is running and no other program holds the port." % (RAW_ENTER_TIMEOUT, self.port))
        elif phase == "c_loading":
            if now >= deadline:
                self._begin_abort(now, "Timed out after %.0f s waiting for KG_READY from the bridge. See BOARD OUTPUT for the last firmware lines." % BOOT_READY_TIMEOUT)
        elif phase == "abort_interrupt":
            if now >= deadline:
                self._reset_input_buffer()
                self._decoder.reset()
                self._awaiting_ok = False
                self._okbuf.clear()
                if self._write_raw(b"\x04", now):
                    self._phase = "abort_boot_wait"
                    self._phase_deadline = now + RECOVERY_BOOT_TIMEOUT
                    self._log("Sent Ctrl-C / Ctrl-B / Ctrl-D; waiting up to %.0f s for normal firmware UI boot markers..." % RECOVERY_BOOT_TIMEOUT, "info")
        elif phase == "d_ctrl_b":
            if now >= deadline:
                self._reset_input_buffer()
                self._decoder.reset()
                self._awaiting_ok = False
                self._okbuf.clear()
                if self._write_raw(b"\x04", now):
                    self._phase = "d_boot_wait"
                    self._phase_deadline = now + RECOVERY_BOOT_TIMEOUT
                    self._log("Sent soft reboot (Ctrl-D); waiting up to %.0f s for normal firmware UI boot markers..." % RECOVERY_BOOT_TIMEOUT, "info")
        elif phase == "d_drain":
            if now >= deadline:
                self._begin_abort(now, "The bridge acknowledged Q but the raw REPL prompt did not return within %.1f s; using Ctrl-C / Ctrl-B / Ctrl-D fallback." % QUIT_DRAIN_TIMEOUT)
        elif phase in ("abort_boot_wait", "d_boot_wait"):
            if now >= deadline:
                self._finish_disconnected("Port released. Reset was sent, but normal firmware UI boot markers were not observed within %.0f s. Check the board display; if needed click Hard reset." % RECOVERY_BOOT_TIMEOUT, "fail")
        elif phase == "h_settle":
            if now >= deadline:
                if self._write_raw(b"\x03\x02\x03", now):
                    self._phase = "h_interrupt"
                    self._phase_deadline = now + INTERRUPT_SETTLE
        elif phase == "h_interrupt":
            if now >= deadline:
                self._reset_input_buffer()
                self._enter_buf.clear()
                if self._write_raw(b"\x01", now):
                    self._phase = "h_enter"
                    self._phase_deadline = now + RAW_ENTER_TIMEOUT
        elif phase == "h_enter":
            if now >= deadline:
                self._finish_disconnected("Hard reset failed: raw REPL prompt not seen within %.0f s. Port released; click Recover UI or Hard reset to retry." % RAW_ENTER_TIMEOUT, "fail")
        elif phase == "h_wait_close":
            if now >= deadline:
                self._close_serial_quietly()
                self._phase = "h_reopen"
                self._phase_deadline = None
                self._next_reopen_at = now
                self._reopen_attempts = 0
                self._log("machine.reset() sent; waiting for %s to re-enumerate..." % self.port, "info")
                self._try_reopen(now)
        elif phase == "h_reopen":
            if now >= self._hard_reopen_deadline:
                self._finish_disconnected("Hard reset sent, but %s did not reopen within %.0f s. Check the USB cable; click Recover UI or Connect when it is back." % (self.port, HARD_RESET_REOPEN_TIMEOUT), "fail")
            elif now >= self._next_reopen_at:
                self._try_reopen(now)
        elif phase == "h_boot_wait":
            if now >= deadline:
                self._finish_disconnected("Hard reset sent and %s reopened, but normal firmware UI boot markers were not observed. Check the board display; click Recover UI if needed." % self.port, "fail")

    def _on_boot_observed(self, marker: str) -> None:
        self._log("Normal firmware UI marker observed: %s" % marker, "info")
        if self.state == DISCONNECTING:
            summary = "Disconnected - firmware UI restored; serial port released."
        elif self.state == RECOVERING and self._phase == "h_boot_wait":
            summary = "Hard reset complete - normal firmware UI observed; serial port released."
        else:
            summary = "Recovery complete - normal firmware UI observed; serial port released."
        # Reaching the normal UI proves cleanup worked, not that the operation
        # which required cleanup succeeded.  Keep failed operations red so the
        # GUI shows ATTENTION and the user can retry.
        level = "fail" if self.state == DISCONNECTING and self._abort_failed else "ok"
        self._finish_disconnected(summary, level)

    # ------------------------------------------------------------------ RX tokens
    def _handle_token(self, kind: str, text: str, now: float) -> None:
        phase = self._phase
        if kind == "end":
            if phase == "c_loading":
                self._log("Bridge script ended before KG_READY. See BOARD OUTPUT for the firmware error.", "fail")
                self._begin_abort(now, None, failed=True)
            elif phase == "d_drain":
                self._drain_ends += 1
                if self._drain_ends >= 2:
                    self._begin_ctrl_b(now)
            elif phase in ("d_boot_wait", "abort_boot_wait", "h_boot_wait", "d_ctrl_b"):
                return
            elif self.state == ACTIVE:
                self._begin_abort(now, "Bridge stream ended unexpectedly (without Q). Restoring firmware UI...")
            return
        # Complete text lines.
        if phase == "c_loading":
            self._handle_loading_line(text, now)
            return
        if phase in ("d_boot_wait", "abort_boot_wait", "h_boot_wait"):
            if text.strip():
                self._log_device(text)
                marker = normal_ui_marker(text)
                if marker is not None:
                    self._on_boot_observed(marker)
            return
        # During a clean disconnect the bridge still answers our final U/Q with
        # KG_ACK lines.  Keep decoding protocol replies (not just boot text)
        # until the QUIT ACK moves us into the d_drain phase.
        if self.state in (ACTIVE, DISCONNECTING):
            self._handle_active_line(text, now)
            return
        if text.strip():
            self._log_device(text)

    def _handle_loading_line(self, line: str, now: float) -> None:
        if not line.strip():
            return
        self._log_device(line)
        if line.startswith("KG_READY"):
            try:
                info = protocol.parse_ready(line)
            except protocol.ProtocolError as exc:
                self._begin_abort(now, "Invalid KG_READY from bridge: %s. Restoring firmware UI..." % exc)
                return
            self._on_ready(info, now)

    def _on_ready(self, info: protocol.ReadyInfo, now: float) -> None:
        if self._expected_by_key is not None:
            got = info.by_key
            expected = self._expected_by_key
            if got != expected:
                keys = sorted(set(got) | set(expected))
                diffs = ["KEY%d:%s!=%s" % (k, got.get(k, "-"), expected.get(k, "-")) for k in keys if got.get(k) != expected.get(k)]
                self._begin_abort(now, "Bridge key map does not match the firmware source (%s). Refusing to send keys; restoring firmware UI." % ", ".join(diffs))
                return
        if self._expected_physical is not None:
            got_cells = info.physical_by_key
            expected_cells = self._expected_physical
            if got_cells != expected_cells:
                diffs = ["KEY%d:%s!=%d" % (k, got_cells.get(k, "-"), expected_cells.get(k, -1))
                         for k in sorted(set(got_cells) | set(expected_cells)) if got_cells.get(k) != expected_cells.get(k)]
                self._begin_abort(now, "Bridge physical key map does not match the firmware source (%s). Refusing to send keys; restoring firmware UI." % ", ".join(diffs))
                return
        self.ready = info
        self.held_role = None
        self.held_key = None
        self._pending.clear()
        self._phase = None
        self._phase_deadline = None
        self.rtt_ms = None
        self._next_ping_at = now + 0.15
        self._transition(ACTIVE, "Connected - bridge active on %s @ %d baud" % (self.port, self.baud), "ok")
        self._log("Bridge READY: protocol v%d, input=%s, %d roles verified against firmware." % (info.version, info.input_method, info.key_count), "ok")
        self._log("Bridge physical map: %d populated keys, %d bound roles, %d UNBOUND role=None keys." % (len(info.physical), info.key_count, len(info.unbound_keys)), "ok")

    def _handle_active_line(self, line: str, now: float) -> None:
        if not line.strip():
            return
        parsed = protocol.parse_device_line(line)
        if isinstance(parsed, protocol.Ack):
            self._handle_ack(parsed, now)
        elif isinstance(parsed, protocol.Pong):
            self._handle_pong(parsed, now)
        elif isinstance(parsed, protocol.DeviceError):
            self._log_device(line)
            self._log("Bridge reported an error: %s" % line, "fail")
        elif line.startswith(("KG_ACK", "KG_PONG")):
            self._log_device(line, "error")
            self._log("Malformed bridge reply: %s" % line, "fail")
        else:
            self._log_device(line)

    def _handle_ack(self, ack: protocol.Ack, now: float) -> None:
        pending = self._pending.pop(ack.seq, None)
        if pending is None or pending.op != ack.op:
            self._log("Unexpected ACK #%d (late, duplicate, or unsolicited): %s" % (ack.seq, ack.raw), "fail")
            return
        rtt_ms = max(0, int(round((now - pending.sent_at) * 1000.0)))
        if ack.op == protocol.OP_PING:
            if ack.ok:
                self.rtt_ms = rtt_ms
            self._next_ping_at = now + HEARTBEAT_INTERVAL
            return
        # A tap is an atomic D+U pair already queued on the wire.  Its down
        # ACK can be read before its up ACK (especially behind a slow LCD
        # render); mirroring that transient down as held_role made rapid taps
        # fail locally with "Tap ignored: ... is held".  Only intentional
        # hold/release commands update the mirror, and only when their
        # generation is still current (a late ACK must not revive or clear a
        # newer hold intent).
        tracks_hold = (pending.purpose in ("hold", "release") and
                       pending.hold_generation == self._hold_generation)
        if tracks_hold:
            self._apply_held_token(ack.held)
            if ack.ok:
                if ack.op == protocol.OP_DOWN and ack.role:
                    self.held_key = None
                    self.held_role = ack.role
                elif ack.op == protocol.OP_KDOWN and ack.key:
                    self.held_role = None
                    self.held_key = int(ack.key[3:])
                elif ack.op in (protocol.OP_UP, protocol.OP_KUP, protocol.OP_RELEASE):
                    self.held_role = None
                    self.held_key = None
        self._log(protocol.describe_ack(ack, rtt_ms), "ok" if ack.ok else "fail")
        if ack.op == protocol.OP_QUIT:
            if ack.ok:
                self._phase = "d_drain"
                self._phase_deadline = now + QUIT_DRAIN_TIMEOUT
                self._drain_ends = 0
            elif self.state == DISCONNECTING:
                self._begin_abort(now, "Bridge refused quit (%s); using Ctrl-C / Ctrl-B / Ctrl-D fallback." % (ack.reason or "unknown"))
        elif not ack.ok and ack.op in (protocol.OP_DOWN, protocol.OP_UP, protocol.OP_KDOWN, protocol.OP_KUP):
            if ack.op in (protocol.OP_DOWN, protocol.OP_KDOWN) and ack.reason == "busy":
                self._log("Key press rejected: the bridge is already holding %s." % (ack.held or "another key"), "info")
            elif ack.reason == "use-role":
                self._log("The bridge maps %s to a bound role; use its role-based press instead." % (ack.key or "this key"), "info")

    def _handle_pong(self, pong: protocol.Pong, now: float) -> None:
        pending = self._pending.pop(pong.seq, None)
        if pending is None or pending.op != protocol.OP_PING:
            self._log("Unexpected PONG #%d (late or unsolicited)." % pong.seq, "fail")
            return
        self.rtt_ms = max(0, int(round((now - pending.sent_at) * 1000.0)))
        self._next_ping_at = now + HEARTBEAT_INTERVAL

    def _check_pending(self, now: float) -> None:
        for seq, pending in list(self._pending.items()):
            if now - pending.sent_at < pending.timeout:
                continue
            if self._pending.get(seq) is not pending:
                continue
            del self._pending[seq]
            if pending.op == protocol.OP_PING:
                if self.state == ACTIVE:
                    self._begin_abort(now, "Heartbeat #%d timed out after %.1f s - the bridge is not responding. Restoring firmware UI and releasing the port..." % (seq, pending.timeout))
                if self._serial is None:
                    return
                continue
            if pending.op == protocol.OP_QUIT:
                if self._phase == "d_quit":
                    self._begin_abort(now, "Quit #%d was not acknowledged within %.1f s; using Ctrl-C / Ctrl-B / Ctrl-D fallback." % (seq, pending.timeout))
                if self._serial is None:
                    return
                continue
            if (pending.purpose == "hold" and
                    pending.hold_generation == self._hold_generation):
                if pending.op == protocol.OP_DOWN and self.held_role == pending.role:
                    self.held_role = None
                if pending.op == protocol.OP_KDOWN and self.held_key == pending.key:
                    self.held_key = None
            detail = protocol.describe_tx(pending.op, seq, pending.role, pending.key)
            self._log("TIMEOUT  %s - no ACK within %.1f s" % (detail.replace("TX   ", "", 1), pending.timeout), "fail")
            if self.state == ACTIVE:
                self._log("The bridge may still be busy or the reply was lost. Click Release all; if the heartbeat also fails, reconnect.", "info")
        if self._serial is None:
            return

    def _maybe_heartbeat(self, now: float) -> None:
        if self.state != ACTIVE or self._serial is None:
            return
        if now < self._next_ping_at:
            return
        if any(p.op == protocol.OP_PING for p in self._pending.values()):
            return
        self._next_ping_at = now + HEARTBEAT_INTERVAL
        self._send_command(protocol.OP_PING, now=now, timeout=HEARTBEAT_TIMEOUT, log=False, purpose="heartbeat")
