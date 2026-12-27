#!/usr/bin/env python3
"""Host tests for Figma-aligned Button variants and the CheckBox/Switch controls."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(HERE))

import native_host  # noqa: E402
from firefly import themes as theme  # noqa: E402
from firefly.controls import (  # noqa: E402
    BUTTON_ICONS, BUTTON_STYLES, Button, CONTROL_STATES, Canvas, CheckBox,
    SWITCH_ICONS, Switch,
)
from firefly.core import RGB565Surface, assets  # noqa: E402
from firefly.native import NativeRenderer  # noqa: E402
from firefly.native.scene import (  # noqa: E402
    KIND_BUTTON, KIND_CHECKBOX, KIND_SWITCH, compile_controls, theme_tokens,
)

STATE_CODES = {'rest': 0, 'focused': 1, 'disabled': 2}
ICON_CODES = {'none': 0, 'left': 1, 'right': 2, 'both': 3}


def compiled_row(control, kind):
    root = Canvas(width=320, height=40, background=theme.color('background'))
    root.place(control, 8, 6)
    root.measure(320, 40)
    root.arrange(0, 0, 320, 40)
    rows, glyphs, images, tokens = compile_controls(root)
    return next(row for row in rows if row[0] == kind), glyphs, tokens


class ControlContractTests(unittest.TestCase):
    def test_variant_axes_are_the_only_supported_figma_options(self):
        self.assertEqual(BUTTON_STYLES, ('default', 'primary'))
        self.assertEqual(BUTTON_ICONS, ('none', 'left', 'right', 'both'))
        self.assertEqual(CONTROL_STATES, ('rest', 'focused', 'disabled'))
        self.assertEqual(SWITCH_ICONS, ('none', 'left'))
        self.assertEqual(tuple(STATE_CODES), CONTROL_STATES)
        self.assertEqual(tuple(ICON_CODES), BUTTON_ICONS)

    def test_all_24_button_variants_compile_with_the_figma_icons(self):
        for style, style_code in (('default', 0), ('primary', 1)):
            for icon in ('none', 'left', 'right', 'both'):
                for state, state_code in STATE_CODES.items():
                    with self.subTest(style=style, icon=icon, state=state):
                        if icon == 'none':
                            glyph = None
                        elif icon == 'right':
                            glyph = 'arrow_right'
                        else:
                            glyph = 'settings'
                        button = Button('Button', style=style, icon=icon, glyph=glyph,
                                        state=state, trailing_glyph='arrow_right')
                        row, glyphs, _ = compiled_row(button, KIND_BUTTON)
                        self.assertEqual(len(row), 17)
                        self.assertEqual(tuple(row[7:10]), (style_code, ICON_CODES[icon], state_code))
                        self.assertEqual((row[10], row[11], row[13], row[14]), (0, 6, 23, 0))
                        self.assertEqual(row[15], 1)
                        if icon == 'none':
                            self.assertEqual((row[12], row[16]), (-1, -1))
                        elif icon in ('left', 'right'):
                            expected = assets.ICONS['settings' if icon == 'left' else 'arrow_right']
                            self.assertEqual(glyphs[row[12]], expected)
                            self.assertEqual(row[16], -1)
                        else:
                            self.assertEqual(glyphs[row[12]], assets.ICONS['settings'])
                            self.assertEqual(glyphs[row[16]], assets.ICONS['arrow_right'])
                            self.assertNotEqual(row[12], row[16])

    def test_all_six_checkbox_variants_compile_and_bake_the_selected_check(self):
        for selected in (False, True):
            for state, state_code in STATE_CODES.items():
                with self.subTest(selected=selected, state=state):
                    row, glyphs, _ = compiled_row(CheckBox('Label', selected=selected, state=state), KIND_CHECKBOX)
                    self.assertEqual(len(row), 17)
                    self.assertEqual(tuple(row[7:10]), (int(selected), 0, state_code))
                    self.assertEqual((row[10], row[11], row[13], row[14], row[16]), (0, 5, 23, 0, -1))
                    if selected:
                        self.assertEqual(glyphs[row[12]], assets.CHECK_MARK)
                    else:
                        self.assertEqual(row[12], -1)

    def test_all_twelve_switch_variants_compile_with_optional_leading_icon(self):
        for selected in (False, True):
            for icon in ('none', 'left'):
                for state, state_code in STATE_CODES.items():
                    with self.subTest(selected=selected, icon=icon, state=state):
                        switch = Switch('Label', selected=selected, state=state, icon=icon,
                                        glyph='settings' if icon == 'left' else None)
                        row, glyphs, _ = compiled_row(switch, KIND_SWITCH)
                        self.assertEqual(len(row), 17)
                        self.assertEqual(tuple(row[7:10]), (int(selected), int(icon == 'left'), state_code))
                        self.assertEqual((row[10], row[11], row[13], row[14], row[16]), (0, 5, 23, 0, -1))
                        if icon == 'left':
                            self.assertEqual(glyphs[row[12]], assets.ICONS['settings'])
                        else:
                            self.assertEqual(row[12], -1)

    def test_scene_theme_adds_the_checkbox_border_colour_without_moving_existing_tokens(self):
        tokens = theme_tokens()
        self.assertEqual(len(tokens), 12)
        self.assertEqual(tokens[-1], theme.color('on-surface-variant'))
        self.assertEqual(tokens[7:9], (theme.BUTTON_WIDTH, theme.BUTTON_HEIGHT))

    def test_controls_reject_bad_option_values_and_missing_icons(self):
        for option in (dict(style='secondary'), dict(style=''), dict(icon='leading'),
                       dict(state='on'), dict(state=None)):
            with self.subTest(option=option), self.assertRaises(ValueError):
                Button('Button', **option)
        for icon in ('left', 'right', 'both'):
            with self.subTest(icon=icon), self.assertRaises(ValueError):
                Button('Button', icon=icon)
        with self.assertRaises(ValueError):
            Button('Button', icon='both', glyph='settings', trailing_glyph=None)
        with self.assertRaises(ValueError):
            Switch('Label', icon='left')
        for option in (dict(selected=1), dict(state='on')):
            with self.assertRaises(ValueError):
                CheckBox('Label', **option)
        for option in (dict(selected=1), dict(state='on'), dict(icon='right')):
            with self.assertRaises(ValueError):
                Switch('Label', **option)
        with self.assertRaises(TypeError):
            CheckBox('Label', action=True)
        with self.assertRaises(TypeError):
            Switch('Label', action=True)

    def test_scene_still_guards_variants_mutated_after_construction(self):
        button = Button('Button', style='primary', icon='both', glyph='settings')
        button.style = 'secondary'
        with self.assertRaisesRegex(ValueError, 'unknown button style'):
            compiled_row(button, KIND_BUTTON)
        button = Button('Button', style='primary', icon='both', glyph='settings')
        button.icon = 'leading'
        with self.assertRaisesRegex(ValueError, 'unknown button icon'):
            compiled_row(button, KIND_BUTTON)
        button = Button('Button', style='primary', icon='both', glyph='settings')
        button.state.set('on')
        with self.assertRaisesRegex(ValueError, 'unknown button state'):
            compiled_row(button, KIND_BUTTON)
        checkbox = CheckBox('Label')
        checkbox.state.set('on')
        with self.assertRaisesRegex(ValueError, 'unknown checkbox state'):
            compiled_row(checkbox, KIND_CHECKBOX)
        switch = Switch('Label')
        switch.icon = 'right'
        with self.assertRaisesRegex(ValueError, 'unknown switch icon'):
            compiled_row(switch, KIND_SWITCH)


class ToggleBehaviourTests(unittest.TestCase):
    def exercise_toggle(self, make):
        calls = []
        control = make(lambda now: calls.append((now, control.selected.value)))
        self.assertEqual(control.state.value, 'rest')
        self.assertTrue(control.is_focusable())
        self.assertTrue(control.activates_on_exe())
        control.on_focused_changed(True)
        self.assertEqual(control.state.value, 'focused')
        self.assertTrue(control.activate(123))
        self.assertEqual(calls, [(123, True)])
        self.assertEqual(control.selected.value, True)
        control.on_focused_changed(False)
        self.assertEqual(control.state.value, 'rest')
        self.assertTrue(control.activate(124))
        self.assertEqual(calls, [(123, True), (124, False)])
        self.assertFalse(control.selected.value)

        locked_calls = []
        locked = make(locked_calls.append, selected=True, state='disabled')
        self.assertFalse(locked.is_focusable())
        self.assertFalse(locked.activates_on_exe())
        locked.on_focused_changed(True)
        self.assertEqual(locked.state.value, 'disabled')
        self.assertFalse(locked.activate(125))
        self.assertTrue(locked.selected.value)
        self.assertEqual(locked_calls, [])

    def test_checkbox_toggles_and_honours_disabled_state(self):
        self.exercise_toggle(lambda action, **kw: CheckBox('Remember me', action=action, **kw))

    def test_switch_toggles_with_and_without_a_leading_icon(self):
        for icon in ('none', 'left'):
            with self.subTest(icon=icon):
                self.exercise_toggle(lambda action, **kw: Switch(
                    'Wireless', icon=icon, glyph='settings' if icon == 'left' else None, action=action, **kw))


class NativeControlPaintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.backend = native_host.HostNativeModule()

    def render(self, control, width=228, height=52, ox=24, oy=12):
        root = Canvas(width=width, height=height, background=theme.color('background'))
        root.place(control, ox, oy)
        root.measure(width, height)
        root.arrange(0, 0, width, height)
        surface = RGB565Surface(width, height)
        NativeRenderer(self.backend).render(root, surface)
        return surface

    @staticmethod
    def pixel(surface, x, y):
        start = (y * surface.width + x) * 2
        return (surface.pixels[start] << 8) | surface.pixels[start + 1]

    def region_matches(self, a, b, ox, oy, x0, y0, x1, y1):
        return all(self.pixel(a, ox + x, oy + y) == self.pixel(b, ox + x, oy + y)
                   for y in range(y0, y1) for x in range(x0, x1))

    def test_buttons_render_both_independent_icons_in_every_style_and_state(self):
        bg, focus = theme.color('background'), theme.color('secondary')
        faded = 59132  # #1D1B20 at Figma layer opacity 0.10 over #FEF7FF in RGB565.
        ox, oy = 24, 12
        frames = {}
        for style in ('default', 'primary'):
            fill = theme.color('primary' if style == 'primary' else 'surface-variant')
            for icon in ('none', 'left', 'right', 'both'):
                glyph = None if icon == 'none' else ('arrow_right' if icon == 'right' else 'settings')
                for state in ('rest', 'focused', 'disabled'):
                    with self.subTest(style=style, icon=icon, state=state):
                        surface = self.render(Button('', style=style, icon=icon, glyph=glyph,
                            state=state, trailing_glyph='arrow_right'), ox=ox, oy=oy)
                        frames[style, icon, state] = surface
                        if state == 'disabled':
                            self.assertNotEqual(self.pixel(surface, ox + 100, oy + 14), bg)
                            self.assertEqual(self.pixel(surface, ox + 100, oy + 14), faded)
                        else:
                            self.assertEqual(self.pixel(surface, ox + 100, oy + 14), fill)
                        if state == 'focused':
                            self.assertEqual(self.pixel(surface, ox - 3, oy + 14), focus)
                            self.assertEqual(self.pixel(surface, ox - 2, oy + 14), focus)
                            self.assertEqual(self.pixel(surface, ox - 1, oy + 14), bg)
                        else:
                            self.assertEqual(self.pixel(surface, ox - 3, oy + 14), bg)
                        if state == 'disabled' and style == 'default' and icon == 'none':
                            # Figma's Default/None/Disabled frame alone is 180 x 24 at y + 2.
                            self.assertEqual(self.pixel(surface, ox + 100, oy + 1), bg)
                        elif state == 'disabled':
                            self.assertEqual(self.pixel(surface, ox + 100, oy + 1), faded)
        for style in ('default', 'primary'):
            for state in ('rest', 'focused', 'disabled'):
                with self.subTest(both_icons=True, style=style, state=state):
                    both = frames[style, 'both', state]
                    left = frames[style, 'left', state]
                    right = frames[style, 'right', state]
                    # Both draws settings on the left (like Left) and the arrow on
                    # the right (like Right); neither is the same glyph copied twice.
                    self.assertTrue(self.region_matches(both, left, ox, oy, 8, 4, 28, 24))
                    self.assertTrue(self.region_matches(both, right, ox, oy, 152, 4, 172, 24))
                    self.assertFalse(self.region_matches(both, right, ox, oy, 8, 4, 28, 24))
                    self.assertFalse(self.region_matches(both, left, ox, oy, 152, 4, 172, 24))

    def test_button_label_ink_tracks_the_variant_text_frame(self):
        def glyph_bounds(glyph):
            width, height, xoff, yoff, _, mask = glyph[:6]
            xs = [x for x in range(width) if any(mask[y * width + x] for y in range(height))]
            ys = [y for y in range(height) if any(mask[y * width + x] for x in range(width))]
            return xoff + min(xs), xoff + max(xs) + 1, yoff + min(ys), yoff + max(ys) + 1

        def expected_ink(width, icon, row, glyphs):
            # Figma's nested Text frame, not the full button width, drives the
            # alignment: Left starts after the icon, Right ends before it.
            frame_x, frame_width, alignment = {
                'none': (8, width - 16, 'center'),
                'left': (32, width - 40, 'left'),
                'right': (8, width - 40, 'right'),
                'both': (32, width - 64, 'center'),
            }[icon]
            run = glyphs[row[10]:row[10] + row[11]]
            advance = sum(glyph[4] for glyph in run)
            if alignment == 'left':
                pen = frame_x
            elif alignment == 'right':
                pen = frame_x + frame_width - advance
            else:
                pen = frame_x + (frame_width - advance + 1) // 2
            bounds = (10 ** 6, -1, 10 ** 6, -1)
            for glyph in run:
                left, right, top, bottom = glyph_bounds(glyph)
                bounds = (min(bounds[0], pen + left), max(bounds[1], pen + right),
                          min(bounds[2], top), max(bounds[3], bottom))
                pen += glyph[4]
            return bounds[0], bounds[1], bounds[2] + 3 + row[14], bounds[3] + 3 + row[14]

        for width in (180, 304):
            for style in ('default', 'primary'):
                for icon in ('none', 'left', 'right', 'both'):
                    glyph = None if icon == 'none' else ('arrow_right' if icon == 'right' else 'settings')
                    for state in ('rest', 'focused', 'disabled'):
                        with self.subTest(width=width, style=style, icon=icon, state=state):
                            options = dict(width=width, style=style, icon=icon, state=state,
                                           trailing_glyph='arrow_right', glyph=glyph)
                            labelled = Button('Button', **options)
                            row, glyphs, _ = compiled_row(labelled, KIND_BUTTON)
                            ink = self.render(Button('Button', **options), width=width + 48)
                            empty = self.render(Button('', **options), width=width + 48)
                            points = [(x, y) for y in range(ink.height) for x in range(ink.width)
                                      if self.pixel(ink, x, y) != self.pixel(empty, x, y)]
                            actual = (min(x for x, _ in points) - 24,
                                      max(x for x, _ in points) + 1 - 24,
                                      min(y for _, y in points) - 12,
                                      max(y for _, y in points) + 1 - 12)
                            self.assertEqual(actual, expected_ink(width, icon, row, glyphs))

    def test_all_six_checkbox_variants_match_figma_geometry_and_tints(self):
        bg = theme.color('background')
        container, primary = theme.color('surface-variant'), theme.color('primary')
        focus, border, light = theme.color('secondary'), theme.color('on-surface-variant'), theme.color('on-primary')
        faded_container, disabled_border = 59132, 44341
        disabled_box, disabled_check = 40115, 50680
        ox, oy = 24, 12
        for selected in (False, True):
            for state in ('rest', 'focused', 'disabled'):
                with self.subTest(selected=selected, state=state):
                    control = CheckBox('', selected=selected, state=state, width=180, height=28)
                    s = self.render(control, ox=ox, oy=oy)
                    outer = self.pixel(s, ox + 100, oy + 14)
                    row_colour = faded_container if state == 'disabled' else container
                    self.assertEqual(outer, row_colour)
                    # The 2026-12-27 Figma row uses r8, not the old pill.
                    self.assertEqual(self.pixel(s, ox + 1, oy + 6), row_colour)
                    self.assertEqual(self.pixel(s, ox + 178, oy + 6), row_colour)
                    if state != 'focused':
                        self.assertEqual(self.pixel(s, ox + 1, oy + 1), bg)
                        self.assertEqual(self.pixel(s, ox + 178, oy + 1), bg)
                    if state == 'focused':
                        self.assertEqual(self.pixel(s, ox - 3, oy + 14), focus)
                        self.assertEqual(self.pixel(s, ox - 2, oy + 14), focus)
                        self.assertEqual(self.pixel(s, ox - 1, oy + 14), bg)
                        # Figma r9 outside stroke -> outer r11: the top edge
                        # follows the rounded indicator through this pixel.
                        self.assertEqual(self.pixel(s, ox + 4, oy - 2), focus)
                        self.assertEqual(self.pixel(s, ox + 175, oy - 2), focus)
                    else:
                        self.assertEqual(self.pixel(s, ox - 3, oy + 14), bg)
                    if selected:
                        self.assertEqual(self.pixel(s, ox + 18, oy + 8), disabled_box if state == 'disabled' else primary)
                        self.assertEqual(self.pixel(s, ox + 22, oy + 10), disabled_check if state == 'disabled' else light)
                    else:
                        self.assertEqual(self.pixel(s, ox + 18, oy + 6), disabled_border if state == 'disabled' else border)
                        self.assertEqual(self.pixel(s, ox + 18, oy + 8), outer)

    def test_all_twelve_switch_variants_match_figma_track_and_thumb_geometry(self):
        bg = theme.color('background')
        container, primary = theme.color('surface-variant'), theme.color('primary')
        focus, outline, light = theme.color('secondary'), theme.color('outline'), theme.color('on-primary')
        faded_container, faded_ink = 59132, 54874
        disabled_dot = 40115
        ox, oy = 24, 12
        for selected in (False, True):
            for icon in ('none', 'left'):
                for state in ('rest', 'focused', 'disabled'):
                    with self.subTest(selected=selected, icon=icon, state=state):
                        control = Switch('', selected=selected, state=state, icon=icon,
                                         glyph='settings' if icon == 'left' else None, width=180, height=28)
                        s = self.render(control, ox=ox, oy=oy)
                        outer = self.pixel(s, ox + 100, oy + 14)
                        row_colour = faded_container if state == 'disabled' else container
                        self.assertEqual(outer, row_colour)
                        # The row is a rounded rectangle r8; its right corner
                        # mirrors the left, unlike the previous pill.
                        self.assertEqual(self.pixel(s, ox + 1, oy + 6), row_colour)
                        self.assertEqual(self.pixel(s, ox + 178, oy + 6), row_colour)
                        if state != 'focused':
                            self.assertEqual(self.pixel(s, ox + 1, oy + 1), bg)
                            self.assertEqual(self.pixel(s, ox + 178, oy + 1), bg)
                        if state == 'focused':
                            self.assertEqual(self.pixel(s, ox - 3, oy + 14), focus)
                            self.assertEqual(self.pixel(s, ox - 2, oy + 14), focus)
                            self.assertEqual(self.pixel(s, ox - 1, oy + 14), bg)
                            # Shared r9 outside-stroke focus indicator.
                            self.assertEqual(self.pixel(s, ox + 4, oy - 2), focus)
                            self.assertEqual(self.pixel(s, ox + 175, oy - 2), focus)
                        else:
                            self.assertEqual(self.pixel(s, ox - 3, oy + 14), bg)
                        if selected:
                            track_colour = faded_ink if state == 'disabled' else primary
                            self.assertEqual(self.pixel(s, ox + 150, oy + 3), track_colour)
                            for x in (130, 140, 171):
                                self.assertEqual(self.pixel(s, ox + x, oy + 14), track_colour)
                            self.assertEqual(self.pixel(s, ox + 160, oy + 14), bg if state == 'disabled' else light)
                        else:
                            stroke_colour = faded_ink if state == 'disabled' else outline
                            self.assertEqual(self.pixel(s, ox + 150, oy + 3), stroke_colour)
                            for x in (130, 171):
                                self.assertEqual(self.pixel(s, ox + x, oy + 14), stroke_colour)
                            self.assertEqual(self.pixel(s, ox + 142, oy + 14), disabled_dot if state == 'disabled' else outline)
                            self.assertEqual(self.pixel(s, ox + 160, oy + 14), outer)
                        # The sampled leading-icon box is empty with icon='none';
                        # the 42 px track sits at x+w-50 = 130..171 in this 180 px row.
                        ink = any(self.pixel(s, ox + x, oy + y) != outer
                                  for y in range(4, 24) for x in range(8, 28))
                        if icon == 'left':
                            self.assertTrue(ink, 'leading settings glyph was not painted')
                        else:
                            self.assertFalse(ink)

    def test_stretched_switch_keeps_its_track_anchored_to_the_right_edge(self):
        ox, oy = 24, 12
        for selected in (False, True):
            with self.subTest(selected=selected):
                s = self.render(Switch('', selected=selected, state='rest', width=304, height=28),
                                width=352, ox=ox, oy=oy)
                if selected:
                    self.assertEqual(self.pixel(s, ox + 256, oy + 14), theme.color('primary'))
                    self.assertEqual(self.pixel(s, ox + 284, oy + 14), theme.color('on-primary'))
                    self.assertEqual(self.pixel(s, ox + 295, oy + 14), theme.color('primary'))
                    self.assertEqual(self.pixel(s, ox + 296, oy + 14), theme.color('surface-variant'))
                else:
                    self.assertEqual(self.pixel(s, ox + 254, oy + 14), theme.color('outline'))
                    self.assertEqual(self.pixel(s, ox + 266, oy + 14), theme.color('outline'))
                    self.assertEqual(self.pixel(s, ox + 295, oy + 14), theme.color('outline'))
                    self.assertEqual(self.pixel(s, ox + 296, oy + 14), theme.color('surface-variant'))


if __name__ == '__main__':
    unittest.main()
