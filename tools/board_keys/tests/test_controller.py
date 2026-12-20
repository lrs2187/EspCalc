"""Hardware-free integration tests: host controller <-> fake raw REPL / bridge."""
from __future__ import annotations

import unittest

from board_keys import controller as c
from board_keys import protocol
from board_keys.device_script import build_device_script
from board_keys.tests.fake_board import FakeBoard, FakeClock, FakeSerialError, pump_for, pump_until

PORT = "COM4"
BAUD = 115200


class Harness:
    def __init__(self, **board_kwargs):
        self.clock = FakeClock()
        self.board = FakeBoard(self.clock)
        # FakeBoard's switches are plain attributes (not constructor kwargs).
        for name, value in board_kwargs.items():
            setattr(self.board, name, value)
        self.events = []
        self.handles = []
        self.factory_calls = []
        base = self.board.make_factory()

        def factory(port, baud):
            self.factory_calls.append((port, baud))
            handle = base(port, baud)
            self.handles.append(handle)
            return handle

        self.controller = c.SerialController(
            event_sink=self.events.append, serial_factory=factory,
            clock=self.clock, expected_keymap=self.board.expected,
            expected_physical=self.board.expected_physical,
        )

    def connect(self):
        ok = self.controller.connect(PORT, BAUD)
        if ok:
            ok = pump_until(self.controller, self.clock, lambda: self.controller.state == c.ACTIVE, max_seconds=15)
        return ok

    def tick(self, seconds=0.0):
        self.clock.advance(seconds)
        self.controller.tick()

    def pump_to_disconnected(self, max_seconds=45):
        return pump_until(self.controller, self.clock, lambda: self.controller.state == c.DISCONNECTED, max_seconds=max_seconds)

    def sends(self, level=None):
        return [e.text for e in self.events if e.kind == "send" and (level is None or e.data.get("level") == level)]

    def devices(self, level=None):
        return [e.text for e in self.events if e.kind == "device" and (level is None or e.data.get("level") == level)]

    def states(self):
        return [e.data.get("state") for e in self.events if e.kind == "state"]

    def state_events(self):
        return [e for e in self.events if e.kind == "state"]

    def raw_tx(self):
        return bytes(self.board.raw_host_bytes)

    def clear_events(self):
        self.events.clear()


class ConnectTests(unittest.TestCase):
    def test_full_handshake_reaches_active_with_verified_keymap(self):
        h = Harness()
        self.assertTrue(h.controller.connect(PORT, BAUD))
        self.assertEqual(h.controller.state, c.CONNECTING)
        self.assertEqual((h.controller.port, h.controller.baud), (PORT, BAUD))
        self.assertTrue(pump_until(h.controller, h.clock, lambda: h.controller.state == c.ACTIVE, max_seconds=10))
        ctl = h.controller
        self.assertEqual(ctl.port, PORT)
        self.assertEqual(ctl.baud, BAUD)
        self.assertEqual(h.board.state, "bridge")
        self.assertEqual(h.board.port_requests, [(PORT, BAUD)])
        self.assertEqual(len(h.handles), 1)
        self.assertTrue(h.handles[0].is_open)
        self.assertEqual(h.handles[0].closed_calls, 0)
        self.assertEqual(ctl.ready.key_count, 23)
        self.assertEqual(ctl.ready.by_key[8], "page_up")
        self.assertEqual(ctl.ready.by_key[14], "page_down")
        self.assertEqual(ctl.ready.input_method, "poll")
        self.assertEqual(ctl.ready.by_key, {int(k[3:]): v for k, v in h.board.expected.items()})
        self.assertEqual(h.board.script_bytes, len(build_device_script().encode("ascii")))
        self.assertEqual(ctl._pending, {})
        self.assertIsNone(ctl.held_role)
        raw = h.raw_tx()
        self.assertIn(b"\x03\x02\x03", raw)
        self.assertIn(b"\x01", raw)
        self.assertIn(h.controller._payload + b"\x04", raw)
        ok = h.sends("ok")
        self.assertTrue(any("Bridge READY: protocol v2, input=poll, 23 roles verified against firmware." in x for x in ok))
        self.assertTrue(any("Bridge physical map: 50 populated keys, 23 bound roles, 27 UNBOUND role=None keys." in x for x in ok))
        self.assertEqual(ctl.ready.physical_by_key, h.board.expected_physical)
        self.assertIn(c.ACTIVE, h.states())
        self.assertEqual(h.states()[-1], c.ACTIVE)
        summary = h.state_events()[-1]
        self.assertEqual(summary.text, "Connected - bridge active on COM4 @ 115200 baud")
        self.assertEqual(summary.data.get("level"), "ok")
        # Boot/prelude device output is preserved in board output, including READY.
        self.assertTrue(any(x.startswith("KG_READY v=2 ") for x in h.devices()))
        self.assertTrue(any(x == "HOME_INTERACTIVE 1" for x in h.devices()))
        # Connecting must never type a key command at the board.  Inspect whole
        # writes: the uploaded script itself contains 'D ' in its own source.
        for write in h.board.host_writes:
            self.assertFalse(write.startswith((b"D ", b"U ", b"R ", b"Q ")), write[:120])
            self.assertNotIn(b"\nD ", write)
            self.assertNotIn(b"\nU ", write)

    def test_connect_refuses_nonzero_state_without_opening_second_handle(self):
        h = Harness()
        self.assertTrue(h.connect())
        calls = len(h.factory_calls)
        self.assertFalse(h.controller.connect(PORT, BAUD))
        self.assertEqual(len(h.factory_calls), calls)
        self.assertEqual(len(h.handles), 1)
        self.assertIn("Already active; disconnect before connecting again.", h.sends("fail"))

    def test_connect_while_connecting_is_rejected(self):
        h = Harness()
        self.assertTrue(h.controller.connect(PORT, BAUD))
        self.assertEqual(len(h.handles), 1)
        self.assertFalse(h.controller.connect(PORT, BAUD))
        self.assertEqual(len(h.handles), 1)
        self.assertFalse(h.controller.hard_reset(PORT, BAUD))
        self.assertFalse(h.controller.recover(PORT, BAUD))
        self.assertTrue(pump_until(h.controller, h.clock, lambda: h.controller.state == c.ACTIVE, max_seconds=10))

    def test_busy_port_and_missing_port_errors_are_actionable(self):
        for error, needles in (
            ("PermissionError(13, 'Access is denied.', None, 5)", ("in use by another program", "retry", "COM4")),
            ("could not open port 'COM9': FileNotFoundError(2, 'The system cannot find the file specified.')", ("port not found", "Refresh", "retry")),
        ):
            with self.subTest(error=error):
                events = []

                def factory(port, baud, error=error):
                    raise FakeSerialError(error)

                ctl = c.SerialController(event_sink=events.append, serial_factory=factory)
                self.assertFalse(ctl.connect("COM9" if "COM9" in error else "COM4", BAUD))
                self.assertEqual(ctl.state, c.DISCONNECTED)
                self.assertIsNone(ctl._serial)
                self.assertEqual([e.data["state"] for e in events if e.kind == "state"], [c.CONNECTING, c.DISCONNECTED])
                self.assertEqual(events[-1].kind, "state")
                self.assertEqual(events[-1].data["level"], "fail")
                for needle in needles:
                    self.assertIn(needle, events[-1].text)
                ctl.tick()  # no handle: must be a harmless no-op

    def test_invalid_baud_and_empty_port_do_not_open(self):
        calls = []
        ctl = c.SerialController(serial_factory=lambda p, b: calls.append((p, b)))
        self.assertFalse(ctl.connect("", BAUD))
        self.assertFalse(ctl.connect(PORT, "not-a-baud"))
        self.assertFalse(ctl.connect(PORT, 0))
        self.assertEqual(calls, [])
        self.assertEqual(ctl.state, c.DISCONNECTED)


