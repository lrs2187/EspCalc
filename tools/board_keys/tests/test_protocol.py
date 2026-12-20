"""Pure protocol tests: encoders, decoders and friendly rendering."""
from __future__ import annotations

import unittest

from board_keys import protocol as p
from board_keys.catalog import load_catalog


class EncoderTests(unittest.TestCase):
    def test_command_encodings_end_with_one_newline(self):
        self.assertEqual(p.encode_down(12, "digit1"), "D 12 digit1\n")
        self.assertEqual(p.encode_up(13, "shift"), "U 13 shift\n")
        self.assertEqual(p.encode_release(14), "R 14\n")
        self.assertEqual(p.encode_ping(15), "P 15\n")
        self.assertEqual(p.encode_quit(16), "Q 16\n")
        self.assertEqual(p.encode_kdown(17, 7), "K 17 down KEY7\n")
        self.assertEqual(p.encode_kup(18, 7), "K 18 up KEY7\n")

    def test_physical_key_numbers_and_tokens(self):
        self.assertEqual(p.key_token(7), "KEY7")
        for good in (1, 7, 52, 999):
            self.assertTrue(p.valid_key_number(good))
        for bad in (0, -1, 1000, True, False, "7", "KEY7", None, 7.0):
            self.assertFalse(p.valid_key_number(bad))
            with self.assertRaises(ValueError):
                p.key_token(bad)
        for bad in (0, -1, True, "7", None):
            with self.assertRaises(ValueError):
                p.encode_kdown(1, bad)
            with self.assertRaises(ValueError):
                p.encode_kup(1, bad)

    def test_sequence_must_be_positive_integer_not_bool(self):
        for bad in (0, -1, True, False, "3", None, 1.5):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    p.encode_down(bad, "ok")

    def test_role_validation_blocks_injection(self):
        for bad in ("", "OK", "digit1\nQ 3", "1abc", "a b", "a" * 25, None, 5):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    p.encode_down(1, bad)
        for good in ("ok", "digit0", "a", "x_y2"):
            self.assertTrue(p.valid_role(good))

    def test_page_roles_encode_as_ordinary_role_commands(self):
        self.assertTrue(p.valid_role("page_up"))
        self.assertTrue(p.valid_role("page_down"))
        self.assertEqual(p.encode_down(1, "page_up"), "D 1 page_up\n")
        self.assertEqual(p.encode_up(2, "page_down"), "U 2 page_down\n")
        down = p.parse_ack("KG_ACK seq=1 op=down ok=1 role=page_up key=KEY8 cell=5 held=page_up")
        self.assertTrue(down.ok)
        self.assertEqual((down.role, down.key, down.cell, down.held), ("page_up", "KEY8", "5", "page_up"))
        self.assertIn("ACK #1  OK  down  page_up  held=page_up", p.describe_ack(down, 9))
        up = p.parse_ack("KG_ACK seq=2 op=up ok=1 role=page_down key=KEY14 cell=11 held=none")
        self.assertEqual((up.role, up.key, up.cell), ("page_down", "KEY14", "11"))
        self.assertEqual(p.describe_tx("down", 1, "page_up"), "TX   #1  D page_up")

    def test_max_role_length_boundary(self):
        self.assertTrue(p.valid_role("a" * p.MAX_ROLE_LEN))
        self.assertFalse(p.valid_role("a" * (p.MAX_ROLE_LEN + 1)))


