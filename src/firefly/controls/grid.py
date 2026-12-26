"""A small Avalonia-style Grid: pixel, Auto and weighted Star tracks."""
from ..core.property import Invalidation, Property
from .basic import Border


class GridLength:
    __slots__ = ('kind', 'value')

    def __init__(self, kind, value=0):
        if kind not in ('auto', 'pixel', 'star'):
            raise ValueError('unknown grid length kind')
        if kind == 'auto':
            value = 0
        elif kind == 'pixel':
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError('pixel grid length must be a non-negative integer')
        else:
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError('star weight must be a positive integer')
        self.kind = kind
        self.value = value

    @staticmethod
    def auto():
        return GridLength('auto')

    @staticmethod
    def pixels(value):
        return GridLength('pixel', value)

    @staticmethod
    def star(weight=1):
        return GridLength('star', weight)

    def __eq__(self, other):
        return isinstance(other, GridLength) and self.kind == other.kind and self.value == other.value

    def __ne__(self, other):
        return not self == other

    def __repr__(self):
        return 'GridLength(%s, %d)' % (self.kind, self.value)


def _normalise_track(spec):
    if isinstance(spec, GridLength):
        return spec
    if isinstance(spec, int) and not isinstance(spec, bool):
        return GridLength.pixels(spec)
    if isinstance(spec, str):
        if spec == 'auto':
            return GridLength.auto()
        if spec.endswith('*'):
            prefix = spec[:-1]
            if not prefix:
                return GridLength.star()
            try:
                weight = int(prefix)
            except ValueError:
                raise ValueError('invalid star grid track: %s' % spec)
            return GridLength.star(weight)
    raise ValueError('grid tracks are Auto, pixel integers, or Star weights')


def _validate_tracks(value):
    if isinstance(value, (str, int)) or isinstance(value, GridLength):
        raise ValueError('rows/columns must be a sequence of grid track definitions')
    try:
        specs = tuple(value)
    except TypeError:
        raise ValueError('rows/columns must be sequences of grid track definitions')
    if not specs:
        raise ValueError('a Grid needs at least one row and one column')
    return tuple(_normalise_track(spec) for spec in specs)