class KeyTransportTests(unittest.TestCase):
    def setUp(self):
        self.h = Harness()
        self.assertTrue(self.h.connect(), "harness should reach ACTIVE")
        self.ctl = self.h.controller
        self.clear()

    def clear(self):
        self.h.clear_events()
        self.h.board.host_writes.clear()

    def test_single_tap_digit_sends_down_then_up_and_shows_ack_plus_firmware_echo(self):
        self.assertTrue(self.ctl.tap("digit1"))
        self.tick_and_assert_roundtrip()
        self.assertEqual(self.h.board.host_writes, [b"D 1 digit1\n", b"U 2 digit1\n"])
        texts = self.h.sends()
        self.assertIn("TX   #1  D digit1", texts)
        self.assertIn("TX   #2  U digit1", texts)
        ack_down = next(x for x in texts if x.startswith("ACK #1"))
        ack_up = next(x for x in texts if x.startswith("ACK #2"))
        self.assertEqual(ack_down, "ACK #1  OK  down  digit1  held=digit1  RTT 0 ms")
        self.assertEqual(ack_up, "ACK #2  OK  up  digit1  held=none  RTT 0 ms")
        echo = [x for x in self.h.devices() if x.startswith("UI_KEY ")]
        self.assertEqual(len(echo), 1)
        self.assertIn("role=digit1", echo[0])
        self.assertIn("key=KEY43", echo[0])
        # Firmware echo arrives between the down ACK and the up ACK in this fake.
        kinds = [(e.kind, e.text.split()[0]) for e in self.h.events if e.kind in ("device",) and e.text.startswith("UI_KEY")]
        self.assertEqual(len(kinds), 1)
        idx_down = next(i for i, e in enumerate(self.h.events) if "ACK #1" in e.text)
        idx_echo = next(i for i, e in enumerate(self.h.events) if e.text.startswith("UI_KEY"))
        idx_up = next(i for i, e in enumerate(self.h.events) if "ACK #2" in e.text)
        self.assertLess(idx_down, idx_echo)
        self.assertLess(idx_echo, idx_up)
        self.assertIsNone(self.ctl.held_role)
        self.assertIsNone(self.h.board.bridge.held)

    def tick_and_assert_roundtrip(self):
        self.h.clock.advance(0.0)
        self.ctl.tick()
        self.assertEqual(self.ctl._pending, {})
        self.assertEqual(self.ctl.state, c.ACTIVE)

    def test_every_role_taps_successfully_and_leaves_bridge_idle(self):
        import re
        roles = [s.role for s in __import__("board_keys.catalog", fromlist=["load_catalog"]).load_catalog().specs]
        for index, role in enumerate(roles):
            with self.subTest(role=role):
                self.clear()
                self.assertTrue(self.ctl.tap(role))
                self.h.clock.advance(0.0)
                self.ctl.tick()
                sends = self.h.sends()
                tx = [x for x in sends if x.startswith("TX")]
                self.assertEqual(len(tx), 2, tx)
                self.assertRegex(tx[0], r"^TX   #\d+  D " + re.escape(role) + "$")
                self.assertRegex(tx[1], r"^TX   #\d+  U " + re.escape(role) + "$")
                oks = [x for x in sends if x.startswith("ACK") and "  OK  " in x]
                self.assertEqual(len(oks), 2, sends)
                self.assertTrue(any(x.startswith("UI_KEY ") and ("role=" + role + " ") in x for x in self.h.devices()), sends)
                self.assertEqual(self.ctl.held_role, None)
                self.assertIsNone(self.h.board.bridge.held)

    def test_hold_down_sends_only_down_until_hold_up(self):
        self.assertTrue(self.ctl.hold_down("shift"))
        self.assertEqual(self.ctl.held_role, "shift")
        self.assertEqual(self.h.board.host_writes, [b"D 1 shift\n"])
        self.tick_and_assert_roundtrip()
        self.assertEqual(self.ctl.held_role, "shift")
        self.assertEqual(self.h.board.bridge.held, "shift")
        self.assertIn("ACK #1  OK  down  shift  held=shift  RTT 0 ms", self.h.sends())
        self.assertTrue(any("role=shift" in x for x in self.h.devices()))

        # Tapping while held is rejected locally and does not touch the wire.
        before = len(self.h.board.host_writes)
        self.assertFalse(self.ctl.tap("ok"))
        self.assertEqual(len(self.h.board.host_writes), before)
        self.assertIn("Tap ignored: shift is held. Release it before tapping another key.", self.h.sends("fail"))
        self.assertFalse(self.ctl.hold_down("ok"))
        self.assertEqual(len(self.h.board.host_writes), before)
        self.assertIn("Hold ignored: shift is already held. Release it before pressing ok.", self.h.sends("fail"))
        self.assertFalse(self.ctl.hold_down("shift"))
        self.assertEqual(len(self.h.board.host_writes), before)

        self.assertTrue(self.ctl.hold_up())
        self.assertIsNone(self.ctl.held_role)
        self.assertEqual(self.h.board.host_writes[-1], b"U 2 shift\n")
        self.ctl.tick()
        self.assertEqual(self.ctl.held_role, None)
        self.assertIsNone(self.h.board.bridge.held)
        self.assertIn("ACK #2  OK  up  shift  held=none  RTT 0 ms", self.h.sends())
        self.assertFalse(self.ctl.hold_up())

    def test_release_all_and_idle_release(self):
        self.assertTrue(self.ctl.hold_down("ok"))
        self.ctl.tick()
        self.assertIn("ACK #1  OK  down  ok  held=ok  RTT 0 ms", self.h.sends())
        self.assertTrue(self.ctl.release_all())
        self.assertIsNone(self.ctl.held_role)
        self.ctl.tick()
        self.assertEqual(self.ctl.held_role, None)
        self.assertIsNone(self.h.board.bridge.held)
        self.assertEqual(self.h.board.host_writes[-1], b"R 2\n")
        self.assertIn("ACK #2  OK  release  released=ok  RTT 0 ms", self.h.sends())
        # Empty release is harmless and acknowledged.
        self.assertTrue(self.ctl.release_all())
        self.ctl.tick()
        self.assertIn("ACK #3  OK  release  released=none  RTT 0 ms", self.h.sends())

    def test_negative_ack_from_board_is_shown_as_failure_and_does_not_lock_ui(self):
        self.assertTrue(self.ctl.tap("digit99"))
        self.ctl.tick()
        fails = self.h.sends("fail")
        self.assertEqual(len([x for x in fails if x.startswith("ACK #1")]), 1, fails)
        self.assertIn("ACK #1  FAIL  down  digit99  reason=unknown-role  held=none  RTT 0 ms", fails)
        self.assertIn("ACK #2  FAIL  up  digit99  reason=unknown-role  held=none  RTT 0 ms", fails)
        self.assertIsNone(self.ctl.held_role)
        self.assertEqual(self.ctl.state, c.ACTIVE)
        self.assertTrue(self.ctl.tap("ok"))
        self.ctl.tick()
        self.assertIn("ACK #3  OK  down  ok  held=ok  RTT 0 ms", self.h.sends())

    def test_invalid_role_and_nonactive_calls_do_not_write(self):
        before = list(self.h.board.host_writes)
        self.assertFalse(self.ctl.tap("Bad Role"))
        self.assertFalse(self.ctl.tap(""))
        self.assertFalse(self.ctl.hold_down("bad\nrole"))
        self.assertEqual(self.h.board.host_writes, before)
        self.assertEqual(len([x for x in self.h.sends("fail") if x.startswith("Invalid key role:")]), 3)

        fresh = Harness()
        self.assertFalse(fresh.controller.tap("ok"))
        self.assertFalse(fresh.controller.hold_down("ok"))
        self.assertFalse(fresh.controller.hold_up())
        self.assertFalse(fresh.controller.release_all())
        self.assertEqual(fresh.controller.state, c.DISCONNECTED)
        self.assertEqual(fresh.board.host_writes, [])

