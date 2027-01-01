"""Debounced 9 x 6 EspCalc key-matrix input for the Firefly home screen.

The panel is wired without per-key diodes.  This driver uses a conservative
"first key wins until fully released" policy: after the first debounced press
no further presses are reported until the debounced raw matrix returns to 0.
That avoids emitting new navigation events from ghosted cells while other keys
remain held.  It is not multi-key rollover.  IO2 / the battery divider is never
touched.
"""
import time

try:
    import machine
except ImportError:  # host tests import the pure MatrixState
    machine = None

ROWS = (10, 11, 12, 13, 14, 21, 47, 1, 41)  # ROW_0 .. ROW_8
COLS = (38, 39, 40, 42, 15, 46)              # COL_0 .. COL_5
DEBOUNCE_MS = 25
SETTLE_US = 100
# All 50 fitted keys are listed.  KEY1=RESET and KEY2=BOOT are not scanned.
# A role names the key's primary (Content) legend on the 2027-01-01 Figma
# board; the SHIFT/ALPHA legends live on the same physical key and are
# resolved by the consuming page (see docs/design/keymap.md for the full
# table).  A key keeps its primary role even when a modifier changes its
# legend: 0 stays digit0 although ALPHA maps it to X.
# Back is KEY10 (legend 返回), OK is KEY13 (legend 确定), settings is KEY7
# (设置) and menu is KEY9 (菜单).
KEY_ROLES = {
    3: "shift", 4: "alpha", 5: "up", 6: "right", 7: "settings",
    8: "page_up", 9: "menu", 10: "back", 11: "left", 12: "down",
    13: "ok", 14: "page_down",
    15: "ans", 16: "var", 17: "func", 18: "catalog", 19: "tools",
    20: "integral",
    21: "x", 22: "frac", 23: "sqrt", 24: "pow", 25: "square", 26: "log",
    27: "neg", 28: "sin", 29: "cos", 30: "tan", 31: "lparen", 32: "rparen",
    33: "digit7", 34: "digit8", 35: "digit9", 36: "del", 37: "ac",
    38: "digit4", 39: "digit5", 40: "digit6", 41: "mul", 42: "div",
    43: "digit1", 44: "digit2", 45: "digit3", 46: "add", 47: "sub",
    48: "digit0", 49: "dot", 50: "exp10", 51: "format", 52: "exe",
}
# Shell logical keys have the same names.  Runtime consumes arrows/OK/EXE;
# InputMethodApp also consumes Shift/Alpha/digits/DEL/AC and treats KEY8 /
# KEY14 as page_up / page_down.  Calculator pages will consume the remaining
# roles; pages that do not know a role ignore it.
HOME_LOGICAL_KEYS = {role: role for role in KEY_ROLES.values()}


def home_logical_key(role):
    """Translate a schematic-labelled role to the Firefly input key."""
    return HOME_LOGICAL_KEYS.get(role)


def _elapsed(now_ms, since_ms):
    try:
        return time.ticks_diff(now_ms, since_ms)
    except AttributeError:  # CPython tests use a plain monotonic integer
        return now_ms - since_ms


def matrix_key(index):
    """Map a row*6+column cell index to its schematic KEY designator."""
    if not 0 <= index < 54:
        raise ValueError("matrix cell index outside 0..53")
    row, col = divmod(index, 6)
    if row <= 4:
        return 3 + row * 6 + col
    if col <= 4:
        return 33 + (row - 5) * 5 + col
    return None


class MatrixState:
    """Pure debounce and first-key latch logic; no hardware dependency."""

    def __init__(self, debounce_ms=DEBOUNCE_MS):
        self.debounce_ms = debounce_ms
        self.stable = 0
        self.candidate = 0
        self.candidate_since = None
        self.latched_cell = None

    def update(self, raw, now_ms):
        """Consume one raw bitmap, returning stable ("down"/"up", cell) events."""
        if raw != self.candidate:
            self.candidate = raw
            self.candidate_since = now_ms
            return []
        if self.candidate_since is None:
            self.candidate_since = now_ms
            return []
        if raw == self.stable:
            return []
        if _elapsed(now_ms, self.candidate_since) < self.debounce_ms:
            return []
        old = self.stable
        self.stable = raw
        events = []
        if self.latched_cell is not None:
            bit = 1 << self.latched_cell
            if (old & bit) and not (raw & bit):
                events.append(("up", self.latched_cell))
            if raw == 0:
                self.latched_cell = None
            return events
        if raw:
            lsb = raw & -raw
            index = 0
            while lsb > 1:
                lsb >>= 1
                index += 1
            self.latched_cell = index
            events.append(("down", index))
        return events


class MatrixKeyboard:
    """Hardware scanner: 25 ms debounce, ~2 ms per full 54-cell scan."""

    def __init__(self, debounce_ms=DEBOUNCE_MS, settle_us=SETTLE_US):
        if machine is None:
            raise RuntimeError("MatrixKeyboard needs a MicroPython board")
        if len(ROWS) != 9 or len(COLS) != 6:
            raise ValueError("expected a 9 x 6 matrix")
        self.debounce_ms = debounce_ms
        self.settle_us = settle_us
        self.state = MatrixState(debounce_ms)
        self.raw = 0
        # Columns are inputs only.  Probe columns stay high-impedance inputs;
        # only one row is driven low for each measurement.
        self.row_pins = [machine.Pin(g, machine.Pin.IN, pull=machine.Pin.PULL_UP) for g in ROWS]
        self.col_pins = [machine.Pin(g, machine.Pin.IN, pull=machine.Pin.PULL_UP) for g in COLS]
        time.sleep_ms(5)
        if any(p.value() == 0 for p in self.row_pins + self.col_pins):
            self.close()
            raise OSError("keyboard line is low while idle")

    def _scan_raw(self):
        raw = 0
        for row_index, row in enumerate(self.row_pins):
            row.init(mode=machine.Pin.OUT, value=0)
            if self.settle_us:
                time.sleep_us(self.settle_us)
            mask = 0
            for col_index, col in enumerate(self.col_pins):
                if col.value() == 0:
                    mask |= 1 << col_index
            row.init(mode=machine.Pin.IN, pull=machine.Pin.PULL_UP)
            raw |= mask << (row_index * 6)
        self.raw = raw
        return raw

    def poll(self, now_ms=None):
        """Scan once and return ("down"/"up", cell, key_number, role) events."""
        raw = self._scan_raw()
        if now_ms is None:
            now_ms = time.ticks_ms()
        out = []
        for kind, cell in self.state.update(raw, now_ms):
            key = matrix_key(cell)
            out.append((kind, cell, key, KEY_ROLES.get(key)))
        return out

    def close(self):
        for pin in self.row_pins:
            pin.init(mode=machine.Pin.IN, pull=machine.Pin.PULL_UP)
