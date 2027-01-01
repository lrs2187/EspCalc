#!/usr/bin/env python3
"""Host tests for retained StackPanel layout and the migrated views."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(HERE))

import native_host  # noqa: E402
from firefly import Dispatcher  # noqa: E402
from firefly import themes as theme  # noqa: E402
from firefly.controls import (  # noqa: E402
    Border, Canvas, Grid, GridLength, ScrollViewer, StackPanel, TextBlock, measure_text)
from firefly.core import RGB565Surface  # noqa: E402
from firefly.input_method.session import InputMethodSession  # noqa: E402
from firefly.input_method.layout import (  # noqa: E402
    INPUT_CANDIDATE_GAP, INPUT_CANDIDATE_HEIGHT, INPUT_CANDIDATE_Y,
    INPUT_DEFAULT_CANDIDATES, INPUT_DEFAULT_COMPOSITION,
    INPUT_DEFAULT_SELECTED, INPUT_DEFAULT_TEXT, candidate_window)
from firefly.native import NativeRenderer  # noqa: E402
from firefly.rendering import RetainedHost  # noqa: E402
from views.common.input_method import InputMethodView  # noqa: E402
from views.common.message_box import MessageBoxView  # noqa: E402
from views.home import build_home  # noqa: E402
from views.menu import MenuView  # noqa: E402


class RecordingDisplay:
    def __init__(self):
        self.calls = []

    def show(self, surface):
        self.calls.append(("show", 0, 0, surface.width, surface.height,
                           bytes(surface.pixels)))

    def show_region(self, surface, x, y):
        self.calls.append(("region", x, y, surface.width, surface.height,
                           bytes(surface.pixels)))


def crop(frame, width, x, y, region_width, region_height):
    stride = width * 2
    data = bytearray()
    for row in range(y, y + region_height):
        start = row * stride + x * 2
        data.extend(frame[start:start + region_width * 2])
    return bytes(data)


def solid(width, height, role):
    return Border(width=width, height=height, background=theme.color(role))


class StackPanelLayoutTests(unittest.TestCase):
    def test_defaults_vertical_intrinsic_size_and_child_offsets(self):
        first = solid(50, 12, "primary")
        second = solid(30, 20, "on-background")
        third = solid(42, 8, "surface-variant")
        panel = StackPanel(children=(first, second, third), spacing=5)
        self.assertEqual(panel.orientation.value, "vertical")
        self.assertEqual((panel.width.value, panel.height.value), (None, None))
        self.assertEqual(panel.measure(320, 240), (50, 50))
        panel.arrange(7, 9, 50, 50)
        self.assertEqual(first.bounds, (7, 9, 50, 12))
        self.assertEqual(second.bounds, (7, 26, 30, 20))
        self.assertEqual(third.bounds, (7, 51, 42, 8))

    def test_horizontal_intrinsic_size_and_child_offsets(self):
        first = solid(50, 12, "primary")
        second = solid(30, 20, "on-background")
        third = solid(42, 8, "surface-variant")
        panel = StackPanel(children=[first, second, third],
                           orientation="horizontal", spacing=5)
        self.assertEqual(panel.measure(320, 240), (132, 20))
        panel.arrange(3, 4, 132, 20)
        self.assertEqual(first.bounds, (3, 4, 50, 12))
        self.assertEqual(second.bounds, (58, 4, 30, 20))
        self.assertEqual(third.bounds, (93, 4, 42, 8))

    def test_measured_children_explicit_panel_size_empty_and_add_remove(self):
        empty = StackPanel()
        self.assertEqual(empty.measure(320, 240), (0, 0))
        empty.arrange(0, 0, 0, 0)
        self.assertEqual(empty.children, [])

        # Unspecified child sizes come from the preceding measure pass.
        first = Border(width=20)
        second = Border(height=6)
        measured = StackPanel(children=[first, second], spacing=8)
        self.assertEqual(measured.measure(320, 240), (20, 14))
        measured.arrange(1, 2, 20, 14)
        self.assertEqual(first.bounds, (1, 2, 20, 0))
        self.assertEqual(second.bounds, (1, 10, 20, 6))

        # Explicit dimensions size the panel, not its children.
        child = solid(80, 30, "primary")
        fixed = StackPanel(children=[child], width=50, height=20)
        self.assertEqual(fixed.measure(320, 240), (50, 20))
        fixed.arrange(4, 5, 50, 20)
        self.assertEqual(fixed.bounds, (4, 5, 50, 20))
        self.assertEqual(child.bounds, (4, 5, 80, 30))

        added = solid(12, 7, "surface-variant")
        measured.add(added)
        measured.spacing.set(2)
        self.assertEqual(measured.measure(320, 240), (20, 17))
        measured.arrange(0, 0, 20, 17)
        self.assertEqual(first.bounds, (0, 0, 20, 0))
        self.assertEqual(second.bounds, (0, 2, 20, 6))
        self.assertEqual(added.bounds, (0, 10, 12, 7))
        measured.remove(added)
        self.assertEqual(measured.measure(320, 240), (20, 8))

    def test_properties_validate_before_mutating_or_notifying(self):
        panel = StackPanel(spacing=4)
        notifications = []
        panel.orientation.subscribe(lambda prop, old, new: notifications.append((old, new)))
        panel.spacing.subscribe(lambda prop, old, new: notifications.append((old, new)))
        for value in ("diagonal", "", None, 1, []):
            with self.assertRaises(ValueError):
                panel.orientation.set(value)
            self.assertEqual(panel.orientation.value, "vertical")
        for value in (-1, True, False, 1.5, "8", None):
            with self.assertRaises(ValueError):
                panel.spacing.set(value)
            self.assertEqual(panel.spacing.value, 4)
        self.assertEqual(notifications, [])
        self.assertFalse(panel.spacing.set(4))
        self.assertTrue(panel.spacing.value == 4)
        self.assertTrue(panel.orientation.set("horizontal"))
        self.assertTrue(panel.spacing.set(0))
        self.assertEqual(notifications, [("vertical", "horizontal"), (4, 0)])
        self.assertEqual(panel.orientation.invalidation, 2)
        self.assertEqual(panel.spacing.invalidation, 2)

    def test_auto_height_stack_scrolls_and_ensures_its_last_child_visible(self):
        viewport = ScrollViewer(width=140, height=80,
                                background=theme.color("surface-variant"))
        panel = StackPanel(spacing=8)
        children = []
        for index in range(6):
            child = solid(120, 28, "surface-variant" if index % 2 == 0 else "primary")
            children.append(child)
            panel.add(child)
        viewport.add(panel)
        self.assertEqual(viewport.measure(160, 120), (140, 80))
        viewport.arrange(10, 20, 140, 80)
        self.assertEqual((panel.bounds, panel.width.value, panel.height.value),
                         ((10, 20, 140, 208), None, None))
        self.assertEqual((viewport.content_width, viewport.content_height,
                          viewport.viewport_height, viewport.max_scroll),
                         (140, 208, 80, 128))
        self.assertEqual([child.bounds[1] for child in children],
                         [20, 56, 92, 128, 164, 200])
        self.assertTrue(viewport.ensure_visible(children[-1]))
        self.assertEqual(viewport.scroll_y, 128)
        viewport.arrange(10, 20, 140, 80)
        self.assertEqual(panel.bounds, (10, -108, 140, 208))
        self.assertEqual(children[-1].bounds, (10, 72, 120, 28))
        self.assertEqual(children[-1].bounds[1] + children[-1].bounds[3], 100)
        self.assertEqual((viewport.content_height, viewport.max_scroll), (208, 128))


class StackPanelRetainedHostTests(unittest.TestCase):
    def setUp(self):
        self.backend = native_host.HostNativeModule()

    def full_frame(self, root, width=320, height=240):
        root.measure(width, height)
        root.arrange(0, 0, width, height)
        surface = RGB565Surface(width, height)
        NativeRenderer(self.backend).render(root, surface)
        frame = bytes(surface.pixels)
        root.dispose()
        return frame

    def flow(self, orientation="vertical", spacing=4, width=320, height=240):
        root = Border(width=width, height=height,
                      background=theme.color("background"))
        panel = StackPanel(orientation=orientation, spacing=spacing,
                           margin=(12, 10, 0, 0), horizontal_alignment="start",
                           vertical_alignment="start")
        for size, role in zip(((40, 18), (72, 24), (52, 14)),
                              ("primary", "on-background", "surface-variant")):
            panel.add(solid(size[0], size[1], role))
        root.add(panel)
        return root, panel

    def manual_frame(self, rects):
        root = Canvas(width=320, height=240,
                      background=theme.color("background"))
        for (x, y, width, height), role in zip(rects,
                                               ("primary", "on-background", "surface-variant")):
            root.place(solid(width, height, role), x, y)
        return self.full_frame(root)

    def test_transparent_panel_pixels_spacing_and_orientation_reflow(self):
        root, panel = self.flow()
        display = RecordingDisplay()
        host = RetainedHost(root, NativeRenderer(self.backend), display,
                            dispatcher=Dispatcher(clock=lambda: 0))
        self.addCleanup(host.dispose)
        host.flush(1)
        initial = bytes(host.surface.pixels)
        self.assertEqual(initial, self.manual_frame([(12, 10, 40, 18),
                                                     (12, 32, 72, 24),
                                                     (12, 60, 52, 14)]))
        self.assertEqual(panel.bounds, (12, 10, 72, 64))
        self.assertTrue(host.last_full)

        layouts, renders = host.layout_count, host.render_count
        calls = len(display.calls)
        self.assertTrue(panel.spacing.set(12))
        self.assertTrue(host.measure_pending)
        self.assertTrue(host.dirty.pending)
        self.assertEqual((host.layout_count, host.render_count), (layouts, renders))
        self.assertEqual(len(display.calls), calls)
        self.assertEqual(host.flush(2), 1)
        vertical_wide = bytes(host.surface.pixels)
        self.assertEqual(vertical_wide, self.full_frame(self.flow(spacing=12)[0]))
        self.assertEqual(panel.bounds, (12, 10, 72, 80))
        self.assertEqual([child.bounds for child in panel.children],
                         [(12, 10, 40, 18), (12, 40, 72, 24), (12, 76, 52, 14)])
        self.assertEqual(host.layout_count, layouts + 1)
        self.assertFalse(host.measure_pending)
        self.assertEqual(host.last_present_reason, "region")
        self.assertFalse(host.last_full)
        for call in display.calls[calls:]:
            self.assertEqual(call[0], "region")
            self.assertEqual(call[5], crop(vertical_wide, 320, call[1], call[2],
                                           call[3], call[4]))

        calls = len(display.calls)
        renders = host.render_count
        self.assertTrue(panel.orientation.set("horizontal"))
        self.assertTrue(host.measure_pending)
        self.assertEqual((host.render_count, len(display.calls)), (renders, calls))
        self.assertEqual(host.flush(3), 1)
        self.assertEqual(panel.bounds, (12, 10, 188, 24))
        self.assertEqual([child.bounds for child in panel.children],
                         [(12, 10, 40, 18), (64, 10, 72, 24), (148, 10, 52, 14)])
        self.assertEqual(bytes(host.surface.pixels),
                         self.full_frame(self.flow("horizontal", 12)[0]))
        self.assertEqual(host.last_present_reason, "region")

        before = bytes(host.surface.pixels)
        renders = host.render_count
        self.assertFalse(panel.spacing.set(12))
        self.assertFalse(host.dirty.pending)
        for value in (-1, True, 1.5, "8", None):
            with self.assertRaises(ValueError):
                panel.spacing.set(value)
            self.assertEqual(panel.spacing.value, 12)
            self.assertFalse(host.dirty.pending)
        for value in ("diagonal", "", None, 0):
            with self.assertRaises(ValueError):
                panel.orientation.set(value)
            self.assertEqual(panel.orientation.value, "horizontal")
            self.assertFalse(host.dirty.pending)
        self.assertEqual(host.flush(4), 0)
        self.assertEqual((host.render_count, bytes(host.surface.pixels)), (renders, before))

    def label_flow(self, text):
        root = Border(width=160, height=120,
                      background=theme.color("background"))
        panel = StackPanel(orientation="horizontal", spacing=4,
                           margin=(8, 8, 0, 0), horizontal_alignment="start",
                           vertical_alignment="start")
        label = TextBlock(text, font="regular16", color=theme.color("on-background"))
        second = solid(30, 12, "primary")
        panel.add(label)
        panel.add(second)
        root.add(panel)
        return root, panel, label, second

    def test_text_measure_growth_moves_following_sibling_and_matches_full_frame(self):
        root, panel, label, second = self.label_flow("A")
        display = RecordingDisplay()
        host = RetainedHost(root, NativeRenderer(self.backend), display,
                            width=160, height=120,
                            dispatcher=Dispatcher(clock=lambda: 0))
        self.addCleanup(host.dispose)
        host.flush(1)
        old_width = label.bounds[2]
        old_height = panel.bounds[3]
        old_x = second.bounds[0]
        calls = len(display.calls)
        layouts = host.layout_count
        renders = host.render_count
        self.assertTrue(label.text.set("WWWWWWWWWW"))
        self.assertTrue(host.measure_pending)
        self.assertEqual((host.layout_count, host.render_count, len(display.calls)),
                         (layouts, renders, calls))
        self.assertEqual(host.flush(2), 1)
        self.assertGreater(label.bounds[2], old_width)
        self.assertEqual(label.bounds[2], measure_text("WWWWWWWWWW", "regular16"))
        self.assertEqual(label.bounds[3], old_height)
        self.assertEqual(second.bounds[0], label.bounds[0] + label.bounds[2] + 4)
        self.assertGreater(second.bounds[0], old_x)
        self.assertEqual(bytes(host.surface.pixels),
                         self.full_frame(self.label_flow("WWWWWWWWWW")[0], 160, 120))
        self.assertEqual(host.layout_count, layouts + 1)
        self.assertEqual(host.last_present_reason, "region")


class MigratedViewLayoutTests(unittest.TestCase):
    def test_home_body_is_vertical_stack_with_owned_action_buttons(self):
        home = build_home("19:42")
        try:
            home.measure(320, 240)
            home.arrange(0, 0, 320, 240)
            self.assertIsInstance(home.body, StackPanel)
            self.assertEqual(home.body.orientation.value, "vertical")
            self.assertEqual(home.body.spacing.value, 8)
            self.assertEqual(home.body.bounds, (8, 32, 304, 167))
            self.assertEqual(len(home.body.children), 5)
            self.assertEqual(len(home.buttons), 4)
            self.assertEqual(tuple(home.body.children[1:]), home.buttons)
            self.assertEqual(home.body.children[0].bounds, (8, 32, 304, 23))
            self.assertEqual([button.bounds for button in home.buttons],
                             [(8, 63, 304, 28), (8, 99, 304, 28),
                              (8, 135, 304, 28), (8, 171, 304, 28)])
            self.assertEqual([button.label.value for button in home.buttons],
                             ["计算器", "主菜单", "快应用", "设置"])
            self.assertEqual([(button.style, button.icon, button.state.value, button.glyph)
                              for button in home.buttons],
                             [("primary", "left", "rest", "calculator"),
                              ("default", "left", "rest", "apps_list"),
                              ("default", "left", "rest", "apps"),
                              ("default", "left", "rest", "settings")])
            self.assertEqual(home.status.bounds, (0, 0, 320, 24))
        finally:
            home.dispose()
        self.assertEqual((home.body, home.buttons), (None, ()))

    def test_menu_form_is_one_vertical_form_stack(self):
        menu = MenuView(time_text="19:42")
        try:
            menu.measure(320, 240)
            menu.arrange(0, 0, 320, 240)
            self.assertIsInstance(menu.form, StackPanel)
            self.assertEqual((menu.form.orientation.value, menu.form.spacing.value),
                             ("vertical", 8))
            self.assertEqual(menu.form.bounds, (8, 32, 304, 136))
            self.assertEqual(menu.form.children, [menu.field, menu.message_button,
                                                  menu.checkbox, menu.switch])
            self.assertEqual(menu.field.bounds, (8, 32, 304, 28))
            self.assertEqual(menu.message_button.bounds, (8, 68, 304, 28))
            self.assertEqual(menu.checkbox.bounds, (8, 104, 304, 28))
            self.assertEqual(menu.switch.bounds, (8, 140, 304, 28))
            self.assertEqual(menu.status.bounds, (0, 0, 320, 24))
        finally:
            menu.dispose()
        self.assertIsNone(menu.form)

    def test_message_box_actions_are_equal_star_grid_columns(self):
        box = MessageBoxView(time_text="19:42", message="Message")
        try:
            box.measure(320, 240)
            box.arrange(0, 0, 320, 240)
            self.assertIsInstance(box.actions, Grid)
            self.assertEqual(box.actions.columns.value, (GridLength.star(), GridLength.star()))
            self.assertEqual(box.actions.column_spacing.value, 8)
            self.assertEqual(box.actions.bounds, (8, 204, 304, 28))
            self.assertEqual(box.actions.children, [box.cancel_button, box.confirm_button])
            self.assertEqual((box.cancel_button.icon, box.cancel_button.glyph), ("left", "cancel"))
            self.assertEqual((box.confirm_button.icon, box.confirm_button.glyph), ("right", "check"))
            self.assertEqual(box.cancel_button.bounds, (8, 204, 148, 28))
            self.assertEqual(box.confirm_button.bounds, (164, 204, 148, 28))
        finally:
            box.dispose()
        self.assertIsNone(box.actions)

    def test_input_method_candidate_strip_is_a_horizontal_chip_stack(self):
        session = InputMethodSession(
            text=INPUT_DEFAULT_TEXT, composition=INPUT_DEFAULT_COMPOSITION,
            candidates=INPUT_DEFAULT_CANDIDATES,
            selected_index=INPUT_DEFAULT_SELECTED, page_name="测试")
        view = InputMethodView(session, clock_text="19:42")
        try:
            view.measure(320, 240)
            view.arrange(0, 0, 320, 240)
            strip = view._candidate_strip
            self.assertIsInstance(strip, StackPanel)
            self.assertEqual((strip.orientation.value, strip.spacing.value),
                             ("horizontal", INPUT_CANDIDATE_GAP))
            self.assertEqual(strip.bounds, (8, INPUT_CANDIDATE_Y, 304,
                                            INPUT_CANDIDATE_HEIGHT))
            expected = candidate_window(tuple(session.candidates),
                                        session.selected_index)
            self.assertGreater(len(expected), 1)
            self.assertEqual(len(strip.children), len(expected))
            for index, label, x, width in expected:
                chip = strip.children[index - expected[0][0]]
                self.assertEqual(chip.label.value, label)
                self.assertEqual(chip.selected.value, index == session.selected_index)
                self.assertEqual(chip.width.value, width)
                self.assertEqual(chip.bounds, (x, INPUT_CANDIDATE_Y, width,
                                              INPUT_CANDIDATE_HEIGHT))
            xs = [chip.bounds[0] for chip in strip.children]
            self.assertEqual(xs, sorted(xs))
            self.assertEqual(xs[0], 8)
        finally:
            view.dispose()


if __name__ == "__main__":
    unittest.main()
