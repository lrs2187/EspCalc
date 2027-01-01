"""EspCalc composition root for the retained Firefly UI.

The application owns only wiring, services and clock updates; each view pushes
its own child pages through its Navigator.  Platform drivers are passed in as
the existing keyboard/display interfaces or their thin adapters; host tests
can therefore exercise the same stack without hardware.
"""
from firefly.application import Application
from firefly.controls import FocusWrapper, NavigationView
from firefly.core.focus import FocusManager
from firefly.input import InputService
from firefly.native import NativeRenderer
from firefly.rendering import RetainedHost
from views.common.status_bar import CLOCK_FALLBACK
from views.home import build_home


class EspCalcApp(Application):
    """Home -> menu -> editor/message stack using the retained services."""

    def __init__(self, keyboard, display, renderer=None, clock=None,
                 time_text=CLOCK_FALLBACK, colon_visible=True, time_reader=None,
                 settings=None, backlight=None):
        if keyboard is None:
            raise ValueError("keyboard must not be None")
        if display is None:
            raise ValueError("display must not be None")
        if time_reader is not None and not callable(time_reader):
            raise TypeError("time_reader must be callable or None")
        if backlight is not None and not callable(backlight):
            raise TypeError("backlight must be callable or None")
        Application.__init__(self, clock=clock)
        self.keyboard = keyboard
        self.display = display
        self.renderer = renderer
        self.time_reader = time_reader
        self.settings = settings
        self.backlight = backlight
        self._time_text = time_text
        self._time_colon = colon_visible
        self.input_service = None
        self.focus_manager = None
        self.navigation = None
        self.root = None
        self.home = None
        self.ui_host = None
        self.last_action = None
        self._tick_subscription = None
        self._disposed = False

    def initialize_host(self, host):
        service = InputService(self.keyboard)
        self.input_service = service
        host.register(InputService, service)

    def initialize_app(self):
        # Validate the initial display value before creating any retained host;
        # each page validates it again for its own status bar.
        from views.home import _validate_clock
        _validate_clock(self._time_text)
        if not isinstance(self._time_colon, bool):
            raise TypeError("colon_visible must be True or False")
        if self.settings is not None:
            from settings import apply_saved_theme
            apply_saved_theme(self.settings)
        # DeviceShell.show_splash already applied the saved brightness before
        # revealing the Splash; the app only forwards the callback to pages.
        manager = FocusManager()
        root = FocusWrapper(manager)
        navigation = NavigationView(manager)
        root.add(navigation)
        native_renderer = self.renderer
        if native_renderer is None:
            native_renderer = NativeRenderer()
            self.renderer = native_renderer
        ui_host = RetainedHost(root, native_renderer, self.display,
                                width=320, height=240,
                                dispatcher=self.dispatcher)
        self.focus_manager = manager
        self.root = root
        self.navigation = navigation
        self.ui_host = ui_host
        self.host.register(NativeRenderer, native_renderer)
        self.host.register(FocusManager, manager)
        self.host.register(NavigationView, navigation)
        self.host.register(RetainedHost, ui_host)
        self.input_service.set_key_handler(manager.handle_key)
        home = build_home(self._time_text, colon_visible=self._time_colon,
                          on_action=self._handle_home_action,
                          input_service=self.input_service,
                          settings=self.settings,
                          time_reader=self.time_reader,
                          backlight=self.backlight)
        # Build first, then push, so focus is applied to the mounted controls.
        self.home = home
        navigation.push(home)
        self._tick_subscription = self.input_service.add_tick(self._update_time)

    @property
    def time_text(self):
        return self._time_text

    @property
    def colon_visible(self):
        return self._time_colon

    def set_time(self, time_text, colon_visible=True):
        """Update clocks on every live/hidden page; controls only mark dirty."""
        if self.navigation is None:
            from views.home import _validate_clock
            _validate_clock(time_text)
            if not isinstance(colon_visible, bool):
                raise TypeError("colon_visible must be True or False")
            self._time_text = time_text
            self._time_colon = colon_visible
            return False
        changed = False
        for view in self.navigation.views:
            setter = getattr(view, "set_clock", None)
            if setter is not None:
                changed = bool(setter(time_text, colon_visible)) or changed
        self._time_text = time_text
        self._time_colon = colon_visible
        return changed

    def _update_time(self, now_ms):
        reader = self.time_reader
        if reader is None:
            return False
        reading = reader(now_ms)
        if reading is None:
            return False
        time_text, colon_visible = reading
        if time_text == self._time_text and colon_visible == self._time_colon:
            return False
        changed = self.set_time(time_text, colon_visible)
        return bool(changed)

    def _handle_home_action(self, action_name, now_ms):
        self.last_action = (action_name, now_ms)

    def dispose(self):
        """Detach ticks, page subscriptions and input wiring, then close input."""
        if self._disposed:
            return
        self._disposed = True
        subscription = self._tick_subscription
        self._tick_subscription = None
        if subscription is not None:
            subscription.dispose()
        ui_host = self.ui_host
        self.ui_host = None
        if ui_host is not None:
            ui_host.dispose()
        if self.input_service is not None:
            self.input_service.set_key_handler(None)
        keyboard = self.keyboard
        self.keyboard = None
        if keyboard is not None:
            close = getattr(keyboard, "close", None)
            if close is not None:
                close()
