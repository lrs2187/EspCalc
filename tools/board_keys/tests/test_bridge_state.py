"""Unit tests for the RAM-only board-side state machine."""
from __future__ import annotations

import unittest

from board_keys import protocol as p
from board_keys.bridge_state import BridgeState
from board_keys.catalog import load_catalog


class BridgeStateTests(unittest.TestCase):
    def setUp(self):
        self.catalog = load_catalog()
        self.keymap = {s.role: (s.key, s.cell) for s in self.catalog.specs}
        self.state = BridgeState(self.keymap)

    def send(self, line):
        return self.state.handle_line(line)

    def test_keymap_is_copied_not_aliased(self):
        source = {"ok": [13, 10]}
        state = BridgeState(source)
        source["ok"][0] = 999
        self.assertEqual(state.keymap["ok"], (13, 10))

    def test_down_ack_event_and_up_ack_event(self):
        r = self.send("D 5 digit1")
        self.assertEqual(r["events"], [("down", 42, 43, "digit1")])
        self.assertEqual(r["replies"], ["KG_ACK seq=5 op=down ok=1 role=digit1 key=KEY43 cell=42 held=digit1"])
        self.assertFalse(r["quit"])
        self.assertEqual(self.state.held, "digit1")
        ack = p.parse_ack(r["replies"][0])
        self.assertTrue(ack.ok)
        self.assertEqual((ack.role, ack.key, ack.cell), ("digit1", "KEY43", "42"))

        r = self.send("U 6 digit1")
        self.assertEqual(r["events"], [("up", 42, 43, "digit1")])
        self.assertEqual(r["replies"], ["KG_ACK seq=6 op=up ok=1 role=digit1 key=KEY43 cell=42 held=none"])
        self.assertIsNone(self.state.held)
        self.assertTrue(p.parse_ack(r["replies"][0]).ok)

    def test_every_firmware_role_down_up_roundtrip(self):
        for spec in self.catalog.specs:
            with self.subTest(role=spec.role):
                r = self.send("D 10 " + spec.role)
                self.assertEqual(r["events"], [("down", spec.cell, spec.key, spec.role)])
                ack = p.parse_ack(r["replies"][0])
                self.assertTrue(ack.ok)
                self.assertEqual((ack.key, ack.cell, ack.held), ("KEY%d" % spec.key, str(spec.cell), spec.role))
                self.assertEqual(ack.seq, 10)
                r = self.send("U 11 " + spec.role)
                self.assertEqual(r["events"], [("up", spec.cell, spec.key, spec.role)])
                self.assertTrue(p.parse_ack(r["replies"][0]).ok)
                self.assertIsNone(self.state.held)

    def test_second_down_busy_while_held_does_not_emit_event(self):
        self.send("D 1 shift")
        r = self.send("D 2 alpha")
        self.assertEqual(r["events"], [])
        self.assertEqual(r["replies"], ["KG_ACK seq=2 op=down ok=0 role=alpha key=KEY4 cell=1 reason=busy held=shift"])
        self.assertEqual(self.state.held, "shift")
        ack = p.parse_ack(r["replies"][0])
        self.assertFalse(ack.ok)
        self.assertEqual(ack.reason, "busy")
        self.assertEqual(ack.held, "shift")

    def test_repeated_down_same_role_is_already_held(self):
        self.send("D 1 ok")
        r = self.send("D 2 ok")
        self.assertEqual(r["events"], [])
        self.assertEqual(r["replies"], ["KG_ACK seq=2 op=down ok=0 role=ok key=KEY13 cell=10 reason=already-held held=ok"])
        self.assertEqual(self.state.held, "ok")

    def test_up_wrong_role_is_rejected_and_keeps_held(self):
        self.send("D 1 up")
        r = self.send("U 2 down")
        self.assertEqual(r["events"], [])
        self.assertEqual(r["replies"], ["KG_ACK seq=2 op=up ok=0 role=down key=KEY12 cell=9 reason=not-held held=up"])
        self.assertEqual(self.state.held, "up")
        r = self.send("U 3 up")
        self.assertTrue(p.parse_ack(r["replies"][0]).ok)
        self.assertEqual(r["events"], [("up", 2, 5, "up")])

    def test_up_when_idle_reports_none(self):
        r = self.send("U 1 ok")
        self.assertEqual(r["events"], [])
        self.assertEqual(r["replies"], ["KG_ACK seq=1 op=up ok=0 role=ok key=KEY13 cell=10 reason=not-held held=none"])
        self.assertEqual(self.state.held, None)

    def test_release_all_idle_and_held(self):
        r = self.send("R 1")
        self.assertEqual(r["events"], [])
        self.assertTrue(p.parse_ack(r["replies"][0]).ok)
        self.assertEqual((p.parse_ack(r["replies"][0]).released, p.parse_ack(r["replies"][0]).held), ("none", "none"))

        self.send("D 2 back")
        r = self.send("R 3")
        self.assertEqual(r["events"], [("up", 7, 10, "back")])
        ack = p.parse_ack(r["replies"][0])
        self.assertTrue(ack.ok)
        self.assertEqual((ack.seq, ack.op, ack.released, ack.held), (3, "release", "back", "none"))
        self.assertIsNone(self.state.held)

    def test_quit_releases_held_key_then_quit_flag(self):
        self.send("D 2 exe")
        r = self.send("Q 3")
        self.assertEqual(r["events"], [("up", 52, 52, "exe")])
        self.assertEqual(r["replies"], ["KG_ACK seq=3 op=quit ok=1"])
        self.assertTrue(r["quit"])
        self.assertIsNone(self.state.held)

    def test_ping_does_not_change_state(self):
        self.send("D 1 ok")
        r = self.send("P 2")
        self.assertEqual(r["replies"], ["KG_PONG seq=2"])
        self.assertEqual(r["events"], [])
        self.assertEqual(self.state.held, "ok")
        self.assertFalse(r["quit"])

    def test_whitespace_is_stripped(self):
        r = self.send("  D 1   alpha  ")
        self.assertEqual(r["replies"], ["KG_ACK seq=1 op=down ok=1 role=alpha key=KEY4 cell=1 held=alpha"])

    def test_empty_and_none_lines(self):
        for line in (None, "", "   "):
            r = self.send(line)
            self.assertEqual(r, {"events": [], "replies": [], "quit": False})
            self.assertIsNone(self.state.held)

    def test_unknown_but_syntactically_valid_role_is_negative_ack(self):
        r = self.send("D 9 digit5x")
        self.assertEqual(r["events"], [])
        ack = p.parse_ack(r["replies"][0])
        self.assertFalse(ack.ok)
        self.assertEqual((ack.op, ack.role, ack.reason, ack.held), ("down", "digit5x", "unknown-role", "none"))
        self.assertIsNone(self.state.held)

    def test_unknown_role_up_is_also_negative_ack(self):
        r = self.send("U 9 nope")
        ack = p.parse_ack(r["replies"][0])
        self.assertFalse(ack.ok)
        self.assertEqual((ack.op, ack.reason), ("up", "unknown-role"))

    def test_bad_args_seq_role_command(self):
        cases = {
            "D": "KG_ERR reason=bad-args cmd=D",
            "D 1": "KG_ERR reason=bad-args cmd=D",
            "D 1 ok extra": "KG_ERR reason=bad-args cmd=D",
            "U 1": "KG_ERR reason=bad-args cmd=U",
            "R": "KG_ERR reason=bad-args cmd=R",
            "R 1 2": "KG_ERR reason=bad-args cmd=R",
            "P": "KG_ERR reason=bad-args cmd=P",
            "Q": "KG_ERR reason=bad-args cmd=Q",
            "D 0 ok": "KG_ERR reason=bad-seq cmd=D",
            "D -1 ok": "KG_ERR reason=bad-seq cmd=D",
            "D abc ok": "KG_ERR reason=bad-seq cmd=D",
            "D 99999999999 ok": "KG_ERR reason=bad-seq cmd=D",
            "D 1 BadRole": "KG_ERR reason=bad-role cmd=D",
            "D 1 2bad": "KG_ERR reason=bad-role cmd=D",
            "D 1 ok\x00": "KG_ERR reason=bad-role cmd=D",
            "D 1 " + "a" * 25: "KG_ERR reason=bad-role cmd=D",
            "D 1 " + "a" * 93: "KG_ERR reason=line-too-long cmd=?",
            "HELLO": "KG_ERR reason=unknown-command cmd=?",
            "d 1 ok": "KG_ERR reason=unknown-command cmd=?",
        }
        for line, expected in cases.items():
            with self.subTest(line=line):
                r = self.send(line)
                self.assertEqual(r["replies"], [expected])
                self.assertEqual(r["events"], [])
                self.assertFalse(r["quit"])
        self.assertIsNone(self.state.held)

    def test_failed_commands_never_emit_events_or_change_held(self):
        self.send("D 1 digit0")
        for line in ("D 2 shift", "D 3 digit0", "U 4 ok", "D 5 unknownrole", "D x ok", "WHAT", "P"):
            self.send(line)
            self.assertEqual(self.state.held, "digit0")
        r = self.send("Q 50")
        self.assertTrue(r["quit"])
        self.assertEqual(r["events"], [("up", 48, 48, "digit0")])


