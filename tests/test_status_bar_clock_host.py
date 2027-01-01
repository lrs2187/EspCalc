#!/usr/bin/env python3
"""Host regression tests for the unified Figma status-bar clock typography."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from firefly.controls import ContentView  # noqa: E402
from firefly.controls.basic import measure_text  # noqa: E402
from firefly.core.control import flatten_controls  # noqa: E402
from firefly.input_method.session import InputMethodSession  # noqa: E402
from views.common.message_box import MessageBoxView  # noqa: E402
from views.common.status_bar import StatusBar  # noqa: E402
from views.home import build_home  # noqa: E402
from views.menu import MenuView  # noqa: E402
from views.common.input_method import InputMethodView  # noqa: E402
from views.common.status_bar import (CLOCK_FONT, CLOCK_FRAME_HEIGHT, CLOCK_FRAME_WIDTH,  # noqa: E402
    CLOCK_FRAME_Y, CLOCK_FALLBACK)


class ClockTypographyTests(unittest.TestCase):
    def arrange(self, view, width=320, height=240):
        self.addCleanup(view.dispose)
        view.measure(width, height)
        view.arrange(0, 0, width, height)
        return view

    def test_figma_regular16_frame_and_right_anchor(self):
        self.assertEqual(CLOCK_FONT, "regular16")
        self.assertEqual((CLOCK_FRAME_WIDTH, CLOCK_FRAME_Y, CLOCK_FRAME_HEIGHT),
                         (41, 0, 23))
        band = StatusBar(time_text="19:42")
        self.arrange(band, height=24)
        clock = band.clock
        # Figma: 41x23 text frame flush with the 4px right padding.
        self.assertEqual(tuple(clock.bounds), (275, 0, 41, 23))
        self.assertEqual(band._clock_x, 275)
        self.assertEqual(clock.font, "regular16")
        self.assertEqual(band._clock_origin("19:42") + measure_text("19:42", CLOCK_FONT),
                         band._clock_x + CLOCK_FRAME_WIDTH - 1)

    def test_colon_blink_and_fallback_keep_the_same_frame_and_font(self):
        band = self.arrange(StatusBar(time_text="19:42"), height=24)
        clock = band.clock
        self.assertFalse(band.set_clock("19:42", True))
        self.assertTrue(band.set_clock("19:43", False))
        self.assertEqual(clock.text.value, "19\u206043")
        self.assertEqual((clock.font, tuple(clock.bounds)),
                         ("regular16", (275, 0, 41, 23)))
        self.assertEqual(clock.bounds[0] + CLOCK_FRAME_WIDTH - 1 - measure_text(clock.text.value, CLOCK_FONT),
                         band._clock_origin("19\u206043"))
        self.assertTrue(band.set_clock(CLOCK_FALLBACK, False))
        self.assertEqual(clock.text.value, "--:--")
        self.assertEqual((clock.font, tuple(clock.bounds)),
                         ("regular16", (275, 0, 41, 23)))
        self.assertEqual(band._clock_origin("--:--"), 288)

    def test_every_live_page_uses_the_same_clock_face_and_frame(self):
        session = InputMethodSession(text="Text", page_name="测试")
        views = [
            ("home", build_home("19:42")),
            ("menu", MenuView(time_text="19:42")),
            ("message", MessageBoxView(time_text="19:42")),
            ("editor", InputMethodView(session, clock_text="19:42")),
        ]
        for name, view in views:
            with self.subTest(page=name):
                self.arrange(view)
                band = view.status
                self.assertEqual(band.clock.font, "regular16")
                self.assertEqual(tuple(band.clock.bounds), (275, 0, 41, 23))
                self.assertEqual(band._clock_x, 275)

    def test_each_page_owns_and_updates_only_its_own_status_bar(self):
        session = InputMethodSession(text="Text", page_name="测试")
        pages = [
            ("home", build_home("19:42")),
            ("menu", MenuView(time_text="19:42")),
            ("message", MessageBoxView(time_text="19:42")),
            ("editor", InputMethodView(session, clock_text="19:42")),
        ]
        bands = []
        for name, page in pages:
            with self.subTest(page=name):
                self.arrange(page)
                self.assertIsInstance(page.status, StatusBar)
                self.assertIn(page.status, tuple(flatten_controls(page)))
                self.assertIs(page.status, page.children[0].children[0])
                self.assertIs(page.status.parent, page.children[0])
                bands.append(page.status)
        self.assertEqual(len({id(band) for band in bands}), len(pages))
        first = pages[0][1]
        self.assertTrue(first.set_clock("--:--", False))
        self.assertEqual(first.status.time_text, "--:--")
        self.assertFalse(first.status.colon_visible)
        for name, page in pages[1:]:
            with self.subTest(unchanged=name):
                self.assertEqual(page.status.time_text, "19:42")
                self.assertTrue(page.status.colon_visible)
        first.dispose()
        self.assertIsNone(first.status)
        self.assertIsNone(first.set_clock("19:43", True))

    def test_mixed_clock_font_overrides_are_no_longer_accepted(self):
        with self.assertRaises(TypeError):
            StatusBar(time_text="19:42", clock_font="regular14")
        with self.assertRaises(TypeError):
            ContentView("测试页", clock_font="regular14")

    def test_figma_right_slot_geometry_and_centered_language_badges(self):
        band = StatusBar(time_text="19:42", page_name="输入法", show_back=True,
                         parent_page_name="Parent", line_number=1,
                         indicators=("chinese", "english", "shift", "alpha"))
        self.arrange(band, height=24)
        # Figma UI/InputMethod: right status slot x=174..271, gap 4,
        # clock frame x=275..316, then 4 px padding to the screen edge.
        self.assertEqual(tuple(band._right.bounds), (174, 0, 142, 24))
        self.assertEqual(tuple(band._status_slot.bounds), (174, 0, 97, 24))
        self.assertEqual(tuple(band.clock.bounds), (275, 0, 41, 23))
        children = tuple(band._status_slot.children)
        self.assertEqual([tuple(child.bounds) for child in children],
                         [(174, 2, 25, 20), (201, 3, 16, 16),
                          (219, 3, 16, 16), (237, 4, 16, 16),
                          (255, 4, 16, 16)])
        for child, text in zip(children[1:3], ("中", "英")):
            self.assertEqual(child.text.value, text)
            self.assertEqual((child.font, child.align), ("bold14", "center"))
            # The bold14 baked masks have a 3 px top bearing.  y=3 puts
            # their ink at y=6..19 inside the 24 px bar, as in Figma, with
            # equal horizontal inset in the 16 px text frame (14 px advance).
            self.assertEqual((child.height.value, child.vertical_alignment.value), (16, "start"))
            self.assertEqual(child.margin.value, (0, 3, 0, 0))

    def test_empty_status_slot_keeps_clock_anchored_and_updates_rebuild_in_flow(self):
        band = self.arrange(StatusBar(time_text="19:42", page_name="测试"), height=24)
        self.assertEqual(tuple(band._status_slot.bounds), (271, 0, 0, 24))
        self.assertEqual(tuple(band.clock.bounds), (275, 0, 41, 23))
        band.set_indicators(("english", "shift", "alpha"))
        band.set_line_number(1)
        band.measure(320, 24)
        band.arrange(0, 0, 320, 24)
        self.assertEqual(tuple(band._status_slot.bounds), (192, 0, 79, 24))
        self.assertEqual(tuple(band.clock.bounds), (275, 0, 41, 23))
        self.assertEqual([tuple(child.bounds) for child in band._status_slot.children],
                         [(192, 2, 25, 20), (219, 3, 16, 16),
                          (237, 4, 16, 16), (255, 4, 16, 16)])
        band.set_indicators(())
        band.measure(320, 24)
        band.arrange(0, 0, 320, 24)
        self.assertEqual(tuple(band._status_slot.bounds), (246, 0, 25, 24))
        self.assertEqual(tuple(band.clock.bounds), (275, 0, 41, 23))


if __name__ == "__main__":
    unittest.main(verbosity=2)
