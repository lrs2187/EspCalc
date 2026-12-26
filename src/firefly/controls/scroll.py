"""Vertically scrolling viewport for one auto-layout content root."""
from ..core.property import Invalidation
from .basic import Border


class ScrollViewer(Border):
    """Clip one retained content root and offset it vertically by scroll_y.

    The content root is laid out with its natural height at the viewport width.
    Parents size the viewport through the ordinary width/height/margin/alignment
    properties.  Content never uses screen or parent coordinates of its own.
    ensure_visible scrolls the minimum distance needed to include a descendant
    visual bounds (including any focus-ring outset).  Requesting a scroll only
    schedules measure/render invalidation; it never paints synchronously.
    """
    __slots__ = ("_scroll_y", "_arranged_scroll_y", "_content_width",
                 "_content_height", "_viewport_height", "_max_scroll",
                 "_pending_visible")

    def __init__(self, children=None, width=None, height=None, background=None,
                 min_width=0, min_height=0, max_width=None, max_height=None,
                 margin=0, horizontal_alignment="stretch",
                 vertical_alignment="stretch"):
        if children is not None and len(children) > 1:
            raise ValueError("ScrollViewer accepts at most one content child")
        Border.__init__(self, width=width, height=height, min_width=min_width,
                        min_height=min_height, max_width=max_width, max_height=max_height,
                        margin=margin, horizontal_alignment=horizontal_alignment,
                        vertical_alignment=vertical_alignment, background=background)
        self._scroll_y = 0
        self._arranged_scroll_y = 0
        self._content_width = 0
        self._content_height = 0
        self._viewport_height = 0
        self._max_scroll = 0
        self._pending_visible = None
        if children:
            self.add(children[0])

    @property
    def content(self):
        if not self.children:
            return None
        return self.children[0]

    def add(self, child):
        if self.children:
            raise ValueError("ScrollViewer accepts one content child")
        return Border.add(self, child)

    @property
    def scroll_y(self):
        return self._scroll_y

    @property
    def content_width(self):
        return self._content_width

    @property
    def content_height(self):
        return self._content_height

    @property
    def viewport_height(self):
        return self._viewport_height

    @property
    def max_scroll(self):
        return self._max_scroll

    def _clip_bounds(self):
        return self.bounds

    def _measure(self, available_width, available_height):
        content = self.content
        if content is None:
            self._content_width = 0
            self._content_height = 0
            width = self.width.value
            height = self.height.value
            if width is None:
                width = available_width if available_width is not None else 0
            if height is None:
                height = available_height if available_height is not None else 0
            return width, height
        hint = self.width.value if self.width.value is not None else available_width
        content_width, content_height = content.measure(hint, None)
        self._content_width = content_width
        self._content_height = content_height
        width = self.width.value
        height = self.height.value
        if width is None:
            width = content_width
        if height is None:
            height = available_height if available_height is not None else content_height
        viewport = height
        max_scroll = content_height - viewport
        self._viewport_height = viewport
        self._max_scroll = max_scroll if max_scroll > 0 else 0
        return width, height

    def _clamp_scroll(self, value):
        if value < 0:
            return 0
        if value > self._max_scroll:
            return self._max_scroll
        return value

    def _place_content(self):
        x, y, width, unused_height = self.bounds
        offset = self._scroll_y
        self._arranged_scroll_y = offset
        content = self.content
        if content is not None:
            content.arrange(x, y - offset, width, content._desired_height)

    def _is_descendant(self, control):
        cursor = control
        while cursor is not None:
            if cursor is self:
                return control is not self
            cursor = cursor.parent
        return False

    def _scroll_target_for(self, control):
        visual = control._visual_bounds()
        if visual is None or self.bounds is None:
            return None
        viewport_top = self.bounds[1]
        viewport_bottom = viewport_top + self.bounds[3]
        top = visual[1]
        bottom = top + visual[3]
        # Bounds reflect the last arranged offset.  Repeated focus moves before
        # a flush must build on that offset and the already requested scroll.
        shift = self._arranged_scroll_y - self._scroll_y
        effective_top = top + shift
        effective_bottom = bottom + shift
        if effective_top < viewport_top:
            return self._clamp_scroll(self._arranged_scroll_y + top - viewport_top)
        if effective_bottom > viewport_bottom:
            return self._clamp_scroll(self._arranged_scroll_y + bottom - viewport_bottom)
        return self._scroll_y

    def _arrange_children(self):
        self._viewport_height = self.bounds[3]
        max_scroll = self._content_height - self._viewport_height
        self._max_scroll = max_scroll if max_scroll > 0 else 0
        self._scroll_y = self._clamp_scroll(self._scroll_y)
        self._place_content()
        if self.children:
            # Report the width the content actually received after alignment;
            # stretch can differ from its natural desired width.
            self._content_width = self.children[0].bounds[2]
        target = self._pending_visible
        if target is not None:
            self._pending_visible = None
            if self._is_descendant(target):
                wanted = self._scroll_target_for(target)
                if wanted is not None and wanted != self._scroll_y:
                    self._scroll_y = wanted
                    self._place_content()

    def scroll_to(self, y):
        """Request a clamped vertical content offset; invalidation stays deferred."""
        target = self._clamp_scroll(y)
        if target == self._scroll_y:
            return False
        self._scroll_y = target
        self._invalidate(Invalidation.AFFECTS_MEASURE)
        return True

    def scroll_by(self, delta):
        return self.scroll_to(self._scroll_y + delta)

    def ensure_visible(self, control):
        """Scroll just enough to reveal a descendant visual bounds."""
        if not self._is_descendant(control):
            return False
        if self.bounds is None or control._visual_bounds() is None:
            self._pending_visible = control
            return False
        self._pending_visible = None
        target = self._scroll_target_for(control)
        if target is None or target == self._scroll_y:
            return False
        self._scroll_y = target
        self._invalidate(Invalidation.AFFECTS_MEASURE)
        return True
