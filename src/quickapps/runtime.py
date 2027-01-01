"""Single-foreground quick app runtime with lifecycle and error isolation."""
from .context import (
    QuickAppClock,
    QuickAppContext,
    QuickAppKeys,
    QuickAppSystem,
    QuickAppUI,
)
from .storage import QuickAppStorage


class QuickAppRuntime:
    """Drives one QuickApp instance: start, key, tick, exit and cleanup."""

    __slots__ = (
        "app", "manifest", "context", "ui", "keys", "storage", "clock",
        "system", "started", "running", "exit_requested", "exit_reason",
        "error", "disposed", "on_exit_request",
    )

    def __init__(self, app, time_reader=None):
        manifest = app.manifest
        self.app = app
        self.manifest = manifest
        self.ui = QuickAppUI()
        self.ui.on_error = self._action_error
        self.keys = QuickAppKeys()
        self.storage = QuickAppStorage(app.directory)
        self.clock = QuickAppClock(time_reader)
        self.system = QuickAppSystem(self)
        self.context = QuickAppContext(
            manifest, self.ui, self.keys, self.storage, self.clock, self.system)
        self.started = False
        self.running = False
        self.exit_requested = False
        self.exit_reason = None
        self.error = None
        self.disposed = False
        self.on_exit_request = None

    def _handler(self, name):
        callback = self.app.namespace.get(name)
        if callable(callback):
            return callback
        return None

    def _fail(self, phase, exc):
        if self.error is None:
            self.error = "%s: %s" % (type(exc).__name__, exc)
        self.exit_requested = True
        self.exit_reason = "error"
        print("QUICKAPP_ERROR id=%s phase=%s %s"
              % (self.manifest.id, phase, self.error))
        try:
            import sys
            if hasattr(sys, "print_exception"):
                sys.print_exception(exc)
        except Exception:
            pass

    def _invoke(self, name, *args):
        callback = self._handler(name)
        if callback is None:
            return False
        try:
            callback(*args)
        except Exception as exc:
            self._fail(name, exc)
            return False
        return True

    def start(self):
        """Run on_start.  Return True when the app is ready to show."""
        if self.started:
            return True
        if self.disposed:
            return False
        self.running = True
        self._invoke("on_start", self.context)
        if self.exit_reason == "error":
            self.running = False
            return False
        self.started = True
        if not self.exit_requested:
            print("QUICKAPP_STARTED id=%s version=%s"
                  % (self.manifest.id, self.manifest.version))
        return True

    def handle_key(self, event, now_ms):
        if self.disposed or not self.started or self.exit_requested:
            return False
        self.clock._now_ms = now_ms
        self.keys.last = str(event.key)
        self.keys.kind = event.kind
        callback = self._handler("on_key")
        if callback is None:
            return False
        try:
            return bool(callback(self.context, event))
        except Exception as exc:
            self._fail("on_key", exc)
            return True

    def tick(self, now_ms):
        if self.disposed or not self.started or self.exit_requested:
            return False
        self.clock._now_ms = now_ms
        self._invoke("on_tick", self.context)
        return True

    def request_exit(self, reason="user"):
        if self.disposed or self.exit_requested:
            return
        self.exit_requested = True
        self.exit_reason = reason
        self._notify_exit_request()

    def _notify_exit_request(self):
        callback = self.on_exit_request
        if callback is None:
            return
        try:
            callback()
        except Exception as exc:
            if not self.disposed and self.error is None:
                self._fail("exit", exc)

    def _action_error(self, exc):
        if self.disposed or self.exit_requested:
            return
        self._fail("action", exc)
        self._notify_exit_request()

    def dispose(self):
        """Run on_exit once, drop runtime references and stop callbacks."""
        if self.disposed:
            return
        self.disposed = True
        self.on_exit_request = None
        if self.running:
            try:
                if self.error is None:
                    self._invoke("on_exit", self.context)
            finally:
                self.running = False
        self.ui.on_change = None
        self.ui.dispose()
        self.system._runtime = None
        print("QUICKAPP_STOPPED id=%s reason=%s error=%s"
              % (self.manifest.id, self.exit_reason or "-", self.error or "-"))
