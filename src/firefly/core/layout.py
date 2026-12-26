"""Avalonia-style layout values shared by controls and layout containers."""

START = 'start'
CENTER = 'center'
END = 'end'
STRETCH = 'stretch'
ALIGNMENTS = (START, CENTER, END, STRETCH)


class Thickness:
    """Immutable non-negative insets. Accepts scalar, (h/v) or (l/t/r/b)."""
    __slots__ = ('left', 'top', 'right', 'bottom')

    def __init__(self, left=0, top=None, right=None, bottom=None):
        if top is None:
            top = left
        if right is None:
            right = left
        if bottom is None:
            bottom = top
        for component in (left, top, right, bottom):
            _non_negative_int(component, 'thickness')
        self.left = left
        self.top = top
        self.right = right
        self.bottom = bottom

    @property
    def horizontal(self):
        return self.left + self.right

    @property
    def vertical(self):
        return self.top + self.bottom

    def __eq__(self, other):
        if isinstance(other, Thickness):
            return (self.left == other.left and self.top == other.top and
                    self.right == other.right and self.bottom == other.bottom)
        if isinstance(other, tuple) and len(other) == 4:
            return (self.left, self.top, self.right, self.bottom) == other
        return False

    def __ne__(self, other):
        return not self == other

    def __repr__(self):
        return 'Thickness(%d, %d, %d, %d)' % (self.left, self.top, self.right, self.bottom)


def _non_negative_int(value, label):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError('%s must be a non-negative integer' % label)
    return value


def validate_thickness(value):
    if isinstance(value, Thickness):
        return value
    if isinstance(value, bool):
        raise ValueError('thickness must be a non-negative integer or tuple')
    if isinstance(value, int):
        return Thickness(value)
    if isinstance(value, (tuple, list)):
        if len(value) == 2:
            return Thickness(value[0], value[1])
        if len(value) == 4:
            return Thickness(value[0], value[1], value[2], value[3])
    raise ValueError('thickness must be a non-negative integer or 2/4-tuple')


def validate_dimension(value):
    if value is None:
        return None
    return _non_negative_int(value, 'dimension')


def validate_minimum(value):
    if value is None:
        return 0
    return _non_negative_int(value, 'minimum dimension')


def validate_alignment(value):
    if not isinstance(value, str) or value not in ALIGNMENTS:
        raise ValueError('alignment must be start, center, end, or stretch')
    return value
