"""Line protocol shared by the desktop console and the RAM-only board bridge.

Host -> board (ASCII lines ending in a single newline):
    D <seq> <role>     press / key-down for a bound firmware key role
    U <seq> <role>     release key-up for that bound role
    K <seq> down KEYn  press an UNBOUND physical key (role None at firmware)
    K <seq> up KEYn    lift that UNBOUND physical key
    R <seq>            release all held roles (at most one on this firmware)
    P <seq>            heartbeat ping
    Q <seq>            leave the bridge and return to the raw REPL prompt

Board -> host (one ASCII line per event):
     KG_READY v=2 input=poll keys=23 keymap=KEY3:shift,... physical=KEY3:0,...
    KG_ACK seq=12 op=down ok=1 role=digit1 key=KEY43 cell=6 held=digit1
    KG_ACK seq=13 op=up ok=0 role=shift reason=not-held held=none
    KG_ACK seq=14 op=release ok=1 released=digit1 held=none
    KG_ACK seq=15 op=quit ok=1
    KG_ACK seq=17 op=kdown ok=1 role=none key=KEY7 cell=4 bound=0 held=KEY7
    KG_ACK seq=18 op=kup ok=1 role=none key=KEY7 cell=4 bound=0 held=none
    KG_PONG seq=16
    KG_ERR reason=bad-args

Everything here is pure host code: no serial or GUI imports.  The board
side parser lives in bridge_state.py (MicroPython compatible) and both sides
are exercised against each other in tests/test_protocol.py.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re

PROTOCOL_VERSION = 2
BAUD_CHOICES = ("115200", "230400", "460800", "921600")
# tools/deploy_ui.py and tests/board_runner.py both default to 115200 on COM4.
DEFAULT_BAUD = 115200
DEFAULT_PORT = "COM4"
MAX_COMMAND_LINE = 96
MAX_ROLE_LEN = 24
OP_DOWN = "down"
OP_UP = "up"
OP_RELEASE = "release"
OP_QUIT = "quit"
OP_PING = "ping"
OP_KDOWN = "kdown"
OP_KUP = "kup"
KEY_OPS = (OP_DOWN, OP_UP, OP_KDOWN, OP_KUP, OP_RELEASE, OP_QUIT)
_ROLE_RE = re.compile(r"^[a-z][a-z0-9_]{0,%d}$" % (MAX_ROLE_LEN - 1))


class ProtocolError(ValueError):
    """A device line was recognised but did not satisfy the protocol."""


@dataclass(frozen=True)
class ReadyInfo:
    version: int
    input_method: str
    key_count: int
    keymap: tuple[tuple[int, str], ...] = field(default_factory=tuple)
    physical: tuple[tuple[int, int], ...] = field(default_factory=tuple)
    raw: str = ""

    @property
    def by_key(self) -> dict[int, str]:
        return {key: role for key, role in self.keymap}

    @property
    def keymap_text(self) -> str:
        return ",".join("KEY%d:%s" % (key, role) for key, role in self.keymap)

    @property
    def physical_by_key(self) -> dict[int, int]:
        return {key: cell for key, cell in self.physical}

    @property
    def physical_text(self) -> str:
        return ",".join("KEY%d:%d" % (key, cell) for key, cell in self.physical)

    @property
    def unbound_keys(self) -> tuple[int, ...]:
        bound = {key for key, _role in self.keymap}
        return tuple(key for key, _cell in self.physical if key not in bound)


@dataclass(frozen=True)
class Ack:
    seq: int
    op: str
    ok: bool
    fields: dict[str, str] = field(default_factory=dict)
    raw: str = ""

    def get(self, name: str, default: str | None = None) -> str | None:
        return self.fields.get(name, default)

    @property
    def role(self) -> str | None:
        return self.fields.get("role")

    @property
    def key(self) -> str | None:
        return self.fields.get("key")

    @property
    def cell(self) -> str | None:
        return self.fields.get("cell")

    @property
    def reason(self) -> str | None:
        return self.fields.get("reason")

    @property
    def held(self) -> str | None:
        return self.fields.get("held")

    @property
    def released(self) -> str | None:
        return self.fields.get("released")


@dataclass(frozen=True)
class Pong:
    seq: int
    raw: str = ""


@dataclass(frozen=True)
class DeviceError:
    reason: str
    fields: dict[str, str] = field(default_factory=dict)
    raw: str = ""


@dataclass(frozen=True)
class OtherLine:
    raw: str


# ---------------------------------------------------------------------------
# Host -> board encoders.  A newline is the only framing delimiter.
# ---------------------------------------------------------------------------
def valid_role(role: str) -> bool:
    return isinstance(role, str) and _ROLE_RE.match(role) is not None


def _check_seq(seq: int) -> int:
    if isinstance(seq, bool) or not isinstance(seq, int) or seq <= 0:
        raise ValueError("sequence numbers must be positive integers")
    return seq


def encode_down(seq: int, role: str) -> str:
    if not valid_role(role):
        raise ValueError("invalid role: %r" % (role,))
    return "D %d %s\n" % (_check_seq(seq), role)


def encode_up(seq: int, role: str) -> str:
    if not valid_role(role):
        raise ValueError("invalid role: %r" % (role,))
    return "U %d %s\n" % (_check_seq(seq), role)


def valid_key_number(key) -> bool:
    """True for an integer physical KEY number; rejects bools, text, <= 0."""
    return isinstance(key, int) and not isinstance(key, bool) and 1 <= key <= 999


def key_token(key: int) -> str:
    if not valid_key_number(key):
        raise ValueError("invalid physical key number: %r" % (key,))
    return "KEY%d" % key


def encode_kdown(seq: int, key: int) -> str:
    return "K %d down %s\n" % (_check_seq(seq), key_token(key))


def encode_kup(seq: int, key: int) -> str:
    return "K %d up %s\n" % (_check_seq(seq), key_token(key))


def encode_release(seq: int) -> str:
    return "R %d\n" % _check_seq(seq)


def encode_ping(seq: int) -> str:
    return "P %d\n" % _check_seq(seq)


def encode_quit(seq: int) -> str:
    return "Q %d\n" % _check_seq(seq)


# ---------------------------------------------------------------------------
# Board -> host decoders.  They never raise on unknown/garbled lines; those
# are surfaced as OtherLine so the GUI can keep showing the raw output.
# ---------------------------------------------------------------------------
def _parse_fields(tokens: list[str]) -> dict[str, str]:
    fields: dict[str, str] = {}
    for token in tokens:
        if "=" not in token:
            raise ProtocolError("field without =: %r" % token)
        name, value = token.split("=", 1)
        if not name or not value or name in fields:
            raise ProtocolError("bad field: %r" % token)
        fields[name] = value
    return fields


def parse_keymap(text: str) -> tuple[tuple[int, str], ...]:
    """Parse ``KEY3:shift,KEY4:alpha`` into ordered ``(key, role)`` pairs."""
    if not text:
        return ()
    entries: list[tuple[int, str]] = []
    seen_keys: set[int] = set()
    seen_roles: set[str] = set()
    for item in text.split(","):
        if ":" not in item:
            raise ProtocolError("bad keymap entry %r" % item)
        key_text, role = item.split(":", 1)
        if not key_text.startswith("KEY"):
            raise ProtocolError("bad key designator %r" % key_text)
        try:
            key = int(key_text[3:])
        except ValueError:
            raise ProtocolError("bad key designator %r" % key_text) from None
        if key <= 0 or not valid_role(role):
            raise ProtocolError("bad keymap entry %r" % item)
        if key in seen_keys or role in seen_roles:
            raise ProtocolError("duplicate keymap entry %r" % item)
        seen_keys.add(key)
        seen_roles.add(role)
        entries.append((key, role))
    return tuple(entries)


def format_keymap(by_key: dict[int, str]) -> str:
    return ",".join("KEY%d:%s" % (key, by_key[key]) for key in sorted(by_key))


def parse_physical(text: str) -> tuple[tuple[int, int], ...]:
    """Parse the READY ``physical=KEY3:0,...`` table (all populated KEYs)."""
    if not text:
        raise ProtocolError("KG_READY physical table is empty")
    entries: list[tuple[int, int]] = []
    seen_keys: set[int] = set()
    seen_cells: set[int] = set()
    for item in text.split(","):
        if ":" not in item:
            raise ProtocolError("bad physical entry %r" % item)
        key_text, cell_text = item.split(":", 1)
        if not key_text.startswith("KEY") or not key_text[3:].isdigit() or not cell_text.isdigit():
            raise ProtocolError("bad physical entry %r" % item)
        key = int(key_text[3:])
        cell = int(cell_text)
        if key <= 0 or key in seen_keys or cell in seen_cells:
            raise ProtocolError("duplicate or invalid physical entry %r" % item)
        seen_keys.add(key)
        seen_cells.add(cell)
        entries.append((key, cell))
    return tuple(entries)


def parse_ready(line: str) -> ReadyInfo:
    tokens = line.split()
    if not tokens or tokens[0] != "KG_READY":
        raise ProtocolError("not a KG_READY line")
    fields = _parse_fields(tokens[1:])
    for required in ("v", "input", "keys", "keymap", "physical"):
        if required not in fields:
            raise ProtocolError("KG_READY missing %s" % required)
    try:
        version = int(fields["v"])
        key_count = int(fields["keys"])
    except ValueError:
        raise ProtocolError("KG_READY has a non-numeric version/count") from None
    if version != PROTOCOL_VERSION:
        raise ProtocolError("unsupported bridge protocol version %s" % version)
    unexpected = sorted(set(fields) - {"v", "input", "keys", "keymap", "physical"})
    if unexpected:
        raise ProtocolError("KG_READY has unexpected field(s): %s" % ", ".join(unexpected))
    keymap = parse_keymap(fields["keymap"])
    if key_count != len(keymap):
        raise ProtocolError("KG_READY keys=%d but keymap has %d entries" % (key_count, len(keymap)))
    physical = parse_physical(fields["physical"])
    cells = {key: cell for key, cell in physical}
    for key, _role in keymap:
        if key not in cells:
            raise ProtocolError("KG_READY keymap KEY%d is absent from physical table" % key)
    return ReadyInfo(version=version, input_method=fields["input"],
                     key_count=key_count, keymap=keymap, physical=physical, raw=line)


def parse_ack(line: str) -> Ack:
    tokens = line.split()
    if not tokens or tokens[0] != "KG_ACK":
        raise ProtocolError("not a KG_ACK line")
    fields = _parse_fields(tokens[1:])
    for required in ("seq", "op", "ok"):
        if required not in fields:
            raise ProtocolError("KG_ACK missing %s" % required)
    try:
        seq = int(fields.pop("seq"))
        ok_value = fields.pop("ok")
    except ValueError:
        raise ProtocolError("KG_ACK has a non-numeric seq/ok") from None
    if seq <= 0 or ok_value not in ("0", "1"):
        raise ProtocolError("KG_ACK has a bad seq/ok value")
    op = fields.pop("op")
    if op not in KEY_OPS:
        raise ProtocolError("KG_ACK has an unknown op %r" % op)
    return Ack(seq=seq, op=op, ok=(ok_value == "1"), fields=fields, raw=line)


def parse_pong(line: str) -> Pong:
    tokens = line.split()
    if not tokens or tokens[0] != "KG_PONG":
        raise ProtocolError("not a KG_PONG line")
    fields = _parse_fields(tokens[1:])
    try:
        seq = int(fields.get("seq", ""))
    except ValueError:
        raise ProtocolError("KG_PONG has a non-numeric seq") from None
    if seq <= 0:
        raise ProtocolError("KG_PONG has a bad seq")
    return Pong(seq=seq, raw=line)


def parse_device_line(line: str):
    """Classify one complete line from the board.  Blank lines give None."""
    text = line.rstrip("\r\n")
    if not text.strip():
        return None
    head = text.split(" ", 1)[0]
    try:
        if head == "KG_READY":
            return parse_ready(text)
        if head == "KG_ACK":
            return parse_ack(text)
        if head == "KG_PONG":
            return parse_pong(text)
        if head == "KG_ERR":
            tokens = text.split()[1:]
            try:
                fields = _parse_fields(tokens)
            except ProtocolError:
                fields = {}
            return DeviceError(reason=fields.get("reason", "unspecified"), fields=fields, raw=text)
    except ProtocolError:
        return OtherLine(raw=text)
    return OtherLine(raw=text)


def describe_ack(ack: Ack, rtt_ms: int | None = None) -> str:
    """Compact single-line rendering used in the Send log (ASCII only)."""
    parts = ["ACK #%d" % ack.seq, "OK" if ack.ok else "FAIL", ack.op]
    is_physical = ack.op in (OP_KDOWN, OP_KUP)
    if is_physical:
        if ack.key:
            parts.append(ack.key)
        if ack.role and ack.role != "none":
            parts.append(ack.role)
        if ack.get("bound") == "0":
            parts.extend(["role=none", "UNBOUND"])
    elif ack.role:
        parts.append(ack.role)
    if ack.ok:
        if ack.op in (OP_DOWN, OP_KDOWN) and ack.held:
            parts.append("held=%s" % ack.held)
        elif ack.op in (OP_UP, OP_KUP):
            parts.append("held=%s" % (ack.held or "none"))
        elif ack.op == OP_RELEASE:
            parts.append("released=%s" % (ack.released or "none"))
    else:
        if ack.reason:
            parts.append("reason=%s" % ack.reason)
        if ack.held:
            parts.append("held=%s" % ack.held)
    if rtt_ms is not None:
        parts.append("RTT %d ms" % rtt_ms)
    return "  ".join(parts)


def describe_tx(op: str, seq: int, role: str | None = None, key: int | None = None) -> str:
    """Human-readable TX entry; the wire form is ``encode_*`` above."""
    if op == OP_DOWN:
        return "TX   #%d  D %s" % (seq, role)
    if op == OP_UP:
        return "TX   #%d  U %s" % (seq, role)
    if op == OP_KDOWN:
        return "TX   #%d  K down %s  role=none  UNBOUND" % (seq, key_token(key))
    if op == OP_KUP:
        return "TX   #%d  K up %s  role=none  UNBOUND" % (seq, key_token(key))
    if op == OP_RELEASE:
        return "TX   #%d  R" % seq
    if op == OP_QUIT:
        return "TX   #%d  Q" % seq
    return "TX   #%d  P" % seq
