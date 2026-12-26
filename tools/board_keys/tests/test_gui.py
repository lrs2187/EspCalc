"""Hardware-free PySide6 GUI tests: real Qt widgets + fake serial board.

Run with the isolated venv (PySide6 + pyserial).  QT_QPA_PLATFORM=offscreen is
set before importing Qt; no real serial port is opened.  Serial I/O is injected
through SerialController's serial_factory and port enumeration is a static list.
All protocol timing uses FakeClock; the QTimer is never started in these tests.
"""
from __future__ import annotations

import os
import re
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.path.isdir(r"C:\Windows\Fonts"):
    os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QFontInfo, QKeyEvent, QPainterPath
from PySide6.QtWidgets import QApplication, QComboBox, QPushButton, QWidget

from board_keys import gui, layout
from board_keys.controller import ACTIVE, CONNECTING, DISCONNECTED, DISCONNECTING, RECOVERING, Event, SerialController
from board_keys.tests.fake_board import FakeBoard, FakeClock

QT_KEYS = {keysym: code for code, keysym in gui.QT_HOTKEYS.items()}


class GuiHarness:
    """Owns a fake MCU, its fake serial handles and one hidden PySide6 window."""

    def __init__(self, ports=None, lister_error=None):
        self.qapp = QApplication.instance() or QApplication([])
        self.ports = list(ports) if ports is not None else [gui.PortOption("COM4", "Fake USB CDC (test)")]
        self.lister_error = lister_error
        self.clock = FakeClock()
        self.board = FakeBoard(self.clock)
        self.handles = []
        self.base_factory = self.board.make_factory()
        self.ctl = None

        def factory(port, baud):
            handle = self.base_factory(port, baud)
            self.handles.append(handle)
            return handle

        def controller_factory(sink, keymap, physical):
            self.ctl = SerialController(event_sink=sink, serial_factory=factory, clock=self.clock,
                                        expected_keymap=keymap, expected_physical=physical)
            return self.ctl

        def lister():
            if self.lister_error is not None:
                raise self.lister_error
            return list(self.ports)

        self.app = gui.BoardKeysApp(controller_factory=controller_factory, port_lister=lister,
                                    preferred_port="COM4", now=lambda: "12:34:56")

    # ------------------------------------------------------------- fake time/pumping
    def pump(self, seconds=0.08, step=0.02):
        for _ in range(max(1, int(round(seconds / step)))):
            self.clock.advance(step)
            self.app._pump()

    def drive_until(self, predicate, max_seconds=45.0, step=0.02):
        for _ in range(int(max_seconds / step)):
            if predicate():
                return True
            self.clock.advance(step)
            self.app._pump()
        return bool(predicate())

    def connect(self):
        self.app._on_connect()
        return self.drive_until(lambda: self.ctl.state == ACTIVE, max_seconds=20)

    def drive_close(self):
        for _ in range(5000):
            if self.app._closed:
                break
            self.clock.advance(0.02)
            self.app._pump()

    def cleanup(self):
        if self.app._closed:
            return
        try:
            if not self.app._closing:
                self.app._on_close()
            if not self.app._closed:
                self.drive_close()
        except Exception:
            pass
        finally:
            if not self.app._closed:
                try:
                    self.ctl.force_close()
                except Exception:
                    pass
                self.app._closed = True
                self.app.hide()

    # ------------------------------------------------------------------- interactions
    def click(self, key):
        """Click the real accessible QAbstractButton for KEYn."""
        self.app.keypad.buttons[key].click()

    def key(self, code, kind="press", autorepeat=False, modifiers=Qt.KeyboardModifier.NoModifier, widget=None):
        etype = QEvent.Type.KeyPress if kind == "press" else QEvent.Type.KeyRelease
        event = QKeyEvent(etype, code, modifiers, "", autorepeat)
        return self.app.eventFilter(widget if widget is not None else self.app.keypad, event)

    def hover(self, key, entered=True):
        self.app.keypad._hover_changed(layout.TILES_BY_KEY[key], entered)

    def fill(self, key):
        return self.app.keypad.tile_fill(layout.TILES_BY_KEY[key])

    def send_log(self):
        return self.app.send_log.toPlainText()

    def board_log(self):
        return self.app.board_log.toPlainText()

    def status_main(self):
        return self.app.status_main.text()

    def status_sub(self):
        return self.app.status_sub.text()

    def tone(self):
        return self.app.status_pill.property("tone")


class PortHelperTests(unittest.TestCase):
    def test_port_label_avoids_duplicate_description(self):
        self.assertEqual(gui.PortOption("COM4", "COM4").label, "COM4")
        self.assertEqual(gui.PortOption("COM4", "").label, "COM4")
        self.assertEqual(gui.PortOption("COM4", "USB Serial Device (COM4)").label, "COM4 — USB Serial Device (COM4)")

    def test_default_port_choice_prefers_com4_then_espressif_then_first(self):
        espressif = gui.PortOption("COM7", "USB JTAG/serial debug unit", "USB VID:PID=303A:1001 SER=XX")
        bluetooth = gui.PortOption("COM9", "Standard Serial over Bluetooth link", "BTHENUM\\{0000}")
        self.assertEqual(gui.choose_default_port([bluetooth, espressif], "COM4"), "COM7")
        self.assertEqual(gui.choose_default_port([gui.PortOption("COM4", "Something"), espressif], "COM4"), "COM4")
        self.assertEqual(gui.choose_default_port([bluetooth], "COM4"), "COM9")
        self.assertEqual(gui.choose_default_port([], "COM4"), "COM4")

    def test_rounded_paths_for_regular_key_and_tall_scroll_pill(self):
        plain = gui._rounded_path(QRectF(0, 0, 100, 80), 12)
        self.assertIsInstance(plain, QPainterPath)
        self.assertFalse(plain.isEmpty())
        self.assertAlmostEqual(plain.boundingRect().width(), 100.0, places=3)
        self.assertFalse(plain.contains(QPointF(1, 1)))       # rounded corner
        self.assertTrue(plain.contains(QPointF(50, 40)))
        top = gui._rounded_path(QRectF(0, 0, 100, 160), 12, "top")
        bottom = gui._rounded_path(QRectF(0, 0, 100, 160), 12, "bottom")
        self.assertTrue(top.contains(QPointF(1, 159)))       # square lower ends
        self.assertFalse(top.contains(QPointF(1, 0)))
        self.assertTrue(bottom.contains(QPointF(1, 1)))      # square upper ends
        self.assertFalse(bottom.contains(QPointF(1, 159)))


class GuiTestCase(unittest.TestCase):
    def harness(self, **kwargs):
        h = GuiHarness(**kwargs)
        self.addCleanup(h.cleanup)
        return h


