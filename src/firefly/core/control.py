from .property import Invalidation
from .property import Property
from .layout import (Thickness, validate_alignment, validate_dimension,
                     validate_minimum, validate_thickness)


class Control:
    """Base retained control: explicit property subscriptions and tree bounds.

    A Property setter only marks invalidation through this control's host.  It
    never paints or lays out synchronously. Parents own placement: controls
    declare size/margins/alignment, while only Canvas can place a child explicitly.
    """
    __slots__ = (
        "width", "height", "min_width", "min_height", "max_width", "max_height",
        "margin", "horizontal_alignment", "vertical_alignment", "bounds",
        "parent", "children", "_host", "_measured_width", "_measured_height",
        "_desired_width", "_desired_height", "_property_subscriptions",
        "_invalid_bounds", "_disposed", "_theme_bindings",
    )

    def __init__(self, width=None, height=None, min_width=0, min_height=0,
                 max_width=None, max_height=None, margin=0,
                 horizontal_alignment='stretch', vertical_alignment='stretch'):
        self.bounds = None
        self.parent = None
        self.children = []
        self._host = None
        self._measured_width = 0
        self._measured_height = 0
        self._desired_width = 0
        self._desired_height = 0
        self._property_subscriptions = []
        self._invalid_bounds = None
        self._disposed = False
        self._theme_bindings = []
        from .. import themes as _themes
        _themes.watch_theme(self)
        m = Invalidation.AFFECTS_MEASURE
        self.width = Property(width, m, validate_dimension)
        self.height = Property(height, m, validate_dimension)
        self.min_width = Property(min_width, m, validate_minimum)
        self.min_height = Property(min_height, m, validate_minimum)
        self.max_width = Property(max_width, m, validate_dimension)
        self.max_height = Property(max_height, m, validate_dimension)
        self.margin = Property(margin, m, validate_thickness)
        self.horizontal_alignment = Property(horizontal_alignment, m, validate_alignment)
        self.vertical_alignment = Property(vertical_alignment, m, validate_alignment)
        for prop in (self.width, self.height, self.min_width, self.min_height,
                     self.max_width, self.max_height, self.margin,
                     self.horizontal_alignment, self.vertical_alignment):
            self._watch(prop)

    def _watch(self, prop):
        subscription = prop.subscribe(self._on_property_change)
        self._property_subscriptions.append(subscription)
        return subscription

    def _on_property_change(self, prop, old, new):
        kind = prop.invalidation
        if kind != Invalidation.NONE:
            self._invalidate(kind)

    def _invalidate(self, kind):
        if self._host is not None:
            self._host.on_control_invalidated(self, kind)

    def bind_theme(self, prop, role, backdrop=None, alpha=None):
        """Keep ``prop`` in sync with an active-theme role.

        With ``backdrop`` the value is the blended colour of ``role`` over
        ``backdrop`` at ``alpha``.  Roles missing from a custom theme are
        skipped rather than raising during a theme switch.
        """
        if not isinstance(prop, Property):
            raise TypeError("bind_theme expects a Property")
        if not isinstance(role, str) or not role:
            raise ValueError("theme role must be a non-empty string")
        if (backdrop is None) != (alpha is None):
            raise ValueError("blended theme colours need both backdrop and alpha")
        self._theme_bindings.append((prop, role, backdrop, alpha))
        self._refresh_theme_binding(prop, role, backdrop, alpha)
        return self

    @staticmethod
    def _resolve_theme_value(role, backdrop, alpha):
        from .. import themes as _themes
        if backdrop is None:
            return _themes.color(role)
        return _themes.blend(role, backdrop, alpha)

    def _refresh_theme_binding(self, prop, role, backdrop, alpha):
        try:
            value = self._resolve_theme_value(role, backdrop, alpha)
        except KeyError:
            return False
        prop.set(value)
        return True

    def _theme_changed(self):
        if self._disposed:
            return
        for prop, role, backdrop, alpha in tuple(self._theme_bindings):
            self._refresh_theme_binding(prop, role, backdrop, alpha)

    def set_invalidation_bounds(self, rect):
        """Optionally widen the region a property change marks dirty."""
        self._invalid_bounds = rect

    def _visual_bounds(self):
        if self._invalid_bounds is not None:
            return self._invalid_bounds
        return self.bounds

    def _clip_bounds(self):
        """Optional rectangle inherited as a paint clip by this subtree."""
        return None

    # Focus and input hooks.  Plain presentation controls ignore them; widgets
    # that participate in navigation override only what they need.
    def is_focusable(self):
        return False

    def on_focused_changed(self, focused):
        pass

    def activate(self, now_ms):
        return False

    def handle_key(self, event, now_ms):
        return False

    def handle_back(self, now_ms):
        return False

    def _set_host(self, host):
        self._host = host
        for child in self.children:
            child._set_host(host)

    def add(self, child):
        if not isinstance(child, Control):
            raise TypeError("children must be Controls")
        if child is self or child.parent is not None:
            raise ValueError("control already has a parent")
        cursor = self
        while cursor is not None:
            if cursor is child:
                raise ValueError("control cannot contain itself")
            cursor = cursor.parent
        self.children.append(child)
        child.parent = self
        if self._host is not None:
            child._set_host(self._host)
            self._invalidate(Invalidation.AFFECTS_MEASURE)
        return child

    def remove(self, child):
        """Detach a direct child, retaining a dirty region for its old subtree."""
        if child.parent is not self:
            raise ValueError("control is not a child of this parent")
        host = self._host
        if host is not None:
            for item in flatten_controls(child):
                host.on_control_invalidated(item, Invalidation.AFFECTS_MEASURE)
        self.children.remove(child)
        child.parent = None
        if host is not None:
            self._invalidate(Invalidation.AFFECTS_MEASURE)
            child._set_host(None)
        return child

    def measure(self, available_width, available_height):
        margin = self.margin.value
        inner_width = (None if available_width is None else
                       self._subtract(available_width, margin.horizontal, 'available width'))
        inner_height = (None if available_height is None else
                        self._subtract(available_height, margin.vertical, 'available height'))
        natural_width, natural_height = self._measure(inner_width, inner_height)
        width = self._constrain(natural_width, self.width.value,
                                self.min_width.value, self.max_width.value, 'width')
        height = self._constrain(natural_height, self.height.value,
                                 self.min_height.value, self.max_height.value, 'height')
        self._measured_width = width
        self._measured_height = height
        self._desired_width = width + margin.horizontal
        self._desired_height = height + margin.vertical
        return self._desired_width, self._desired_height

    def _measure(self, available_width, available_height):
        return 0, 0

    @staticmethod
    def _subtract(available, inset, label):
        if isinstance(available, bool) or not isinstance(available, int):
            raise ValueError('%s must be an integer or None' % label)
        remaining = available - inset
        return remaining if remaining > 0 else 0

    @staticmethod
    def _constrain(natural, explicit, minimum, maximum, label):
        value = natural if explicit is None else explicit
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError('%s measurement must be a non-negative integer' % label)
        if value < minimum:
            value = minimum
        if maximum is not None and value > maximum:
            value = maximum
        if value < 0:
            value = 0
        return value

    def arrange(self, slot_x, slot_y, slot_width, slot_height):
        """Arrange inside the parent's slot, honouring own margin/alignment."""
        if isinstance(slot_width, bool) or not isinstance(slot_width, int) or slot_width < 0:
            raise ValueError('slot width must be a non-negative integer')
        if isinstance(slot_height, bool) or not isinstance(slot_height, int) or slot_height < 0:
            raise ValueError('slot height must be a non-negative integer')
        margin = self.margin.value
        available_width = slot_width - margin.horizontal
        if available_width < 0:
            available_width = 0
        available_height = slot_height - margin.vertical
        if available_height < 0:
            available_height = 0
        width = self._arranged_extent(self.width.value, self._measured_width,
                                      available_width, self.horizontal_alignment.value,
                                      self.min_width.value, self.max_width.value)
        height = self._arranged_extent(self.height.value, self._measured_height,
                                       available_height, self.vertical_alignment.value,
                                       self.min_height.value, self.max_height.value)
        offset_x = self._alignment_offset(available_width, width, self.horizontal_alignment.value)
        offset_y = self._alignment_offset(available_height, height, self.vertical_alignment.value)
        self.bounds = (slot_x + margin.left + offset_x,
                       slot_y + margin.top + offset_y, width, height)
        self._arrange_children()

    @staticmethod
    def _arranged_extent(explicit, measured, available, alignment, minimum, maximum):
        if alignment == 'stretch' and explicit is None:
            size = available
            if size < minimum:
                size = minimum
            if maximum is not None and size > maximum:
                size = maximum
            if size < 0:
                size = 0
            return size
        return measured

    @staticmethod
    def _alignment_offset(available, actual, alignment):
        leftover = available - actual
        if leftover <= 0:
            return 0
        if alignment == 'center':
            return leftover // 2
        if alignment == 'end':
            return leftover
        return 0

    def _arrange_children(self):
        pass

    def dispose(self):
        """Explicitly drop subscriptions and child links (no weakrefs)."""
        if self._disposed:
            return
        self._disposed = True
        self._dispose_contents()

    def _dispose_contents(self):
        # Subclasses may mark themselves disposed before releasing callbacks to
        # prevent reentrancy; they still need the retained tree cleanup.
        from .. import themes as _themes
        _themes.unwatch_theme(self)
        self._theme_bindings = []
        for subscription in self._property_subscriptions:
            subscription.dispose()
        self._property_subscriptions = []
        for child in self.children:
            child.dispose()
            child.parent = None
        self.children = []
        self._host = None
        self.parent = None
        self.bounds = None