def _validate_spacing(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError('grid spacing must be a non-negative integer')
    return value


class Grid(Border):
    """Auto/pixel/star cells. Use add(..., row, column, row_span, column_span)."""
    __slots__ = ('rows', 'columns', 'row_spacing', 'column_spacing', '_cells')

    def __init__(self, children=None, rows=(GridLength.star(),), columns=(GridLength.star(),),
                 row_spacing=0, column_spacing=0, width=None, height=None,
                 min_width=0, min_height=0, max_width=None, max_height=None,
                 margin=0, horizontal_alignment='stretch', vertical_alignment='stretch',
                 background=None, padding=0):
        self._cells = {}
        Border.__init__(self, width=width, height=height, min_width=min_width,
                        min_height=min_height, max_width=max_width,
                        max_height=max_height, margin=margin,
                        horizontal_alignment=horizontal_alignment,
                        vertical_alignment=vertical_alignment,
                        background=background, padding=padding)
        m = Invalidation.AFFECTS_MEASURE
        self.rows = Property(rows, m, self._validate_rows)
        self.columns = Property(columns, m, self._validate_columns)
        self.row_spacing = Property(row_spacing, m, _validate_spacing)
        self.column_spacing = Property(column_spacing, m, _validate_spacing)
        for prop in (self.rows, self.columns, self.row_spacing, self.column_spacing):
            self._watch(prop)
        if children:
            for child in children:
                self.add(child)

    def _validate_cell(self, row, column, row_span, column_span):
        for value, label in ((row, 'row'), (column, 'column'), (row_span, 'row span'),
                             (column_span, 'column span')):
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError('%s must be an integer' % label)
        if row < 0 or row >= len(self.rows.value):
            raise ValueError('row is outside the Grid')
        if column < 0 or column >= len(self.columns.value):
            raise ValueError('column is outside the Grid')
        if row_span < 1 or row + row_span > len(self.rows.value):
            raise ValueError('row span is outside the Grid')
        if column_span < 1 or column + column_span > len(self.columns.value):
            raise ValueError('column span is outside the Grid')
        return row, column, row_span, column_span

    def _validate_rows(self, value):
        tracks = _validate_tracks(value)
        # Changing the track list must not leave an existing cell's span
        # pointing outside the Grid. Reject it before the Property is touched.
        for row, column, row_span, column_span in self._cells.values():
            if row + row_span > len(tracks):
                raise ValueError('rows cannot be fewer than an existing row span')
        return tracks

    def _validate_columns(self, value):
        tracks = _validate_tracks(value)
        for row, column, row_span, column_span in self._cells.values():
            if column + column_span > len(tracks):
                raise ValueError('columns cannot be fewer than an existing column span')
        return tracks

    def add(self, child, row=0, column=0, row_span=1, column_span=1):
        cell = self._validate_cell(row, column, row_span, column_span)
        Border.add(self, child)
        self._cells[id(child)] = cell
        return child

    def place(self, child, row=0, column=0, row_span=1, column_span=1):
        """Set a child's cell, adding it to this Grid first when necessary."""
        cell = self._validate_cell(row, column, row_span, column_span)
        if child.parent is None:
            return self.add(child, row, column, row_span, column_span)
        if child.parent is not self:
            raise ValueError('grid child belongs to another parent')
        self._cells[id(child)] = cell
        self._invalidate(Invalidation.AFFECTS_MEASURE)
        return child

    def _cell_for(self, child):
        cell = self._cells.get(id(child))
        if cell is None:
            raise RuntimeError('grid child is missing its cell')
        return cell

    def remove(self, child):
        Border.remove(self, child)
        self._cells.pop(id(child), None)
        return child

    def _dispose_contents(self):
        self._cells = {}
        Border._dispose_contents(self)

    @staticmethod
    def _contribute(tracks, auto, star, start, span, desired, spacing):
        fixed = spacing * (span - 1)
        variables = []
        for index in range(start, start + span):
            track = tracks[index]
            if track.kind == 'pixel':
                fixed += track.value
            else:
                variables.append(index)
        if not variables:
            return
        need = desired - fixed
        if need <= 0:
            return
        share = (need + len(variables) - 1) // len(variables)
        for index in variables:
            if tracks[index].kind == 'auto':
                if share > auto[index]:
                    auto[index] = share
            elif share > star[index]:
                star[index] = share

    @staticmethod
    def _resolve(tracks, auto, star, spacing, available):
        sizes = []
        gaps = spacing * (len(tracks) - 1)
        fixed = gaps
        total_weight = 0
        for index, track in enumerate(tracks):
            if track.kind == 'pixel':
                sizes.append(track.value)
                fixed += track.value
            elif track.kind == 'auto':
                sizes.append(auto[index])
                fixed += auto[index]
            else:
                sizes.append(0)
                total_weight += track.value
        if available is None:
            for index, track in enumerate(tracks):
                if track.kind == 'star':
                    sizes[index] = star[index]
            return sizes
        remaining = available - fixed
        if remaining < 0:
            remaining = 0
        used = 0
        last_star = -1
        for index, track in enumerate(tracks):
            if track.kind == 'star':
                portion = remaining * track.value // total_weight
                sizes[index] = portion
                used += portion
                last_star = index
        if last_star >= 0:
            sizes[last_star] += remaining - used
        return sizes

    @staticmethod
    def _measure_tracks(tracks, auto, star, spacing, available):
        return Grid._resolve(tracks, auto, star, spacing, available)

    def _measure(self, available_width, available_height):
        padding = self.padding.value
        inner_width = (None if available_width is None else
                       Border._subtract(available_width, padding.horizontal, 'width'))
        inner_height = (None if available_height is None else
                        Border._subtract(available_height, padding.vertical, 'height'))
        rows = self.rows.value
        columns = self.columns.value
        auto_w = [0] * len(columns)
        star_w = [0] * len(columns)
        auto_h = [0] * len(rows)
        star_h = [0] * len(rows)
        for child in self.children:
            row, column, row_span, column_span = self._cell_for(child)
            width, height = child.measure(None, None)
            self._contribute(columns, auto_w, star_w, column, column_span,
                             width, self.column_spacing.value)
            self._contribute(rows, auto_h, star_h, row, row_span,
                             height, self.row_spacing.value)
        widths = self._resolve(columns, auto_w, star_w, self.column_spacing.value, inner_width)
        heights = self._resolve(rows, auto_h, star_h, self.row_spacing.value, inner_height)
        # Track sizes exclude the gaps between them; a naturally sized grid
        # must include those gaps so an auto-sized parent allocates enough.
        columns_width = (sum(widths) + self.column_spacing.value * (len(columns) - 1) +
                         padding.horizontal)
        rows_height = (sum(heights) + self.row_spacing.value * (len(rows) - 1) +
                       padding.vertical)
        return columns_width, rows_height

    def _arrange_children(self):
        x, y, width, height = self.bounds
        left, top, inner_width, inner_height = self._content_box(x, y, width, height)
        columns = self.columns.value
        rows = self.rows.value
        column_spacing = self.column_spacing.value
        row_spacing = self.row_spacing.value
        # Recollect natural star contributions, then distribute the real slot.
        # Auto and pixel tracks use the same rules as measure; children that
        # span several tracks occupy their union including internal gaps.
        auto_w = [0] * len(columns)
        star_w = [0] * len(columns)
        auto_h = [0] * len(rows)
        star_h = [0] * len(rows)
        for child in self.children:
            row, column, row_span, column_span = self._cell_for(child)
            self._contribute(columns, auto_w, star_w, column, column_span,
                             child._desired_width, column_spacing)
            self._contribute(rows, auto_h, star_h, row, row_span,
                             child._desired_height, row_spacing)
        widths = self._resolve(columns, auto_w, star_w, column_spacing, inner_width)
        heights = self._resolve(rows, auto_h, star_h, row_spacing, inner_height)
        column_offsets = [left]
        for index in range(1, len(widths)):
            column_offsets.append(column_offsets[-1] + widths[index - 1] + column_spacing)
        row_offsets = [top]
        for index in range(1, len(heights)):
            row_offsets.append(row_offsets[-1] + heights[index - 1] + row_spacing)
        for child in self.children:
            row, column, row_span, column_span = self._cell_for(child)
            slot_x = column_offsets[column]
            slot_y = row_offsets[row]
            slot_width = sum(widths[column:column + column_span]) + column_spacing * (column_span - 1)
            slot_height = sum(heights[row:row + row_span]) + row_spacing * (row_span - 1)
            child.arrange(slot_x, slot_y, slot_width, slot_height)
