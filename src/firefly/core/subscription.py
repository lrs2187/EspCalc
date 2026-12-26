class Subscription:
    """A one-shot cancellation handle for listeners registered with the core."""

    __slots__ = ("_dispose", "active")

    def __init__(self, dispose):
        if not callable(dispose):
            raise TypeError("dispose must be callable")
        self._dispose = dispose
        self.active = True

    def dispose(self):
        """Detach without depending on weak references or finalizers."""
        if not self.active:
            return False
        self.active = False
        dispose = self._dispose
        self._dispose = None
        dispose()
        return True
