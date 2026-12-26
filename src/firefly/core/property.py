from .subscription import Subscription


class Invalidation:
    """What a Property setter asks its owner to mark dirty; it never paints."""

    NONE = 0
    AFFECTS_RENDER = 1
    AFFECTS_MEASURE = 2


class Property:
    """A value object with synchronous, explicit change subscriptions."""

    __slots__ = ("_value", "_invalidation", "_listeners", "_validator")

    def __init__(self, default=None, invalidation=Invalidation.NONE, validator=None):
        if invalidation is None:
            invalidation = Invalidation.NONE
        if validator is not None and not callable(validator):
            raise TypeError("validator must be callable or None")
        self._validator = validator
        if validator is not None:
            default = validator(default)
        self._value = default
        self._invalidation = invalidation
        self._listeners = []

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, new_value):
        self.set(new_value)

    @property
    def invalidation(self):
        return self._invalidation

    def get(self):
        return self._value

    def set(self, new_value):
        """Update first, then notify in subscription order; return whether it changed."""
        if self._validator is not None:
            # Validation and normalisation happen before touching the value or
            # notifying subscribers; a rejected write is completely inert.
            new_value = self._validator(new_value)
        old_value = self._value
        if old_value == new_value:
            return False
        self._value = new_value
        # Subscription changes during notification affect the next set, not this one.
        listeners = tuple(self._listeners)
        for entry in listeners:
            if entry[0].active:
                entry[1](self, old_value, new_value)
        return True

    def subscribe(self, listener):
        if not callable(listener):
            raise TypeError("listener must be callable")
        entry = [None, listener]

        def detach(entry=entry):
            self._remove_listener(entry)

        subscription = Subscription(detach)
        entry[0] = subscription
        self._listeners.append(entry)
        return subscription

    def bind(self, source, mode=None, convert=None, reverse_convert=None):
        """Bind this property to ``source`` and return the Binding handle.

        Like the reference framework, ``property.bind(source)`` defaults to
        two-way.  Use BindingMode.ONE_WAY or ONE_WAY_TO_SOURCE for one-sided
        propagation.  ``convert`` applies source -> this property and
        ``reverse_convert`` applies this property -> source.
        """
        from .binding import Binding, BindingMode
        if mode is None:
            mode = BindingMode.TWO_WAY
        return Binding(source, self, convert=convert, mode=mode,
                       reverse_convert=reverse_convert)

    def _remove_listener(self, entry):
        for index in range(len(self._listeners)):
            if self._listeners[index] is entry:
                del self._listeners[index]
                return