class StartupAndPortTests(GuiTestCase):
    def test_startup_lists_ports_without_opening_serial_and_all_50_keys_are_clickable(self):
        h = self.harness()
        app = h.app
        self.assertEqual(app.windowTitle(), "EspCalc 串口按键工具")
        self.assertEqual(h.ctl.state, DISCONNECTED)
        self.assertEqual(h.board.open_attempts, 0)
        self.assertEqual(h.board.port_requests, [])
        self.assertEqual(h.handles, [])
        self.assertEqual(app._selected_port(), "COM4")
        self.assertEqual(app._selected_baud(), 115200)
        self.assertEqual(app.baud_combo.currentText(), "115200")
        self.assertEqual(h.status_main(), "未连接")
        self.assertEqual(h.tone(), "idle")
        self.assertEqual(app.status_dot.styleSheet(), "")
        self.assertTrue(app.btn_connect.isEnabled())
        self.assertTrue(app.btn_recover.isEnabled())
        self.assertTrue(app.btn_reset.isEnabled())
        self.assertFalse(app.btn_disconnect.isEnabled())
        self.assertFalse(app.btn_release.isEnabled())
        self.assertTrue(app.port_combo.isEnabled())
        self.assertTrue(app.baud_combo.isEnabled())
        self.assertEqual(h.send_log(), "")
        self.assertEqual(h.board_log(), "")
        self.assertIn("点按模式", app.hint_label.text())

        # All 50 physical keys are real, enabled, visible buttons with the same
        # active appearance. Unbound keys are NOT disabled or dimmed.
        self.assertEqual(len(app.keypad.buttons), 50)
        self.assertEqual(set(app.keypad.buttons), set(range(3, 53)))
        for key, button in app.keypad.buttons.items():
            tile = layout.TILES_BY_KEY[key]
            self.assertTrue(button.isEnabled(), key)
            self.assertFalse(button.isHidden(), key)
            self.assertGreaterEqual(button.width(), 40)
            self.assertGreaterEqual(button.height(), 30)
            self.assertIn(tile.key_name, button.accessibleName())
            self.assertIn(tile.key_name, button.toolTip())
            self.assertEqual(h.fill(key), gui.KEY_ACTIVE, key)
            if key in app._role_by_key:
                self.assertIn("绑定按键 %s" % app._role_by_key[key], button.accessibleName())
            else:
                self.assertIn("未绑定", button.accessibleName())
                self.assertIn("仍可点击", button.accessibleName())
        self.assertEqual(sum(1 for tile in layout.TILES if tile.key in app._role_by_key), 23)
        self.assertEqual(len(app.catalog.unbound), 27)
        self.assertEqual(app.keypad.accessibleName(), "EspCalc 实体键盘")
        self.assertIn("50 个可访问按键", app.keypad.accessibleDescription())
        self.assertIn("23 个绑定按键发送各自的固件角色", app.keypad.accessibleDescription())
        self.assertIn("27 个未绑定按键仍可点击", app.keypad.accessibleDescription())

        # KEY8/KEY14 are firmware-bound page keys even before the first connect.
        for key, role, caption in ((8, "page_up", "上一页"), (14, "page_down", "下一页")):
            with self.subTest(key=key, role=role):
                button = app.keypad.buttons[key]
                self.assertTrue(button.isEnabled())
                self.assertIn("KEY%d %s" % (key, caption), button.accessibleName())
                self.assertIn("绑定按键 %s" % role, button.accessibleName())
                self.assertNotIn("UNBOUND", button.accessibleName())
                self.assertIn("绑定角色：%s" % role, button.toolTip())
                self.assertNotIn("UNBOUND", button.toolTip())
                h.hover(key, True)
                hint = app.hint_label.text()
                self.assertIn("KEY%d" % key, hint)
                self.assertIn(role, hint)
                self.assertIn("快捷键 %s" % ("PageUp" if key == 8 else "PageDown"), hint)
                self.assertIn("D + U %s（绑定按键）" % role, hint)
                self.assertNotIn("UNBOUND", hint)
                self.assertEqual(h.fill(key), gui.KEY_HOVER)
                h.hover(key, False)

        # Clicking a bound OR unbound tile before connecting only logs a notice.
        h.click(10)
        h.click(7)
        h.click(8)
        h.click(14)
        h.pump(0.04)
        self.assertFalse(h.ctl.state == ACTIVE)
        self.assertEqual(h.board.open_attempts, 0)
        self.assertEqual(h.handles, [])
        self.assertIn("ok (KEY10) not sent: not connected", h.send_log())
        self.assertIn("KEY7 (菜单, UNBOUND) not sent: not connected", h.send_log())
        self.assertIn("page_up (KEY8) not sent: not connected", h.send_log())
        self.assertIn("page_down (KEY14) not sent: not connected", h.send_log())
        self.assertNotIn("KEY8 (菜单, UNBOUND)", h.send_log())
        self.assertIn("尚未连接", app.hint_label.text())
        self.assertTrue(app.btn_connect.isEnabled())

    def test_refresh_preserves_listed_selection_and_reselects_when_missing(self):
        h = self.harness(ports=[gui.PortOption("COM9", "USB Serial", "USB VID:PID=303A:1001"),
                                 gui.PortOption("COM3", "Comms Port")])
        app = h.app
        self.assertEqual(app._selected_port(), "COM9")  # Espressif port beats preferred COM4 when absent
        self.assertIn("COM9 — USB Serial", app.port_combo.currentText())
        label3 = next(label for label, dev in app._port_labels.items() if dev == "COM3")
        app.port_combo.setCurrentText(label3)
        self.assertEqual(app._selected_port(), "COM3")
        app.refresh_ports(keep_selection=True)
        self.assertEqual(app._selected_port(), "COM3")
        h.ports[:] = [gui.PortOption("COM8", "USB Serial", "USB VID:PID=303A:1001")]
        app._on_refresh()
        self.assertEqual(app._selected_port(), "COM3")
        self.assertEqual(app.port_combo.currentText(), "COM3（未列出）")
        app.refresh_ports(keep_selection=False)
        self.assertEqual(app._selected_port(), "COM8")
        self.assertEqual(app._selected_baud(), 115200)
        self.assertEqual(h.board.open_attempts, 0)
        self.assertEqual(h.handles, [])

    def test_port_listing_error_is_visible_and_leaves_a_usable_fallback(self):
        h = self.harness(lister_error=gui.PortListingError("access denied (fake)"))
        app = h.app
        self.assertIn("Could not list serial ports: access denied (fake)", h.send_log())
        self.assertIn("--port COMx", h.send_log())
        self.assertEqual(app._selected_port(), "COM4")
        self.assertEqual(app.port_combo.currentText(), "COM4（未列出）")
        self.assertTrue(app.btn_connect.isEnabled())
        self.assertTrue(app.btn_refresh.isEnabled())
        self.assertEqual(h.status_main(), "未连接")
        self.assertEqual(h.board.open_attempts, 0)


