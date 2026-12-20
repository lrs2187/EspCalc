"""Interactive 9x6 keyboard-matrix scan test for the EspCalc N16R8 board.

Run with tests/board_runner.py. The matrix is wired without diodes. During
the capture window press ONE key at a time, release it, then press the next.
This is a raw hardware scan: it reports the schematic switch designator and
row/column cell, and debounces each cell for 25 ms. It does not assign logical
key codes or implement the final multi-key conflict policy. The battery ADC
(IO2) and power circuits are not touched.
"""
import gc
import machine
import time

ROWS = (10, 11, 12, 13, 14, 21, 47, 1, 41)       # ROW_0 .. ROW_8
COLS = (38, 39, 40, 42, 15, 46)                   # COL_0 .. COL_5
DEBOUNCE_MS = 25
CAPTURE_MS = 120000
BENCH_SCANS = 100
SETTLE_US = 100

def release_rows(rows):
    for pin in rows:
        pin.init(mode=machine.Pin.IN, pull=machine.Pin.PULL_UP)

def scan_once(rows, cols):
    # Drive only the selected row low; all other rows stay high-impedance.
    masks = []
    for row in rows:
        row.init(mode=machine.Pin.OUT, value=0)
        time.sleep_us(SETTLE_US)
        mask = 0
        for col_index, col in enumerate(cols):
            if col.value() == 0:
                mask |= 1 << col_index
        row.init(mode=machine.Pin.IN, pull=machine.Pin.PULL_UP)
        masks.append(mask)
    return masks

def raw_bitmap(masks):
    raw = 0
    for row_index, mask in enumerate(masks):
        raw |= mask << (row_index * 6)
    return raw

def matrix_key(index):
    # LCEDA schematic: KEY1=RESET and KEY2=BOOT; KEY3..KEY52 are the matrix.
    # Rows 0..4 have six keys. Rows 5..8 have only COL_0..COL_4 (five keys).
    row, col = divmod(index, 6)
    if row <= 4:
        return "KEY%d" % (3 + row * 6 + col)
    if col <= 4:
        return "KEY%d" % (33 + (row - 5) * 5 + col)
    return None

def cell_name(index):
    row, col = divmod(index, 6)
    key = matrix_key(index)
    return "%sROW_%d/COL_%d(row_gpio=%d,col_gpio=%d)" % (("" if key is None else key + " "), row, col, ROWS[row], COLS[col])

gc.collect()
row_pins = [machine.Pin(g, machine.Pin.IN, pull=machine.Pin.PULL_UP) for g in ROWS]
col_pins = [machine.Pin(g, machine.Pin.IN, pull=machine.Pin.PULL_UP) for g in COLS]
time.sleep_ms(10)
print("KEYBOARD_TEST 9x6 no_diodes debounce_ms=%d capture_ms=%d" % (DEBOUNCE_MS, CAPTURE_MS))
print("KEYBOARD_WIRING rows=%r cols=%r" % (ROWS, COLS))
print("KEYBOARD_IDLE rows=" + " ".join(str(p.value()) for p in row_pins) + " cols=" + " ".join(str(p.value()) for p in col_pins))
if any(p.value() == 0 for p in row_pins + col_pins):
    release_rows(row_pins)
    print("RESULT FAIL KEYBOARD_IDLE_NOT_HIGH")
    raise RuntimeError("keyboard line sags low while idle")

# Benchmark complete 9-row scans and verify that all 54 cells read released.
worst_us = 0
nonzero_scans = 0
bench_start = time.ticks_us()
for _ in range(BENCH_SCANS):
    scan_start = time.ticks_us()
    raw = raw_bitmap(scan_once(row_pins, col_pins))
    elapsed_us = time.ticks_diff(time.ticks_us(), scan_start)
    if elapsed_us > worst_us:
        worst_us = elapsed_us
    if raw:
        nonzero_scans += 1
bench_total_us = time.ticks_diff(time.ticks_us(), bench_start)
print("KEYBOARD_IDLE_SCANS n=%d nonzero=%d clear=%d" % (BENCH_SCANS, nonzero_scans, nonzero_scans == 0))
print("KEYBOARD_SCAN_TIME avg_us=%d worst_us=%d" % (bench_total_us // BENCH_SCANS, worst_us))
if nonzero_scans:
    release_rows(row_pins)
    print("RESULT FAIL KEYBOARD_IDLE_FALSE_PRESS")
    raise RuntimeError("idle keyboard scan reported a pressed cell")

print("KEYBOARD_CAPTURE_START press one key at a time, release before next")
stable = 0
pending = {}
press_counts = [0] * 54
total_presses = 0
capture_start = time.ticks_ms()
capture_end = time.ticks_add(capture_start, CAPTURE_MS)
while time.ticks_diff(capture_end, time.ticks_ms()) > 0:
    raw = raw_bitmap(scan_once(row_pins, col_pins))
    now = time.ticks_ms()
    different = raw ^ stable
    for index in range(54):
        bit = 1 << index
        if different & bit:
            if index not in pending:
                pending[index] = now
            elif time.ticks_diff(now, pending[index]) >= DEBOUNCE_MS:
                if raw & bit:
                    stable |= bit
                    press_counts[index] += 1
                    total_presses += 1
                else:
                    stable &= ~bit
                print("KEY_%s t_ms=%d %s" % ("DOWN" if raw & bit else "UP", time.ticks_diff(now, capture_start), cell_name(index)))
                del pending[index]
        elif index in pending:
            del pending[index]
    # Stop early once every populated switch has been pressed and released.
    if stable == 0 and sum(1 for i in range(54) if press_counts[i] and matrix_key(i) is not None) == 50:
        break

release_rows(row_pins)
print("KEYBOARD_CAPTURE_END stable=%d" % stable)
observed = [i for i in range(54) if press_counts[i]]
mapped = [i for i in observed if matrix_key(i) is not None]
unmapped = [i for i in observed if matrix_key(i) is None]
missing = [matrix_key(i) for i in range(54) if matrix_key(i) is not None and not press_counts[i]]
print("KEYBOARD_CELL_COUNTS " + " ".join("%s=%d" % (cell_name(i), press_counts[i]) for i in observed))
print("KEYBOARD_COVERAGE observed_unique_cells=%d of_54 observed_keys=%d of_50 total_presses=%d full_50_key_coverage=%d" % (len(observed), len(mapped), total_presses, int(len(mapped) == 50)))
if missing:
    print("KEYBOARD_MISSING_KEYS " + " ".join(missing))
if unmapped:
    print("KEYBOARD_UNMAPPED_CELL_PRESSES " + " ".join(cell_name(i) for i in unmapped))
if total_presses:
    print("RESULT PASS KEYBOARD_SCAN_OBSERVED observed_unique_cells=%d total_presses=%d" % (len(observed), total_presses))
else:
    print("RESULT FAIL KEYBOARD_NO_KEY_PRESSES")
    raise RuntimeError("no key press was observed during the capture window")
gc.collect()
