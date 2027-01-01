#!/usr/bin/env python3
"""Host tests for UP/DOWN scrolling on the retained About page."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(HERE))

import native_host  # noqa: E402
from firefly import KeyKind, themes  # noqa: E402
from firefly.core import FocusManager, KeyEvent  # noqa: E402
from firefly.core.input import KeyEventKind  # noqa: E402
from firefly.native import NativeRenderer  # noqa: E402
from firefly.rendering import RetainedHost  # noqa: E402
from views.settings_views.about import AboutView  # noqa: E402
from views.settings_views.about import (ABOUT_SCROLL_STEP,  # noqa: E402
                                         ABOUT_VIEWPORT_HEIGHT)


class RecordingDisplay:
    def __init__(self):
        self.calls = []

    def show(self, surface):
        self.calls.append(('show', bytes(surface.pixels)))

    def show_region(self, surface, x, y):
        self.calls.append(('region', x, y, surface.width, surface.height,
                           bytes(surface.pixels)))


class AboutScrollTests(unittest.TestCase):
    def setUp(self):
        self.previous = themes.set_theme('light')
        self.addCleanup(themes.set_theme, self.previous)

    def test_about_body_is_clipped_in_a_viewport_taller_than_screen_slot(self):
        view = AboutView(time_text='19:42')
        self.addCleanup(view.dispose)
        view.measure(320, 240)
        view.arrange(0, 0, 320, 240)
        self.assertEqual(tuple(view.bounds), (0, 0, 320, 240))
        self.assertEqual(tuple(view.status.bounds), (0, 0, 320, 24))
        self.assertEqual(tuple(view.viewport.bounds),
                         (0, 32, 320, ABOUT_VIEWPORT_HEIGHT))
        self.assertEqual(view.viewport.content, view.body)
        self.assertEqual(view.viewport.max_scroll, 15)
        self.assertEqual(view.viewport.scroll_y, 0)
        self.assertEqual(tuple(view.body.bounds), (8, 32, 304, 223))
        self.assertEqual(tuple(view.license_lines[-1].bounds),
                         (8, 232, 304, 23))
        # The last licence line ends below the 240px panel until scrolled.
        self.assertGreater(view.license_lines[-1].bounds[1]
                           + view.license_lines[-1].bounds[3], 240)

    def test_focus_manager_routes_up_down_and_page_keys_to_scroll(self):
        view = AboutView(time_text='19:42')
        self.addCleanup(view.dispose)
        view.measure(320, 240)
        view.arrange(0, 0, 320, 240)
        manager = FocusManager()
        manager.push_scope(view)
        self.assertIsNone(manager.focused)
        self.assertTrue(manager.handle_key(KeyEvent(KeyKind.DOWN), 1))
        self.assertEqual(view.viewport.scroll_y, view.viewport.max_scroll)
        self.assertEqual(view.viewport.scroll_y, 15)
        self.assertFalse(manager.handle_key(KeyEvent(KeyKind.DOWN), 2))
        self.assertTrue(manager.handle_key(KeyEvent(KeyKind.UP), 3))
        self.assertEqual(view.viewport.scroll_y, 0)
        self.assertFalse(manager.handle_key(KeyEvent(KeyKind.UP), 4))
        self.assertTrue(manager.handle_key(KeyEvent(KeyKind.PAGE_DOWN), 5))
        self.assertEqual(view.viewport.scroll_y, 15)
        self.assertTrue(manager.handle_key(KeyEvent(KeyKind.PAGE_UP), 6))
        self.assertEqual(view.viewport.scroll_y, 0)
        # Key release edges never scroll.
        self.assertFalse(manager.handle_key(
            KeyEvent(KeyKind.DOWN, KeyEventKind.UP), 7))
        self.assertEqual(view.viewport.scroll_y, 0)
        self.assertEqual(ABOUT_SCROLL_STEP, 24)

    def test_scroll_changes_content_below_header_and_reverts(self):
        view = AboutView(time_text='19:42')
        display = RecordingDisplay()
        host = RetainedHost(view, NativeRenderer(native_host.HostNativeModule()),
                            display)
        self.addCleanup(host.dispose)
        host.flush(0)
        manager = FocusManager()
        manager.push_scope(view)
        top_frame = bytes(host.surface.pixels)
        self.assertTrue(manager.handle_key(KeyEvent(KeyKind.DOWN), 1))
        self.assertTrue(host.measure_pending)
        self.assertEqual(bytes(host.surface.pixels), top_frame)
        host.flush(1)
        self.assertEqual(view.viewport.scroll_y, 15)
        self.assertEqual(tuple(view.status.bounds), (0, 0, 320, 24))
        self.assertEqual(tuple(view.title_block.bounds), (8, 17, 304, 29))
        self.assertLessEqual(view.license_lines[-1].bounds[1]
                             + view.license_lines[-1].bounds[3], 240)
        scrolled_frame = bytes(host.surface.pixels)
        self.assertNotEqual(scrolled_frame, top_frame)
        row_bytes = 320 * 2
        self.assertEqual(scrolled_frame[:24 * row_bytes],
                         top_frame[:24 * row_bytes])
        self.assertNotEqual(scrolled_frame[32 * row_bytes:],
                            top_frame[32 * row_bytes:])
        self.assertTrue(manager.handle_key(KeyEvent(KeyKind.UP), 2))
        host.flush(2)
        self.assertEqual(view.viewport.scroll_y, 0)
        self.assertEqual(bytes(host.surface.pixels), top_frame)


if __name__ == '__main__':
    unittest.main()
