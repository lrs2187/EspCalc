"""Vertical/horizontal auto-layout stack with explicit spacing and cross alignment."""
from ..core.property import Invalidation, Property
from .basic import Border


def _validate_orientation(value):
    if value not in ('vertical', 'horizontal'):
        raise ValueError("stack orientation must be 'vertical' or 'horizontal'")
    return value


def _validate_spacing(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError('stack spacing must be a non-negative integer')
    return value


class StackPanel(Border):
    """Place children sequentially; cross-axis alignment/margins belong to each child."""
    __slots__ = ('orientation', 'spacing')

    def __init__(self, children=None, orientation='vertical', spacing=0,
                 width=None, height=None, min_width=0, min_height=0,
                 max_width=None, max_height=None, margin=0,
                 horizontal_alignment='stretch', vertical_alignment='stretch',
                 background=None, padding=0):
        Border.__init__(self, width=width, height=height, min_width=min_width,
                        min_height=min_height, max_width=max_width,
                        max_height=max_height, margin=margin,
                        horizontal_alignment=horizontal_alignment,
                        vertical_alignment=vertical_alignment,
                        background=background, padding=padding)
        self.orientation = Property(orientation, Invalidation.AFFECTS_MEASURE,
                                    _validate_orientation)
        self.spacing = Property(spacing, Invalidation.AFFECTS_MEASURE, _validate_spacing)
        self._watch(self.orientation)
        self._watch(self.spacing)
        if children:
            for child in children:
                self.add(child)

    def _measure(self, available_width, available_height):
        padding = self.padding.value
        inner_width = (None if available_width is None else
                       Border._subtract(available_width, padding.horizontal, 'width'))
        inner_height = (None if available_height is None else
                        Border._subtract(available_height, padding.vertical, 'height'))
        vertical = self.orientation.value == 'vertical'
        cross = 0
        main = 0
        for index, child in enumerate(self.children):
            if vertical:
                width, height = child.measure(inner_width, None)
                child_main, child_cross = height, width
            else:
                width, height = child.measure(None, inner_height)
                child_main, child_cross = width, height
            main += child_main
            if child_cross > cross:
                cross = child_cross
            if index:
                main += self.spacing.value
        if vertical:
            return cross + padding.horizontal, main + padding.vertical
        return main + padding.horizontal, cross + padding.vertical

    def _arrange_children(self):
        x, y, width, height = self.bounds
        left, top, inner_width, inner_height = self._content_box(x, y, width, height)
        vertical = self.orientation.value == 'vertical'
        cursor = top if vertical else left
        spacing = self.spacing.value
        for index, child in enumerate(self.children):
            if index:
                cursor += spacing
            if vertical:
                slot_height = child._desired_height
                child.arrange(left, cursor, inner_width, slot_height)
                cursor += slot_height
            else:
                slot_width = child._desired_width
                child.arrange(cursor, top, slot_width, inner_height)
                cursor += slot_width
