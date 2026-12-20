"""RAM-only EspCalc key bridge state machine (MicroPython and CPython).

This file is concatenated into the script the desktop console uploads over the
raw REPL.  Keep it free of CPython-only syntax (no f-strings, dataclasses,
typing, pathlib).  It never imports machine/flash modules: it only maps host
lines to synthetic MatrixKeyboard.poll() events and acknowledgement lines.

Protocol v2 keeps the v1 role commands (D/U/R/P/Q).  It adds physical-key
commands for UNBOUND keys (the KEYn positions KEY_ROLES does not map):
    K <seq> down KEY7    /  K <seq> up KEY7
Those events have role None, exactly like MatrixKeyboard.poll() on the real
matrix.  main.py therefore prints HOME_KEY_IGNORED for them and does not call
the navigator.  Bound keys still use D/U <role> only; K on them is refused.
"""
PROTOCOL_VERSION = 2
MAX_HOST_LINE = 96
MAX_ROLE_LEN = 24


def _kg_valid_role(role):
    if not role or len(role) > MAX_ROLE_LEN:
        return False
    c = role[0]
    if c < "a" or c > "z":
        return False
    for i in range(1, len(role)):
        ch = role[i]
        if not (("a" <= ch <= "z") or ("0" <= ch <= "9") or ch == "_"):
            return False
    return True


def _kg_parse_seq(text):
    if not text or len(text) > 10:
        return None
    for ch in text:
        if ch < "0" or ch > "9":
            return None
    value = int(text)
    if value <= 0 or value > 2147483647:
        return None
    return value


def _kg_parse_key(text):
    """Return the number in a canonical KEYn token, or None."""
    if not text or len(text) > 6 or not text.startswith("KEY"):
        return None
    digits = text[3:]
    if not digits:
        return None
    for i in range(len(digits)):
        ch = digits[i]
        if ch < "0" or ch > "9":
            return None
    if len(digits) > 1 and digits[0] == "0":
        return None
    value = int(digits)
    if value <= 0 or value > 999:
        return None
    return value


