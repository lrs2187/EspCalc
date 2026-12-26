import time


def _clock_ms():
    ticks_ms = getattr(time, "ticks_ms", None)
    if ticks_ms is not None:
        return ticks_ms()
    return int(time.monotonic() * 1000)


class Dispatcher:
    """Runs posted work and one coalesced frame handler against a supplied now.

    Callbacks receive now_ms explicitly. A flush works from a FIFO snapshot:
    work posted while it runs waits for the next flush. request_render()
    coalesces any number of invalidations into one frame handler call after
    that flush's posted work. A frame request raised by the frame handler
    itself is kept for the next flush.
    """

    __slots__ = ("_clock", "_tasks", "_frame_handler", "_frame_requested",
                 "_flushing", "_now")

    def __init__(self, clock=None):
        if clock is not None and not callable(clock):
            raise TypeError("clock must be callable or None")
        self._clock = _clock_ms if clock is None else clock
        self._tasks = []
        self._frame_handler = None
        self._frame_requested = False
        self._flushing = False
        self._now = None

    @property
    def now(self):
        return self._now

    def clock_now(self):
        return self._clock()

    def post(self, callback):
        if not callable(callback):
            raise TypeError("callback must be callable")
        self._tasks.append(callback)

    def set_frame_handler(self, handler):
        if handler is not None and not callable(handler):
            raise TypeError("frame handler must be callable or None")
        self._frame_handler = handler

    def request_render(self):
        self._frame_requested = True

    def flush(self, now_ms=None):
        if self._flushing:
            raise RuntimeError("Dispatcher.flush is not reentrant")
        if now_ms is None:
            now_ms = self.clock_now()
        self._now = now_ms
        self._flushing = True
        processed = 0
        try:
            tasks = self._tasks
            self._tasks = []
            for callback in tasks:
                callback(now_ms)
                processed += 1
            if self._frame_requested and self._frame_handler is not None:
                self._frame_requested = False
                self._frame_handler(now_ms)
                processed += 1
        finally:
            self._flushing = False
        return processed