class RapidTapAndHoldRaceTests(unittest.TestCase):
    """Real USB CDC interleaving: a tap's down ACK may arrive before its up ACK."""

    def setUp(self):
        self.h = Harness()
        self.assertTrue(self.h.connect())
        self.ctl = self.h.controller
        self.h.clear_events()
        self.h.board.host_writes.clear()
        self.h.board.to_host.clear()
        self.assertEqual(self.ctl._pending, {})
        # Expose one complete device line per tick so ACKs can be observed
        # individually instead of all arriving in one batch.
        self.h.board.output_lines_per_read = 1

    def pump_lines(self, ticks=80):
        for _ in range(ticks):
            if not self.h.board.to_host and not self.ctl._pending:
                break
            self.h.clock.advance(0.01)
            self.ctl.tick()
        self.assertEqual(self.ctl._pending, {})

    def test_tap_ignores_transient_down_ack_so_rapid_taps_keep_working(self):
        ctl = self.ctl
        self.assertTrue(ctl.tap("digit8"))
        self.h.clock.advance(0.01)
        ctl.tick()  # only ACK #1 down is visible; ACK #2 up is still queued
        self.assertTrue(any(x.startswith("ACK #1  OK  down  digit8  held=digit8") for x in self.h.sends("ok")))
        self.assertIsNone(ctl.held_role, "a completed tap must not look like an intentional HOLD")
        self.assertIsNone(ctl.held_key)
        self.assertTrue(ctl.tap("digit6"), "next rapid tap was rejected while previous U ACK was in flight")
        self.assertTrue(ctl.tap("digit6"))
        self.pump_lines()
        self.assertIsNone(ctl.held_role)
        self.assertIsNone(self.h.board.bridge.held)
        self.assertFalse([x for x in self.h.sends("fail") if "Tap ignored" in x], self.h.sends("fail"))
        self.assertEqual(self.h.sends("fail"), [])
        ui = [x for x in self.h.devices("ui") if x.startswith("UI_KEY")]
        self.assertEqual(len(ui), 3, ui)
        self.assertIn("role=digit8 ", ui[0])
        self.assertIn("role=digit6 ", ui[1])
        self.assertIn("role=digit6 ", ui[2])
        self.assertTrue(all("handled=1" in x for x in ui), ui)
        self.assertEqual(len(self.h.board.host_writes), 6)

    def test_unbound_tap_ignores_transient_kdown_ack(self):
        ctl = self.ctl
        self.assertTrue(ctl.tap_key(7))
        self.h.clock.advance(0.01)
        ctl.tick()  # ACK kdown KEY7; K up ACK and the ignored echo are queued behind
        self.assertTrue(any("OK  kdown  KEY7  role=none  UNBOUND" in x for x in self.h.sends("ok")))
        self.assertIsNone(ctl.held_key)
        self.assertIsNone(ctl.held_role)
        self.assertTrue(ctl.tap_key(15), "unbound rapid tap was rejected by its own down ACK")
        self.pump_lines()
        self.assertIsNone(ctl.held_key)
        self.assertEqual(self.h.devices("ignored"), [
            "HOME_KEY_IGNORED key=KEY7 cell=4 role=none",
            "HOME_KEY_IGNORED key=KEY15 cell=12 role=none",
        ])
        self.assertEqual(self.h.sends("fail"), [])
        self.assertEqual(self.h.devices("ui"), [])

    def test_tap_then_hold_keeps_new_hold_when_taps_up_ack_arrives(self):
        ctl = self.ctl
        self.assertTrue(ctl.tap("digit8"))
        self.h.clock.advance(0.01)
        ctl.tick()  # ACK down for the tap
        self.assertIsNone(ctl.held_role)
        self.assertTrue(ctl.hold_down("shift"))
        self.assertEqual(ctl.held_role, "shift")
        self.pump_lines()
        self.assertEqual(ctl.held_role, "shift", "the earlier tap's U ACK cleared the newer hold intent")
        self.assertIsNone(ctl.held_key)
        self.assertEqual(self.h.board.bridge.held, "shift")
        self.assertEqual(self.h.sends("fail"), [])
        ui = [x for x in self.h.devices("ui") if x.startswith("UI_KEY")]
        self.assertTrue(any("role=digit8 " in x for x in ui), ui)
        self.assertTrue(any("role=shift " in x for x in ui), ui)
        self.assertTrue(ctl.hold_up())
        self.pump_lines()
        self.assertIsNone(ctl.held_role)
        self.assertIsNone(self.h.board.bridge.held)

    def test_hold_release_then_new_hold_stays_held_across_stale_up_ack(self):
        ctl = self.ctl
        self.assertTrue(ctl.hold_down("shift"))
        self.h.clock.advance(0.01)
        ctl.tick()  # ACK down shift only
        self.assertEqual(ctl.held_role, "shift")
        self.assertTrue(ctl.hold_up())
        self.assertIsNone(ctl.held_role)
        self.assertTrue(ctl.hold_down("ok"))
        self.assertEqual(ctl.held_role, "ok")
        for _ in range(80):
            if not self.h.board.to_host and not ctl._pending:
                break
            h_now = self.h.clock
            h_now.advance(0.01)
            ctl.tick()
            self.assertEqual(ctl.held_role, "ok", "stale up ACK from the previous hold cleared the new hold")
        self.assertEqual(ctl._pending, {})
        self.assertEqual(self.h.board.bridge.held, "ok")
        self.assertEqual(self.h.sends("fail"), [])
        self.assertTrue(any(x.startswith("ACK #2  OK  up  shift  held=none") for x in self.h.sends("ok")))
        self.assertTrue(ctl.hold_up())
        self.pump_lines()
        self.assertIsNone(ctl.held_role)
        self.assertIsNone(self.h.board.bridge.held)

    def test_old_down_ack_does_not_revive_hold_after_quick_release(self):
        ctl = self.ctl
        self.assertTrue(ctl.hold_down("shift"))
        self.assertEqual(ctl.held_role, "shift")
        self.assertTrue(ctl.hold_up())  # release before the D ACK has been read
        self.assertIsNone(ctl.held_role)
        for _ in range(80):
            if not self.h.board.to_host and not ctl._pending:
                break
            self.h.clock.advance(0.01)
            ctl.tick()
            self.assertIsNone(ctl.held_role, "old down ACK revived a released hold")
            self.assertIsNone(ctl.held_key)
        self.assertEqual(ctl._pending, {})
        self.assertIsNone(self.h.board.bridge.held)
        self.assertEqual(self.h.sends("fail"), [])
        self.assertTrue(any(x.startswith("ACK #1  OK  down  shift  held=shift") for x in self.h.sends("ok")))
        self.assertTrue(any(x.startswith("ACK #2  OK  up  shift  held=none") for x in self.h.sends("ok")))

    def test_release_all_then_new_hold_keeps_new_hold_across_release_ack(self):
        ctl = self.ctl
        self.assertTrue(ctl.hold_down("ok"))
        self.h.clock.advance(0.01)
        ctl.tick()  # ACK down ok only
        self.assertEqual(ctl.held_role, "ok")
        self.assertTrue(ctl.release_all())
        self.assertIsNone(ctl.held_role)
        self.assertTrue(ctl.hold_down("shift"))
        self.assertEqual(ctl.held_role, "shift")
        for _ in range(80):
            if not self.h.board.to_host and not ctl._pending:
                break
            self.h.clock.advance(0.01)
            ctl.tick()
            self.assertEqual(ctl.held_role, "shift", "stale release ACK cleared the newer hold")
            self.assertIsNone(ctl.held_key)
        self.assertEqual(ctl._pending, {})
        self.assertEqual(self.h.board.bridge.held, "shift")
        self.assertEqual(self.h.sends("fail"), [])
        self.assertTrue(any(x.startswith("ACK #2  OK  release  released=ok") for x in self.h.sends("ok")))
        self.assertTrue(ctl.hold_up())
        self.pump_lines()
        self.assertIsNone(ctl.held_role)
        self.assertIsNone(self.h.board.bridge.held)

