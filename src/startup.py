"""EspCalc user-layer startup shell used by the board's default main.py.

Boot orchestration stays separate from hardware setup: drivers and font assets
are prepared by main.py, which then hands the display and keyboard factory to
this shell.  Host tests inject clocks and a keyboard through the same seam.
"""
import time

from views.common.status_bar import CLOCK_FALLBACK
from views.splash import MIN_VISIBLE_MS, build_splash
from firefly.dispatcher import Dispatcher
from firefly.native import NativeRenderer
from firefly.rendering import RetainedHost


class IdleKeyboard:
    """No-input adapter for diagnostics that do not open the key scanner."""
    __slots__ = ()

    def poll(self, now_ms=None):
        return ()

    def close(self):
        pass


def _default_now():
    ticks_ms = getattr(time, "ticks_ms", None)
    if ticks_ms is not None:
        return ticks_ms()
    return int(time.monotonic() * 1000)


def _default_sleep(ms):
    sleep_ms = getattr(time, "sleep_ms", None)
    if sleep_ms is not None:
        sleep_ms(ms)
    else:
        time.sleep(ms / 1000.0)


def _diff_ms(end, start):
    ticks_diff = getattr(time, "ticks_diff", None)
    if ticks_diff is not None:
        return ticks_diff(end, start)
    return end - start


class DeviceShell:
    """Own the Splash -> Home handoff and the long-lived retained application.

    show_splash() presents the retained Splash and turns the backlight on.
    hold_splash() enforces the minimum visible interval.  start_home() creates
    the keyboard and application but leaves the Splash in GRAM until
    present_home() performs the single full-screen Home upload.  The board
    loop then calls pump(now_ms) rather than rebuilding or repainting pages.
    """
    __slots__ = (
        "display", "keyboard_factory", "time_reader", "renderer", "clock",
        "now_ms", "sleep_ms", "backlight", "initial_time", "initial_colon",
        "splash_min_visible_ms", "settings", "timings", "app", "_splash_view",
        "_splash_host", "_visible_start", "_held", "_disposed",
    )

    def __init__(self, display, keyboard_factory, time_reader,
                 initial_time=CLOCK_FALLBACK, initial_colon=True,
                 renderer=None, clock=None, now_ms=None, sleep_ms=None,
                 backlight=None, splash_min_visible_ms=MIN_VISIBLE_MS,
                 settings=None):
        if display is None:
            raise ValueError("display must not be None")
        if not callable(keyboard_factory):
            raise TypeError("keyboard_factory must be callable")
        if time_reader is not None and not callable(time_reader):
            raise TypeError("time_reader must be callable or None")
        if backlight is not None and not callable(backlight):
            raise TypeError("backlight must be callable or None")
        if splash_min_visible_ms < 0:
            raise ValueError("splash_min_visible_ms must be non-negative")
        self.display = display
        self.keyboard_factory = keyboard_factory
        self.time_reader = time_reader
        self.renderer = renderer if renderer is not None else NativeRenderer()
        self.clock = clock if clock is not None else _default_now
        self.now_ms = now_ms if now_ms is not None else _default_now
        self.sleep_ms = sleep_ms if sleep_ms is not None else _default_sleep
        self.backlight = backlight
        self.initial_time = initial_time
        self.initial_colon = initial_colon
        self.splash_min_visible_ms = splash_min_visible_ms
        self.settings = settings
        self.timings = {}
        self.app = None
        self._splash_view = None
        self._splash_host = None
        self._visible_start = None
        self._held = False
        self._disposed = False

    def show_splash(self):
        """Build, paint and upload Splash once; then reveal the lit frame."""
        if self._disposed:
            raise RuntimeError("device shell is disposed")
        if self._splash_host is not None or self.app is not None:
            raise RuntimeError("device shell has already started")
        if self.settings is not None:
            from settings import apply_saved_theme
            apply_saved_theme(self.settings)
        started = self.now_ms()
        self._splash_view = build_splash()
        self._splash_host = RetainedHost(
            self._splash_view, self.renderer, self.display,
            dispatcher=Dispatcher(self.now_ms))
        processed = self._splash_host.flush(self.now_ms())
        if self._splash_host.present_count != 1 or not self._splash_host.last_full:
            raise RuntimeError("splash did not present one full frame")
        if self.backlight is not None:
            if self.settings is not None:
                from backlight import read_backlight_level
                self.backlight(read_backlight_level(self.settings))
            else:
                self.backlight(True)
        self._visible_start = self.now_ms()
        self.timings["splash_render_ms"] = _diff_ms(self._visible_start, started)
        return processed

    def hold_splash(self):
        """Keep Splash visible for the required interval, without repainting."""
        if self._disposed:
            raise RuntimeError("device shell is disposed")
        if self._visible_start is None:
            raise RuntimeError("show_splash must run before hold_splash")
        while _diff_ms(self.now_ms(), self._visible_start) < self.splash_min_visible_ms:
            self.sleep_ms(1)
        held = _diff_ms(self.now_ms(), self._visible_start)
        self.timings["splash_hold_ms"] = held
        self._held = True
        return held

    def start_home(self):
        """Create the keyboard/app and lay out Home while Splash is still shown."""
        if self._disposed:
            raise RuntimeError("device shell is disposed")
        if self._visible_start is None or not self._held:
            raise RuntimeError("hold_splash must finish before start_home")
        if self.app is not None:
            raise RuntimeError("Home has already started")
        self.timings["visible_lower_bound_ms"] = _diff_ms(
            self.now_ms(), self._visible_start)
        # Splash remains in GRAM; only its retained host state is released.
        host = self._splash_host
        self._splash_host = None
        if host is not None:
            host.dispose()
        started = self.now_ms()
        # The application and page stack are not needed to paint Splash;
        # load them only when the splash has already been shown and held.
        from app import EspCalcApp
        keyboard = self.keyboard_factory()
        app = EspCalcApp(keyboard, self.display, renderer=self.renderer,
                         clock=self.clock, time_text=self.initial_time,
                         colon_visible=self.initial_colon,
                         time_reader=self.time_reader,
                         settings=self.settings, backlight=self.backlight)
        try:
            app.start()
        except BaseException:
            app.dispose()
            app.stop()
            raise
        self.app = app
        self.timings["home_build_ms"] = _diff_ms(self.now_ms(), started)
        return app

    def present_home(self):
        """Render and upload the first Home frame through one dispatcher flush."""
        if self._disposed:
            raise RuntimeError("device shell is disposed")
        if self.app is None:
            raise RuntimeError("start_home must run before present_home")
        started = self.now_ms()
        processed = self.app.pump(self.now_ms())
        host = self.app.ui_host
        if host.present_count != 1 or not host.last_full:
            raise RuntimeError("Home did not present one full frame")
        self.timings["home_first_frame_ms"] = _diff_ms(self.now_ms(), started)
        self.timings["total_until_next_frame_ms"] = _diff_ms(
            self.now_ms(), self._visible_start)
        return processed

    def pump(self, now_ms=None):
        if self._disposed:
            raise RuntimeError("device shell is disposed")
        if self.app is None:
            raise RuntimeError("start_home must run before pump")
        if now_ms is None:
            now_ms = self.now_ms()
        return self.app.pump(now_ms)

    def dispose(self):
        """Release the app, keyboard subscriptions and any still-held Splash."""
        if self._disposed:
            return
        self._disposed = True
        host = self._splash_host
        self._splash_host = None
        if host is not None:
            host.dispose()
        app = self.app
        self.app = None
        if app is not None:
            app.dispose()
            app.stop()