class ActiveSessionTests(GuiTestCase):
    def test_connect_updates_controls_status_and_both_logs_for_protocol_v2(self):
        h = self.harness()
        app = h.app
        self.assertTrue(h.connect())
        self.assertEqual(h.ctl.state, ACTIVE)
        self.assertEqual(h.board.port_requests, [("COM4", 115200)])
        self.assertEqual(len(h.handles), 1)
        self.assertTrue(h.handles[0].is_open)
        self.assertEqual(h.status_main(), "已连接 · 桥接运行中")
        self.assertEqual(h.tone(), "ok")
        self.assertEqual(app.status_dot.styleSheet(), "")
        self.assertIn("COM4 @ 115200 波特率", h.status_sub())
        self.assertIn("RTT", h.status_sub())
        self.assertFalse(app.btn_connect.isEnabled())
        self.assertTrue(app.btn_disconnect.isEnabled())
        self.assertEqual(app.btn_disconnect.text(), "断开")
        self.assertFalse(app.btn_recover.isEnabled())
        self.assertFalse(app.btn_reset.isEnabled())
        self.assertFalse(app.btn_refresh.isEnabled())
        self.assertTrue(app.btn_release.isEnabled())
        self.assertFalse(app.port_combo.isEnabled())
        self.assertFalse(app.baud_combo.isEnabled())
        # A stray programmatic click cannot take a second port while active.
        app._on_connect()
        self.assertEqual(len(h.handles), 1)
        self.assertEqual(len(h.board.port_requests), 1)
        self.assertIn("KG_READY v=2 input=poll keys=23", h.board_log())
        self.assertIn("KEY8:page_up", h.board_log())
        self.assertIn("KEY14:page_down", h.board_log())
        self.assertIn("physical=KEY3:0", h.board_log())
        self.assertIn("HOME_KEYBOARD READY", h.board_log())
        self.assertIn("Bridge READY: protocol v2, input=poll, 23 roles verified against firmware.", h.send_log())
        self.assertIn("Bridge physical map: 50 populated keys, 23 bound roles, 27 UNBOUND role=None keys.", h.send_log())
        self.assertIn("Connected - bridge active on COM4 @ 115200 baud", h.send_log())

    def test_tap_bound_key_sends_role_down_up_and_shows_ack_rtt_and_ui_echo(self):
        h = self.harness()
        self.assertTrue(h.connect())
        mark = len(h.board.raw_host_bytes)
        h.click(43)  # KEY43, digit1
        h.pump(0.10)
        send, board = h.send_log(), h.board_log()
        raw = bytes(h.board.raw_host_bytes[mark:])
        self.assertTrue(raw.startswith(b"D 1 digit1\nU 2 digit1\n"), raw[:80])
        self.assertRegex(raw.split(b"U 2 digit1\n", 1)[1], rb"^(P \d+\n)*$")
        self.assertRegex(send, r"TX   #1  D digit1")
        self.assertRegex(send, r"TX   #2  U digit1")
        self.assertRegex(send, r"ACK #1  OK  down  digit1.*RTT \d+ ms")
        self.assertRegex(send, r"ACK #2  OK  up  digit1.*RTT \d+ ms")
        self.assertIn("UI_KEY key=KEY43 role=digit1 logical=digit1", board)
        self.assertIsNone(h.ctl.held_role)
        self.assertIsNone(h.ctl.held_key)
        self.assertIsNone(h.board.bridge.held)
        self.assertIn("已按住：无", h.app.held_label.text())
        self.assertIn("D/U 角色路径", h.app.hint_label.text())

    def test_every_one_of_the_23_bound_keys_is_clickable_acknowledged_and_reaches_ui(self):
        h = self.harness()
        self.assertTrue(h.connect())
        app = h.app
        self.assertEqual(len(app.catalog.specs), 23)
        self.assertEqual({spec.role for spec in app.catalog.specs if spec.key in (8, 14)}, {"page_up", "page_down"})
        for spec in app.catalog.specs:
            h.click(spec.key)
            h.pump(0.08)
            send, board = h.send_log(), h.board_log()
            self.assertIn("OK  down  %s" % spec.role, send, spec.key)
            self.assertIn("OK  up  %s" % spec.role, send, spec.key)
            self.assertIn("UI_KEY key=KEY%d role=%s " % (spec.key, spec.role), board, spec.key)
            self.assertIsNone(h.board.bridge.held, spec.key)
            self.assertIsNone(h.ctl.held_role, spec.key)
            self.assertIn("%s (%s)" % (spec.role, spec.key_name), app.hint_label.text())
            if spec.key in (8, 14):
                self.assertIn("D/U 角色路径", app.hint_label.text())
        self.assertRegex(h.send_log(), r"TX\s+#\d+\s+D page_up")
        self.assertRegex(h.send_log(), r"TX\s+#\d+\s+D page_down")
        self.assertRegex(h.send_log(), r"ACK #\d+  OK  down  page_up")
        self.assertRegex(h.send_log(), r"ACK #\d+  OK  down  page_down")
        self.assertEqual(len(re.findall(r"TX   #\d+  D ", h.send_log())), 23)
        self.assertEqual(len(re.findall(r"TX   #\d+  U ", h.send_log())), 23)
        self.assertEqual(len(re.findall(r"ACK #\d+  OK  down ", h.send_log())), 23)
        self.assertEqual(len(re.findall(r"ACK #\d+  OK  up ", h.send_log())), 23)
        self.assertEqual(h.board_log().count("UI_KEY "), 23)
        self.assertIn("UI_KEY key=KEY8 role=page_up ", h.board_log())
        self.assertIn("UI_KEY key=KEY14 role=page_down ", h.board_log())
        self.assertEqual(h.board_log().count("HOME_KEY_IGNORED "), 0)
        self.assertNotIn("kdown", h.send_log())
        self.assertNotIn("kup", h.send_log())
        self.assertNotIn("role=none", h.send_log())

    def test_every_one_of_the_27_unbound_keys_is_clickable_and_reports_sent_but_ignored(self):
        h = self.harness()
        self.assertTrue(h.connect())
        app = h.app
        unbound = app.catalog.unbound
        self.assertEqual(len(unbound), 27)
        self.assertEqual({p.key for p in unbound}, {7, 13, 41, 42, 46, 47, 49, 50, 51} | set(range(15, 33)))
        self.assertNotIn(8, {p.key for p in unbound})
        self.assertNotIn(14, {p.key for p in unbound})
        self.assertEqual([p.key for p in unbound], [tile.key for tile in layout.TILES if tile.key not in app._role_by_key])
        mark = len(h.board.raw_host_bytes)
        for physical in unbound:
            button = app.keypad.buttons[physical.key]
            self.assertTrue(button.isEnabled(), physical.key)
            self.assertIn("仍可点击", button.accessibleName())
            self.assertIn("固件角色：无（未绑定）", button.toolTip())
            self.assertIn("HOME_KEY_IGNORED", button.toolTip())
            h.click(physical.key)
            h.pump(0.08)
            send = h.send_log()
            self.assertIn("TX   #", send)
            self.assertIn("K down KEY%d  role=none  UNBOUND" % physical.key, send)
            self.assertIn("K up KEY%d  role=none  UNBOUND" % physical.key, send)
            self.assertRegex(send, r"ACK #\d+  OK  kdown  KEY%d  role=none  UNBOUND  held=KEY%d" % (physical.key, physical.key))
            self.assertIn("ACK #", send)
            self.assertIn("HOME_KEY_IGNORED key=KEY%d cell=%d role=none" % (physical.key, physical.cell), h.board_log())
            self.assertIn("UNBOUND  KEY%d was delivered to the firmware with role=None; firmware echoed HOME_KEY_IGNORED." % physical.key, send)
            self.assertIn("No UI_KEY and no UI action (expected).", send)
            self.assertIsNone(h.board.bridge.held)
            self.assertIsNone(h.ctl.held_key)
            self.assertIsNone(h.ctl.held_role)
            self.assertIn("已按住：无", app.held_label.text())
        raw = bytes(h.board.raw_host_bytes[mark:])
        for physical in unbound:
            self.assertRegex(raw, rb"K \d+ down KEY" + str(physical.key).encode() +
                             rb"\nK \d+ up KEY" + str(physical.key).encode() + rb"\n")
        self.assertEqual(len(re.findall(r"TX   #\d+  K down ", h.send_log())), 27)
        self.assertEqual(len(re.findall(r"TX   #\d+  K up ", h.send_log())), 27)
        self.assertEqual(h.board_log().count("HOME_KEY_IGNORED "), 27)
        self.assertEqual(h.board_log().count("UI_KEY "), 0)
        self.assertNotIn("HOME_ACTION", h.board_log())
        self.assertEqual(h.send_log().count("was delivered to the firmware"), 27)
        self.assertNotIn("HOME_KEY_IGNORED key=KEY8 ", h.board_log())
        self.assertNotIn("HOME_KEY_IGNORED key=KEY14 ", h.board_log())
        self.assertIn("未绑定", app.hint_label.text())
        self.assertIn("不会触发界面动作", app.hint_label.text())

    def test_rapid_six_click_pinyin_sequence_stays_accepted_when_acks_interleave(self):
        h = self.harness()
        self.assertTrue(h.connect())
        # Deliver one device line per tick. The first click's down ACK then
        # arrives before its up ACK, exactly as on the real slow-render board.
        h.board.output_lines_per_read = 1
        h.board.to_host.clear()
        before = h.send_log()
        # Real physical KEYs: 4,4,8,6,6,6 (digit4,digit4,digit8,digit6,digit6,digit6).
        for key in (38, 38, 34, 40, 40, 40):
            h.click(key)
            h.pump(0.02, step=0.02)  # receive at most the next queued device line
        h.pump(1.0)
        self.assertNotIn("Tap ignored", h.send_log())
        self.assertEqual(h.ctl.state, ACTIVE)
        self.assertIsNone(h.ctl.held_role)
        self.assertIsNone(h.ctl.held_key)
        self.assertIsNone(h.board.bridge.held)
        sent = h.send_log()[len(before):]
        downs = re.findall(r"TX\s+#\d+\s+D\s+(\w+)", sent)
        self.assertEqual(downs, ["digit4", "digit4", "digit8", "digit6", "digit6", "digit6"], sent)
        ups = re.findall(r"TX\s+#\d+\s+U\s+(\w+)", sent)
        self.assertEqual(ups, ["digit4", "digit4", "digit8", "digit6", "digit6", "digit6"], sent)
        self.assertEqual(h.board_log().count("UI_KEY key="), 6, h.board_log())
        self.assertIn("role=digit8 logical=digit8", h.board_log())
        self.assertIn("role=digit6 logical=digit6", h.board_log())
        self.assertRegex(h.send_log(), r"ACK #\d+  OK  up  digit6  held=none")
    def test_pointer_hover_leave_and_bound_hold_lifecycle(self):
        h = self.harness()
        app = h.app
        self.assertTrue(h.connect())
        h.hover(10, True)
        hint = app.hint_label.text()
        self.assertIn("KEY10", hint)
        self.assertIn("ok", hint)
        self.assertIn("D + U ok", hint)
        self.assertEqual(h.fill(10), gui.KEY_HOVER)
        self.assertEqual(app.keypad._hovered_key, 10)
        h.hover(10, False)
        self.assertEqual(h.fill(10), gui.KEY_ACTIVE)
        self.assertEqual(app.hint_label.text(), app._default_hint())

        h.hover(41, True)  # unbound × key: still gets a clear clickable hint
        hint = app.hint_label.text()
        self.assertIn("KEY41", hint)
        self.assertIn("未绑定（role=None）", hint)
        self.assertIn("HOME_KEY_IGNORED", hint)
        self.assertIn("·  ×", hint)
        self.assertEqual(h.fill(41), gui.KEY_HOVER)
        h.hover(41, False)

        app.set_mode("hold")
        self.assertEqual(app.mode, "hold")
        self.assertIn("按住模式", app.hint_label.text())
        self.assertTrue(app.btn_mode_hold.isChecked())
        self.assertFalse(app.btn_mode_tap.isChecked())
        button = app.keypad.buttons[3]  # KEY3, shift
        button.pressed.emit()
        button.setDown(True)
        h.pump(0.08)
        self.assertEqual(h.ctl.held_role, "shift")
        self.assertEqual(h.board.bridge.held, "shift")
        self.assertEqual(app.held_label.text(), "已按住：shift")
        self.assertEqual(h.fill(3), gui.KEY_PRESSED)
        self.assertIn("OK  down  shift  held=shift", h.send_log())
        self.assertTrue(app.btn_release.isEnabled())
        button.setDown(False)
        button.released.emit()
        h.pump(0.08)
        self.assertIsNone(h.ctl.held_role)
        self.assertIsNone(h.board.bridge.held)
        self.assertEqual(app.held_label.text(), "已按住：无")
        self.assertEqual(h.fill(3), gui.KEY_ACTIVE)
        self.assertRegex(h.send_log(), r"ACK #\d+  OK  up  shift  held=none")
        self.assertIn(b"D 1 shift\nU 2 shift\n", bytes(h.board.raw_host_bytes))
        self.assertEqual(len(re.findall(r"TX   #\d+  D ", h.send_log())), 1)
        self.assertEqual(len(re.findall(r"TX   #\d+  U ", h.send_log())), 1)
        # The fake firmware echoes UI_KEY for the down event; its real loop
        # ignores non-down events, so the hold produces exactly one line.
        self.assertEqual(h.board_log().count("UI_KEY "), 1)
        self.assertIn("UI_KEY key=KEY3 role=shift", h.board_log())

    def test_unbound_hold_sends_kdown_then_kup_reports_ignored_and_releases_cleanly(self):
        h = self.harness()
        app = h.app
        self.assertTrue(h.connect())
        app.set_mode("hold")
        button = app.keypad.buttons[7]  # menu key KEY7, role omitted from physical map
        button.pressed.emit()
        button.setDown(1)
        h.pump(0.08)
        self.assertEqual(h.ctl.held_key, 7)
        self.assertIsNone(h.ctl.held_role)
        self.assertEqual(h.board.bridge.held, "KEY7")
        self.assertEqual(app.held_label.text(), "已按住：KEY7")
        self.assertEqual(h.fill(7), gui.KEY_PRESSED)
        self.assertIn("TX   #1  K down KEY7  role=none  UNBOUND", h.send_log())
        self.assertRegex(h.send_log(), r"ACK #1  OK  kdown  KEY7  role=none  UNBOUND  held=KEY7")
        self.assertIn("HOME_KEY_IGNORED key=KEY7 cell=4 role=none", h.board_log())
        self.assertNotIn("UI_KEY ", h.board_log())
        # Repeated press while down is rejected by controller; no second K down.
        app._on_tile_pressed(layout.TILES_BY_KEY[7], "pointer")
        h.pump(0.04)
        self.assertEqual(h.send_log().count("TX   #"), 1)
        button.setDown(0)
        button.released.emit()
        h.pump(0.08)
        self.assertIsNone(h.ctl.held_key)
        self.assertIsNone(h.board.bridge.held)
        self.assertEqual(app.held_label.text(), "已按住：无")
        self.assertEqual(h.fill(7), gui.KEY_ACTIVE)
        self.assertIn("TX   #2  K up KEY7  role=none  UNBOUND", h.send_log())
        self.assertRegex(h.send_log(), r"ACK #\d+  OK  kup  KEY7  role=none  UNBOUND  held=none")
        self.assertEqual(h.send_log().count("TX   #"), 2)
        self.assertEqual(h.board_log().count("UI_KEY "), 0)
        self.assertNotIn("HOME_ACTION", h.board_log())

    def test_hold_hotkey_ignores_auto_repeat_and_release_all_lifts_it(self):
        h = self.harness()
        app = h.app
        self.assertTrue(h.connect())
        app.set_mode("hold")
        self.assertTrue(h.key(Qt.Key.Key_5, autorepeat=False))
        h.pump(0.08)
        self.assertEqual(h.board.bridge.held, "digit5")
        self.assertEqual(app.held_label.text(), "已按住：digit5")
        self.assertEqual(len(re.findall(r"TX   #\d+  D ", h.send_log())), 1)
        # Auto-repeat while the key stays physically down must not queue another tap.
        self.assertTrue(h.key(Qt.Key.Key_5, autorepeat=True))
        h.pump(0.08)
        self.assertEqual(len(re.findall(r"TX   #\d+  D ", h.send_log())), 1)
        self.assertEqual(len(re.findall(r"TX   #\d+  K down ", h.send_log())), 0)
        self.assertEqual(h.board.bridge.held, "digit5")
        self.assertTrue(h.key(Qt.Key.Key_5, "release"))
        h.pump(0.08)
        self.assertIsNone(h.board.bridge.held)
        self.assertIsNone(h.ctl.held_role)
        self.assertRegex(h.send_log(), r"ACK #\d+  OK  up  digit5  held=none")

        self.assertTrue(h.key(Qt.Key.Key_A))
        h.pump(0.08)
        self.assertEqual(h.board.bridge.held, "alpha")
        self.assertEqual(h.fill(4), gui.KEY_PRESSED)
        self.assertEqual(app.held_label.text(), "已按住：alpha")
        app._on_release_all()
        h.pump(0.08)
        self.assertIsNone(h.board.bridge.held)
        self.assertIsNone(h.ctl.held_role)
        self.assertEqual(app.held_label.text(), "已按住：无")
        self.assertEqual(h.fill(4), gui.KEY_ACTIVE)
        self.assertIn("OK  release  released=alpha", h.send_log())
        # A real release after Release all is harmless.
        self.assertTrue(h.key(Qt.Key.Key_A, "release"))
        h.pump(0.04)
        self.assertIsNone(h.board.bridge.held)

    def test_every_hotkey_maps_to_a_real_role_and_input_widgets_are_excluded(self):
        h = self.harness()
        app = h.app
        self.assertTrue(h.connect())
        self.assertEqual(len(layout.HOTKEYS), 24)
        for keysym, role in layout.HOTKEYS.items():
            code = QT_KEYS.get(keysym)
            self.assertIsNotNone(code, keysym)
            before_ui = h.board_log().count("UI_KEY ")
            self.assertTrue(h.key(code), keysym)
            h.pump(0.08)
            self.assertTrue(h.key(code, "release"), keysym)
            self.assertGreater(h.board_log().count("UI_KEY "), before_ui, keysym)
            self.assertIn("role=%s " % role, h.board_log().split("UI_KEY ")[-1])
            self.assertIsNone(h.board.bridge.held, keysym)
        self.assertEqual(len(re.findall(r"TX   #\d+  D ", h.send_log())), 24)
        self.assertEqual(len(re.findall(r"ACK #\d+  OK  down ", h.send_log())), 24)

        before_tx = len(re.findall(r"TX   #\d+  ", h.send_log()))
        for widget in (app.board_log, app.send_log, app.port_combo):
            self.assertFalse(h.key(Qt.Key.Key_7, widget=widget), widget)
            self.assertFalse(h.key(Qt.Key.Key_7, "release", widget=widget), widget)
        # Ctrl/Alt/Meta modified keys are never captured as plain shortcuts.
        self.assertFalse(h.key(Qt.Key.Key_7, modifiers=Qt.KeyboardModifier.ControlModifier))
        self.assertFalse(h.key(Qt.Key.Key_7, modifiers=Qt.KeyboardModifier.AltModifier))
        h.pump(0.08)
        self.assertEqual(len(re.findall(r"TX   #\d+  ", h.send_log())), before_tx)
        self.assertIsNone(h.board.bridge.held)

    def test_mode_switch_and_focus_loss_release_held_keys(self):
        h = self.harness()
        app = h.app
        self.assertTrue(h.connect())
        app.set_mode("hold")
        app._on_tile_pressed(layout.TILES_BY_KEY[44], "pointer")  # KEY44 digit2
        h.pump(0.08)
        self.assertEqual(h.board.bridge.held, "digit2")
        self.assertEqual(app.held_label.text(), "已按住：digit2")
        app.set_mode("tap")
        h.pump(0.08)
        self.assertIsNone(h.board.bridge.held)
        self.assertIsNone(h.ctl.held_role)
        self.assertIn("OK  release  released=digit2", h.send_log())
        self.assertIn("点按模式", app.hint_label.text())
        self.assertEqual(app.held_label.text(), "已按住：无")

        app.set_mode("hold")
        app._on_tile_pressed(layout.TILES_BY_KEY[45], "pointer")  # digit3
        h.pump(0.08)
        self.assertEqual(h.board.bridge.held, "digit3")
        app._on_focus_out()
        h.pump(0.08)
        self.assertIsNone(h.board.bridge.held)
        self.assertIsNone(h.ctl.held_role)
        self.assertEqual(app.held_label.text(), "已按住：无")
        self.assertIn("OK  release  released=digit3", h.send_log())

        # Unbound hold is also released on focus loss (K up).
        before_ui = h.board_log().count("UI_KEY ")
        app._on_tile_pressed(layout.TILES_BY_KEY[15], "pointer")  # unbound blank physical key
        h.pump(0.08)
        self.assertEqual(h.board.bridge.held, "KEY15")
        self.assertEqual(app.held_label.text(), "已按住：KEY15")
        app._on_focus_out()
        h.pump(0.08)
        self.assertIsNone(h.board.bridge.held)
        self.assertIsNone(h.ctl.held_key)
        self.assertEqual(app.held_label.text(), "已按住：无")
        # Focus loss uses the protocol's single safe Release-all command R,
        # which lifts whichever token (role or physical KEYn) the bridge holds.
        self.assertIn("TX   #7  R", h.send_log())
        self.assertIn("OK  release  released=KEY15", h.send_log())
        self.assertEqual(h.board_log().count("UI_KEY "), before_ui)
        self.assertNotIn("UI_KEY key=KEY15", h.board_log())

        self.assertTrue(h.key(Qt.Key.Key_S))
        h.pump(0.08)
        self.assertEqual(h.board.bridge.held, "shift")
        app._on_focus_out()
        h.pump(0.08)
        self.assertIsNone(h.board.bridge.held)
        self.assertIsNone(app._hotkey_held_key)
        self.assertIn("OK  release  released=shift", h.send_log())

    def test_clear_buttons_only_clear_logs_while_session_stays_active(self):
        h = self.harness()
        app = h.app
        self.assertTrue(h.connect())
        h.click(43)
        h.pump(0.08)
        self.assertNotEqual(h.board_log(), "")
        self.assertNotEqual(h.send_log(), "")
        app._on_clear_board()
        self.assertEqual(h.board_log(), "")
        self.assertNotEqual(h.send_log(), "")
        app._on_clear_send()
        self.assertEqual(h.send_log(), "")
        self.assertEqual(h.ctl.state, ACTIVE)
        self.assertTrue(h.handles[0].is_open)
        h.click(44)  # digit2
        h.pump(0.08)
        self.assertIn("UI_KEY key=KEY44 role=digit2", h.board_log())
        self.assertIn("ACK #", h.send_log())


