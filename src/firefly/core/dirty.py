"""Rectangle bookkeeping: merge overlapping/touching regions, cap at a frame."""


def _intersect(rect, width, height):
    x, y, w, h = rect
    x0 = x if x > 0 else 0
    y0 = y if y > 0 else 0
    x1 = x + w
    y1 = y + h
    if x1 > width:
        x1 = width
    if y1 > height:
        y1 = height
    if x0 >= x1 or y0 >= y1:
        return None
    return (x0, y0, x1 - x0, y1 - y0)


def _touches(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax <= bx + bw and bx <= ax + aw and ay <= by + bh and by <= ay + ah


def _union(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    x0 = ax if ax < bx else bx
    y0 = ay if ay < by else by
    ax1 = ax + aw
    bx1 = bx + bw
    ay1 = ay + ah
    by1 = by + bh
    x1 = ax1 if ax1 > bx1 else bx1
    y1 = ay1 if ay1 > by1 else by1
    return (x0, y0, x1 - x0, y1 - y0)


class DirtyRegion:
    """Coalesce pending rectangles; become a full-frame fallback past a cap."""
    __slots__ = ("width", "height", "max_dirty_fraction", "_rects", "_full")

    def __init__(self, width, height, max_dirty_fraction=0.5):
        if width <= 0 or height <= 0:
            raise ValueError("frame dimensions must be positive")
        if max_dirty_fraction <= 0 or max_dirty_fraction > 1:
            raise ValueError("max_dirty_fraction must be in (0, 1]")
        self.width = width
        self.height = height
        self.max_dirty_fraction = max_dirty_fraction
        self._rects = []
        self._full = False

    @property
    def pending(self):
        return bool(self._rects)

    @property
    def full(self):
        return self._full

    @property
    def rects(self):
        return tuple(self._rects)

    def add(self, rect):
        if self._full:
            return
        clipped = _intersect(rect, self.width, self.height)
        if clipped is None:
            return
        self._rects.append(clipped)
        changed = True
        while changed:
            changed = False
            i = 0
            while i < len(self._rects):
                j = i + 1
                while j < len(self._rects):
                    if _touches(self._rects[i], self._rects[j]):
                        self._rects[i] = _union(self._rects[i], self._rects[j])
                        del self._rects[j]
                        changed = True
                    else:
                        j += 1
                i += 1
        covered = 0
        for item in self._rects:
            covered += item[2] * item[3]
        if covered >= self.width * self.height * self.max_dirty_fraction:
            self._full = True
            self._rects = [(0, 0, self.width, self.height)]

    def clear(self):
        self._rects = []
        self._full = False
