#!/usr/bin/env python3
"""Host checks for the native clipped renderer (no board required).

Every clip is compared to the corresponding crop of an unmodified full-frame
C render.  The whole destination buffer, including guard pixels outside the
clip, must remain byte-identical outside that crop.
"""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(HERE))

import native_host  # noqa: E402
from firefly import themes as theme  # noqa: E402
from firefly.controls import Button, Canvas, Image, TextBlock  # noqa: E402
from firefly.controls.fields import Icon, InputSelect, TextField  # noqa: E402
from views.home import build_home  # noqa: E402
from views.menu import MenuView  # noqa: E402
from views.common.input_method import InputMethodView  # noqa: E402
from firefly.input_method.layout import (  # noqa: E402
    INPUT_DEFAULT_CANDIDATES, INPUT_DEFAULT_COMPOSITION, INPUT_DEFAULT_SELECTED,
    INPUT_DEFAULT_TEXT, INPUT_MAX_LINES)
from firefly.input_method.session import InputMethodSession  # noqa: E402
from firefly.native.scene import compile_controls  # noqa: E402

GOLDEN_TIME = "19:42"


def arrange(root, width, height):
    """Give a standalone retained page the bounds RetainedHost normally assigns."""
    if root.bounds is None:
        root.measure(width, height)
        root.arrange(0, 0, width, height)
    return root


def pattern(byte_count, seed):
    """Deterministic non-background bytes, so accidental writes are visible."""
    return bytearray(((i * 73 + seed * 29 + (i >> 3) * 11) & 0xff) for i in range(byte_count))


def intersect(clip, sw, sh):
    x, y, w, h = clip
    x0 = max(0, x)
    y0 = max(0, y)
    x1 = min(sw, x + w)
    y1 = min(sh, y + h)
    if x0 >= x1 or y0 >= y1:
        return None
    return (x0, y0, x1, y1)


class NativeClipHostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.backend = native_host.HostNativeModule()

    def scenes(self):
        # A composite fixture exercises text masks, alpha icons, nearest-neighbour
        # scaled images, a focused button ring extending outside button bounds,
        # and a regular32 text run straddling the top-left frame edge.
        composite = Canvas(width=96, height=56, background=theme.LIGHT_THEME.color('primary'))
        composite.place(TextBlock("ESP32-S3 Calc", font="regular32", color=theme.LIGHT_THEME.color('on-primary')), -8, -7)
        composite.place(Button("Button", style="default", icon="right", glyph="arrow_right",
                              state="focused", width=170, height=28), 68, 31)
        composite.place(Image("logo", width=64, height=40), 55, 24)
        composite.place(Icon("settings", color=theme.LIGHT_THEME.color('on-background')), -3, 31)
        # All input primitives: focused and disabled rounded wells, glyph masks,
        # a stroke ring and a selected rounded chip with centred text.
        controls = Canvas(width=228, height=100, background=theme.LIGHT_THEME.color('background'))
        controls.place(TextField("Text", label="测试", state="focused", icon="settings",
                                 width=190, height=28), 8, 6)
        controls.place(TextField("Locked", label="Label", state="disabled",
                                 width=190, height=28, icon=None), 8, 44)
        controls.place(InputSelect("你好", selected=True, width=64, height=33), 8, 70)
        controls.place(InputSelect("你好", selected=False, width=64, height=33), 82, 70)
        home = build_home(GOLDEN_TIME)
        home.buttons[0].state.set("focused")
        menu = MenuView(time_text=GOLDEN_TIME)
        menu.field.state = "focused"
        session = InputMethodSession(
            text=INPUT_DEFAULT_TEXT, composition=INPUT_DEFAULT_COMPOSITION,
            candidates=INPUT_DEFAULT_CANDIDATES, selected_index=INPUT_DEFAULT_SELECTED,
            page_name="测试")
        editor = InputMethodView(session, clock_text=GOLDEN_TIME)
        arrange(editor, 320, 240)
        return [
            ("home-focus", arrange(home, 320, 240), 320, 240, [
                (0, 0, 320, 240),
                (272, 0, 48, 24),
                (0, 56, 40, 40),             # focused pill: AA ring outside bounds
                (8, 63, 1, 28),              # one-pixel vertical slice
                (140, 69, 47, 15),           # regular16 glyph masks
                (294, 60, 26, 35),           # right cap of the pill/ring
                (-7, 10, 30, 20),            # partly outside the left edge
                (300, 225, 40, 30),          # partly outside bottom-right
            ]),
            ("menu-field-focus", arrange(menu, 320, 240), 320, 240, [
                (0, 0, 320, 240),
                (0, 24, 36, 44),             # round focus stroke at field top-left
                (40, 27, 54, 22),            # label/value masks through rounded well
                (295, 30, 25, 38),           # rounded right cap and focus ring
                (4, 70, 80, 34),             # rest button and adjacent background
            ]),
            ("input-method", editor, 320, 240, [
                (0, 0, 320, 240),
                (0, 26, 90, 34),
                (104, 138, 90, 30),
                (0, 190, 100, 50),
                (298, 0, 22, 24),
            ]),
            ("composite-image-alpha", arrange(composite, 96, 56), 96, 56, [
                (0, 0, 96, 56),
                (0, 0, 17, 17),              # negative-origin large text + icon clip
                (48, 22, 48, 34),            # alpha image + focus ring intersections
                (87, 30, 9, 26),
                (95, 55, 10, 10),            # touches only one frame corner
            ]),
            ("input-controls-round", arrange(controls, 228, 100), 228, 100, [
                (0, 0, 228, 100),
                (2, 1, 26, 22),              # focused rounded ring at top-left
                (181, 28, 25, 19),           # right round cap
                (4, 40, 60, 62),             # disabled field + chip
                (66, 66, 94, 33),            # selected chip AA edges and text
            ]),
        ]

    def test_every_clip_equals_full_frame_crop_and_never_touches_outside(self):
        for name, root, width, height, clips in self.scenes():
            scene = compile_controls(root)
            sw = width + 9
            sh = height + 7
            full = pattern(sw * sh * 2, 3)
            self.backend.render(scene, width, height, full, sw, sh)
            for clip in clips:
                with self.subTest(scene=name, clip=clip):
                    before = pattern(sw * sh * 2, 11)
                    original = bytes(before)
                    self.backend.render_clip(scene, width, height, before, sw, sh, clip)
                    # width/height are the logical frame; sw/sh include guard
                    # padding which clipped rendering must never modify.
                    bounds = intersect(clip, width, height)
                    expected = bytearray(original)
                    if bounds is not None:
                        x0, y0, x1, y1 = bounds
                        for y in range(y0, y1):
                            start = (y * sw + x0) * 2
                            end = (y * sw + x1) * 2
                            expected[start:end] = full[start:end]
                        self.assertNotEqual(bytes(before), original)
                    self.assertEqual(bytes(before), bytes(expected))

    def test_entirely_offscreen_clip_is_an_untouched_success(self):
        w, h = 320, 240
        scene = compile_controls(arrange(build_home(GOLDEN_TIME), w, h))
        for clip in [(w + 2, 4, 20, 20), (4, h + 2, 20, 20), (-30, 4, 20, 20), (4, -30, 20, 20)]:
            with self.subTest(clip=clip):
                pixels = pattern(w * h * 2, 7)
                original = bytes(pixels)
                self.backend.render_clip(scene, w, h, pixels, w, h, clip)
                self.assertEqual(bytes(pixels), original)

    def test_zero_or_negative_clip_dimensions_are_errors_without_writes(self):
        w, h = 320, 240
        scene = compile_controls(arrange(build_home(GOLDEN_TIME), w, h))
        for clip in [(5, 5, 0, 15), (5, 5, 15, 0), (5, 5, -3, 15), (5, 5, 15, -3)]:
            with self.subTest(clip=clip):
                pixels = pattern(w * h * 2, 17)
                original = bytes(pixels)
                with self.assertRaises(ValueError):
                    self.backend.render_clip(scene, w, h, pixels, w, h, clip)
                self.assertEqual(bytes(pixels), original)

    def test_full_frame_entry_point_is_still_available_and_unchanged(self):
        roots = [arrange(build_home(GOLDEN_TIME), 320, 240),
                 arrange(MenuView(time_text=GOLDEN_TIME), 320, 240)]
        for root in roots:
            scene = compile_controls(root)
            first = pattern(320 * 240 * 2, 1)
            second = pattern(320 * 240 * 2, 1)
            self.backend.render(scene, 320, 240, first, 320, 240)
            self.backend.render_clip(scene, 320, 240, second, 320, 240, (0, 0, 320, 240))
            self.assertEqual(bytes(first), bytes(second))


if __name__ == "__main__":
    unittest.main()
