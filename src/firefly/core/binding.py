from .property import Property


class BindingMode:
    """Directions supported by :class:`Binding` and :meth:`Property.bind`.

    ``ONE_WAY`` is the historic source-to-target default on ``Binding``.
    ``Property.bind`` follows the reference framework and defaults to two-way.
    """

    ONE_WAY = "one_way"
    ONE_WAY_TO_SOURCE = "one_way_to_source"
    TWO_WAY = "two_way"

    # Names used by the amber/core reference are accepted as aliases.
    OneWay = ONE_WAY
    OneWayToSource = ONE_WAY_TO_SOURCE
    TwoWay = TWO_WAY


_MODES = (BindingMode.ONE_WAY, BindingMode.ONE_WAY_TO_SOURCE, BindingMode.TWO_WAY)


class Binding:
    """Synchronise two Property values without coupling their owners.

    ``convert`` transforms source -> target; ``reverse_convert`` transforms
    target -> source.  Omitted converters are identity functions.  ``mode``
    chooses which direction(s) are live; the default stays ONE_WAY for
    compatibility with the original Firefly skeleton.

    Writes are synchronous and only mutate Properties.  A control target still
    only becomes dirty; rendering remains the Dispatcher/RetainedHost job.
    No weak references or finalizers are used: call ``detach()`` explicitly.
    """

    __slots__ = (
        "source", "target", "convert", "reverse_convert", "mode",
        "_subscriptions", "_draining", "_source_dirty", "_target_dirty",
        "_writing_side", "_writing_value",
    )

    def __init__(self, source, target, convert=None, mode=BindingMode.ONE_WAY,
                 reverse_convert=None):
        if not isinstance(source, Property) or not isinstance(target, Property):
            raise TypeError("source and target must be Properties")
        if source is target:
            raise ValueError("source and target must be different Properties")
        if mode not in _MODES:
            raise ValueError("unknown binding mode: %r" % (mode,))
        if convert is not None and not callable(convert):
            raise TypeError("convert must be callable or None")
        if reverse_convert is not None and not callable(reverse_convert):
            raise TypeError("reverse_convert must be callable or None")
        if mode == BindingMode.TWO_WAY and convert is not None and reverse_convert is None:
            raise ValueError("two-way conversion requires reverse_convert")

        self.source = source
        self.target = target
        self.convert = convert
        self.reverse_convert = reverse_convert
        self.mode = mode
        self._subscriptions = []
        self._draining = False
        self._source_dirty = False
        self._target_dirty = False
        self._writing_side = None
        self._writing_value = None
        try:
            if mode != BindingMode.ONE_WAY_TO_SOURCE:
                self._subscriptions.append(source.subscribe(self._on_source_changed))
            if mode != BindingMode.ONE_WAY:
                self._subscriptions.append(target.subscribe(self._on_target_changed))
            # Source is authoritative on construction, as in the original
            # one-way Binding.  OneWayToSource seeds from the target instead.
            if mode == BindingMode.ONE_WAY_TO_SOURCE:
                self._target_dirty = True
            else:
                self._source_dirty = True
            self._drain()
        except BaseException:
            self.detach()
            raise

    @property
    def active(self):
        return self._subscriptions is not None

    def _converted_from_source(self, value):
        if self.convert is None:
            return value
        return self.convert(value)

    def _converted_from_target(self, value):
        if self.reverse_convert is None:
            return value
        return self.reverse_convert(value)

    def _on_source_changed(self, prop, old_value, new_value):
        if self._subscriptions is None:
            return
        # Ignore only the notification caused by this binding's own write of
        # this exact value.  A different reentrant write must still converge.
        if self._writing_side == "source" and new_value == self._writing_value:
            return
        self._source_dirty = True
        self._drain()

    def _on_target_changed(self, prop, old_value, new_value):
        if self._subscriptions is None:
            return
        if self._writing_side == "target" and new_value == self._writing_value:
            return
        self._target_dirty = True
        self._drain()

    def _write_target(self, value):
        # The marker suppresses our own echo while the target notifies its
        # other subscribers.  Their reentrant writes are queued by _drain.
        self._writing_side = "target"
        self._writing_value = value
        try:
            self.target.set(value)
        finally:
            self._writing_side = None
            self._writing_value = None

    def _write_source(self, value):
        self._writing_side = "source"
        self._writing_value = value
        try:
            self.source.set(value)
        finally:
            self._writing_side = None
            self._writing_value = None

    def _drain(self):
        if self._draining or self._subscriptions is None:
            return
        self._draining = True
        try:
            while self._subscriptions is not None and (self._source_dirty or self._target_dirty):
                if self._source_dirty:
                    self._source_dirty = False
                    value = self._converted_from_source(self.source.get())
                    if self._subscriptions is None:
                        break
                    self._write_target(value)
                elif self._target_dirty:
                    self._target_dirty = False
                    value = self._converted_from_target(self.target.get())
                    if self._subscriptions is None:
                        break
                    self._write_source(value)
        finally:
            self._draining = False

    def detach(self):
        """Stop both directions and release every subscription (idempotent)."""
        if self._subscriptions is None:
            return False
        subscriptions = self._subscriptions
        self._subscriptions = None
        self._source_dirty = False
        self._target_dirty = False
        for subscription in subscriptions:
            subscription.dispose()
        return True
