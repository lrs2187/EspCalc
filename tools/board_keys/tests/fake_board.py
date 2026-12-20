"""In-memory fake ESP32-S3 raw REPL + RAM bridge for hardware-free tests.

FakeSerial never touches a real COM port.  It simulates the small part of the
MicroPython raw REPL the controller relies on (Ctrl-C / Ctrl-A / Ctrl-B / Ctrl-D,
OK prefix, 0x04 terminators, prompt), executes the *real* BridgeState parser on
host commands, and simulates machine.reset() USB re-enumeration.
"""
from __future__ import annotations

from board_keys import protocol
from board_keys.bridge_state import BridgeState


class FakeSerialError(Exception):
    pass


class FakeClock:
    def __init__(self, now: float = 100.0) -> None:
        self.now = float(now)

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def matrix_cell_for_key(key: int) -> int:
    if 3 <= key <= 32:
        offset = key - 3
        return (offset // 6) * 6 + (offset % 6)
    if 33 <= key <= 52:
        offset = key - 33
        return (offset // 5 + 5) * 6 + (offset % 5)
    raise ValueError("no matrix cell for KEY%d" % key)


def bridge_map_from_expected(expected: dict[str, str] | None = None) -> dict[str, tuple[int, int]]:
    if expected is None:
        from board_keys.catalog import load_catalog
        expected = load_catalog().expected_keymap
    out: dict[str, tuple[int, int]] = {}
    for key_name, role in expected.items():
        key = int(key_name[3:])
        out[role] = (key, matrix_cell_for_key(key))
    return out


class FakeBoard:
    """Simulates raw REPL + a RAM bridge, including role=None physical events.

    Unbound keys do not produce UI_KEY: the fake mirrors src/main.py and prints
    only HOME_KEY_IGNORED for a down event with no role.
    """

    def __init__(self, clock: FakeClock, expected: dict[str, str] | None = None,
                 expected_physical: dict[int, int] | None = None) -> None:
        self.clock = clock
        self.bridge_map = bridge_map_from_expected(expected)
        if expected_physical is None:
            from board_keys.catalog import load_catalog
            expected_physical = load_catalog().expected_physical
        self.expected_physical = {int(key): int(cell) for key, cell in expected_physical.items()}
        self.physical_text = ",".join("KEY%d:%d" % (key, self.expected_physical[key]) for key in sorted(self.expected_physical))
        self.physical_positions = dict(self.expected_physical)
        self.expected = {("KEY%d" % key): role for role, (key, _cell) in self.bridge_map.items()}
        self.expected_keymap_text = ",".join(
            "KEY%d:%s" % (key, self.expected["KEY%d" % key]) for key in sorted(k for r, (k, c) in self.bridge_map.items()))
        self.ready_keymap_text = self.expected_keymap_text
        self.emit_ready = True
        self.normal_boot_markers = True
        self.script_fails = False
        self.reopen_delay = 0.35
        self.to_host = bytearray()
        self.state = "normal"
        self.usb_up = True
        self.bridge = BridgeState(self.bridge_map, self.physical_positions)
        self.bridge_ready = False
        self._codebuf = bytearray()
        self._linebuf = bytearray()
        self.open_attempts = 0
        self.reopen_successes = 0
        self.soft_reset_count = 0
        self.hard_reset_count = 0
        self.raw_prompt_count = 0
        self.script_bytes = 0
        self.host_writes: list[bytes] = []
        self.raw_host_bytes = bytearray()
        self.reset_at: float | None = None
        self.port_requests: list[tuple[str, int]] = []
        # Test knob: withhold all device output until this clock time.  Real
        # firmware stops draining USB CDC while a synchronous LCD render is
        # running, so ACKs/PONGs for later commands arrive in one late burst.
        self.host_output_blocked_until: float | None = None
        # Test knob: expose only the first N complete lines per in_waiting/read.
        # Lets tests reproduce real USB CDC interleaving where a tap's down ACK
        # is read before its up ACK (and before the firmware UI echo).
        self.output_lines_per_read: int | None = None

    # ------------------------------------------------------------------ helpers
    def make_factory(self):
        def factory(port: str, baud: int):
            self.port_requests.append((port, int(baud)))
            self.open_attempts += 1
            if self.state == "usb_down" or not self.usb_up:
                if self.reset_at is not None and self.clock() < self.reset_at:
                    raise FakeSerialError("could not open port %s: FileNotFoundError(2, 'The system cannot find the file specified.')" % port)
                # The board has reset and is booting its normal firmware again.
                self.state = "normal"
                self.usb_up = True
                self.reset_at = None
                self.reopen_successes += 1
                self._codebuf.clear()
                self._linebuf.clear()
                self.bridge = BridgeState(self.bridge_map, self.physical_positions)
                self.bridge_ready = False
                self.to_host.clear()
                self._emit_normal_boot()
            return FakeSerial(self, port, int(baud))
        return factory

    def emit(self, line: str) -> None:
        self.to_host.extend(line.encode("utf-8") + b"\r\n")

    def _emit_normal_boot(self) -> None:
        self.emit("ESPCALC_FIREFLY_BOOT 1")
        self.emit("OTA_BOOT confirmed")
        if self.normal_boot_markers:
            self.emit("RESULT PASS SPLASH_VISIBLE_MS>=1000")
            self.emit("HOME_INTERACTIVE 1")
            self.emit("HOME_KEYBOARD READY debounce_ms=25 rows=9 cols=6 keymap=%s" % self.expected_keymap_text)

    def _emit_bridge_boot(self) -> None:
        self.emit("ESPCALC_FIREFLY_BOOT 1")
        self.emit("KG_PREFLIGHT old_sd_mounted=1 unmounted=1")
        self.emit("SPLASH_VISIBLE ms=1000")
        self.emit("RESULT PASS SPLASH_VISIBLE_MS>=1000")
        self.emit("HOME_INTERACTIVE 1")
        if self.emit_ready:
            self.emit("KG_READY v=2 input=poll keys=%d keymap=%s physical=%s" % (len(self.ready_keymap_text.split(",")), self.ready_keymap_text, self.physical_text))
            self.bridge_ready = True
        self.emit("HOME_KEYBOARD READY debounce_ms=25 rows=9 cols=6 keymap=%s" % self.expected_keymap_text)

    def _execute_code(self) -> None:
        code = bytes(self._codebuf)
        self._codebuf.clear()
        if b"machine.reset()" in code:
            self.hard_reset_count += 1
            self.to_host.extend(b"OK")
            self.emit("KG_HARD_RESET_REQUESTED")
            # USB CDC disappears while the chip resets.  Nothing already sent
            # in this connection can be read by the next open.
            self.to_host.clear()
            self.state = "usb_down"
            self.usb_up = False
            self.bridge_ready = False
            self.reset_at = self.clock() + self.reopen_delay
            return
        self.script_bytes = len(code)
        self.to_host.extend(b"OK")
        self.bridge = BridgeState(self.bridge_map, self.physical_positions)
        self.bridge_ready = False
        if self.script_fails:
            self.emit("KG_FATAL stage=run error=simulated failure")
            self.to_host.extend(b"\x04\x04>")
            self.state = "raw_idle"
            return
        self.state = "bridge"
        self._emit_bridge_boot()

    def _bridge_interrupt(self) -> None:
        self.bridge = BridgeState(self.bridge_map, self.physical_positions)
        self.bridge_ready = False
        self.to_host.extend(b"\r\nKeyboardInterrupt: bridge interrupted\r\n\x04\x04>")
        self.state = "raw_idle"
        self._linebuf.clear()

    def _handle_bridge_line(self, raw: bytes) -> None:
        if not raw:
            return
        try:
            line = raw.decode("ascii")
        except UnicodeDecodeError:
            self.emit("KG_ERR reason=bad-encoding")
            return
        result = self.bridge.handle_line(line)
        for reply in result["replies"]:
            self.emit(reply)
        for kind, cell, key, role in result["events"]:
            if kind == "down":
                if role is None:
                    self.emit("HOME_KEY_IGNORED key=KEY%d cell=%d role=none" % (key, cell))
                    continue
                self.emit("UI_KEY key=KEY%d role=%s logical=%s from=home to=home from_page=home to_page=home handled=1 render_ms=4 show_ms=21 revision=3" % (key, role, role))
                if role in ("ok", "exe"):
                    self.emit("HOME_ACTION key=KEY%d role=%s handled=1" % (key, role))
        if result["quit"]:
            self.emit("KG_STOPPED reason=quit")
            self.bridge_ready = False
            self.to_host.extend(b"\x04\x04>")
            self.state = "raw_idle"

    def _consume_byte(self, b: int) -> None:
        state = self.state
        if state in ("normal", "friendly"):
            if b == 0x03:
                self.state = "friendly"
                self.to_host.extend(b"\r\nKeyboardInterrupt\r\n>>> ")
            elif b == 0x01 and state == "friendly":
                self.state = "raw_idle"
                self.raw_prompt_count += 1
                self.to_host.extend(b"\r\nraw REPL; CTRL-B to exit\r\n>")
            elif b == 0x04 and state == "friendly":
                self.soft_reset_count += 1
                self.state = "normal"
                self.to_host.extend(b"\r\nMPY: soft reboot\r\n")
                self._emit_normal_boot()
            return
        if state == "raw_idle":
            if b == 0x01:
                self.raw_prompt_count += 1
                self.to_host.extend(b"\r\nraw REPL; CTRL-B to exit\r\n>")
            elif b == 0x02:
                self.state = "friendly"
                self._codebuf.clear()
                self.to_host.extend(b"\r\n>>> ")
            elif b == 0x03:
                self._codebuf.clear()
            elif b == 0x04:
                self._execute_code()
            else:
                self._codebuf.append(b)
            return
        if state == "bridge":
            if b == 0x03:
                self._bridge_interrupt()
            elif b == 10:
                line = bytes(self._linebuf)
                self._linebuf.clear()
                self._handle_bridge_line(line)
            elif b == 13:
                pass
            elif b == 0x04:
                pass  # not meaningful while the script runs
            elif b == 0x02:
                pass
            elif len(self._linebuf) < 200:
                self._linebuf.append(b)
            return
        if state == "usb_down":
            raise FakeSerialError("device is not connected")

    def host_write(self, data: bytes) -> None:
        self.host_writes.append(bytes(data))
        self.raw_host_bytes.extend(data)
        for b in data:
            self._consume_byte(b)

    def block_host_output(self, seconds: float) -> None:
        """Hide device replies for ``seconds`` of fake monotonic time."""
        self.host_output_blocked_until = self.clock() + float(seconds)


class FakeSerial:
    def __init__(self, board: FakeBoard, port: str, baud: int) -> None:
        self.board = board
        self.port = port
        self.baudrate = baud
        self.timeout = 0.0
        self.write_timeout = 3.0
        self.is_open = True
        self.closed_calls = 0
        self.read_calls = 0

    def _check(self) -> None:
        if not self.is_open:
            raise FakeSerialError("serial port is closed")
        if not self.board.usb_up or self.board.state == "usb_down":
            raise FakeSerialError("ClearCommError failed (device disconnected)")

    @property
    def in_waiting(self) -> int:
        self._check()
        until = self.board.host_output_blocked_until
        if until is not None and self.board.clock() < until:
            return 0
        available = len(self.board.to_host)
        limit = self.board.output_lines_per_read
        if limit is not None and available:
            end = 0
            for _ in range(max(0, limit)):
                newline = self.board.to_host.find(b"\r\n", end)
                if newline < 0:
                    end = available
                    break
                end = newline + 2
            return min(available, end)
        return available

    def read(self, size: int = 1) -> bytes:
        self._check()
        self.read_calls += 1
        if size is None or size < 0:
            size = len(self.board.to_host)
        chunk = bytes(self.board.to_host[:size])
        del self.board.to_host[:len(chunk)]
        return chunk

    def write(self, data) -> int:
        self._check()
        raw = bytes(data)
        self.board.host_write(raw)
        return len(raw)

    def reset_input_buffer(self) -> None:
        self._check()
        self.board.to_host.clear()

    def reset_output_buffer(self) -> None:
        self._check()

    def flush(self) -> None:
        self._check()

    def close(self) -> None:
        if self.is_open:
            self.is_open = False
            self.closed_calls += 1


def pump_for(controller, clock: FakeClock, seconds: float, step: float = 0.02) -> None:
    end = clock() + seconds
    while clock.now < end - 1e-12:
        clock.advance(min(step, end - clock.now))
        controller.tick()


def pump_until(controller, clock: FakeClock, predicate, max_seconds: float = 40.0, step: float = 0.02) -> bool:
    end = clock() + max_seconds
    while clock.now < end - 1e-12:
        if predicate():
            return True
        clock.advance(step)
        controller.tick()
    return bool(predicate())
