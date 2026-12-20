"""PCF8563 RTC smoke/ticking test on the EspCalc N16R8 board (I2C0).

Run through tests/board_runner.py over the USB raw REPL. Wiring: SDA=IO4,
SCL=IO5, 7-bit address 0x51. The test scans the bus and, if the RTC responds,
prints the register image and verifies that its calendar seconds advance.
If the voltage-low flag is set or the stored BCD is invalid (typical after
backup/main power was lost), initialize the calendar to the deterministic
diagnostic time 2026-12-19 12:34:56, weekday=6, then verify readback and
ticking. If a valid calendar is already running it is left untouched; the
test may clear a set STOP bit so the clock runs.
"""
import gc
import machine
import time

SDA, SCL = 4, 5
RTC_ADDR = 0x51
# decode_time order: year, century bit, month, day, weekday, hours, minutes, seconds.
INITIAL_TIME = (26, 0, 12, 19, 6, 12, 34, 56)
INITIAL_REGS = bytes((0x56, 0x34, 0x12, 0x19, 0x06, 0x12, 0x26))

def bcd_value(b):
    high = (b >> 4) & 0x0F
    low = b & 0x0F
    if high > 9 or low > 9:
        raise ValueError("invalid RTC BCD digit")
    return high * 10 + low

def decode_time(regs):
    seconds = bcd_value(regs[2] & 0x7F)
    minutes = bcd_value(regs[3] & 0x7F)
    hours = bcd_value(regs[4] & 0x3F)
    day = bcd_value(regs[5] & 0x3F)
    weekday = regs[6] & 0x07
    month_reg = regs[7]
    month = bcd_value(month_reg & 0x1F)
    year = bcd_value(regs[8])
    if seconds > 59 or minutes > 59 or hours > 23 or day < 1 or day > 31 or month < 1 or month > 12:
        raise ValueError("invalid RTC BCD/time")
    return (year, (month_reg >> 7) & 1, month, day, weekday, hours, minutes, seconds)

def fmt_time(t):
    return "year=%02d century_bit=%d month=%02d day=%02d weekday=%d time=%02d:%02d:%02d" % (t[0], t[1], t[2], t[3], t[4], t[5], t[6], t[7])

gc.collect()
# Read the idle levels with the MCU internal pull-ups before assigning I2C0.
print("RTC_TEST PCF8563 address=0x%02X SDA=IO%d SCL=IO%d" % (RTC_ADDR, SDA, SCL))
sda_pin = machine.Pin(SDA, machine.Pin.IN, pull=machine.Pin.PULL_UP)
scl_pin = machine.Pin(SCL, machine.Pin.IN, pull=machine.Pin.PULL_UP)
print("RTC_IDLE sda=%d scl=%d internal_pullups=1" % (sda_pin.value(), scl_pin.value()))
bus = None
try:
    bus = machine.I2C(0, sda=sda_pin, scl=scl_pin, freq=100000)
    found = bus.scan()
    print("RTC_SCAN found=%r" % ([hex(a) for a in found],))
    if RTC_ADDR not in found:
        print("RESULT FAIL RTC_NO_ACK expected_address=0x%02X" % RTC_ADDR)
        raise RuntimeError("PCF8563 did not acknowledge address 0x51; check U4 presence, soldering and VDD")
    regs = list(bus.readfrom_mem(RTC_ADDR, 0x00, 9))
    print("RTC_REGS " + " ".join("%02X" % x for x in regs))
    print("RTC_STATUS status1=0x%02X status2=0x%02X stop=%d voltage_low=%d" % (regs[0], regs[1], (regs[0] >> 5) & 1, (regs[2] >> 7) & 1))
    needs_initialize = bool(regs[2] & 0x80)
    invalid_bcd = False
    if not needs_initialize:
        try:
            decode_time(regs)
        except ValueError:
            needs_initialize = True
            invalid_bcd = True
    if regs[0] & 0x20:
        bus.writeto_mem(RTC_ADDR, 0x00, bytes(((regs[0] & ~0x20) & 0xFF,)))
        time.sleep_ms(20)
        regs = list(bus.readfrom_mem(RTC_ADDR, 0x00, 9))
        print("RTC_CLOCK_STARTED status1=0x%02X" % regs[0])
    if needs_initialize:
        print("RTC_INIT_NEEDED voltage_low=%d invalid_bcd=%d" % (bool(regs[2] & 0x80), invalid_bcd))
        # Clear TEST1/STOP/TESTC, then set a known valid calendar and clear VL.
        bus.writeto_mem(RTC_ADDR, 0x00, bytes((0x00,)))
        time.sleep_ms(20)
        bus.writeto_mem(RTC_ADDR, 0x02, INITIAL_REGS)
        time.sleep_ms(30)
        regs = list(bus.readfrom_mem(RTC_ADDR, 0x00, 9))
        print("RTC_REGS_AFTER_INIT " + " ".join("%02X" % x for x in regs))
        print("RTC_STATUS_AFTER_INIT stop=%d voltage_low=%d" % ((regs[0] >> 5) & 1, (regs[2] >> 7) & 1))
        try:
            readback = decode_time(regs)
        except ValueError:
            print("RESULT FAIL RTC_INIT_INVALID_READBACK")
            raise RuntimeError("RTC did not accept the initialized calendar")
        if readback != INITIAL_TIME:
            print("RESULT FAIL RTC_INIT_READBACK_MISMATCH got=" + fmt_time(readback))
            raise RuntimeError("RTC initialization readback did not match the requested time")
        print("RTC_INITIALIZED " + fmt_time(readback))
    first = decode_time(regs)
    print("RTC_TIME_BEFORE " + fmt_time(first))
    t0 = time.ticks_ms()
    time.sleep_ms(2300)
    host_ms = time.ticks_diff(time.ticks_ms(), t0)
    regs2 = list(bus.readfrom_mem(RTC_ADDR, 0x00, 9))
    second = decode_time(regs2)
    print("RTC_TIME_AFTER  " + fmt_time(second))
    sec_before = first[5] * 3600 + first[6] * 60 + first[7]
    sec_after = second[5] * 3600 + second[6] * 60 + second[7]
    delta = (sec_after - sec_before) % 86400
    print("RTC_TICK host_ms=%d rtc_delta_s=%d" % (host_ms, delta))
    if not (1 <= delta <= 5):
        print("RESULT FAIL RTC_NOT_TICKING delta_s=%d" % delta)
        raise RuntimeError("PCF8563 clock did not advance as expected")
    print("RESULT PASS RTC_ACK_READ_TIME_STILL_TICKING delta_s=%d" % delta)
finally:
    if bus is not None:
        bus.deinit()
    gc.collect()