class ShutdownTests(GuiTestCase):
    def test_disconnect_releases_held_key_restores_firmware_ui_and_frees_port(self):
        h = self.harness()
        app = h.app
        self.assertTrue(h.connect())
        app.set_mode("hold")
        app._on_tile_pressed(layout.TILES_BY_KEY[3], "pointer")
        h.pump(0.08)
        self.assertEqual(h.board.bridge.held, "shift")
        app._on_disconnect()
        self.assertEqual(h.ctl.state, DISCONNECTING)
        self.assertEqual(h.status_main(), "正在断开 · 恢复界面")
        self.assertEqual(h.tone(), "warn")
        self.assertFalse(app.btn_disconnect.isEnabled())
        self.assertFalse(app.btn_connect.isEnabled())
        self.assertTrue(h.drive_until(lambda: h.ctl.state == DISCONNECTED, max_seconds=45))
        app._sync_controls()
        send = h.send_log()
        self.assertRegex(send, r"TX   #\d+  U shift")
        self.assertRegex(send, r"TX   #\d+  Q")
        self.assertEqual(h.board.soft_reset_count, 1)
        self.assertEqual(h.board.state, "normal")
        self.assertIsNone(h.board.bridge.held)
        self.assertIsNone(h.ctl.held_role)
        self.assertEqual(len(h.handles), 1)
        self.assertFalse(h.handles[0].is_open)
        self.assertEqual(h.handles[0].closed_calls, 1)
        self.assertEqual(h.board.open_attempts, 1)
        self.assertEqual(h.status_main(), "已断开 · 界面已恢复")
        self.assertEqual(h.tone(), "ok")
        self.assertEqual(app.status_dot.styleSheet(), "")
        self.assertIn("串口已释放且可用", h.status_sub())
        self.assertIn("Disconnected - firmware UI restored; serial port released.", send)
        self.assertTrue(app.btn_connect.isEnabled())
        self.assertTrue(app.btn_recover.isEnabled())
        self.assertTrue(app.btn_reset.isEnabled())
        self.assertFalse(app.btn_disconnect.isEnabled())
        self.assertTrue(app.btn_refresh.isEnabled())
        self.assertTrue(app.port_combo.isEnabled())
        self.assertTrue(app.baud_combo.isEnabled())
        self.assertIn("MPY: soft reboot", h.board_log())

    def test_disconnect_releases_unbound_hold_with_kup_quit(self):
        h = self.harness()
        app = h.app
        self.assertTrue(h.connect())
        app.set_mode("hold")
        app._on_tile_pressed(layout.TILES_BY_KEY[13], "pointer")  # settings gear, unbound
        h.pump(0.08)
        self.assertEqual(h.board.bridge.held, "KEY13")
        app._on_disconnect()
        self.assertTrue(h.drive_until(lambda: h.ctl.state == DISCONNECTED, max_seconds=45))
        app._sync_controls()
        send = h.send_log()
        self.assertRegex(send, r"TX   #\d+  K up KEY13  role=none  UNBOUND")
        self.assertRegex(send, r"TX   #\d+  Q")
        self.assertEqual(h.board.soft_reset_count, 1)
        self.assertIsNone(h.board.bridge.held)
        self.assertIsNone(h.ctl.held_key)
        self.assertFalse(h.handles[0].is_open)
        self.assertEqual(h.tone(), "ok")
        self.assertIn("OK  quit", send)
        self.assertIn("Disconnected - firmware UI restored; serial port released.", send)

    def test_window_close_restores_ui_frees_port_and_hides_window(self):
        h = self.harness()
        app = h.app
        self.assertTrue(h.connect())
        app.set_mode("hold")
        app._on_tile_pressed(layout.TILES_BY_KEY[3], "pointer")
        h.pump(0.08)
        self.assertEqual(h.board.bridge.held, "shift")
        app._on_close()
        self.assertTrue(app._closing)
        self.assertFalse(app._closed)
        self.assertIn("正在关闭", h.status_main())
        self.assertIn("正在释放串口", h.status_main())
        h.drive_close()
        self.assertTrue(app._closed)
        self.assertEqual(h.ctl.state, DISCONNECTED)
        self.assertEqual(h.board.soft_reset_count, 1)
        self.assertEqual(h.board.state, "normal")
        self.assertIsNone(h.board.bridge.held)
        self.assertEqual(len(h.handles), 1)
        self.assertFalse(h.handles[0].is_open)
        self.assertEqual(h.handles[0].closed_calls, 1)
        self.assertEqual(h.board.open_attempts, 1)
        self.assertFalse(app.isVisible())
        self.assertIn("Disconnected - firmware UI restored; serial port released.", h.send_log())

    def test_close_deadline_force_closes_handle_and_reports_watchdog_fallback(self):
        h = self.harness()
        self.assertTrue(h.connect())
        with mock.patch.object(gui, "CLOSE_GRACE_SECONDS", -1.0):
            h.app._on_close()
            h.app._pump()
        self.assertTrue(h.app._closed)
        self.assertFalse(h.handles[0].is_open)
        self.assertGreaterEqual(h.handles[0].closed_calls, 1)
        self.assertEqual(len(h.handles), 1)
        self.assertEqual(h.ctl.state, DISCONNECTED)
        self.assertIn("Close deadline reached; force-closing the serial port", h.send_log())

    def test_close_while_never_connected_releases_immediately_without_opening(self):
        h = self.harness()
        h.app._on_close()
        self.assertTrue(h.app._closed)
        self.assertEqual(h.handles, [])
        self.assertEqual(h.board.open_attempts, 0)
        self.assertEqual(h.ctl.state, DISCONNECTED)