class BridgeState:
    """Single-held-key semantic model of MatrixKeyboard for serial injection.

    handle_line() returns a dict:
      events  - tuples (kind, cell, key_number, role), like keyboard.poll()
      replies - complete reply lines without trailing newline
      quit    - True after a valid Q (the agent exits main.run)

    ``keymap`` maps bound role -> (key number, cell).  ``positions`` maps every
    populated physical KEY number (bound or not) -> cell.  If omitted, only
    the bound positions are known, which keeps small unit-test instances easy.
    """

    def __init__(self, keymap, positions=None):
        self.keymap = {}
        for role in keymap:
            pair = keymap[role]
            self.keymap[role] = (int(pair[0]), int(pair[1]))
        if positions is None:
            positions = {}
            for role in self.keymap:
                pair = self.keymap[role]
                positions[pair[0]] = pair[1]
        self.positions = {}
        for key in positions:
            self.positions[int(key)] = int(positions[key])
        self.bound_keys = set()
        for role in self.keymap:
            self.bound_keys.add(self.keymap[role][0])
        self.held = None

    def _ack(self, seq, op, ok, fields):
        line = "KG_ACK seq=%d op=%s ok=%d" % (seq, op, 1 if ok else 0)
        for i in range(len(fields)):
            line += " %s=%s" % (fields[i][0], fields[i][1])
        return line

    def _error(self, reason, cmd):
        return "KG_ERR reason=%s cmd=%s" % (reason, cmd)

    def _release_held(self, result):
        """Emit the up event for the held token (role or KEYn) and clear it."""
        released = self.held
        if released is None:
            return "none"
        key = None
        cell = None
        role = None
        if released in self.keymap:
            role = released
            key, cell = self.keymap[released]
        else:
            key = int(released[3:])
            cell = self.positions[key]
        self.held = None
        result["events"].append(("up", cell, key, role))
        return released

    def _handle_physical(self, parts, result):
        if len(parts) != 4:
            result["replies"].append(self._error("bad-args", "K"))
            return
        seq = _kg_parse_seq(parts[1])
        if seq is None:
            result["replies"].append(self._error("bad-seq", "K"))
            return
        direction = parts[2]
        if direction != "down" and direction != "up":
            result["replies"].append(self._error("bad-op", "K"))
            return
        key = _kg_parse_key(parts[3])
        if key is None:
            result["replies"].append(self._error("bad-key", "K"))
            return
        keyname = "KEY%d" % key
        op = "kdown" if direction == "down" else "kup"
        cell = self.positions.get(key)
        heldtext = self.held or "none"
        if cell is None:
            fields = [("key", keyname), ("role", "none"), ("bound", "0"),
                      ("reason", "unknown-key"), ("held", heldtext)]
            result["replies"].append(self._ack(seq, op, False, fields))
            return
        celltext = "%d" % cell
        if key in self.bound_keys:
            # A bound key must take the v1 role path so the firmware sees the
            # same role as a real MatrixKeyboard and host logs stay role-based.
            role = ""
            for r in self.keymap:
                if self.keymap[r][0] == key:
                    role = r
                    break
            fields = [("role", role), ("key", keyname), ("cell", celltext),
                      ("bound", "1"), ("reason", "use-role"), ("held", heldtext)]
            result["replies"].append(self._ack(seq, op, False, fields))
            return
        if direction == "down":
            if self.held is None:
                self.held = keyname
                result["events"].append(("down", cell, key, None))
                fields = [("role", "none"), ("key", keyname), ("cell", celltext),
                          ("bound", "0"), ("held", keyname)]
                result["replies"].append(self._ack(seq, op, True, fields))
            else:
                reason = "already-held" if self.held == keyname else "busy"
                fields = [("role", "none"), ("key", keyname), ("cell", celltext),
                          ("bound", "0"), ("reason", reason), ("held", self.held)]
                result["replies"].append(self._ack(seq, op, False, fields))
            return
        if self.held == keyname:
            self.held = None
            result["events"].append(("up", cell, key, None))
            fields = [("role", "none"), ("key", keyname), ("cell", celltext),
                      ("bound", "0"), ("held", "none")]
            result["replies"].append(self._ack(seq, op, True, fields))
        else:
            fields = [("role", "none"), ("key", keyname), ("cell", celltext),
                      ("bound", "0"), ("reason", "not-held"), ("held", heldtext)]
            result["replies"].append(self._ack(seq, op, False, fields))

    def handle_line(self, line):
        result = {"events": [], "replies": [], "quit": False}
        if line is None:
            return result
        raw = line.strip()
        if not raw:
            return result
        if len(raw) > MAX_HOST_LINE:
            result["replies"].append(self._error("line-too-long", "?"))
            return result
        parts = raw.split()
        cmd = parts[0]
        if cmd == "K":
            self._handle_physical(parts, result)
            return result
        if cmd == "D" or cmd == "U":
            op = "down" if cmd == "D" else "up"
            if len(parts) != 3:
                result["replies"].append(self._error("bad-args", cmd))
                return result
            seq = _kg_parse_seq(parts[1])
            if seq is None:
                result["replies"].append(self._error("bad-seq", cmd))
                return result
            role = parts[2]
            if not _kg_valid_role(role):
                result["replies"].append(self._error("bad-role", cmd))
                return result
            spec = self.keymap.get(role)
            if spec is None:
                fields = [("role", role), ("reason", "unknown-role"), ("held", self.held or "none")]
                result["replies"].append(self._ack(seq, op, False, fields))
                return result
            key, cell = spec
            keyname = "KEY%d" % key
            celltext = "%d" % cell
            if op == "down":
                if self.held is None:
                    self.held = role
                    result["events"].append(("down", cell, key, role))
                    fields = [("role", role), ("key", keyname), ("cell", celltext), ("held", role)]
                    result["replies"].append(self._ack(seq, op, True, fields))
                else:
                    reason = "already-held" if self.held == role else "busy"
                    fields = [("role", role), ("key", keyname), ("cell", celltext),
                              ("reason", reason), ("held", self.held)]
                    result["replies"].append(self._ack(seq, op, False, fields))
            else:
                if self.held == role:
                    self.held = None
                    result["events"].append(("up", cell, key, role))
                    fields = [("role", role), ("key", keyname), ("cell", celltext), ("held", "none")]
                    result["replies"].append(self._ack(seq, op, True, fields))
                else:
                    fields = [("role", role), ("key", keyname), ("cell", celltext),
                              ("reason", "not-held"), ("held", self.held or "none")]
                    result["replies"].append(self._ack(seq, op, False, fields))
            return result
        if cmd == "R":
            if len(parts) != 2:
                result["replies"].append(self._error("bad-args", cmd))
                return result
            seq = _kg_parse_seq(parts[1])
            if seq is None:
                result["replies"].append(self._error("bad-seq", cmd))
                return result
            released = self._release_held(result)
            fields = [("released", released), ("held", "none")]
            result["replies"].append(self._ack(seq, "release", True, fields))
            return result
        if cmd == "P":
            if len(parts) != 2:
                result["replies"].append(self._error("bad-args", cmd))
                return result
            seq = _kg_parse_seq(parts[1])
            if seq is None:
                result["replies"].append(self._error("bad-seq", cmd))
                return result
            result["replies"].append("KG_PONG seq=%d" % seq)
            return result
        if cmd == "Q":
            if len(parts) != 2:
                result["replies"].append(self._error("bad-args", cmd))
                return result
            seq = _kg_parse_seq(parts[1])
            if seq is None:
                result["replies"].append(self._error("bad-seq", cmd))
                return result
            self._release_held(result)
            result["replies"].append(self._ack(seq, "quit", True, []))
            result["quit"] = True
            return result
        result["replies"].append(self._error("unknown-command", "?"))
        return result
