#!/usr/bin/env python3
"""Host-only tests for the pure PCF8563 register decoder in src/core/rtc.py.

No hardware or Pillow is needed.  The real-bus behaviour is exercised by the
existing on-board tests/test_rtc.py and by the boot/clock-refresh probe.
"""
from pathlib import Path
import importlib.util
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("espcalc_rtc_codec", ROOT / "src" / "core" / "rtc.py")
rtc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rtc)

# Raw image read from EspCalc on 2026-12-19: control1, control2, then seconds
# through years.  Upper weekday bits read back as 1s on this board and are
# excluded by the PCF8563 weekday field mask.
READING = bytes.fromhex("00 00 19 28 17 19 1E 12 26")


def image(**changes):
    data = bytearray(READING)
    for index, value in changes.items():
        data[int(index)] = value
    return bytes(data)


class RTCDecoderTests(unittest.TestCase):
    def test_valid_chip_image(self):
        value = rtc.decode_registers(READING)
        self.assertEqual((value.year, value.month, value.day, value.weekday,
                          value.hours, value.minutes, value.seconds, value.century),
                         (2026, 12, 19, 6, 17, 28, 19, 0))
        self.assertEqual(value.hhmm(), "17:28")
        self.assertIn("RTCReading(year=2026", repr(value))
        self.assertIn("time=17:28:19", repr(value))

    def test_24_hour_boundaries(self):
        self.assertEqual(rtc.decode_registers(image(**{"2": 0x00, "3": 0x00, "4": 0x00})).hhmm(), "00:00")
        self.assertEqual(rtc.decode_registers(image(**{"2": 0x59, "3": 0x59, "4": 0x23})).hhmm(), "23:59")
        self.assertEqual(rtc.decode_registers(image(**{"2": 0x59, "3": 0x59, "4": 0x23})).seconds, 59)

    def test_observed_high_bits_outside_fields_are_masked(self):
        # Actual 100 ms-spaced reads from this board: bits outside the
        # documented fields stay set while the valid low fields advance 50..52.
        observed = bytes.fromhex("00 40 50 31 57 59 56 52 26")
        value = rtc.decode_registers(observed)
        self.assertEqual((value.year, value.month, value.day, value.weekday,
                          value.hours, value.minutes, value.seconds, value.century),
                         (2026, 12, 19, 6, 17, 31, 50, 0))
        for raw_sec, seconds in ((0x50, 50), (0x51, 51), (0x52, 52)):
            self.assertEqual(rtc.decode_registers(image(**{"1": 0x40, "2": raw_sec, "4": 0x57})).seconds, seconds)
        # A real out-of-range field still fails rather than being masked away.
        for raw_hour in (0x40 | 0x24, 0x40 | 0x30):
            with self.assertRaises(rtc.RTCError):
                rtc.decode_registers(image(**{"4": raw_hour}))

    def test_integrity_flags_are_not_silently_ignored(self):
        with self.assertRaisesRegex(rtc.RTCError, "STOP"):
            rtc.decode_registers(image(**{"0": 0x20}))
        with self.assertRaisesRegex(rtc.RTCError, "voltage-low"):
            rtc.decode_registers(image(**{"2": 0x80 | 0x19}))
        with self.assertRaisesRegex(rtc.RTCError, "9 RTC"):
            rtc.decode_registers(b"\x00" * 8)
        with self.assertRaisesRegex(rtc.RTCError, "9 RTC"):
            rtc.decode_registers(b"\x00" * 10)

    def test_invalid_bcd_and_time_ranges_are_rejected(self):
        cases = [
            ({"2": 0x6A}, "BCD"), ({"3": 0x0F}, "BCD"), ({"4": 0x2A}, "BCD"),
            ({"5": 0x3A}, "BCD"), ({"7": 0x1A}, "BCD"), ({"8": 0x2E}, "BCD"),
            ({"3": 0x60}, "time"), ({"4": 0x24}, "time"), ({"5": 0x00}, "day"),
            ({"6": 0x07}, "weekday"), ({"7": 0x00}, "month"), ({"7": 0x13}, "month"),
        ]
        for changes, message in cases:
            with self.assertRaisesRegex(rtc.RTCError, message, msg=repr(changes)):
                rtc.decode_registers(image(**changes))

    def test_calendar_day_validation_and_leap_years(self):
        self.assertEqual(rtc.decode_registers(image(**{"7": 0x02, "5": 0x29, "8": 0x24})).day, 29)
        with self.assertRaises(rtc.RTCError):
            rtc.decode_registers(image(**{"7": 0x02, "5": 0x29, "8": 0x26}))  # 2026 is not leap
        self.assertEqual(rtc.decode_registers(image(**{"5": 0x30, "7": 0x04})).day, 30)  # April has 30 days
        with self.assertRaises(rtc.RTCError):
            rtc.decode_registers(image(**{"5": 0x31, "7": 0x04}))
        self.assertEqual(rtc.decode_registers(image(**{"5": 0x31, "7": 0x07})).day, 31)
        # The century flag is retained rather than silently dropped.
        self.assertEqual(rtc.decode_registers(image(**{"7": 0x92})).century, 1)

    def test_host_has_no_machine_module_and_cannot_open_a_physical_clock(self):
        self.assertIsNone(rtc.I2C)
        with self.assertRaises(RuntimeError):
            rtc.PCF8563()


if __name__ == "__main__":
    unittest.main(verbosity=2)
