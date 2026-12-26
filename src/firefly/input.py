from .core.subscription import Subscription


def _hook_order(entry):
    return (entry[0], entry[1])


class InputService:
    """Polls an IKeyboard and dispatches key edges through ordered hooks.

    A hook is called with (event, now_ms); a truthy return handles the event,
    so later hooks and the fallback key handler are skipped. Lower priority
    numbers run first; registration order breaks ties. Tick callbacks run once
    at the start of each pump, before polling, with the same now value that is
    passed to every resulting key handler in that pump.
    """

    __slots__ = ("keyboard", "_hooks", "_ticks", "_next_sequence", "_handler", "_pumping")

    def __init__(self, keyboard):
        if keyboard is None:
            raise ValueError("keyboard must not be None")
        self.keyboard = keyboard
        self._hooks = []
        self._ticks = []
        self._next_sequence = 0
        self._handler = None
        self._pumping = False

    def add_hook(self, hook, priority=0):
        if not callable(hook):
            raise TypeError("hook must be callable")
        entry = [priority, self._next_sequence, hook, None]
        self._next_sequence += 1

        def detach(entry=entry):
            for index in range(len(self._hooks)):
                if self._hooks[index] is entry:
                    del self._hooks[index]
                    return

        subscription = Subscription(detach)
        entry[3] = subscription
        self._hooks.append(entry)
        self._hooks.sort(key=_hook_order)
        return subscription

    def add_tick(self, callback, priority=0):
        """Run callback(now_ms) once per pump before keyboard polling."""
        if not callable(callback):
            raise TypeError("tick callback must be callable")
        entry = [priority, self._next_sequence, callback, None]
        self._next_sequence += 1

        def detach(entry=entry):
            for index in range(len(self._ticks)):
                if self._ticks[index] is entry:
                    del self._ticks[index]
                    return

        subscription = Subscription(detach)
        entry[3] = subscription
        self._ticks.append(entry)
        self._ticks.sort(key=_hook_order)
        return subscription

    def set_key_handler(self, handler):
        if handler is not None and not callable(handler):
            raise TypeError("key handler must be callable or None")
        self._handler = handler

    def dispatch(self, event, now_ms):
        """Return True when a hook or the fallback handler consumed the event."""
        # A hook may dispose another hook while this snapshot is being walked.
        for entry in tuple(self._hooks):
            if entry[3].active and entry[2](event, now_ms):
                return True
        handler = self._handler
        if handler is not None and handler(event, now_ms):
            return True
        return False

    def pump(self, now_ms):
        """Poll once and deliver every returned event with the same now."""
        if now_ms is None:
            raise ValueError("InputService.pump requires now_ms")
        if self._pumping:
            raise RuntimeError("InputService.pump is not reentrant")
        self._pumping = True
        received = 0
        try:
            # A ticking callback may register/dispose ticks; this pump sees the
            # snapshot taken here, and detached entries are skipped in place.
            for entry in tuple(self._ticks):
                if entry[3].active:
                    entry[2](now_ms)
            for event in self.keyboard.poll(now_ms):
                received += 1
                self.dispatch(event, now_ms)
        finally:
            self._pumping = False
        return received
