#!/usr/bin/env python3
"""End-to-end EXE regressions from raw scanner tuples to live Button actions."""
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(HERE))

import native_host  # noqa: E402
from app import EspCalcApp  # noqa: E402
from firefly.native import NativeRenderer  # noqa: E402
from firefly.platform.espcalc import EspCalcKeyboard  # noqa: E402


class RawFeed:
    """Poll batches with the same tuple shape as core.keyboard.MatrixKeyboard."""
    def __init__(self):
        self.polls = []
        self.times = []
        self.closed = 0

    def poll(self, now_ms=None):
        self.times.append(now_ms)
        return self.polls.pop(0) if self.polls else []

    def close(self):
        self.closed += 1


class RecordingDisplay:
    def __init__(self):
        self.calls = []

    def show(self, surface):
        self.calls.append(("full", surface.width, surface.height))

    def show_region(self, surface, x, y):
        self.calls.append(("region", x, y, surface.width, surface.height))


class RawExeButtonTests(unittest.TestCase):
    def setUp(self):
        self.raw = RawFeed()
        self.display = RecordingDisplay()
        self.backend = native_host.HostNativeModule()
        self.app = EspCalcApp(EspCalcKeyboard(self.raw), self.display,
                              NativeRenderer(self.backend),
                              clock=lambda: 0, time_text="19:42")
        self.app.start()
        self.addCleanup(self.cleanup_app)
        self.pump(100)

    def cleanup_app(self):
        self.app.dispose()
        self.app.stop()

    def pump(self, now, *events):
        if events:
            self.raw.polls.append(list(events))
        self.app.pump(now)
        self.assertEqual(self.raw.times[-1], now)

    def reach_message_button(self):
        self.pump(110, ("down", 1, 12, "down"))
        self.pump(120, ("down", 2, 52, "exe"))
        self.assertEqual(self.app.last_action, ("menu", 120))
        self.assertEqual(self.app.navigation.depth, 2)
        self.pump(130, ("down", 3, 12, "down"))
        menu = self.app.navigation.current
        self.assertIs(self.app.focus_manager.focused, menu.message_button)
        self.assertEqual(menu.message_button.state.value, "focused")
        return menu

    def test_raw_exe_opens_menu_then_message_and_confirm_exits_dialog(self):
        # EXE on the first Home button opens the calculator page.  BACK on
        # its empty history returns to Home without a confirmation dialog.
        self.pump(105, ("down", 0, 52, "exe"))
        self.assertEqual(self.app.last_action, ("calculator", 105))
        self.assertEqual(self.app.navigation.depth, 2)
        self.assertEqual(self.app.navigation.current.title, "计算器")
        self.pump(106, ("down", 0, 10, "back"))
        self.assertEqual(self.app.navigation.depth, 1)
        self.reach_message_button()
        self.pump(140, ("down", 4, 52, "exe"))
        dialog = self.app.navigation.current
        self.assertEqual(dialog.title, "消息")
        self.assertEqual(self.app.navigation.depth, 3)
        self.assertIs(self.app.focus_manager.focused, dialog.confirm_button)
        menu = self.app.navigation.views[1]
        self.assertIsNone(menu.message_result)
        self.pump(150, ("down", 5, 52, "exe"))
        self.assertEqual(menu.message_result, "confirm")
        self.assertEqual(self.app.navigation.depth, 2)
        self.assertIs(self.app.focus_manager.focused, menu.message_button)
        self.assertEqual(menu.message_button.state.value, "focused")
        self.assertIn(("full", 320, 240), self.display.calls)

    def test_raw_exe_cancels_via_focused_cancel_button(self):
        menu = self.reach_message_button()
        self.pump(140, ("down", 4, 52, "exe"))
        dialog = self.app.navigation.current
        self.assertIs(self.app.focus_manager.focused, dialog.confirm_button)
        self.pump(150, ("down", 5, 12, "down"))
        self.assertIs(self.app.focus_manager.focused, dialog.cancel_button)
        self.assertEqual(dialog.confirm_button.state.value, "rest")
        self.pump(160, ("down", 6, 52, "exe"))
        self.assertEqual(menu.message_result, "cancel")
        self.assertEqual(self.app.navigation.depth, 2)
        self.assertIs(self.app.focus_manager.focused, menu.message_button)

    def test_raw_exe_release_is_ignored_and_next_press_activates(self):
        self.pump(110, ("down", 1, 12, "down"))
        focused = self.app.focus_manager.focused
        self.assertEqual(focused.label.value, "主菜单")
        self.pump(120, ("up", 2, 52, "exe"))
        self.assertIsNone(self.app.last_action)
        self.assertEqual(self.app.navigation.depth, 1)
        self.assertIs(self.app.focus_manager.focused, focused)
        self.pump(130, ("down", 3, 52, "exe"))
        self.assertEqual(self.app.last_action, ("menu", 130))
        self.assertEqual(self.app.navigation.depth, 2)
        self.assertEqual(self.raw.closed, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
