"""Retained UI host: invalidation -> one layout -> clipped paint/upload."""
from .core.control import (Control, flatten_controls, effective_clips,
                           effective_clip_for, intersect_rects)
from .core.dirty import DirtyRegion
from .core.property import Invalidation
from .core.surface import RGB565Surface, RGB666Surface
from .dispatcher import Dispatcher


class RetainedHost:
    """Connects retained Controls to a renderer, a surface, and a Display.

    Property setters only call on_control_invalidated.  That marks a region and
    requests a frame; it never calls measure/arrange/render or the display.
    The Dispatcher-owned frame handler performs one layout (if measure was
    invalidated), renders each dirty rectangle through the root, and uploads
    only those rectangles.  A region past the threshold falls back to one full
    frame.  No hardware or legacy UI module is imported here.
    """
    __slots__ = (
        "_root", "_renderer", "_display", "_dispatcher", "_width", "_height",
        "_surface", "_dirty", "_measure_pending", "_disposed",
        "layout_count", "render_count", "present_count", "presented_regions",
        "last_regions", "last_full", "last_present_reason",
    )

    def __init__(self, root, renderer, display, width=320, height=240,
                 surface=None, dispatcher=None, max_dirty_fraction=0.5):
        if not isinstance(root, Control):
            raise TypeError("root must be a Control")
        if width <= 0 or height <= 0:
            raise ValueError("host dimensions must be positive")
        from . import themes as _themes
        if surface is None:
            if _themes.pixel_format() == "rgb666":
                surface = RGB666Surface(width, height)
            else:
                surface = RGB565Surface(width, height)
        if surface.width != width or surface.height != height:
            raise ValueError("surface dimensions must match the host frame")
        if dispatcher is None:
            dispatcher = Dispatcher()
        self._root = root
        self._renderer = renderer
        self._display = display
        self._dispatcher = dispatcher
        self._width = width
        self._height = height
        self._surface = surface
        self._dirty = DirtyRegion(width, height, max_dirty_fraction)
        self._measure_pending = False
        self._disposed = False
        self.layout_count = 0
        self.render_count = 0
        self.present_count = 0
        self.presented_regions = 0
        self.last_regions = ()
        self.last_full = False
        self.last_present_reason = None
        root._set_host(self)
        self._relayout(initial=True)
        self._invalidate_all('initial')
        if hasattr(renderer, 'invalidate'):
            renderer.invalidate(root)
        dispatcher.set_frame_handler(self._on_frame)
        _themes.watch_theme(self)

    def _theme_changed(self):
        # Buttons and other widgets read theme tokens when the native scene is
        # compiled, so a switch repaints the whole frame and recompiles it.
        self.invalidate(None)

    @property
    def dispatcher(self):
        return self._dispatcher

    @property
    def surface(self):
        return self._surface

    @property
    def dirty(self):
        return self._dirty

    @property
    def measure_pending(self):
        return self._measure_pending

    def _invalidate_all(self, reason):
        self._dirty.add((0, 0, self._width, self._height))
        self._dispatcher.request_render()

    def invalidate(self, rect=None):
        """Mark a region dirty (or the whole frame when rect is None)."""
        if self._disposed:
            return
        if rect is None:
            rect = (0, 0, self._width, self._height)
        self._dirty.add(rect)
        if hasattr(self._renderer, 'invalidate'):
            self._renderer.invalidate()
        self._dispatcher.request_render()

    def on_control_invalidated(self, control, kind):
        if self._disposed or kind == Invalidation.NONE:
            return
        if control._host is not self:
            return
        if kind == Invalidation.AFFECTS_MEASURE:
            self._measure_pending = True
        bounds = control._visual_bounds()
        if bounds is not None:
            visible = intersect_rects(bounds, effective_clip_for(control, self._width, self._height))
            if visible is not None:
                self._dirty.add(visible)
        if hasattr(self._renderer, 'invalidate'):
            self._renderer.invalidate()
        self._dispatcher.request_render()

    def _relayout(self, initial=False):
        controls = flatten_controls(self._root)
        previous = []
        if not initial:
            old_clips = effective_clips(controls, self._width, self._height)
            for index, control in enumerate(controls):
                previous.append((control.bounds, control._visual_bounds(), old_clips[index]))
        self._root.measure(self._width, self._height)
        # Parent slots are screen coordinates.  The root control honors its own
        # explicit size, alignment, constraints, and margins inside that slot.
        self._root.arrange(0, 0, self._width, self._height)
        self._measure_pending = False
        self.layout_count += 1
        if not initial:
            new_clips = effective_clips(controls, self._width, self._height)
            for index, control in enumerate(controls):
                old_bounds, old_visual, old_clip = previous[index]
                new_bounds = control.bounds
                new_visual = control._visual_bounds()
                new_clip = new_clips[index]
                if old_bounds != new_bounds:
                    if old_bounds is not None:
                        rect = intersect_rects(old_bounds, old_clip)
                        if rect is not None:
                            self._dirty.add(rect)
                    if new_bounds is not None:
                        rect = intersect_rects(new_bounds, new_clip)
                        if rect is not None:
                            self._dirty.add(rect)
                if old_visual != new_visual:
                    if old_visual is not None:
                        rect = intersect_rects(old_visual, old_clip)
                        if rect is not None:
                            self._dirty.add(rect)
                    if new_visual is not None:
                        rect = intersect_rects(new_visual, new_clip)
                        if rect is not None:
                            self._dirty.add(rect)

    def _on_frame(self, now_ms=None):
        if self._disposed:
            return
        if self._measure_pending:
            self._relayout()
        if not self._dirty.pending:
            return
        regions = self._dirty.rects
        full = self._dirty.full
        # Clear before calling out so invalidations raised during paint or
        # upload remain queued for the next frame instead of being lost.
        self._dirty.clear()
        try:
            for rect in regions:
                self._renderer.render(self._root, self._surface, clip=rect)
                self.render_count += 1
            if full:
                self._display.show(self._surface)
                self.last_present_reason = 'full'
            else:
                for rect in regions:
                    x, y, width, height = rect
                    self._display.show_region(self._surface.crop(x, y, width, height), x, y)
                    self.presented_regions += 1
                self.last_present_reason = 'region'
        except BaseException:
            for rect in regions:
                self._dirty.add(rect)
            self._dispatcher.request_render()
            raise
        self.present_count += 1
        self.last_regions = regions
        self.last_full = full

    def flush(self, now_ms=None):
        return self._dispatcher.flush(now_ms)

    def dispose(self):
        if self._disposed:
            return
        self._disposed = True
        from . import themes as _themes
        _themes.unwatch_theme(self)
        self._dispatcher.set_frame_handler(None)
        self._dirty.clear()
        self._root.dispose()