class HeartbeatAndTimeoutTests(unittest.TestCase):
    def test_heartbeat_ping_pong_sets_rtt_and_never_logs_as_key(self):
        h = Harness()
        self.assertTrue(h.connect())
        before = len(h.sends("tx"))
        pump_for(h.controller, h.clock, 1.2)
        self.assertEqual(h.controller.state, c.ACTIVE)
        self.assertIsNotNone(h.controller.rtt_ms)
        self.assertGreaterEqual(h.controller.rtt_ms, 0)
        after = h.sends("tx")
        self.assertEqual(len(after), before, "PING/PONG traffic must not appear in the send log")
        self.assertIn(b"P ", h.raw_tx())
        self.assertEqual(h.controller._pending, {})

    def test_heartbeat_timeout_aborts_cleans_up_and_restores_normal_ui(self):
        h = Harness()
        self.assertTrue(h.connect())
        original = h.board.bridge.handle_line

        def no_pong(line):
            if line.startswith("P "):
                return {"events": [], "replies": [], "quit": False}
            return original(line)

        h.board.bridge.handle_line = no_pong
        h.clear_events()
        self.assertTrue(pump_until(h.controller, h.clock, lambda: h.controller.state == c.DISCONNECTED, max_seconds=25))
        fails = h.sends("fail")
        self.assertTrue(any("Heartbeat #" in x and "timed out" in x for x in fails), fails)
        self.assertEqual(h.controller.state, c.DISCONNECTED)
        self.assertIsNone(h.controller._serial)
        self.assertIsNone(h.controller.ready)
        self.assertIsNone(h.controller.held_role)
        self.assertEqual(h.controller._pending, {})
        self.assertTrue(all(not handle.is_open for handle in h.handles))
        self.assertEqual(h.board.soft_reset_count, 1)
        self.assertEqual(h.board.state, "normal")
        last = h.state_events()[-1]
        self.assertEqual(last.data["state"], c.DISCONNECTED)
        self.assertTrue(last.text.startswith("Disconnected - firmware UI restored"))
        # UI recovery succeeded, but the heartbeat failure must stay visible
        # so the GUI shows ATTENTION rather than a green restored state.
        self.assertEqual(last.data["level"], "fail")
        self.assertTrue(any("normal firmware UI" in x.lower() or "Normal firmware UI marker" in x for x in h.sends()))
        # Next connect works after the failed session.
        self.assertTrue(h.connect())
        self.assertEqual(h.controller.state, c.ACTIVE)


    def test_slow_blocking_render_does_not_timeout_ack_heartbeat_or_drop_hold(self):
        """Regression for real pinyin: the first ZH digit rendered for 1893 ms.

        The bridge runs on the UI loop, so replies to keys queued behind that
        render are delivered in one burst about 2 s late.  That is success,
        not a lost ACK: keep the optimistic hold, the RTT measurement, and the
        session, then still allow HOLD release to work.
        """
        h = Harness()
        self.assertTrue(h.connect())
        h.clear_events()
        self.assertGreaterEqual(c.ACK_TIMEOUT, 4.0)
        self.assertGreater(c.HEARTBEAT_TIMEOUT, c.ACK_TIMEOUT)
        self.assertTrue(h.controller.hold_down("digit4"))
        self.assertEqual(h.controller.held_role, "digit4")
        # Simulate the firmware's blocking LCD render holding back ALL output.
        h.board.block_host_output(2.2)
        pump_for(h.controller, h.clock, 1.6)
        self.assertEqual(h.controller.state, c.ACTIVE)
        self.assertEqual(h.controller.held_role, "digit4")
        self.assertTrue(any(p.op == protocol.OP_PING for p in h.controller._pending.values()))
        self.assertEqual(h.sends("fail"), [])
        self.assertFalse(any("TIMEOUT" in x or "Unexpected" in x for x in h.sends()))
        # Let the fake LCD finish: the queued ACKs and PONG are read together.
        pump_for(h.controller, h.clock, 0.8)
        self.assertEqual(h.controller.state, c.ACTIVE)
        self.assertEqual(h.controller.held_role, "digit4")
        self.assertEqual(h.controller.held_key, None)
        self.assertEqual(h.controller._pending, {})
        self.assertEqual(h.sends("fail"), [])
        self.assertFalse(any("TIMEOUT" in x or "Unexpected" in x for x in h.sends()))
        oks = h.sends("ok")
        self.assertTrue(any(x.startswith("ACK #1  OK  down  digit4  held=digit4  RTT 22") for x in oks), oks)
        self.assertGreaterEqual(h.controller.rtt_ms, 1900, "late PONG must still measure the real round trip")
        # A hold made during a slow render must remain releasable afterwards.
        self.assertTrue(h.controller.hold_up())
        h.controller.tick()
        self.assertIsNone(h.controller.held_role)
        self.assertEqual(h.controller._pending, {})
        self.assertIsNone(h.board.bridge.held)
        self.assertTrue(any(x.startswith("ACK #3  OK  up  digit4  held=none") for x in h.sends("ok")), h.sends("ok"))