def flatten_controls(root):
    """Return controls in paint/pre-order (parents before children)."""
    result = []
    pending = [root]
    while pending:
        control = pending.pop()
        result.append(control)
        children = control.children
        for index in range(len(children) - 1, -1, -1):
            pending.append(children[index])
    return result


def effective_clips(controls, width, height):
    """Clipping rectangles aligned with a parent-first control sequence.

    Screen bounds are the initial clip; each control can narrow it for itself
    and descendants through _clip_bounds().  Used both by native scene
    compilation and by the host when clipping layout-damage rectangles.
    """
    if width <= 0 or height <= 0:
        raise ValueError("clips need positive surface dimensions")
    inherited = {}
    result = []
    for control in controls:
        if control.parent is None:
            rect = (0, 0, width, height)
        else:
            rect = inherited.get(id(control.parent), (0, 0, width, height))
        own = control._clip_bounds()
        if own is not None:
            x, y, w, h = own
            rx0 = rect[0] if rect[0] > x else x
            ry0 = rect[1] if rect[1] > y else y
            right = rect[0] + rect[2]
            own_right = x + w
            bottom = rect[1] + rect[3]
            own_bottom = y + h
            rx1 = right if right < own_right else own_right
            ry1 = bottom if bottom < own_bottom else own_bottom
            if rx0 >= rx1 or ry0 >= ry1:
                rect = (0, 0, 0, 0)
            else:
                rect = (rx0, ry0, rx1 - rx0, ry1 - ry0)
        inherited[id(control)] = rect
        result.append(rect)
    return tuple(result)