class BridgePhysicalTests(unittest.TestCase):
    """Protocol v2: all 27 unbound keys inject physical events with role None."""

    def setUp(self):
        self.catalog = load_catalog()
        self.keymap = {s.role: (s.key, s.cell) for s in self.catalog.specs}
        self.state = BridgeState(self.keymap, self.catalog.expected_physical)

    def send(self, line):
        return self.state.handle_line(line)

    def test_every_one_of_50_keys_reaches_its_own_cell_and_key_number(self):
        self.assertEqual(len(self.catalog.physical), 50)
        for entry in self.catalog.physical:
            with self.subTest(key=entry.key, role=entry.role):
                if entry.bound:
                    down = self.send("D 20 " + entry.role)
                    up = self.send("U 21 " + entry.role)
                else:
                    down = self.send("K 20 down %s" % entry.key_name)
                    up = self.send("K 21 up %s" % entry.key_name)
                self.assertEqual(down["events"], [("down", entry.cell, entry.key, entry.role)])
                self.assertEqual(up["events"], [("up", entry.cell, entry.key, entry.role)])
                self.assertTrue(p.parse_ack(down["replies"][0]).ok)
                self.assertTrue(p.parse_ack(up["replies"][0]).ok)
                self.assertIsNone(self.state.held)

    def test_unbound_down_up_ack_has_explicit_unbound_marker(self):
        r = self.send("K 1 down KEY7")
        self.assertEqual(r["events"], [("down", 4, 7, None)])
        self.assertEqual(r["replies"], ["KG_ACK seq=1 op=kdown ok=1 role=none key=KEY7 cell=4 bound=0 held=KEY7"])
        self.assertEqual(self.state.held, "KEY7")
        ack = p.parse_ack(r["replies"][0])
        self.assertEqual((ack.op, ack.ok, ack.key, ack.role, ack.cell, ack.held), ("kdown", True, "KEY7", "none", "4", "KEY7"))
        r = self.send("K 2 up KEY7")
        self.assertEqual(r["events"], [("up", 4, 7, None)])
        self.assertEqual(r["replies"], ["KG_ACK seq=2 op=kup ok=1 role=none key=KEY7 cell=4 bound=0 held=none"])
        self.assertIsNone(self.state.held)

    def test_unbound_busy_already_held_and_not_held_do_not_emit(self):
        self.send("K 1 down KEY7")
        r = self.send("K 2 down KEY16")
        self.assertEqual(r["events"], [])
        self.assertEqual(r["replies"], ["KG_ACK seq=2 op=kdown ok=0 role=none key=KEY16 cell=13 bound=0 reason=busy held=KEY7"])
        r = self.send("K 3 down KEY7")
        self.assertEqual(r["events"], [])
        self.assertEqual(r["replies"], ["KG_ACK seq=3 op=kdown ok=0 role=none key=KEY7 cell=4 bound=0 reason=already-held held=KEY7"])
        r = self.send("K 4 up KEY16")
        self.assertEqual(r["events"], [])
        self.assertEqual(r["replies"], ["KG_ACK seq=4 op=kup ok=0 role=none key=KEY16 cell=13 bound=0 reason=not-held held=KEY7"])
        self.assertEqual(self.state.held, "KEY7")

    def test_role_and_physical_share_one_held_slot(self):
        self.send("K 1 down KEY7")
        r = self.send("D 2 ok")
        self.assertEqual(r["events"], [])
        self.assertEqual(r["replies"], ["KG_ACK seq=2 op=down ok=0 role=ok key=KEY13 cell=10 reason=busy held=KEY7"])
        r = self.send("U 3 ok")
        self.assertEqual(r["replies"], ["KG_ACK seq=3 op=up ok=0 role=ok key=KEY13 cell=10 reason=not-held held=KEY7"])
        self.assertEqual(self.state.held, "KEY7")
        self.assertEqual(self.send("K 4 up KEY7")["events"], [("up", 4, 7, None)])

        self.send("D 5 ok")
        r = self.send("K 6 down KEY7")
        self.assertEqual(r["events"], [])
        self.assertEqual(r["replies"], ["KG_ACK seq=6 op=kdown ok=0 role=none key=KEY7 cell=4 bound=0 reason=busy held=ok"])
        r = self.send("K 7 up KEY7")
        self.assertEqual(r["events"], [])
        self.assertEqual(r["replies"], ["KG_ACK seq=7 op=kup ok=0 role=none key=KEY7 cell=4 bound=0 reason=not-held held=ok"])
        self.assertEqual(self.state.held, "ok")

    def test_k_down_on_bound_key_is_refused_with_use_role(self):
        for direction, op in (("down", "kdown"), ("up", "kup")):
            with self.subTest(direction=direction):
                r = self.send("K 8 %s KEY3" % direction)
                self.assertEqual(r["events"], [])
                self.assertEqual(r["replies"], ["KG_ACK seq=8 op=%s ok=0 role=shift key=KEY3 cell=0 bound=1 reason=use-role held=none" % op])
        self.assertIsNone(self.state.held)

    def test_k_unknown_matrix_key_is_refused(self):
        for key in ("KEY1", "KEY2", "KEY99"):
            with self.subTest(key=key):
                r = self.send("K 9 down " + key)
                self.assertEqual(r["events"], [])
                self.assertEqual(r["replies"], ["KG_ACK seq=9 op=kdown ok=0 key=%s role=none bound=0 reason=unknown-key held=none" % key])
        self.assertIsNone(self.state.held)

    def test_new_page_roles_reject_physical_k_and_use_role_path_instead(self):
        bound_keys = {spec.key for spec in self.catalog.specs}
        self.assertEqual(len(bound_keys), 23)
        self.assertEqual({entry.key for entry in self.catalog.unbound}, set(range(3, 53)) - bound_keys)
        self.assertEqual(len(self.catalog.unbound), 27)
        for key, role, cell in ((8, "page_up", 5), (14, "page_down", 11)):
            with self.subTest(key=key, role=role):
                self.assertEqual(self.catalog.by_key[key].role, role)
                for direction, op in (("down", "kdown"), ("up", "kup")):
                    r = self.send("K 6 %s KEY%d" % (direction, key))
                    self.assertEqual(r["events"], [])
                    self.assertEqual(r["replies"], ["KG_ACK seq=6 op=%s ok=0 role=%s key=KEY%d cell=%d bound=1 reason=use-role held=none" % (op, role, key, cell)])
                self.assertIsNone(self.state.held)
                down = self.send("D 7 %s" % role)
                self.assertEqual(down["events"], [("down", cell, key, role)])
                ack = p.parse_ack(down["replies"][0])
                self.assertTrue(ack.ok)
                self.assertEqual((ack.role, ack.key, ack.cell, ack.held), (role, "KEY%d" % key, str(cell), role))
                self.assertEqual(self.state.held, role)
                up = self.send("U 8 %s" % role)
                self.assertEqual(up["events"], [("up", cell, key, role)])
                self.assertTrue(p.parse_ack(up["replies"][0]).ok)
                self.assertIsNone(self.state.held)

    def test_k_malformed_requests_are_protocol_errors(self):
        cases = {}
        for line in ("K", "K 1", "K 1 down", "K 1 down KEY7 extra"):
            cases[line] = "KG_ERR reason=bad-args cmd=K"
        for line in ("K x down KEY7", "K 0 down KEY7", "K -1 down KEY7", "K 99999999999 down KEY7"):
            cases[line] = "KG_ERR reason=bad-seq cmd=K"
        for line in ("K 1 press KEY7", "K 1 DOWN KEY7", "K 1 d KEY7"):
            cases[line] = "KG_ERR reason=bad-op cmd=K"
        for line in ("K 1 down key7", "K 1 down KEY07", "K 1 down KEY0", "K 1 down KEY1000", "K 1 down KEY7x", "K 1 down KEY", "K 1 down 7"):
            cases[line] = "KG_ERR reason=bad-key cmd=K"
        for line, expected in cases.items():
            with self.subTest(line=line):
                r = self.send(line)
                self.assertEqual(r["replies"], [expected])
                self.assertEqual(r["events"], [])
                self.assertFalse(r["quit"])
                self.assertIsNone(self.state.held)

    def test_release_and_quit_lift_held_unbound_key(self):
        self.send("K 1 down KEY31")
        r = self.send("R 2")
        self.assertEqual(r["events"], [("up", 28, 31, None)])
        self.assertEqual(r["replies"], ["KG_ACK seq=2 op=release ok=1 released=KEY31 held=none"])
        self.assertIsNone(self.state.held)

        self.send("K 3 down KEY7")
        r = self.send("Q 4")
        self.assertEqual(r["events"], [("up", 4, 7, None)])
        self.assertEqual(r["replies"], ["KG_ACK seq=4 op=quit ok=1"])
        self.assertTrue(r["quit"])
        self.assertIsNone(self.state.held)

    def test_ping_keeps_unbound_held(self):
        self.send("K 1 down KEY7")
        r = self.send("P 2")
        self.assertEqual(r["replies"], ["KG_PONG seq=2"])
        self.assertEqual(r["events"], [])
        self.assertEqual(self.state.held, "KEY7")


if __name__ == "__main__":
    unittest.main()