class ReadyTests(unittest.TestCase):
    def setUp(self):
        self.catalog = load_catalog()
        self.line = ("KG_READY v=2 input=poll keys=23 keymap=" + self.catalog.expected_keymap_text
                     + " physical=" + self.catalog.expected_physical_text)

    def test_ready_roundtrip_all_50_physical_23_bound_keys(self):
        info = p.parse_ready(self.line)
        self.assertEqual(info.version, 2)
        self.assertEqual(info.input_method, "poll")
        self.assertEqual(info.key_count, 23)
        self.assertEqual(info.by_key, {spec.key: spec.role for spec in self.catalog.specs})
        self.assertEqual(info.by_key[8], "page_up")
        self.assertEqual(info.by_key[14], "page_down")
        self.assertIn("KEY8:page_up", info.keymap_text)
        self.assertIn("KEY14:page_down", info.keymap_text)
        self.assertEqual(info.physical_by_key[8], 5)
        self.assertEqual(info.physical_by_key[14], 11)
        self.assertEqual(info.keymap_text, self.catalog.expected_keymap_text)
        self.assertEqual(len(info.physical), 50)
        self.assertEqual(info.physical_by_key, self.catalog.expected_physical)
        self.assertEqual(info.physical_text, self.catalog.expected_physical_text)
        self.assertEqual(info.unbound_keys, tuple(k.key for k in self.catalog.unbound))
        self.assertEqual(len(info.unbound_keys), 27)
        self.assertNotIn(8, info.unbound_keys)
        self.assertNotIn(14, info.unbound_keys)
        self.assertIsInstance(p.parse_device_line(self.line), p.ReadyInfo)

    def test_ready_bad_shapes_are_protocol_errors(self):
        km = self.catalog.expected_keymap_text
        ph = self.catalog.expected_physical_text
        cases = [
            "KG_READY v=1 input=poll keys=23 keymap=" + km + " physical=" + ph,
            "KG_READY v=2 input=poll keys=22 keymap=" + km + " physical=" + ph,
            "KG_READY v=2 input=poll keys=23 keymap=" + km,
            "KG_READY v=x input=poll keys=23 keymap=" + km + " physical=" + ph,
            "KG_READY v=2 input=poll keys=23 keymap=KEY3:shift,KEY3:alpha physical=" + ph,
            "KG_READY v=2 input=poll keys=2 keymap=KEY3:shift,KEY4:shift physical=" + ph,
            "KG_READY v=2 input=poll keys=1 keymap=KEY0:shift physical=" + ph,
            "KG_READY v=2 input=poll keys=1 keymap=BUTTON3:shift physical=" + ph,
            "KG_READY v=2 input=poll keys=1 keymap=KEY3: physical=" + ph,
            "KG_READY v=2 input=poll keys=23 keymap=" + km + " physical=" + ph + " extra=1",
            "KG_READY v=2 input=poll keys=23 keymap=" + km + " physical=KEY3:0",
            "KG_READY v=2 input=poll keys=23 keymap=" + km + " physical=" + ph + ",KEY15:0",
            "KG_READY v=2 input=poll keys=23 keymap=" + km + " physical=" + ph.replace("KEY3:0,KEY4:1", "KEY3:0,KEY4:0"),
            "KG_READY v=2 input=poll keys=23 keymap=" + km + " physical=" + ph.replace("KEY3:0", "KEY3:zero"),
            "KG_READY v=2 input=poll keys=23 keymap=" + km + " physical=",
        ]
        for line in cases:
            with self.subTest(line=line):
                with self.assertRaises(p.ProtocolError):
                    p.parse_ready(line)
                # Malformed device lines must not crash the GUI: they fall back
                # to raw text rather than raising from parse_device_line.
                self.assertIsInstance(p.parse_device_line(line), p.OtherLine)

    def test_keymap_parser_empty_and_format(self):
        self.assertEqual(p.parse_keymap(""), ())
        self.assertEqual(p.format_keymap({34: "digit8", 3: "shift"}), "KEY3:shift,KEY34:digit8")


class AckTests(unittest.TestCase):
    def test_down_success_ack_fields(self):
        line = "KG_ACK seq=12 op=down ok=1 role=digit1 key=KEY43 cell=6 held=digit1"
        ack = p.parse_ack(line)
        self.assertEqual((ack.seq, ack.op, ack.ok), (12, "down", True))
        self.assertEqual((ack.role, ack.key, ack.cell, ack.held), ("digit1", "KEY43", "6", "digit1"))
        self.assertIsNone(ack.reason)
        self.assertIn("ACK #12  OK  down  digit1  held=digit1", p.describe_ack(ack, 7))
        self.assertTrue(p.describe_ack(ack, 7).endswith("RTT 7 ms"))

    def test_failure_ack_fields(self):
        ack = p.parse_ack("KG_ACK seq=13 op=up ok=0 role=shift reason=not-held held=none")
        self.assertFalse(ack.ok)
        self.assertEqual((ack.role, ack.reason, ack.held), ("shift", "not-held", "none"))
        text = p.describe_ack(ack, 2)
        self.assertIn("ACK #13  FAIL  up  shift  reason=not-held  held=none  RTT 2 ms", text)

    def test_release_and_quit_acks(self):
        rel = p.parse_ack("KG_ACK seq=14 op=release ok=1 released=digit1 held=none")
        self.assertEqual((rel.op, rel.released, rel.held), ("release", "digit1", "none"))
        self.assertIn("released=digit1", p.describe_ack(rel))
        quit_ack = p.parse_ack("KG_ACK seq=15 op=quit ok=1")
        self.assertEqual((quit_ack.op, quit_ack.ok), ("quit", True))
        self.assertEqual(p.describe_ack(quit_ack, 3), "ACK #15  OK  quit  RTT 3 ms")

    def test_malformed_ack_is_otherline_not_exception(self):
        cases = [
            "KG_ACK seq=0 op=down ok=1",
            "KG_ACK seq=1 op=down ok=2",
            "KG_ACK seq=1 op=fly ok=1",
            "KG_ACK seq=1 op=down",
            "KG_ACK seq=1 op=down ok=1 stray",
            "KG_ACK seq=x op=down ok=1",
            "KG_ACK seq=1 op=down ok=1 role=a role=b",
        ]
        for line in cases:
            with self.subTest(line=line):
                with self.assertRaises(p.ProtocolError):
                    p.parse_ack(line)
                self.assertIsInstance(p.parse_device_line(line), p.OtherLine)

    def test_unknown_but_valid_ack_is_not_silently_dropped(self):
        # A syntactically valid ACK with an unexpected op still needs to be
        # classified as protocol data so the controller can report it.
        ack = p.parse_device_line("KG_ACK seq=2 op=up ok=1 role=ok")
        self.assertIsInstance(ack, p.Ack)


