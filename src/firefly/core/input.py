class KeyEventKind:
    """The two edges reported by an input device; no timestamps are stored."""

    DOWN = "down"
    UP = "up"


class KeyEvent:
    """A logical key edge. The current time is supplied when it is dispatched."""

    __slots__ = ("key", "kind")

    def __init__(self, key, kind=KeyEventKind.DOWN):
        if key is None:
            raise ValueError("key must not be None")
        if kind not in (KeyEventKind.DOWN, KeyEventKind.UP):
            raise ValueError("kind must be KeyEventKind.DOWN or KeyEventKind.UP")
        self.key = key
        self.kind = kind

    def __repr__(self):
        return "KeyEvent(key=%r, kind=%r)" % (self.key, self.kind)

    def __eq__(self, other):
        if not isinstance(other, KeyEvent):
            return NotImplemented
        return self.key == other.key and self.kind == other.kind


class IKeyboard:
    """Platform keyboard contract. poll() returns KeyEvent objects, not raw tuples."""

    def poll(self, now_ms=None):
        raise NotImplementedError

    def close(self):
        raise NotImplementedError
