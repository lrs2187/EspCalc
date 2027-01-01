#!/usr/bin/env python3
"""Host tests for Firefly automatic layout values, Grid, Canvas and migrated views."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(HERE))

import native_host  # noqa: E402
from firefly import Dispatcher  # noqa: E402
from firefly import themes as theme  # noqa: E402
from firefly.controls import (  # noqa: E402
    Border, Button, Canvas, ContentView, FocusWrapper, Grid, GridLength,
    NavigationView, ScrollViewer, StackPanel, TextBlock)
from firefly.controls.fields import TextField
from firefly.core import RGB565Surface  # noqa: E402
from firefly.core.control import flatten_controls  # noqa: E402
from firefly.core.layout import Thickness  # noqa: E402
from firefly.core.property import Invalidation  # noqa: E402
from firefly.input_method.session import InputMethodSession  # noqa: E402
from firefly.native import NativeRenderer  # noqa: E402
from firefly.rendering import RetainedHost  # noqa: E402
from views.common.input_method import InputMethodView  # noqa: E402
from views.common.message_box import MessageBoxView  # noqa: E402
from views.home import build_home  # noqa: E402
from views.menu import MenuView  # noqa: E402
from views.splash import build_splash  # noqa: E402


class RecordingDisplay:
    def __init__(self):
        self.calls = []

    def show(self, surface):
        self.calls.append(('show', 0, 0, surface.width, surface.height,
                           bytes(surface.pixels)))

    def show_region(self, surface, x, y):
        self.calls.append(('region', x, y, surface.width, surface.height,
                           bytes(surface.pixels)))


def crop(frame, x, y, width, height):
    stride = 320 * 2
    data = bytearray()
    for row in range(y, y + height):
        start = row * stride + x * 2
        data.extend(frame[start:start + width * 2])
    return bytes(data)


def solid(width, height, role):
    return Border(width=width, height=height, background=theme.color(role))


class LayoutValueTests(unittest.TestCase):
    def test_alignment_margins_padding_and_stretch(self):
        root = Border(width=200, height=100, background=theme.color('background'))
        start = root.add(Border(width=20, height=10, margin=(3, 4, 5, 6),
                                horizontal_alignment='start',
                                vertical_alignment='start'))
        center = root.add(Border(width=31, height=15, margin=(5, 2, 7, 4),
                                 horizontal_alignment='center',
                                 vertical_alignment='center'))
        end = root.add(Border(width=30, height=16, margin=(1, 2, 3, 4),
                              horizontal_alignment='end',
                              vertical_alignment='end'))
        padded = Border(padding=(2, 3, 4, 5), margin=(1, 2, 3, 4))
        rigid = padded.add(Border(width=30, height=12))
        self.assertEqual(padded.measure(400, 400), (40, 26))
        padded.arrange(10, 20, 300, 200)
        self.assertEqual(padded.bounds, (11, 22, 296, 194))
        self.assertEqual(rigid.bounds, (13, 25, 30, 12))
        self.assertEqual(root.measure(400, 300), (200, 100))
        root.arrange(0, 0, 400, 300)
        self.assertEqual(root.bounds, (0, 0, 200, 100))
        self.assertEqual(start.bounds, (3, 4, 20, 10))
        self.assertEqual(center.bounds, (83, 41, 31, 15))
        self.assertEqual(end.bounds, (167, 80, 30, 16))

    def test_minimum_and_maximum_constrain_measure_and_arrange(self):
        child = Border(min_width=40, min_height=20, max_width=90,
                       max_height=50, background=theme.color('primary'))
        self.assertEqual(child.measure(300, 300), (40, 20))
        child.arrange(0, 0, 30, 15)
        self.assertEqual(child.bounds, (0, 0, 40, 20))
        child.arrange(0, 0, 200, 100)
        self.assertEqual(child.bounds, (0, 0, 90, 50))
        constrained = Border(min_width=40, min_height=20, max_width=90,
                             max_height=50, horizontal_alignment='center',
                             vertical_alignment='end')
        constrained.measure(300, 300)
        constrained.arrange(5, 7, 120, 70)
        self.assertEqual(constrained.bounds, (45, 57, 40, 20))
        constrained.width.set(25)
        constrained.measure(300, 300)
        self.assertEqual((constrained._measured_width,
                          constrained._measured_height), (40, 20))

    def test_thickness_forms_validation_and_measure_invalidation(self):
        self.assertEqual(Thickness(3), (3, 3, 3, 3))
        self.assertEqual(Thickness(1, 2), (1, 2, 1, 2))
        self.assertEqual(Thickness(1, 2, 3, 4), (1, 2, 3, 4))
        border = Border(margin=(1, 2, 3, 4), padding=(4, 3))
        self.assertEqual(border.margin.value, (1, 2, 3, 4))
        for value in (-1, True, 1.5, '8', (1, 2, 3), (1, True, 2, 3)):
            with self.assertRaises(ValueError):
                border.margin.set(value)
            self.assertEqual(border.margin.value, (1, 2, 3, 4))
        for value in (False, -1, 'auto'):
            for prop in (border.width, border.height, border.max_width):
                with self.assertRaises(ValueError):
                    prop.set(value)
        for prop in (border.width, border.height, border.max_width):
            prop.set(None)
            self.assertIsNone(prop.value)
        for prop in (border.horizontal_alignment, border.vertical_alignment):
            for value in ('fill', None, 1, True):
                with self.assertRaises(ValueError):
                    prop.set(value)
            self.assertEqual(prop.value, 'stretch')
        self.assertEqual(border.width.invalidation, Invalidation.AFFECTS_MEASURE)
        self.assertEqual(border.height.invalidation, Invalidation.AFFECTS_MEASURE)
        self.assertEqual(border.min_width.invalidation, Invalidation.AFFECTS_MEASURE)
        self.assertEqual(border.min_height.invalidation, Invalidation.AFFECTS_MEASURE)
        self.assertEqual(border.max_width.invalidation, Invalidation.AFFECTS_MEASURE)
        self.assertEqual(border.max_height.invalidation, Invalidation.AFFECTS_MEASURE)
        self.assertEqual(border.margin.invalidation, Invalidation.AFFECTS_MEASURE)
        self.assertEqual(border.horizontal_alignment.invalidation, Invalidation.AFFECTS_MEASURE)
        self.assertEqual(border.vertical_alignment.invalidation, Invalidation.AFFECTS_MEASURE)
        self.assertEqual(border.padding.invalidation, Invalidation.AFFECTS_MEASURE)
        self.assertEqual(border.background.invalidation, Invalidation.AFFECTS_RENDER)
        text = TextBlock('Label')
        self.assertEqual(text.text.invalidation, Invalidation.AFFECTS_MEASURE)
        self.assertEqual(text.color.invalidation, Invalidation.AFFECTS_RENDER)
        button = Button('Label')
        self.assertEqual(button.label.invalidation, Invalidation.AFFECTS_MEASURE)
        self.assertEqual(button.state.invalidation, Invalidation.AFFECTS_RENDER)
        stack = StackPanel(spacing=3)
        self.assertEqual(stack.orientation.invalidation, Invalidation.AFFECTS_MEASURE)
        self.assertEqual(stack.spacing.invalidation, Invalidation.AFFECTS_MEASURE)
        grid = Grid(rows=('auto', '1*'), columns=(40, '2*'), row_spacing=2,
                    column_spacing=3)
        self.assertEqual(grid.rows.invalidation, Invalidation.AFFECTS_MEASURE)
        self.assertEqual(grid.columns.invalidation, Invalidation.AFFECTS_MEASURE)
        self.assertEqual(grid.row_spacing.invalidation, Invalidation.AFFECTS_MEASURE)
        self.assertEqual(grid.column_spacing.invalidation, Invalidation.AFFECTS_MEASURE)

    def test_only_canvas_exposes_explicit_positioning(self):
        controls = (Border(), Button(), TextBlock('x'), StackPanel(), Grid(),
                    ScrollViewer(), ContentView('x'), FocusWrapper(),
                    InputMethodView(InputMethodSession()), MenuView(),
                    MessageBoxView(), build_home('--:--'))
        for control in controls:
            try:
                self.assertFalse(hasattr(control, 'x'))
                self.assertFalse(hasattr(control, 'y'))
            finally:
                control.dispose()
        canvas = Canvas(width=80, height=60)
        self.assertFalse(hasattr(canvas, 'x'))
        self.assertFalse(hasattr(canvas, 'y'))
        child = Border(width=20, height=10)
        self.assertIs(canvas.place(child, 7, 9), child)
        self.assertEqual(canvas.position(child), (7, 9))
        for left, top in ((True, 0), (0, False), (1.5, 0), (None, 0)):
            with self.assertRaises(ValueError):
                canvas.place(child, left, top)
        self.assertEqual(canvas.position(child), (7, 9))
        with self.assertRaises(ValueError):
            Canvas().place(child, 0, 0)
        canvas.dispose()

    def test_stack_cross_alignment_padding_and_margins(self):
        panel = StackPanel(spacing=6, padding=(8, 4, 8, 4))
        start = panel.add(Border(width=20, height=10, margin=(1, 2, 3, 4),
                                 horizontal_alignment='start'))
        stretch = panel.add(Border(height=12))
        center = panel.add(Border(width=30, height=10, margin=(0, 1, 0, 2),
                                  horizontal_alignment='center',
                                  vertical_alignment='center'))
        end = panel.add(Border(width=24, height=10, margin=(0, 0, 1, 0),
                               horizontal_alignment='end'))
        self.assertEqual(panel.measure(200, None), (46, 77))
        panel.arrange(0, 0, 200, 77)
        self.assertEqual(panel.bounds, (0, 0, 200, 77))
        self.assertEqual(start.bounds, (9, 6, 20, 10))
        self.assertEqual(stretch.bounds, (8, 26, 184, 12))
        self.assertEqual(center.bounds, (85, 45, 30, 10))
        self.assertEqual(end.bounds, (167, 63, 24, 10))
        self.assertEqual(panel.padding.value, (8, 4, 8, 4))

    def test_horizontal_stack_main_axis_and_cross_alignment(self):
        panel = StackPanel(orientation='horizontal', spacing=5, padding=(4, 3))
        first = panel.add(Border(width=20, height=10, margin=(0, 2, 0, 4),
                                 vertical_alignment='center'))
        stretch = panel.add(Border(width=12))
        stretch.add(Border(width=8, height=14))
        last = panel.add(Border(width=18, height=12, vertical_alignment='end'))
        self.assertEqual(panel.measure(200, 60), (68, 22))
        panel.arrange(0, 0, 120, 32)
        self.assertEqual(panel.bounds, (0, 0, 120, 32))
        self.assertEqual(first.bounds, (4, 10, 20, 10))
        self.assertEqual(stretch.bounds, (29, 3, 12, 26))
        self.assertEqual(stretch.children[0].bounds, (29, 3, 8, 14))
        self.assertEqual(last.bounds, (46, 17, 18, 12))


class GridLayoutTests(unittest.TestCase):
    def test_grid_length_normalisation(self):
        self.assertEqual(GridLength.auto(), GridLength('auto', 99))
        pixels = GridLength.pixels(24)
        self.assertEqual((pixels.kind, pixels.value), ('pixel', 24))
        star = GridLength.star(3)
        self.assertEqual((star.kind, star.value), ('star', 3))
        self.assertEqual(star, GridLength('star', 3))
        for kind, value in (('bad', 1), ('bad', 0), ('pixel', -1),
                            ('pixel', True), ('star', 0), ('star', 1.5)):
            with self.assertRaises(ValueError):
                GridLength(kind, value)
        self.assertEqual(GridLength('auto', 99), GridLength.auto())
        grid = Grid(rows=('auto', 24, '2*'), columns=(40,))
        self.assertEqual(grid.rows.value, (GridLength.auto(),
                                            GridLength.pixels(24),
                                            GridLength.star(2)))
        for value in ((), 'auto', 10, GridLength.auto(), ('bad',)):
            with self.assertRaises(ValueError):
                grid.rows.set(value)
        for value in (-1, True, 1.5, '2'):
            with self.assertRaises(ValueError):
                grid.row_spacing.set(value)
        self.assertEqual(len(grid.rows.value), 3)
        self.assertEqual(grid.row_spacing.value, 0)
        for kwargs in ({'row': 3}, {'column': -1}, {'row_span': 0},
                       {'row': 2, 'row_span': 2}, {'column_span': 2},
                       {'row': True}, {'column': 1.5}):
            with self.assertRaises(ValueError):
                grid.add(Border(), **kwargs)
        self.assertEqual(grid.children, [])

    def test_auto_pixel_star_columns_and_row_span(self):
        grid = Grid(width=200, rows=('auto', 'auto'),
                    columns=('auto', 40, GridLength.star()),
                    row_spacing=4, column_spacing=6)
        first = grid.add(Border(width=30, height=12), row=0, column=0)
        pixel = grid.add(Border(height=10), row=0, column=1)
        side = grid.add(Border(), row=0, column=2, row_span=2)
        second = grid.add(Border(width=50, height=18), row=1, column=0)
        second_pixel = grid.add(Border(height=14), row=1, column=1)
        self.assertIs(pixel, grid.children[1])
        self.assertEqual(grid.measure(200, 200), (200, 34))
        grid.arrange(0, 0, 200, 34)
        self.assertEqual(grid.bounds, (0, 0, 200, 34))
        self.assertEqual(first.bounds, (0, 0, 30, 12))
        self.assertEqual(pixel.bounds, (56, 0, 40, 10))
        self.assertEqual(side.bounds, (102, 0, 98, 34))
        self.assertEqual(second.bounds, (0, 16, 50, 18))
        self.assertEqual(second_pixel.bounds, (56, 16, 40, 14))
        side_style = grid.add(Border(), row=1, column=0)
        self.assertEqual(side_style.parent, grid)
        grid.remove(side_style)
        self.assertIsNone(side_style.parent)
        grid.remove(second)
        self.assertIsNone(second.parent)
        side_style.dispose()
        second.dispose()
        self.assertEqual(grid.children, [first, pixel, side, second_pixel])
        width, height = grid.measure(200, 200)
        self.assertEqual((width, height), (200, 30))
        grid.arrange(0, 0, width, height)
        self.assertEqual(side.bounds, (82, 0, 118, 30))
        self.assertEqual(second_pixel.bounds, (36, 16, 40, 14))
        grid.dispose()

    def test_weighted_rows_star_columns_gaps_and_spans(self):
        grid = Grid(width=300, height=70, row_spacing=2, column_spacing=4,
                    rows=(GridLength.pixels(20), GridLength.star(),
                          GridLength.star(2)),
                    columns=(GridLength.star(), GridLength.star(),
                             GridLength.star(2)))
        header = grid.add(Border(), row=0, column=0, column_span=3)
        a = grid.add(Border(), row=1, column=0)
        b = grid.add(Border(), row=1, column=1)
        tall = grid.add(Border(), row=1, column=1, row_span=2)
        c = grid.add(Border(), row=2, column=2)
        self.assertEqual(grid.measure(300, 70), (300, 70))
        grid.arrange(0, 0, 300, 70)
        self.assertEqual(header.bounds, (0, 0, 300, 20))
        self.assertEqual(a.bounds, (0, 22, 73, 15))
        self.assertEqual(b.bounds, (77, 22, 73, 15))
        self.assertEqual(tall.bounds, (77, 22, 73, 48))
        self.assertEqual(c.bounds, (154, 39, 146, 31))
        original_rows = grid.rows.value
        with self.assertRaises(ValueError):
            grid.rows.set((GridLength.star(), GridLength.star(2)))
        self.assertEqual(grid.rows.value, original_rows)
        original_columns = grid.columns.value
        with self.assertRaises(ValueError):
            grid.columns.set((GridLength.star(), GridLength.star()))
        self.assertEqual(grid.columns.value, original_columns)
        grid.rows.set((GridLength.pixels(10), GridLength.star(), GridLength.star(2)))
        self.assertEqual(header.parent, grid)
        self.assertEqual(grid.measure(300, 70), (300, 70))
        grid.arrange(0, 0, 300, 70)
        self.assertEqual(header.bounds, (0, 0, 300, 10))
        self.assertEqual(a.bounds, (0, 12, 73, 18))
        self.assertEqual(tall.bounds, (77, 12, 73, 58))
        self.assertEqual(c.bounds, (154, 32, 146, 38))
        grid.dispose()


class RetainedLayoutTests(unittest.TestCase):
    def setUp(self):
        self.backend = native_host.HostNativeModule()

    def full_frame(self, root):
        surface = RGB565Surface(320, 240)
        NativeRenderer(self.backend).render(root, surface)
        return bytes(surface.pixels)

    def test_canvas_move_marks_only_old_and_new_child_regions(self):
        root = Canvas(width=320, height=240, background=theme.color('background'))
        child = root.place(Border(width=40, height=30,
                                  background=theme.color('primary')), 20, 30)
        display = RecordingDisplay()
        host = RetainedHost(root, NativeRenderer(self.backend), display,
                            dispatcher=Dispatcher(clock=lambda: 0))
        self.addCleanup(host.dispose)
        with self.assertRaises(ValueError):
            Canvas().place(child, 0, 0)
        host.flush(1)
        self.assertTrue(host.last_full)
        initial = bytes(host.surface.pixels)
        self.assertEqual(len(display.calls), 1)
        self.assertEqual(child.bounds, (20, 30, 40, 30))
        layouts, renders, calls = host.layout_count, host.render_count, len(display.calls)
        self.assertIs(root.place(child, 80, 60), child)
        self.assertTrue(host.measure_pending)
        self.assertFalse(host.dirty.full)
        self.assertEqual(host.dirty.rects, ((20, 30, 40, 30),))
        self.assertEqual((host.layout_count, host.render_count, len(display.calls)),
                         (layouts, renders, calls))
        self.assertEqual(child.bounds, (20, 30, 40, 30))
        self.assertEqual(root.position(child), (80, 60))
        host.flush(2)
        final = bytes(host.surface.pixels)
        self.assertEqual(final, self.full_frame(root))
        self.assertEqual(child.bounds, (80, 60, 40, 30))
        self.assertEqual((host.layout_count, host.render_count), (layouts + 1, renders + 2))
        self.assertFalse(host.last_full)
        self.assertEqual(host.last_present_reason, 'region')
        regions = set(host.last_regions)
        self.assertEqual(regions, {(20, 30, 40, 30), (80, 60, 40, 30)})
        self.assertEqual(len(display.calls), calls + 2)
        for call in display.calls[calls:]:
            self.assertEqual(call[0], 'region')
            x, y, width, height = call[1:5]
            self.assertIn((x, y, width, height), regions)
            self.assertEqual(call[5], crop(final, x, y, width, height))
        self.assertNotEqual(crop(final, 20, 30, 40, 30), crop(initial, 20, 30, 40, 30))
        self.assertNotEqual(final, initial)
        self.assertEqual(crop(final, 80, 60, 40, 30), crop(initial, 20, 30, 40, 30))
        layouts, renders, calls = host.layout_count, host.render_count, len(display.calls)
        self.assertIs(root.place(child, 80, 60), child)
        self.assertFalse(host.measure_pending)
        self.assertFalse(host.dirty.pending)
        self.assertEqual((host.layout_count, host.render_count, len(display.calls)),
                         (layouts, renders, calls))
        host.flush(3)
        self.assertEqual(len(display.calls), calls)
        self.assertEqual(root.position(child), (80, 60))

    def test_alignment_setter_reflows_deferred_and_repaints_both_positions(self):
        root = Canvas(width=320, height=240, background=theme.color('background'))
        panel = root.place(StackPanel(width=100, height=60), 10, 20)
        child = panel.add(solid(30, 10, 'primary'))
        display = RecordingDisplay()
        host = RetainedHost(root, NativeRenderer(self.backend), display,
                            dispatcher=Dispatcher(clock=lambda: 0))
        self.addCleanup(host.dispose)
        host.flush(1)
        initial = bytes(host.surface.pixels)
        self.assertEqual(child.bounds, (10, 20, 30, 10))
        layouts, renders, calls = host.layout_count, host.render_count, len(display.calls)
        self.assertTrue(child.horizontal_alignment.set('end'))
        self.assertTrue(host.measure_pending)
        self.assertFalse(host.dirty.full)
        self.assertEqual(host.dirty.rects, ((10, 20, 30, 10),))
        self.assertEqual((host.layout_count, host.render_count, len(display.calls)),
                         (layouts, renders, calls))
        self.assertEqual(child.bounds, (10, 20, 30, 10))
        self.assertEqual(panel.bounds, (10, 20, 100, 60))
        host.flush(2)
        final = bytes(host.surface.pixels)
        self.assertEqual(final, self.full_frame(root))
        self.assertEqual(child.bounds, (80, 20, 30, 10))
        self.assertEqual((panel.bounds, child.bounds),
                         ((10, 20, 100, 60), (80, 20, 30, 10)))
        self.assertEqual((host.layout_count, host.render_count), (layouts + 1, renders + 2))
        regions = set(host.last_regions)
        self.assertEqual(regions, {(10, 20, 30, 10), (80, 20, 30, 10)})
        self.assertFalse(host.last_full)
        self.assertEqual(len(display.calls), calls + 2)
        for call in display.calls[calls:]:
            self.assertEqual(call[0], 'region')
            x, y, width, height = call[1:5]
            self.assertIn((x, y, width, height), regions)
            self.assertEqual(call[5], crop(final, x, y, width, height))
        self.assertNotEqual(crop(final, 10, 20, 30, 10), crop(initial, 10, 20, 30, 10))
        self.assertEqual(crop(final, 80, 20, 30, 10), crop(initial, 10, 20, 30, 10))

    def test_grid_spacing_setter_reflows_before_the_next_frame(self):
        root = Grid(width=320, height=240, background=theme.color('background'),
                    rows=(GridLength.star(),),
                    columns=(GridLength.star(), GridLength.star()))
        left = root.add(solid(None, None, 'primary'), column=0)
        right = root.add(solid(None, None, 'surface-variant'), column=1)
        display = RecordingDisplay()
        host = RetainedHost(root, NativeRenderer(self.backend), display,
                            dispatcher=Dispatcher(clock=lambda: 0))
        self.addCleanup(host.dispose)
        host.flush(1)
        self.assertEqual(left.bounds, (0, 0, 160, 240))
        self.assertEqual(right.bounds, (160, 0, 160, 240))
        layouts, renders = host.layout_count, host.render_count
        self.assertTrue(root.column_spacing.set(20))
        self.assertTrue(host.measure_pending)
        self.assertEqual((host.layout_count, host.render_count), (layouts, renders))
        self.assertEqual(left.bounds, (0, 0, 160, 240))
        self.assertEqual(right.bounds, (160, 0, 160, 240))
        host.flush(2)
        self.assertEqual((host.layout_count, host.render_count), (layouts + 1, renders + 1))
        self.assertEqual(left.bounds, (0, 0, 150, 240))
        self.assertEqual(right.bounds, (170, 0, 150, 240))
        self.assertEqual(bytes(host.surface.pixels), self.full_frame(root))


class MigratedViewGeometryTests(unittest.TestCase):
    def arrange_page(self, page):
        self.addCleanup(page.dispose)
        page.measure(320, 240)
        page.arrange(0, 0, 320, 240)
        self.assertEqual(page.bounds, (0, 0, 320, 240))
        for control in flatten_controls(page):
            self.assertFalse(hasattr(control, 'x'))
            self.assertFalse(hasattr(control, 'y'))
            self.assertIsNotNone(control.bounds)
        return page

    def test_home_vertical_stack_and_stretch_buttons(self):
        page = self.arrange_page(build_home('19:42'))
        self.assertIsInstance(page, ContentView)
        self.assertIsInstance(page.layout, StackPanel)
        self.assertEqual(page.layout.orientation.value, 'vertical')
        self.assertEqual(page.layout.spacing.value, 8)
        self.assertEqual(page.children, [page.layout])
        self.assertEqual(page.layout.children, [page.status, page.body])
        self.assertEqual(page.status.parent, page.layout)
        self.assertEqual(page.body.parent, page.layout)
        self.assertIsInstance(page.status, Grid)
        self.assertEqual(page.body.children[0].bounds, (8, 32, 304, 23))
        self.assertEqual(page.body.children[0].text.value, '欢迎使用 ESP32-S3 Calc!')
        self.assertEqual(tuple(page.body.children[1:]), page.buttons)
        self.assertEqual(page.status.bounds, (0, 0, 320, 24))
        self.assertEqual(page.body.bounds, (8, 32, 304, 167))
        self.assertEqual([button.bounds for button in page.buttons],
                         [(8, 63, 304, 28), (8, 99, 304, 28),
                          (8, 135, 304, 28), (8, 171, 304, 28)])
        self.assertEqual(page.status.clock.bounds, (275, 0, 41, 23))

    def test_menu_and_dialog_use_stacks_and_star_grid_actions(self):
        menu = self.arrange_page(MenuView())
        self.assertIsInstance(menu.form, StackPanel)
        self.assertEqual(menu.layout.children, [menu.status, menu.form])
        self.assertEqual(menu.form.children, [menu.field, menu.message_button,
                                              menu.checkbox, menu.switch])
        self.assertEqual(menu.status.bounds, (0, 0, 320, 24))
        self.assertEqual(menu.form.bounds, (8, 32, 304, 136))
        self.assertEqual(menu.field.bounds, (8, 32, 304, 28))
        self.assertEqual(menu.message_button.bounds, (8, 68, 304, 28))
        self.assertEqual(menu.checkbox.bounds, (8, 104, 304, 28))
        self.assertEqual(menu.switch.bounds, (8, 140, 304, 28))
        dialog = self.arrange_page(MessageBoxView(parent_page_name='主菜单'))
        self.assertIsInstance(dialog.layout, Grid)
        self.assertEqual(dialog.layout.rows.value,
                         (GridLength.auto(), GridLength.auto(), GridLength.auto(),
                          GridLength.star(), GridLength.auto()))
        self.assertEqual(dialog.layout.row_spacing.value, 8)
        self.assertEqual(dialog.status.bounds, (0, 0, 320, 24))
        self.assertEqual(dialog.layout.children[1].bounds, (8, 32, 304, 29))
        self.assertEqual(dialog.message_lines.bounds, (8, 69, 304, 20))
        self.assertEqual(dialog.actions.bounds, (8, 204, 304, 28))
        self.assertIsInstance(dialog.actions, Grid)
        self.assertEqual(dialog.actions.columns.value,
                         (GridLength.star(), GridLength.star()))
        self.assertEqual(dialog.actions.column_spacing.value, 8)
        self.assertEqual(dialog.cancel_button.bounds, (8, 204, 148, 28))
        self.assertEqual(dialog.confirm_button.bounds, (164, 204, 148, 28))

    def test_editor_uses_canvas_inside_a_stack_for_glyph_placement(self):
        session = InputMethodSession(text='Text', page_name='测试')
        self.addCleanup(session.dispose)
        page = self.arrange_page(InputMethodView(session))
        self.assertIsInstance(page._layout, StackPanel)
        self.assertEqual(page._layout.children, [page.status, page._body])
        self.assertIsInstance(page._body, Canvas)
        self.assertEqual(page.status.bounds, (0, 0, 320, 24))
        self.assertEqual(page._body.bounds, (8, 32, 304, 200))
        self.assertEqual([line.bounds for line in page._line_controls],
                         [(8, 32 + index * 22, 304, 23) for index in range(6)])
        # The caret follows the advance of 'Text' in Regular16 (34 px), not
        # a fixed-width column. The Canvas origin is (8, 32).
        self.assertEqual(page._caret.bounds, (8 + 34 + 1, 32 + 5, 1, 18))
        self.assertEqual(page._composition.bounds, (8, 172, 304, 23))
        self.assertEqual(page._candidate_strip.bounds, (8, 199, 304, 33))
        body = page._body
        self.assertEqual(body.position(page._composition), (0, 140))
        self.assertEqual(body.position(page._candidate_strip), (0, 167))

    def test_splash_is_an_explicitly_positioned_canvas(self):
        page = self.arrange_page(build_splash())
        self.assertIsInstance(page, Canvas)
        self.assertEqual(page.title.bounds, (16, 16, 208, 46))
        self.assertEqual(page.status.bounds, (16, 189, 92, 35))
        self.assertEqual(page.image.bounds, (230, 192, 32, 32))
        self.assertEqual(page.brand.bounds, (266, 198, 38, 20))
        self.assertEqual(page.position(page.image), (230, 192))
        self.assertEqual(page.position(page.brand), (266, 198))


if __name__ == '__main__':
    unittest.main()