def effective_clip_for(control, width, height):
    """Intersect a control's own and ancestor clips with the screen."""
    chain = []
    cursor = control
    while cursor is not None:
        chain.append(cursor)
        cursor = cursor.parent
    rect = (0, 0, width, height)
    for index in range(len(chain) - 1, -1, -1):
        own = chain[index]._clip_bounds()
        if own is None:
            continue
        x, y, w, h = own
        rx0 = rect[0] if rect[0] > x else x
        ry0 = rect[1] if rect[1] > y else y
        right = rect[0] + rect[2]
        own_right = x + w
        bottom = rect[1] + rect[3]
        own_bottom = y + h
        rx1 = right if right < own_right else own_right
        ry1 = bottom if bottom < own_bottom else own_bottom
        if rx0 >= rx1 or ry0 >= ry1:
            return (0, 0, 0, 0)
        rect = (rx0, ry0, rx1 - rx0, ry1 - ry0)
    return rect


def intersect_rects(one, two):
    """Return the overlapping rectangle or None."""
    x0 = one[0] if one[0] > two[0] else two[0]
    y0 = one[1] if one[1] > two[1] else two[1]
    right = one[0] + one[2]
    other_right = two[0] + two[2]
    x1 = right if right < other_right else other_right
    bottom = one[1] + one[3]
    other_bottom = two[1] + two[3]
    y1 = bottom if bottom < other_bottom else other_bottom
    if x0 >= x1 or y0 >= y1:
        return None
    return (x0, y0, x1 - x0, y1 - y0)