class DisconnectRecoveryTests(unittest.TestCase):
    def test_clean_disconnect_releases_held_key_stops_bridge_soft_reboots_and_closes_port(self):
        h = Harness()
        self.assertTrue(h.connect())
        self.assertTrue(h.controller.hold_down("ok"))
        h.controller.tick()
        self.assertIn("ACK #1  OK  down  ok  held=ok  RTT 0 ms", h.sends())
        h.clear_events()
        self.assertTrue(h.controller.disconnect())
        self.assertEqual(h.controller.state, c.DISCONNECTING)
        self.assertFalse(h.controller.disconnect())
        self.assertIn("A port cleanup is already in progress; please wait.", h.sends("fail"))
        self.assertFalse(h.controller.tap("ok"))
        self.assertFalse(h.controller.release_all())
        self.assertTrue(h.pump_to_disconnected(max_seconds=12))
        self.assertEqual(h.controller.state, c.DISCONNECTED)
        self.assertIsNone(h.controller._serial)
        self.assertEqual(h.controller._pending, {})
        self.assertIsNone(h.controller.ready)
        self.assertIsNone(h.controller.held_role)
        self.assertIsNone(h.controller.rtt_ms)
        self.assertIsNone(h.board.bridge.held)
        self.assertEqual(h.board.state, "normal")
        self.assertEqual(h.board.soft_reset_count, 1)
        self.assertEqual(len(h.handles), 1)
        self.assertFalse(h.handles[0].is_open)
        self.assertEqual(h.handles[0].closed_calls, 1)
        import re
        raw = h.raw_tx()
        self.assertRegex(raw, rb"U \d+ ok\nQ \d+\n")
        texts = h.sends()
        self.assertTrue(any(x.startswith("ACK #2") and "  OK  up  ok  held=none" in x for x in texts), texts)
        self.assertTrue(any("  OK  quit" in x for x in texts), texts)
        self.assertTrue(any("Normal firmware UI marker observed" in x for x in texts))
        last = h.state_events()[-1]
        self.assertEqual(last.data["state"], c.DISCONNECTED)
        self.assertEqual(last.data["level"], "ok")
        self.assertIn("firmware UI restored; serial port released", last.text)
        self.assertTrue(any(x == "KG_STOPPED reason=quit" for x in h.devices()))

    def test_disconnect_without_held_key_sends_no_extra_U(self):
        h = Harness()
        self.assertTrue(h.connect())
        h.clear_events()
        self.assertTrue(h.controller.disconnect())
        self.assertTrue(h.pump_to_disconnected(max_seconds=12))
        import re
        raw = h.raw_tx()
        self.assertNotRegex(raw, rb"\nU \d+")
        self.assertRegex(raw, rb"Q \d+\n")
        self.assertEqual(h.board.soft_reset_count, 1)
        self.assertTrue(all(not x.is_open for x in h.handles))

    def test_quit_timeout_falls_back_to_ctrl_c_b_d_and_recovers(self):
        h = Harness()
        self.assertTrue(h.connect())
        original = h.board.bridge.handle_line

        def no_quit(line):
            if line.startswith("Q "):
                return {"events": [], "replies": [], "quit": False}
            return original(line)

        h.board.bridge.handle_line = no_quit
        h.clear_events()
        self.assertTrue(h.controller.disconnect())
        self.assertTrue(h.pump_to_disconnected(max_seconds=20))
        fails = h.sends("fail")
        self.assertTrue(any("Quit #" in x and "not acknowledged" in x for x in fails), fails)
        self.assertEqual(h.controller.state, c.DISCONNECTED)
        self.assertTrue(all(not x.is_open for x in h.handles))
        self.assertEqual(h.board.soft_reset_count, 1)
        self.assertEqual(h.board.state, "normal")
        last = h.state_events()[-1]
        self.assertEqual(last.data["state"], c.DISCONNECTED)
        self.assertTrue(last.text.startswith("Disconnected - firmware UI restored"))

    def test_reconnect_after_clean_disconnect_uses_single_handle(self):
        h = Harness()
        self.assertTrue(h.connect())
        self.assertTrue(h.controller.disconnect())
        self.assertTrue(h.pump_to_disconnected(max_seconds=12))
        h.clear_events()
        h.board.host_writes.clear()
        self.assertTrue(h.connect())
        self.assertEqual(len(h.handles), 2)
        self.assertFalse(h.handles[0].is_open)
        self.assertTrue(h.handles[1].is_open)
        self.assertEqual(h.controller.state, c.ACTIVE)
        self.assertTrue(h.controller.tap("digit5"))
        h.controller.tick()
        self.assertIn("TX   #1  D digit5", h.sends())
        self.assertIn("ACK #1  OK  down  digit5  held=digit5  RTT 0 ms", h.sends())
        self.assertIn("TX   #2  U digit5", h.sends())
        self.assertIsNone(h.controller.held_role)

    def test_cancel_while_connecting_restores_ui_and_releases_port(self):
        h = Harness()
        self.assertTrue(h.controller.connect(PORT, BAUD))
        self.assertEqual(h.controller.state, c.CONNECTING)
        h.clear_events()
        self.assertTrue(h.controller.disconnect())
        self.assertEqual(h.controller.state, c.DISCONNECTING)
        self.assertTrue(h.pump_to_disconnected(max_seconds=12))
        self.assertIsNone(h.controller._serial)
        self.assertTrue(all(not x.is_open for x in h.handles))
        self.assertEqual(h.board.state, "normal")
        self.assertEqual(h.board.soft_reset_count, 1)
        self.assertNotIn(c.ACTIVE, h.states())


class HandshakeFailureTests(unittest.TestCase):
    def test_keymap_mismatch_refuses_keys_and_restores_ui(self):
        h = Harness()
        # Keep the role syntactically valid but different, so the READY parses
        # and the controller's firmware-source keymap check is what rejects it.
        h.board.ready_keymap_text = h.board.ready_keymap_text.replace("KEY43:digit1", "KEY43:digitx")
        self.assertTrue(h.controller.connect(PORT, BAUD))
        self.assertTrue(h.pump_to_disconnected(max_seconds=15))
        self.assertNotIn(c.ACTIVE, h.states())
        self.assertEqual(h.controller.state, c.DISCONNECTED)
        self.assertIsNone(h.controller.ready)
        self.assertIsNone(h.controller._serial)
        self.assertTrue(all(not x.is_open for x in h.handles))
        fails = h.sends("fail")
        self.assertTrue(any("does not match the firmware source" in x and "KEY43:digitx!=digit1" in x for x in fails), fails)
        self.assertEqual(h.board.soft_reset_count, 1)
        self.assertNotIn(b"\nD ", h.raw_tx())
        last = h.state_events()[-1]
        self.assertEqual(last.data["state"], c.DISCONNECTED)

    def test_script_runtime_failure_before_ready_restores_ui(self):
        h = Harness(script_fails=True)
        self.assertTrue(h.controller.connect(PORT, BAUD))
        self.assertTrue(h.pump_to_disconnected(max_seconds=15))
        self.assertNotIn(c.ACTIVE, h.states())
        self.assertIsNone(h.controller._serial)
        self.assertTrue(all(not x.is_open for x in h.handles))
        self.assertTrue(any("KG_FATAL stage=run error=simulated failure" == x for x in h.devices("error")), h.devices())
        self.assertTrue(any("Bridge script ended before KG_READY" in x for x in h.sends("fail")))
        self.assertEqual(h.board.soft_reset_count, 1)
        self.assertEqual(h.board.state, "normal")
        last = h.state_events()[-1]
        self.assertEqual(last.data["state"], c.DISCONNECTED)
        self.assertEqual(last.data["level"], "fail")
        # A later clean recovery resets the failure flag.
        h.clear_events()
        self.assertTrue(h.controller.recover(PORT, BAUD))
        self.assertTrue(h.pump_to_disconnected(max_seconds=12))
        self.assertEqual(h.state_events()[-1].data["level"], "ok")

    def test_missing_ready_times_out_then_restores_ui(self):
        h = Harness()
        h.board.emit_ready = False
        start = h.clock()
        self.assertTrue(h.controller.connect(PORT, BAUD))
        self.assertTrue(h.pump_to_disconnected(max_seconds=45))
        self.assertNotIn(c.ACTIVE, h.states())
        self.assertIsNone(h.controller._serial)
        self.assertTrue(all(not x.is_open for x in h.handles))
        self.assertTrue(any("Timed out after 25 s waiting for KG_READY" in x for x in h.sends("fail")), h.sends("fail"))
        self.assertGreaterEqual(h.clock() - start, 25.0)
        self.assertEqual(h.board.soft_reset_count, 1)
        self.assertEqual(h.board.state, "normal")

    def test_io_error_while_active_closes_port_and_tells_user_to_retry(self):
        h = Harness()
        self.assertTrue(h.connect())
        h.clear_events()
        h.board.usb_up = False  # simulate unplug / device disconnect
        h.board.state = "usb_down"
        h.clock.advance(0.02)
        h.controller.tick()
        self.assertEqual(h.controller.state, c.DISCONNECTED)
        self.assertIsNone(h.controller._serial)
        self.assertIsNone(h.controller.ready)
        self.assertTrue(all(not x.is_open for x in h.handles))
        self.assertTrue(any("Serial I/O error on COM4" in x for x in h.sends("fail")), h.sends("fail"))
        last = h.state_events()[-1]
        self.assertEqual(last.data["state"], c.DISCONNECTED)
        self.assertIn("Port released after a serial error", last.text)
        self.assertIn("click Connect to try again", last.text)
        self.assertEqual(last.data["level"], "fail")


