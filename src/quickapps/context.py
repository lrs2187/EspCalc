"""Objects handed to a quick app through its lifecycle callbacks."""
from firefly.controls.content_view import ContentView
from firefly.core.control import flatten_controls
from .storage import QuickAppStorage


def _guard_action(action, ui):
    """Keep an app action exception inside the app runtime."""
    def invoke(now_ms):
        try:
            return action(now_ms)
        except Exception as exc:
            callback = ui.on_error
            if callback is not None:
                callback(exc)
            return False
    return invoke


class QuickAppUI:
    """The Firefly ContentView owned by a quick app.

    The app builds a ContentView and publishes it with set_view().  Firefly
    owns measure, arrange, focus, theme binding and rendering; the host view
    only mounts the published ContentView.
    """

    __slots__ = ("_view", "on_change", "on_error")

    def __init__(self):
        self._view = None
        self.on_change = None
        self.on_error = None

    @property
    def view(self):
        return self._view

    def set_view(self, view):
        if view is self._view:
            return False
        if view is not None:
            if not isinstance(view, ContentView):
                raise TypeError("set_view expects a Firefly ContentView or None")
            if view.parent is not None:
                raise ValueError("set_view view must not already have a parent")
            if view._disposed:
                raise ValueError("set_view view has been disposed")
        old = self._view
        if view is not None:
            for child in flatten_controls(view):
                action = getattr(child, "action", None)
                if callable(action):
                    child.action = _guard_action(action, self)
        self._view = view
        if old is not None and old.parent is None:
            old.dispose()
        self._changed()
        return True

    def dispose(self):
        self.on_change = None
        self.on_error = None
        view = self._view
        self._view = None
        if view is not None and not view._disposed:
            view.dispose()

    def _changed(self):
        callback = self.on_change
        if callback is not None:
            callback()


class QuickAppKeys:
    """The most recent key seen by the app (also passed to on_key)."""

    __slots__ = ("last", "kind")

    def __init__(self):
        self.last = None
        self.kind = None


class QuickAppClock:
    __slots__ = ("_now_ms", "time_reader")

    def __init__(self, time_reader=None):
        self._now_ms = 0
        self.time_reader = time_reader

    def now_ms(self):
        return self._now_ms

    def time_text(self):
        reader = self.time_reader
        if reader is None:
            return "--:--"
        try:
            value = reader(self._now_ms)
        except Exception:
            return "--:--"
        if value:
            return value[0]
        return "--:--"


class QuickAppSystem:
    __slots__ = ("_runtime",)

    def __init__(self, runtime):
        self._runtime = runtime

    def exit(self):
        runtime = self._runtime
        if runtime is not None:
            runtime.request_exit("user")


class QuickAppContext:
    """Attribute bag exposed to on_start/on_key/on_tick/on_exit."""

    __slots__ = ("api", "id", "name", "version", "manifest",
                 "_ui", "keys", "storage", "clock", "system")

    def __init__(self, manifest, ui, keys, storage, clock, system):
        self.api = manifest.api
        self.id = manifest.id
        self.name = manifest.name
        self.version = manifest.version
        self.manifest = manifest
        self._ui = ui
        self.keys = keys
        self.storage = storage
        self.clock = clock
        self.system = system

    def set_view(self, view):
        """Publish this app's Firefly ContentView in the host page."""
        return self._ui.set_view(view)