class FailureAndRecoveryTests(GuiTestCase):
    def test_connect_failure_reports_attention_then_connect_retry_succeeds(self):
        h = self.harness()
        app = h.app
        h.board.script_fails = True
        app._on_connect()
        self.assertEqual(h.ctl.state, CONNECTING)
        self.assertEqual(h.status_main(), "正在连接 · 加载 RAM 桥接")
        self.assertEqual(h.tone(), "warn")
        self.assertFalse(app.btn_connect.isEnabled())
        self.assertTrue(app.btn_disconnect.isEnabled())
        self.assertEqual(app.btn_disconnect.text(), "取消")
        self.assertTrue(h.drive_until(lambda: h.ctl.state == DISCONNECTED, max_seconds=15))
        app._sync_controls()
        self.assertEqual(h.status_main(), "已断开 · 需要处理")
        self.assertEqual(h.tone(), "bad")
        self.assertEqual(app.status_dot.styleSheet(), "")
        self.assertIn("串口已释放", h.status_sub())
        self.assertIn("点击“连接”重试", h.status_sub())
        self.assertTrue(app.btn_connect.isEnabled())
        self.assertTrue(app.btn_recover.isEnabled())
        self.assertTrue(app.btn_reset.isEnabled())
        self.assertFalse(app.btn_disconnect.isEnabled())
        self.assertTrue(app.port_combo.isEnabled())
        first_log = h.send_log()
        self.assertIn("[state]  Disconnected - firmware UI restored; serial port released.", first_log)
        self.assertIn("Bridge script ended before KG_READY", first_log)
        self.assertIn("KG_FATAL stage=run error=simulated failure", h.board_log())
        self.assertEqual(len(h.handles), 1)
        self.assertFalse(h.handles[0].is_open)
        self.assertEqual(h.board.open_attempts, 1)
        self.assertEqual(h.board.state, "normal")

        h.board.script_fails = False
        app._on_connect()
        self.assertTrue(h.drive_until(lambda: h.ctl.state == ACTIVE, max_seconds=20))
        app._sync_controls()
        self.assertEqual(h.status_main(), "已连接 · 桥接运行中")
        self.assertEqual(h.tone(), "ok")
        self.assertEqual(len(h.handles), 2)
        self.assertFalse(h.handles[0].is_open)
        self.assertTrue(h.handles[1].is_open)
        self.assertEqual(h.board.open_attempts, 2)
        self.assertFalse(app.btn_connect.isEnabled())
        self.assertTrue(app.btn_disconnect.isEnabled())
        h.click(40)  # digit6
        h.pump(0.08)
        self.assertIn("UI_KEY key=KEY40 role=digit6", h.board_log())
        self.assertIn("OK  down  digit6", h.send_log())

    def test_serial_error_in_active_session_is_reported_then_connect_retry_works(self):
        h = self.harness()
        app = h.app
        self.assertTrue(h.connect())
        h.board.usb_up = False
        h.board.state = "usb_down"
        h.pump(0.10)
        app._sync_controls()
        self.assertEqual(h.ctl.state, DISCONNECTED)
        self.assertEqual(h.status_main(), "已断开 · 需要处理")
        self.assertEqual(h.tone(), "bad")
        self.assertIn("Serial I/O error on COM4", h.send_log())
        self.assertIn("点击“连接”重试", h.status_sub())
        self.assertFalse(h.handles[0].is_open)
        self.assertGreaterEqual(h.handles[0].closed_calls, 1)
        self.assertTrue(app.btn_connect.isEnabled())
        self.assertFalse(app.btn_disconnect.isEnabled())

        h.board.usb_up = True
        h.board.state = "normal"
        app._on_connect()
        self.assertTrue(h.drive_until(lambda: h.ctl.state == ACTIVE, max_seconds=20))
        app._sync_controls()
        self.assertEqual(len(h.handles), 2)
        self.assertFalse(h.handles[0].is_open)
        self.assertTrue(h.handles[1].is_open)
        self.assertEqual(h.board.open_attempts, 2)
        self.assertEqual(h.status_main(), "已连接 · 桥接运行中")
        h.click(35)  # digit9
        h.pump(0.08)
        self.assertIn("UI_KEY key=KEY35 role=digit9", h.board_log())
        self.assertIn("OK  down  digit9", h.send_log())

    def test_recover_ui_button_from_a_fresh_disconnected_window(self):
        h = self.harness()
        app = h.app
        app._on_recover()
        self.assertEqual(h.ctl.state, RECOVERING)
        self.assertEqual(h.status_main(), "正在恢复 · 等待界面")
        self.assertEqual(h.tone(), "warn")
        self.assertFalse(app.btn_connect.isEnabled())
        self.assertFalse(app.btn_recover.isEnabled())
        self.assertTrue(h.drive_until(lambda: h.ctl.state == DISCONNECTED, max_seconds=20))
        app._sync_controls()
        self.assertEqual(h.board.soft_reset_count, 1)
        self.assertEqual(h.board.state, "normal")
        self.assertEqual(h.board.open_attempts, 1)
        self.assertGreaterEqual(len(h.handles), 1)
        self.assertTrue(all(not handle.is_open for handle in h.handles))
        self.assertEqual(h.status_main(), "已断开 · 界面已恢复")
        self.assertEqual(h.tone(), "ok")
        self.assertIn("Recovery complete - normal firmware UI observed", h.send_log())
        self.assertTrue(app.btn_connect.isEnabled())
        self.assertTrue(app.btn_recover.isEnabled())
        self.assertTrue(app.btn_reset.isEnabled())

    def test_hard_reset_button_requests_reset_reopens_and_always_releases_port(self):
        h = self.harness()
        app = h.app
        app._on_hard_reset()
        self.assertEqual(h.ctl.state, RECOVERING)
        self.assertEqual(h.status_main(), "正在恢复 · 等待界面")
        self.assertFalse(app.btn_connect.isEnabled())
        # Reproduce a raw-REPL traceback seen while Ctrl-C interrupts the UI.
        # It styles the hint as an error, but the final OK state must clear it.
        app._on_controller_event(Event("device", "Traceback (most recent call last):", {"level": "error"}))
        self.assertIn("固件错误", app.hint_label.text())
        self.assertEqual(app.hint_label.property("tone"), "error")
        self.assertTrue(h.drive_until(lambda: h.ctl.state == DISCONNECTED, max_seconds=30))
        app._sync_controls()
        self.assertEqual(h.board.hard_reset_count, 1)
        self.assertEqual(h.board.reopen_successes, 1)
        self.assertGreaterEqual(len(h.handles), 2)
        self.assertTrue(all(not handle.is_open for handle in h.handles))
        self.assertTrue(all(handle.closed_calls >= 1 for handle in h.handles))
        # Failed opens while USB CDC re-enumerates are also counted.
        self.assertGreaterEqual(h.board.open_attempts, len(h.handles))
        self.assertGreaterEqual(h.board.open_attempts, 2)
        self.assertEqual(h.board.state, "normal")
        self.assertEqual(h.status_main(), "已断开 · 界面已恢复")
        self.assertEqual(h.tone(), "ok")
        send = h.send_log()
        self.assertIn("requesting machine.reset()", send)
        self.assertIn("Serial port reopened", send)
        self.assertIn("Hard reset complete - normal firmware UI observed; serial port released.", send)
        self.assertEqual(app.hint_label.text(), app._default_hint())
        self.assertEqual(app.hint_label.property("tone"), "muted")
        self.assertTrue(app.btn_connect.isEnabled())


