from .core.host import Host
from .dispatcher import Dispatcher
from .input import InputService


class Application:
    """Owns a Host and Dispatcher and drives the input/present frame seams.

    Subclasses override initialize_host(host) to register platform and business
    services, and optionally initialize_app() to initialize devices. start()
    makes the app current, initializes it once, and discovers an already
    registered InputService. pump() takes one now, polls input, then flushes.
    Hardware setup and UI construction remain in the application/adapters.
    """

    _current = None

    def __init__(self, clock=None):
        self.host = Host()
        self.dispatcher = Dispatcher(clock)
        self.host.register(Dispatcher, self.dispatcher)
        self._host_initialized = False
        self._app_initialized = False
        self._running = False
        self._pumping = False
        self._input_service = None

    @classmethod
    def current(cls):
        app = Application._current
        if app is None:
            raise RuntimeError("No active Application")
        return app

    def initialize_host(self, host):
        """Register this application's services; called once by start()."""

    def initialize_app(self):
        """Initialize application devices; called once by start()."""

    def start(self):
        if self._running:
            return self
        if Application._current is not None:
            raise RuntimeError("Another Application is already running")
        Application._current = self
        try:
            if not self._host_initialized:
                self.initialize_host(self.host)
                self._host_initialized = True
            if not self._app_initialized:
                self.initialize_app()
                self._app_initialized = True
            if self.host.has_service(InputService):
                self._input_service = self.host.get_service(InputService)
            else:
                self._input_service = None
            self._running = True
        except BaseException:
            Application._current = None
            raise
        return self

    def stop(self):
        if not self._running:
            return
        self._running = False
        if Application._current is self:
            Application._current = None

    def pump(self, now_ms=None):
        """Advance one frame; returns how many tasks/frame calls ran."""
        if not self._running:
            raise RuntimeError("Application is not running")
        if self._pumping:
            raise RuntimeError("Application.pump is not reentrant")
        self._pumping = True
        try:
            if now_ms is None:
                now_ms = self.dispatcher.clock_now()
            if self._input_service is not None:
                self._input_service.pump(now_ms)
            return self.dispatcher.flush(now_ms)
        finally:
            self._pumping = False