class RecoverAndResetTests(unittest.TestCase):
    def test_recover_from_normal_ui_soft_reboots_and_observes_markers(self):
        h = Harness()
        h.clear_events()
        self.assertTrue(h.controller.recover(PORT, BAUD))
        self.assertEqual(h.controller.state, c.RECOVERING)
        self.assertTrue(h.pump_to_disconnected(max_seconds=12))
        self.assertEqual(h.board.soft_reset_count, 1)
        self.assertEqual(h.board.hard_reset_count, 0)
        self.assertEqual(h.board.state, "normal")
        self.assertTrue(all(not x.is_open for x in h.handles))
        self.assertIsNone(h.controller._serial)
        last = h.state_events()[-1]
        self.assertEqual(last.data["state"], c.DISCONNECTED)
        self.assertEqual(last.data["level"], "ok")
        self.assertTrue(last.text.startswith("Recovery complete - normal firmware UI observed"))
        self.assertTrue(any("Ctrl-C / Ctrl-B / Ctrl-D" in x for x in h.sends()))
        raw = h.raw_tx()
        self.assertIn(b"\x03\x02\x03", raw)
        self.assertIn(b"\x04", raw)

    def test_recover_rejected_while_active(self):
        h = Harness()
        self.assertTrue(h.connect())
        calls = len(h.factory_calls)
        self.assertFalse(h.controller.recover(PORT, BAUD))
        self.assertEqual(len(h.factory_calls), calls)
        self.assertIn("Recover UI is only available while disconnected. Wait for the current operation first.", h.sends("fail"))
        self.assertEqual(h.controller.state, c.ACTIVE)

    def test_hard_reset_reopens_usb_cdc_waits_for_boot_and_releases_port(self):
        h = Harness()
        self.assertTrue(h.controller.hard_reset(PORT, BAUD))
        self.assertEqual(h.controller.state, c.RECOVERING)
        self.assertTrue(pump_until(h.controller, h.clock, lambda: h.controller.state == c.DISCONNECTED, max_seconds=25))
        self.assertEqual(h.board.hard_reset_count, 1)
        self.assertEqual(h.board.soft_reset_count, 0)
        self.assertEqual(h.board.reopen_successes, 1)
        self.assertGreaterEqual(len(h.handles), 2)
        # open_attempts also counts factory calls that raise while USB CDC is
        # still re-enumerating; only successful handles are appended.
        self.assertGreaterEqual(h.board.open_attempts, len(h.handles))
        self.assertFalse(h.handles[0].is_open)
        self.assertTrue(all(not x.is_open for x in h.handles))
        self.assertIsNone(h.controller._serial)
        self.assertEqual(h.board.state, "normal")
        texts = h.sends()
        self.assertTrue(any("requesting machine.reset()" in e.text for e in h.state_events()))
        self.assertTrue(any("requesting hard reset via machine.reset()" in x for x in texts))
        self.assertTrue(any("Serial port reopened" in x for x in texts))
        self.assertTrue(any("Hard reset complete - normal firmware UI observed; serial port released." == e.text for e in h.state_events()))
        last = h.state_events()[-1]
        self.assertEqual(last.data["level"], "ok")
        self.assertIn(b"machine.reset()", h.raw_tx())

    def test_hard_reset_reopen_timeout_releases_handle_for_retry(self):
        h = Harness()
        h.board.reopen_delay = 9999.0
        self.assertTrue(h.controller.hard_reset(PORT, BAUD))
        start = h.clock()
        self.assertTrue(pump_until(h.controller, h.clock, lambda: h.controller.state == c.DISCONNECTED, max_seconds=25))
        self.assertEqual(h.board.hard_reset_count, 1)
        self.assertEqual(h.controller.state, c.DISCONNECTED)
        self.assertIsNone(h.controller._serial)
        self.assertTrue(all(not x.is_open for x in h.handles))
        self.assertGreaterEqual(h.clock() - start, 12.0)
        self.assertLess(h.clock() - start, 16.0)
        last = h.state_events()[-1]
        self.assertEqual(last.data["state"], c.DISCONNECTED)
        self.assertEqual(last.data["level"], "fail")
        self.assertIn("did not reopen within 12 s", last.text)
        self.assertIn("click Recover UI or Connect", last.text)
        # After the user reconnects the USB device, a retry succeeds.
        h.board.reopen_delay = 0.0
        h.board.usb_up = True
        h.board.state = "normal"
        self.assertTrue(h.controller.recover(PORT, BAUD))
        self.assertTrue(h.pump_to_disconnected(max_seconds=12))
        self.assertEqual(h.board.soft_reset_count, 1)


class ForceCloseTests(unittest.TestCase):
    def test_force_close_releases_port_and_emits_disconnected(self):
        h = Harness()
        self.assertTrue(h.connect())
        h.clear_events()
        h.controller.force_close()
        self.assertEqual(h.controller.state, c.DISCONNECTED)
        self.assertIsNone(h.controller._serial)
        self.assertTrue(all(not x.is_open for x in h.handles))
        self.assertEqual(h.controller._pending, {})
        self.assertIsNone(h.controller.ready)
        last = h.state_events()[-1]
        self.assertEqual(last.data["state"], c.DISCONNECTED)
        self.assertEqual(last.data["level"], "fail")
        self.assertIn("force-closed", last.text)
        self.assertIn("Reconnect", last.text)

    def test_broken_event_sink_never_breaks_cleanup(self):
        clock = FakeClock()
        board = FakeBoard(clock)
        calls = []

        def bad_sink(event):
            calls.append(event)
            raise RuntimeError("widget went away")

        ctl = c.SerialController(event_sink=bad_sink, serial_factory=board.make_factory(), clock=clock, expected_keymap=board.expected)
        self.assertTrue(ctl.connect(PORT, BAUD))
        self.assertTrue(pump_until(ctl, clock, lambda: ctl.state == c.ACTIVE, max_seconds=10))
        self.assertTrue(ctl.tap("ok"))
        clock.advance(0.02)
        ctl.tick()
        self.assertTrue(ctl.disconnect())
        self.assertTrue(pump_until(ctl, clock, lambda: ctl.state == c.DISCONNECTED, max_seconds=12))
        self.assertEqual(ctl.state, c.DISCONNECTED)
        self.assertIsNone(ctl._serial)
        self.assertTrue(calls)


