"""Explicit-position Canvas: the only place where parent-relative left/top is used."""
from ..core.property import Invalidation
from .basic import Border


def _validate_offset(value, label):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError('%s must be an integer' % label)
    return value


class Canvas(Border):
    """A drawing surface; use place(child, left, top) for deliberate absolute layout."""
    __slots__ = ('_positions',)

    def __init__(self, children=None, width=None, height=None, min_width=0,
                 min_height=0, max_width=None, max_height=None, margin=0,
                 horizontal_alignment='stretch', vertical_alignment='stretch',
                 background=None, padding=0):
        self._positions = {}
        Border.__init__(self, width=width, height=height, min_width=min_width,
                        min_height=min_height, max_width=max_width,
                        max_height=max_height, margin=margin,
                        horizontal_alignment=horizontal_alignment,
                        vertical_alignment=vertical_alignment,
                        background=background, padding=padding)
        if children:
            for child in children:
                self.add(child)

    def add(self, child):
        Border.add(self, child)
        self._positions[id(child)] = (0, 0)
        return child

    def place(self, child, left, top):
        _validate_offset(left, 'left')
        _validate_offset(top, 'top')
        if child.parent is None:
            self.add(child)
        elif child.parent is not self:
            raise ValueError('canvas child belongs to another parent')
        previous = self._positions[id(child)]
        if previous == (left, top):
            return child
        # Relocation belongs to this Canvas' parent-owned layout.  Mark only the
        # moved child's old area (the host also adds its new bounds after the
        # next arrange) instead of dirtying the whole drawing surface.
        host = self._host
        if host is not None:
            host.on_control_invalidated(child, Invalidation.AFFECTS_MEASURE)
        self._positions[id(child)] = (left, top)
        return child

    def position(self, child):
        if child.parent is not self:
            raise ValueError('canvas child belongs to another parent')
        return self._positions[id(child)]

    def remove(self, child):
        Border.remove(self, child)
        self._positions.pop(id(child), None)
        return child

    def _dispose_contents(self):
        self._positions = {}
        Border._dispose_contents(self)

    def _measure(self, available_width, available_height):
        padding = self.padding.value
        width = 0
        height = 0
        for child in self.children:
            left, top = self._positions[id(child)]
            child_width, child_height = child.measure(None, None)
            right = left + child_width
            bottom = top + child_height
            if right > width:
                width = right
            if bottom > height:
                height = bottom
        return width + padding.horizontal, height + padding.vertical

    def _arrange_children(self):
        x, y, width, height = self.bounds
        left, top, inner_width, inner_height = self._content_box(x, y, width, height)
        for child in self.children:
            child_left, child_top = self._positions[id(child)]
            child.arrange(left + child_left, top + child_top,
                          child._desired_width, child._desired_height)
