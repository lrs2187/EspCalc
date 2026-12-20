"""PCF8563 real-time clock reader on EspCalc's I2C0 bus (SDA IO4, SCL IO5).

The chip has no way to know the real date or timezone: it only preserves the
calendar written into it.  This module reads and validates that calendar; it
never writes to the RTC or clears its voltage-low/STOP flags.  A missing chip,
a stopped oscillator, a low-voltage flag, or invalid BCD raises ValueError or
OSError so the caller can show an explicit clock-unavailable state.
"""
try:
    from machine import I2C, Pin
except ImportError:  # host decoder tests import this module without hardware
    I2C = None
    Pin = None

RTC_ADDRESS = 0x51
REGISTER_COUNT = 9


class RTCError(ValueError):
    """The RTC responded, but its time registers cannot be trusted."""


class RTCReading:
    """A validated calendar snapshot.  weekday is the chip's 0..6 field."""

    __slots__ = ("year", "month", "day", "weekday", "hours", "minutes", "seconds", "century")

    def __init__(self, year, month, day, weekday, hours, minutes, seconds, century):
        self.year = year
        self.month = month
        self.day = day
        self.weekday = weekday
        self.hours = hours
        self.minutes = minutes
        self.seconds = seconds
        self.century = century

    def hhmm(self):
        return "%02d:%02d" % (self.hours, self.minutes)

    def __repr__(self):
        return ("RTCReading(year=%04d, month=%02d, day=%02d, weekday=%d, "
                "time=%02d:%02d:%02d)") % (self.year, self.month, self.day,
                                           self.weekday, self.hours, self.minutes, self.seconds)


def _bcd(value):
    tens = (value >> 4) & 0x0F
    units = value & 0x0F
    if tens > 9 or units > 9:
        raise RTCError("invalid RTC BCD digit")
    return tens * 10 + units


def _days_in_month(year, month):
    if month == 2:
        leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
        return 29 if leap else 28
    if month in (4, 6, 9, 11):
        return 30
    return 31


def decode_registers(raw):
    """Decode the 9-byte image from register 0x00 without touching the chip.

    Register 0x00 is Control_status_1 (STOP is bit 5); 0x02 is VL_seconds
    (voltage-low flag is bit 7); 0x03..0x08 are minutes..years.  Values are
    validated as BCD, ranges and calendar dates.  This reader expects the
    24-hour layout configured by the bring-up firmware.  Register bits outside
    each documented field are masked: in particular this board's RTC has shown
    bit 6 set in the hours byte while the low six bits still hold 17 (0x17).
    """
    if len(raw) != REGISTER_COUNT:
        raise RTCError("expected 9 RTC registers")
    if raw[0] & 0x20:
        raise RTCError("RTC STOP flag is set")
    if raw[2] & 0x80:
        raise RTCError("RTC voltage-low flag is set")
    seconds = _bcd(raw[2] & 0x7F)
    minutes = _bcd(raw[3] & 0x7F)
    # Only bits 5..0 hold the 24-hour BCD value.  Observed hardware readings
    # occasionally set bits above the documented field (0x57 means 17:xx).
    hours = _bcd(raw[4] & 0x3F)
    day = _bcd(raw[5] & 0x3F)
    weekday = raw[6] & 0x07
    month_raw = raw[7]
    month = _bcd(month_raw & 0x1F)
    century = (month_raw >> 7) & 1
    year = 2000 + _bcd(raw[8])  # century bit is retained separately
    if seconds > 59 or minutes > 59 or hours > 23:
        raise RTCError("invalid RTC time")
    if weekday > 6:
        raise RTCError("invalid RTC weekday")
    if month < 1 or month > 12:
        raise RTCError("invalid RTC month")
    if day < 1 or day > _days_in_month(year, month):
        raise RTCError("invalid RTC day")
    return RTCReading(year, month, day, weekday, hours, minutes, seconds, century)


class PCF8563:
    """Minimal polling reader.  Create once, call read(), then close()."""

    def __init__(self, sda=4, scl=5, freq=100000, i2c_id=0):
        if I2C is None:
            raise RuntimeError("PCF8563 needs a MicroPython board")
        self._i2c = I2C(i2c_id, sda=Pin(sda), scl=Pin(scl), freq=freq)

    def read_registers(self):
        return self._i2c.readfrom_mem(RTC_ADDRESS, 0x00, REGISTER_COUNT)

    def read(self):
        return decode_registers(self.read_registers())

    def close(self):
        self._i2c.deinit()