class PhysicalKeyTransportTests(unittest.TestCase):
    """All 50 keys are sendable: 23 bound by role, 27 unbound as role=None."""

    def setUp(self):
        from board_keys.catalog import load_catalog
        self.catalog = load_catalog()
        self.unbound = [entry for entry in self.catalog.physical if not entry.bound]
        self.bound = list(self.catalog.specs)

    def test_every_unbound_key_taps_via_k_and_firmware_reports_ignored(self):
        self.assertEqual(len(self.unbound), 27)
        self.assertNotIn(8, {entry.key for entry in self.unbound})
        self.assertNotIn(14, {entry.key for entry in self.unbound})
        for entry in self.unbound:
            with self.subTest(key=entry.key):
                h = Harness()
                self.assertTrue(h.connect())
                h.clear_events()
                self.assertTrue(h.controller.tap_key(entry.key))
                h.controller.tick()
                self.assertEqual(h.controller.state, c.ACTIVE)
                self.assertIsNone(h.controller.held_key)
                self.assertIsNone(h.controller.held_role)
                tx = h.sends("tx")
                self.assertTrue(any(("TX   #%d  K down %s  role=none  UNBOUND" % (1, entry.key_name)) in x for x in tx), tx)
                self.assertTrue(any(("TX   #%d  K up %s  role=none  UNBOUND" % (2, entry.key_name)) in x for x in tx), tx)
                ok = h.sends("ok")
                self.assertTrue(any(x.startswith("ACK #1  OK  kdown  %s  role=none  UNBOUND  held=%s" % (entry.key_name, entry.key_name)) for x in ok), ok)
                self.assertTrue(any(x.startswith("ACK #2  OK  kup  %s  role=none  UNBOUND  held=none" % entry.key_name) for x in ok), ok)
                raw = h.raw_tx()
                self.assertIn(("K 1 down %s\nK 2 up %s\n" % (entry.key_name, entry.key_name)).encode("ascii"), raw)
                self.assertNotIn(b"D 1 ", raw)
                ignored = h.devices("ignored")
                self.assertEqual(ignored, ["HOME_KEY_IGNORED key=%s cell=%d role=none" % (entry.key_name, entry.cell)])
                self.assertEqual(h.devices("ui"), [])
                self.assertEqual(h.devices("error"), [])
                self.assertTrue(all("UNBOUND" in line for line in ok if "role=none" in line))
                self.assertTrue(h.controller.disconnect())
                self.assertTrue(h.pump_to_disconnected(max_seconds=15))
                self.assertTrue(all(not handle.is_open for handle in h.handles))
        # Each iteration is an independent fake board; no hardware was used.

    def test_every_bound_role_still_uses_d_u_and_real_ui_key(self):
        h = Harness()
        self.assertTrue(h.connect())
        mark = len(h.board.raw_host_bytes)
        h.clear_events()
        for spec in self.bound:
            with self.subTest(role=spec.role):
                self.assertTrue(h.controller.tap(spec.role))
                h.controller.tick()
                ui = h.devices("ui")
                self.assertTrue(any(x.startswith("UI_KEY key=%s role=%s " % (spec.key_name, spec.role)) for x in ui), ui)
        raw = h.raw_tx()[mark:]  # only commands sent after the handshake
        import re
        self.assertEqual(len(re.findall(rb"(?:^|[\r\n\x04])D \d+ ", raw)), 23)
        self.assertEqual(len(re.findall(rb"(?m)^U \d+ ", raw)), 23)
        self.assertNotIn(b"K ", raw)
        self.assertNotIn(b"role=none", raw)
        self.assertEqual(len(h.devices("ignored")), 0)
        self.assertEqual(len([x for x in h.devices("ui") if x.startswith("UI_KEY")]), 23)
        self.assertEqual(h.sends("fail"), [])
        self.assertEqual(h.controller._pending, {})

    def test_all_50_keys_exactly_once_without_local_errors(self):
        h = Harness()
        self.assertTrue(h.connect())
        mark = len(h.board.raw_host_bytes)
        h.clear_events()
        for entry in self.catalog.physical:
            if entry.bound:
                self.assertTrue(h.controller.tap(entry.role))
            else:
                self.assertTrue(h.controller.tap_key(entry.key))
            h.controller.tick()
        self.assertEqual(h.controller.state, c.ACTIVE)
        self.assertEqual(h.sends("fail"), [])
        ui_keys = sorted(int(x.split()[1].split("=")[1][3:]) for x in h.devices("ui") if x.startswith("UI_KEY"))
        ignored = sorted(int(x.split()[1].split("=")[1][3:]) for x in h.devices("ignored"))
        self.assertEqual(ui_keys, sorted(s.key for s in self.bound))
        self.assertEqual(ignored, sorted(e.key for e in self.unbound))
        self.assertEqual(len(h.devices("ui")), len(ui_keys) + len([x for x in h.devices("ui") if x.startswith("HOME_ACTION")]))
        self.assertEqual(sorted(ui_keys + ignored), [entry.key for entry in self.catalog.physical])
        self.assertEqual(h.controller._pending, {})
        self.assertIsNone(h.controller.held_role)
        self.assertIsNone(h.controller.held_key)
        raw = h.raw_tx()[mark:]  # only commands sent after the handshake
        import re
        self.assertEqual(len(re.findall(rb"(?:^|[\r\n\x04])D \d+ ", raw)), 23)
        self.assertEqual(len(re.findall(rb"(?m)^U \d+ ", raw)), 23)
        self.assertEqual(len(re.findall(rb"(?m)^K \d+ down ", raw)), 27)
        self.assertEqual(len(re.findall(rb"(?m)^K \d+ up ", raw)), 27)
        self.assertEqual(raw.count(b"KG_ACK"), 0)
        self.assertEqual(raw.count(b"HOME_KEY_IGNORED"), 0)
        self.assertEqual(len(h.devices("error")), 0)
        self.assertEqual(len(h.devices("ignored")), 27)
        self.assertEqual(len(ui_keys), 23)

    def test_page_roles_go_through_real_d_u_path_and_emit_ui_key(self):
        h = Harness()
        self.assertTrue(h.connect())
        h.clear_events()
        mark = len(h.board.raw_host_bytes)
        for key, role in ((8, "page_up"), (14, "page_down")):
            with self.subTest(role=role):
                self.assertEqual(h.controller.ready.by_key[key], role)
                self.assertTrue(h.controller.tap(role))
                h.controller.tick()
                self.assertTrue(any(x.startswith("TX   #") and x.endswith("  D " + role) for x in h.sends("tx")), h.sends("tx"))
                self.assertTrue(any(x.startswith("UI_KEY key=KEY%d role=%s " % (key, role)) for x in h.devices("ui")), h.devices("ui"))
        raw = bytes(h.board.raw_host_bytes[mark:])
        self.assertRegex(raw, rb"D \d+ page_up\nU \d+ page_up\n")
        self.assertRegex(raw, rb"D \d+ page_down\nU \d+ page_down\n")
        self.assertNotIn(b"K ", raw)
        self.assertEqual(h.sends("fail"), [])
        # The old physical-key API still refuses these newly bound keys.
        for key in (8, 14):
            self.assertFalse(h.controller.tap_key(key))
            self.assertFalse(h.controller.hold_key_down(key))
        self.assertTrue(any("is bound to role" in x for x in h.sends("fail")))
        self.assertIsNone(h.controller.held_role)
        self.assertIsNone(h.controller.held_key)

    def test_bound_key_refused_by_physical_api_without_sending(self):
        h = Harness()
        self.assertTrue(h.connect())
        h.clear_events()
        before = bytes(h.board.raw_host_bytes)
        writes = len(h.board.host_writes)
        for spec in self.bound:
            with self.subTest(role=spec.role):
                self.assertFalse(h.controller.tap_key(spec.key))
                self.assertFalse(h.controller.hold_key_down(spec.key))
        self.assertEqual(bytes(h.board.raw_host_bytes), before)
        self.assertEqual(len(h.board.host_writes), writes)
        self.assertTrue(any("is bound to role" in x for x in h.sends("fail")))
        self.assertTrue(any("use the role-based press" in x for x in h.sends("fail")))
        self.assertIsNone(h.controller.held_role)
        self.assertIsNone(h.controller.held_key)

    def test_unknown_or_invalid_physical_key_never_sends(self):
        h = Harness()
        self.assertTrue(h.connect())
        h.clear_events()
        before = len(h.board.host_writes)
        for bad in (1, 2, 53, 99, 0, -1, 1000, True, "7", None):
            with self.subTest(key=bad):
                self.assertFalse(h.controller.tap_key(bad))
                self.assertFalse(h.controller.hold_key_down(bad))
        self.assertEqual(len(h.board.host_writes), before)
        self.assertEqual(h.controller.state, c.ACTIVE)
        self.assertIsNone(h.controller.held_key)
        self.assertTrue(any("not a populated physical key" in x for x in h.sends("fail")))
        self.assertTrue(any("Invalid physical key number" in x for x in h.sends("fail")))

    def test_hold_unbound_optimistic_then_ack_then_release(self):
        h = Harness()
        self.assertTrue(h.connect())
        h.clear_events()
        self.assertTrue(h.controller.hold_key_down(7))
        self.assertEqual(h.controller.held_key, 7)
        self.assertIsNone(h.controller.held_role)
        h.controller.tick()
        self.assertEqual(h.controller.held_key, 7)
        ok = h.sends("ok")
        self.assertTrue(any(x.startswith("ACK #1  OK  kdown  KEY7  role=none  UNBOUND  held=KEY7") for x in ok), ok)
        # Single-held-slot guard applies across bound and unbound keys.
        self.assertFalse(h.controller.tap("ok"))
        self.assertFalse(h.controller.tap_key(8))
        self.assertFalse(h.controller.hold_down("ok"))
        self.assertFalse(h.controller.hold_key_down(8))
        self.assertFalse(h.controller.hold_key_down(7))
        self.assertEqual(h.controller.held_key, 7)
        self.assertIn(b"K 1 down KEY7\n", h.raw_tx())
        self.assertNotIn(b"K 2 down", h.raw_tx())
        self.assertTrue(h.controller.hold_up())
        self.assertIsNone(h.controller.held_key)
        h.controller.tick()
        self.assertTrue(any(x.startswith("ACK #2  OK  kup  KEY7  role=none  UNBOUND  held=none") for x in h.sends("ok")))
        self.assertTrue(any("TX   #2  K up KEY7  role=none  UNBOUND" in x for x in h.sends("tx")))
        self.assertIn(b"K 2 up KEY7\n", h.raw_tx())
        self.assertFalse(h.controller.hold_up())
        self.assertEqual(h.devices("ui"), [])
        self.assertEqual(h.devices("ignored"), ["HOME_KEY_IGNORED key=KEY7 cell=4 role=none"])

    def test_release_all_lifts_held_unbound_with_r(self):
        h = Harness()
        self.assertTrue(h.connect())
        h.clear_events()
        self.assertTrue(h.controller.hold_key_down(31))
        h.controller.tick()
        self.assertTrue(h.controller.release_all())
        self.assertIsNone(h.controller.held_key)
        h.controller.tick()
        self.assertTrue(any(x == "TX   #2  R" for x in h.sends("tx")))
        self.assertEqual("ACK #2  OK  release  released=KEY31  RTT 0 ms", h.sends("ok")[-1])
        self.assertEqual(h.controller.held_key, None)
        self.assertEqual(h.devices("ignored"), ["HOME_KEY_IGNORED key=KEY31 cell=28 role=none"])
        self.assertEqual(h.devices("ui"), [])

    def test_disconnect_while_holding_unbound_sends_kup_q_and_restores(self):
        h = Harness()
        self.assertTrue(h.connect())
        self.assertTrue(h.controller.hold_key_down(7))
        h.controller.tick()
        h.clear_events()
        self.assertTrue(h.controller.disconnect())
        self.assertTrue(h.pump_to_disconnected(max_seconds=15))
        self.assertEqual(h.board.state, "normal")
        self.assertEqual(h.board.soft_reset_count, 1)
        self.assertTrue(all(not x.is_open for x in h.handles))
        self.assertIsNone(h.controller.held_key)
        raw = h.raw_tx()
        self.assertIn(b"K 2 up KEY7\n", raw)
        self.assertRegex(raw, rb"\nK 2 up KEY7\nQ \d+\n")
        self.assertFalse(h.controller._pending)
        self.assertEqual(h.state_events()[-1].data["level"], "ok")
        self.assertIn("Disconnected - firmware UI restored; serial port released.", [e.text for e in h.state_events()])
        self.assertTrue(any("ACK #2  OK  kup  KEY7  role=none  UNBOUND  held=none" in x for x in h.sends("ok")), h.sends("ok"))

    def test_unbound_ack_timeout_clears_optimistic_hold_and_logs_unbound_tx(self):
        h = Harness()
        self.assertTrue(h.connect())
        original = h.board.bridge.handle_line

        def drop_physical(line):
            if line.startswith("K "):
                return {"events": [], "replies": [], "quit": False}
            return original(line)

        h.board.bridge.handle_line = drop_physical
        h.clear_events()
        self.assertTrue(h.controller.hold_key_down(7))
        self.assertEqual(h.controller.held_key, 7)
        h.tick(c.ACK_TIMEOUT + 0.1)
        self.assertIsNone(h.controller.held_key)
        fails = h.sends("fail")
        self.assertTrue(any(x.startswith("TIMEOUT  #") and "K down KEY7  role=none  UNBOUND" in x for x in fails), fails)
        self.assertTrue(any("Click Release all" in x for x in h.sends("info")))
        # Release is still available to clear any uncertain bridge state.
        self.assertTrue(h.controller.release_all())

    def test_ready_physical_mismatch_refuses_and_restores(self):
        h = Harness()
        h.board.physical_text = h.board.physical_text.replace("KEY7:4", "KEY7:99")
        self.assertTrue(h.controller.connect(PORT, BAUD))
        self.assertTrue(h.pump_to_disconnected(max_seconds=15))
        self.assertNotIn(c.ACTIVE, h.states())
        self.assertIsNone(h.controller.ready)
        self.assertIsNone(h.controller._serial)
        self.assertTrue(all(not x.is_open for x in h.handles))
        fails = h.sends("fail")
        self.assertTrue(any("physical key map does not match" in x and "KEY7:99!=4" in x for x in fails), fails)
        self.assertEqual(h.state_events()[-1].data["level"], "fail")


if __name__ == "__main__":
    unittest.main()
