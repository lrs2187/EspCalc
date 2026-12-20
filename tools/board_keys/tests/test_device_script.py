"""Checks on the RAM-only device payload (no hardware access)."""
from __future__ import annotations

import ast
import io
import pathlib
import sys
import time
import types
import unittest
from unittest import mock

from board_keys import bridge_state, device_script

HERE = pathlib.Path(device_script.__file__).parent


class DeviceScriptTests(unittest.TestCase):
    def setUp(self):
        self.text = device_script.build_device_script()
        self.payload = device_script.build_device_payload()

    def test_payload_is_ascii_and_matches_script(self):
        self.assertTrue(self.text.isascii())
        self.assertEqual(self.payload, self.text.encode("ascii"))
        self.assertEqual(len(self.payload), 19748)
        self.assertLess(len(self.payload), 32 * 1024)

    def test_payload_contains_both_sources_verbatim(self):
        state_src = (HERE / "bridge_state.py").read_text(encoding="utf-8")
        agent_src = (HERE / "bridge_agent.py").read_text(encoding="utf-8")
        self.assertIn(state_src, self.text)
        self.assertIn(agent_src, self.text)
        self.assertLess(self.text.index("class BridgeState"), self.text.index("class _KGSerialKeyboard"))
        self.assertTrue(self.text.rstrip().endswith("raise"), "entrypoint is top-level code in the payload")

    def test_payload_compiles_as_one_python_module(self):
        code = compile(self.payload.decode("ascii"), "<kg_payload>", "exec")
        tree = ast.parse(self.payload.decode("ascii"))
        self.assertIsInstance(tree, ast.Module)
        classes = [node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]
        self.assertIn("BridgeState", classes)
        self.assertIn("_KGSerialKeyboard", classes)
        # The payload is compiled for MicroPython; avoid CPython-only syntax.
        for node in ast.walk(tree):
            self.assertNotIsInstance(node, ast.JoinedStr, "f-string would not run on MicroPython")
            self.assertNotIsInstance(node, ast.AnnAssign)
            self.assertNotIsInstance(node, ast.AsyncFunctionDef)

    def test_entrypoint_wires_only_RAM_replacement_keyboard(self):
        for needle in (
            "_kg_main.MatrixKeyboard = _KGSerialKeyboard",
            "_kg_main._save_log = _kg_print_only_save_log",
            "_kg_main.run(live=True)",
            "os.umount(\"/sd\")",
            "KG_BRIDGE starting RAM-only bridge (no flash writes)",
            "KG_PREFLIGHT old_sd_mounted=",
        ):
            self.assertIn(needle, self.text)
        # The bridge never asks the firmware to write logs to /splash_timing.log.
        self.assertIn("def _kg_print_only_save_log(lines):", self.text)
        after = self.text.split("def _kg_print_only_save_log(lines):", 1)[1].split("_kg_main._save_log =", 1)[0]
        self.assertNotIn("open(", after)
        self.assertNotIn("write(", after)
        # No Flash/NVS/OTA write APIs in the bridge payload.
        for forbidden in ("nvs.", "esp32.Partition.", "ota.", "/splash_timing.log", ".write("):
            self.assertNotIn(forbidden, self.text)
        # No hard reset and no general machine API use: the only machine call is
        # the dead-host watchdog soft reset (RAM-only reboot, no flash write).
        self.assertNotIn("machine.reset", self.text)
        self.assertEqual(self.text.count("_kg_machine.soft_reset()"), 1)
        self.assertEqual(self.text.count("os.umount(\"/sd\")"), 1)
        self.assertNotIn("open(\"/sd", self.text)

    def test_feed_accepts_micropython_text_stdin_chunks(self):
        """Real USB-CDC stdin.read(1) yields str; unix fakes yield bytes."""
        class FakeStdin:
            def __init__(self, payload):
                if isinstance(payload, (bytes, bytearray)):
                    self.pending = [payload[i:i + 1] for i in range(len(payload))]
                    self.empty = b""
                else:
                    self.pending = list(payload)
                    self.empty = ""

            def read(self, size=1):
                if not self.pending:
                    return self.empty
                return self.pending.pop(0)

        fake_main = types.ModuleType("main")
        fake_keyboard = types.ModuleType("core.keyboard")
        fake_keyboard.ROWS = (1,)
        fake_keyboard.COLS = (1,)
        fake_keyboard.DEBOUNCE_MS = 25
        fake_keyboard.KEY_ROLES = {3: "down"}
        fake_keyboard.matrix_key = lambda cell: 3 if cell == 0 else None
        fake_core = types.ModuleType("core")
        fake_core.keyboard = fake_keyboard
        fake_uselect = types.ModuleType("uselect")
        fake_uselect.POLLIN = 1
        fake_uselect.POLLERR = 8
        fake_uselect.POLLHUP = 16
        stdin_for_poller = {}
        class FakePoller:
            def register(self, stream, flags):
                self.stream = stream
                self.flags = flags

            def poll(self, timeout=0):
                stream = stdin_for_poller["stdin"]
                return [(stream, 1)] if stream.pending else []

        fake_uselect.poll = lambda: FakePoller()
        # Execute the agent portion only up to (not including) the normal main.run
        # entrypoint; the real source itself is what is exercised here.
        prefix = self.text.split("\ndef _kg_print_only_save_log", 1)[0]
        self.assertIn("def _feed(self, data):", prefix)
        fake_modules = {"main": fake_main, "core": fake_core, "core.keyboard": fake_keyboard, "uselect": fake_uselect}
        with mock.patch.dict(sys.modules, fake_modules):
            namespace = {"__name__": "_board_keys_agent_runtime_test"}
            exec(compile(prefix, "<kg_agent_prefix>", "exec"), namespace)
            keyboard_type = namespace["_KGSerialKeyboard"]
            for payload in ("D 1 down\n", b"D 1 down\n"):
                with self.subTest(payload_type=type(payload).__name__):
                    fake_stdin = FakeStdin(payload)
                    stdin_for_poller["stdin"] = fake_stdin
                    with mock.patch.object(sys, "stdin", fake_stdin):
                        with mock.patch.object(time, "ticks_ms", lambda: 1000, create=True):
                            with mock.patch.object(time, "ticks_diff", lambda a, b: a - b, create=True):
                                with mock.patch("sys.stdout", new_callable=io.StringIO) as output:
                                    keyboard = keyboard_type()
                                    events = keyboard.poll()
                                    keyboard.close()
                                self.assertIn("KG_READY v=2 input=poll keys=1", output.getvalue())
                                self.assertIn("KG_ACK seq=1 op=down ok=1 role=down key=KEY3 cell=0 held=down", output.getvalue())
                    self.assertEqual(events, [("down", 0, 3, "down")])
                    self.assertEqual(fake_stdin.pending, [])

    def test_embedded_sources_have_no_non_ascii(self):
        for directory in (pathlib.Path(bridge_state.__file__).parent,):
            for name in ("bridge_state.py", "bridge_agent.py"):
                content = (directory / name).read_text(encoding="utf-8")
                self.assertTrue(content.isascii(), name + " must stay ASCII for raw REPL upload")

    def test_generated_script_does_not_end_with_newline_issues(self):
        self.assertTrue(self.text.rstrip().endswith("raise"))
        self.assertTrue(self.text.startswith("#"))
        self.assertTrue(device_script.BRIDGE_AGENT_PATH.name == "bridge_agent.py")
        self.assertTrue(device_script.BRIDGE_STATE_PATH.name == "bridge_state.py")


if __name__ == "__main__":
    unittest.main()