class VisualDesignTests(GuiTestCase):
    def test_keypad_keeps_figma_palette_while_chrome_uses_native_widgets(self):
        h = self.harness()
        app = h.app
        self.assertEqual((gui.PANEL, gui.FRAME), ("#5A5A5A", "#5A5A5A"))
        self.assertEqual((gui.KEY_ACTIVE, gui.KEY_GLYPH, gui.KEY_CAPTION), ("#8E8E93", "#FFFFFF", "#FFFFFF"))
        self.assertEqual((gui.KEY_HOVER, gui.KEY_PRESSED), ("#A0A0A5", "#454548"))
        for tile in layout.TILES:
            self.assertEqual(app.keypad.tile_fill(tile), gui.KEY_ACTIVE, tile.key)

        # No hand-written theme: every widget, including the window, uses the
        # active QPA style and palette; only the keypad paints itself.
        self.assertIs(type(app.port_combo), QComboBox)
        self.assertIs(type(app.baud_combo), QComboBox)
        self.assertFalse(hasattr(gui, "MaterialComboBox"))
        self.assertEqual(app.styleSheet(), "")
        for widget in [app, *app.findChildren(QWidget)]:
            self.assertEqual(widget.styleSheet(), "", widget.objectName() or type(widget).__name__)
        buttons = [w for w in app.findChildren(QPushButton) if w is not app.keypad]
        self.assertTrue(buttons)
        for button in buttons:
            self.assertFalse(button.property("look"), button.objectName())
        self.assertEqual(app.hint_label.property("tone"), "muted")

    def test_status_and_hint_feedback_is_plain_native_text(self):
        h = self.harness()
        app = h.app
        self.assertEqual(app.status_pill.property("tone"), "idle")
        self.assertEqual(app.status_dot.text(), "●")
        self.assertEqual(app.status_dot.styleSheet(), "")
        app._set_hint("错误示例", "error")
        self.assertEqual(app.hint_label.property("tone"), "error")
        self.assertEqual(app.hint_label.styleSheet(), "")
        self.assertEqual(app.hint_label.toolTip(), "错误示例")
        self.assertFalse(hasattr(app, "hint_icon"))

    def test_logs_keep_coloured_reports_as_plain_text(self):
        h = self.harness()
        app = h.app
        with mock.patch.object(app.board_log, "appendHtml", side_effect=AssertionError("rich text is not native plain text")):
            app._append_to_text(app.board_log, "首行 <原样>", "dev_ui")
            app._append_to_text(app.board_log, "第二行", "dev_error")
        self.assertEqual(app.board_log.toPlainText(), "首行 <原样>\n第二行")

    def test_log_panes_resolve_maple_mono_nf_cn_at_nine_points(self):
        h = self.harness()
        self.assertTrue(gui._ensure_log_font())
        for edit in (h.app.board_log, h.app.send_log):
            self.assertEqual(edit.font().pointSize(), 9)
            info = QFontInfo(edit.font())
            self.assertEqual(info.family(), gui.LOG_FONT_FAMILY)
            self.assertEqual(info.styleName(), "Regular")


class WindowPlacementTests(GuiTestCase):
    def test_run_centers_the_realized_window_on_the_available_screen(self):
        h = self.harness()
        app = h.app
        observed = {}

        def record_then_close():
            try:
                observed["visible"] = app.isVisible()
                observed["frame"] = app.frameGeometry()
                observed["available"] = app.screen().availableGeometry()
            finally:
                app._on_close()

        timer = QTimer(app)
        timer.setSingleShot(True)
        timer.timeout.connect(record_then_close)
        timer.start(0)
        try:
            self.assertEqual(app.run(), 0)
        finally:
            timer.stop()
            app.hide()

        self.assertTrue(observed["visible"])
        frame = observed["frame"]
        available = observed["available"]
        # The frame (not just the client area) is centered in the usable screen.
        # A few pixels of tolerance cover screen rounding and QPA frame margins.
        self.assertLessEqual(abs(frame.center().x() - available.center().x()), 4)
        self.assertLessEqual(abs(frame.center().y() - available.center().y()), 4)


if __name__ == "__main__":
    unittest.main()