class PongAndOtherTests(unittest.TestCase):
    def test_pong(self):
        pong = p.parse_device_line("KG_PONG seq=99")
        self.assertEqual((pong.seq, pong.raw), (99, "KG_PONG seq=99"))
        with self.assertRaises(p.ProtocolError):
            p.parse_pong("KG_PONG seq=0")
        with self.assertRaises(p.ProtocolError):
            p.parse_pong("KG_PONG seq=abc")

    def test_error_line_and_raw_firmware_output(self):
        err = p.parse_device_line("KG_ERR reason=bad-args cmd=D")
        self.assertIsInstance(err, p.DeviceError)
        self.assertEqual(err.reason, "bad-args")
        self.assertEqual(err.fields, {"reason": "bad-args", "cmd": "D"})
        self.assertEqual(p.parse_device_line("KG_ERR"), p.DeviceError(reason="unspecified", fields={}, raw="KG_ERR"))
        raw = p.parse_device_line("UI_KEY key=KEY43 role=digit1 logical=digit1 handled=1")
        self.assertIsInstance(raw, p.OtherLine)
        self.assertEqual(raw.raw, "UI_KEY key=KEY43 role=digit1 logical=digit1 handled=1")
        self.assertIsNone(p.parse_device_line("   "))

    def test_describe_tx(self):
        self.assertEqual(p.describe_tx("down", 7, "ok"), "TX   #7  D ok")
        self.assertEqual(p.describe_tx("up", 8, "ok"), "TX   #8  U ok")
        self.assertEqual(p.describe_tx("release", 9), "TX   #9  R")
        self.assertEqual(p.describe_tx("ping", 10), "TX   #10  P")
        self.assertEqual(p.describe_tx("kdown", 11, key=7), "TX   #11  K down KEY7  role=none  UNBOUND")
        self.assertEqual(p.describe_tx("kup", 12, key=7), "TX   #12  K up KEY7  role=none  UNBOUND")

    def test_unbound_physical_down_up_acks(self):
        down = p.parse_ack("KG_ACK seq=17 op=kdown ok=1 role=none key=KEY7 cell=4 bound=0 held=KEY7")
        self.assertTrue(down.ok)
        self.assertEqual((down.op, down.key, down.role, down.cell, down.held), ("kdown", "KEY7", "none", "4", "KEY7"))
        self.assertEqual(p.describe_ack(down, 7), "ACK #17  OK  kdown  KEY7  role=none  UNBOUND  held=KEY7  RTT 7 ms")
        up = p.parse_ack("KG_ACK seq=18 op=kup ok=1 role=none key=KEY7 cell=4 bound=0 held=none")
        self.assertEqual(p.describe_ack(up, 8), "ACK #18  OK  kup  KEY7  role=none  UNBOUND  held=none  RTT 8 ms")

    def test_unbound_refusals_busy_and_use_role(self):
        busy = p.parse_ack("KG_ACK seq=19 op=kdown ok=0 role=none key=KEY7 cell=4 bound=0 reason=busy held=KEY7")
        self.assertFalse(busy.ok)
        self.assertEqual(p.describe_ack(busy, 4), "ACK #19  FAIL  kdown  KEY7  role=none  UNBOUND  reason=busy  held=KEY7  RTT 4 ms")
        use_role = p.parse_ack("KG_ACK seq=20 op=kdown ok=0 role=shift key=KEY3 cell=0 bound=1 reason=use-role held=shift")
        self.assertEqual(p.describe_ack(use_role), "ACK #20  FAIL  kdown  KEY3  shift  reason=use-role  held=shift")
        self.assertNotIn("UNBOUND", p.describe_ack(use_role))

    def test_physical_parser_rejects_bad_shapes(self):
        for bad in ("", "KEY7", "KEY7:", "KEY7:x", "BUTTON7:4", "KEY0:4", "KEY7:4,KEY7:5", "KEY7:4,KEY8:4", "KEY7:4,"):
            with self.subTest(bad=bad):
                with self.assertRaises(p.ProtocolError):
                    p.parse_physical(bad)


if __name__ == "__main__":
    unittest.main()
