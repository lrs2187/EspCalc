"""Quick-app launcher and single-foreground host view (v1)."""
from firefly.controls import ContentView, ScrollViewer, StackPanel
from firefly.controls.basic import Border, Button, TextBlock
from firefly import themes as _theme
from quickapps.loader import APPS_ROOT, discover_apps
from quickapps.runtime import QuickAppRuntime
from .common.status_bar import CLOCK_FALLBACK, StatusBar
from .common.message_box import MessageBoxView


class QuickAppsView(ContentView):
    """Launcher: lists discovered /sd/apps entries and opens one at a time."""

    __slots__ = ("status", "layout", "viewport", "body", "buttons",
                 "focus_control", "apps", "errors", "notice", "_input_service",
                 "_time_reader", "_apps_root")

    def __init__(self, parent_page_name="主页", time_text=CLOCK_FALLBACK,
                 colon_visible=True, input_service=None, time_reader=None,
                 apps_root=None):
        self._input_service = input_service
        self._time_reader = time_reader
        self._apps_root = APPS_ROOT if apps_root is None else apps_root
        ContentView.__init__(self, "快应用")
        self.layout = self.add(StackPanel(spacing=0))
        self.status = self.layout.add(StatusBar(
            time_text, colon_visible=colon_visible, page_name=self.title,
            show_back=True, parent_page_name=parent_page_name))
        self.viewport = self.layout.add(ScrollViewer(height=216))
        self.body = self.viewport.add(StackPanel(spacing=8, padding=8))
        apps, errors = discover_apps(self._apps_root)
        self.apps = tuple(apps)
        self.errors = tuple(errors)
        # ApplicationsView: the count is the first content row and the only
        # status/empty text.  Load failures are also reported in errors and
        # the serial log so the line's failure count has diagnostics behind it.
        self.notice = self.body.add(TextBlock(
            "共 %d 个快应用，加载失败 %d 个" % (len(self.apps), len(self.errors)),
            font="regular14",
            color=_theme.color("on-background"), height=20, align="left"))
        self.notice.bind_theme(self.notice.color, "on-background")
        buttons = []
        for app in self.apps:
            buttons.append(self.body.add(Button(
                app.name, style="default", icon="left", glyph=app.icon,
                state="rest", action=_open_action(self, app))))
        self.buttons = tuple(buttons)
        self.focus_control = self.buttons[0] if buttons else None
        if errors:
            for reason in self.errors:
                print("QUICKAPP_SKIPPED %s" % reason)

    def set_clock(self, time_text, colon_visible=True):
        if self._disposed:
            return None
        return self.status.set_clock(time_text, colon_visible)

    def _show_error(self, header, message):
        navigator = self.navigator
        if navigator is None:
            return False
        dialog = MessageBoxView(
            time_text=self.status.time_text,
            colon_visible=self.status.colon_visible,
            parent_page_name=self.title, header=header, message=message,
            cancel_label="关闭", confirm_label="确定")
        try:
            navigator.push(dialog, dialog=True,
                           initial_focus=dialog.confirm_button)
        except BaseException:
            if dialog.parent is None and not dialog._disposed:
                dialog.dispose()
            raise
        return True

    def open_app(self, app):
        navigator = self.navigator
        if navigator is None:
            return False
        runtime = QuickAppRuntime(app, time_reader=self._time_reader)
        if not runtime.start():
            message = runtime.error or "unknown error"
            runtime.dispose()
            return self._show_error("应用启动失败", message)
        if runtime.exit_requested:
            runtime.dispose()
            return True
        view = QuickAppView(
            runtime, time_text=self.status.time_text,
            colon_visible=self.status.colon_visible,
            parent_page_name=self.title, input_service=self._input_service,
            time_reader=self._time_reader)
        try:
            navigator.push(view)
        except BaseException:
            if view.parent is None and not view._disposed:
                view.dispose()
            raise
        return True

    def dispose(self):
        if self._disposed:
            return
        ContentView.dispose(self)
        self.status = None
        self.layout = None
        self.viewport = None
        self.body = None
        self.buttons = ()
        self.focus_control = None
        self.notice = None
        self.apps = ()
        self.errors = ()
        self._input_service = None
        self._time_reader = None


def _open_action(view, app):
    def invoke(now_ms):
        return view.open_app(app)
    return invoke


class QuickAppView(ContentView):
    """Foreground host for one running quick app.

    The app publishes a Firefly control tree through ctx.ui.set_root(); this
    view mounts it in the page body.  Focused controls receive keys first,
    then on_key may consume an event by returning a truthy value.  Unconsumed
    keys continue to Firefly focus navigation, Button actions and BACK.
    on_tick is driven by the shared InputService tick.
    """

    __slots__ = ("runtime", "status", "layout", "body",
                 "_tick_subscription", "_input_service", "_closing",
                 "_time_reader")

    def __init__(self, runtime, time_text=CLOCK_FALLBACK, colon_visible=True,
                 parent_page_name="快应用", input_service=None, time_reader=None):
        if runtime is None or not runtime.started:
            raise ValueError("QuickAppView needs a started runtime")
        self.runtime = runtime
        self._input_service = input_service
        self._tick_subscription = None
        self._closing = False
        self._time_reader = time_reader
        self.runtime.clock.time_reader = time_reader
        ContentView.__init__(self, runtime.app.name)
        # The app owns the full 320x216 content slot below the status bar.
        # Each app applies its own padding (the Clock design uses 8 px).
        self.layout = self.add(StackPanel(spacing=0))
        self.status = self.layout.add(StatusBar(
            time_text, colon_visible=colon_visible, page_name=self.title,
            show_back=True, parent_page_name=parent_page_name))
        self.body = self.layout.add(Border(height=216))
        runtime.ui.on_change = self._refresh
        runtime.on_exit_request = self._on_exit_request
        self._refresh()
        if input_service is not None:
            self._tick_subscription = input_service.add_tick(self._on_tick)

    def _refresh(self):
        if self._disposed or self._closing or self.body is None:
            return
        runtime = self.runtime
        if runtime is None:
            return
        body = self.body
        for child in tuple(body.children):
            body.remove(child)
            child.dispose()
        root = runtime.ui.root
        if root is not None:
            body.add(root)
        navigator = self.navigator
        if navigator is not None and navigator.current is self:
            navigator.focus_manager.refresh_focus()

    def _on_exit_request(self):
        if self._disposed or self._closing:
            return
        self._finish()

    def set_clock(self, time_text, colon_visible=True):
        if self._disposed:
            return None
        return self.status.set_clock(time_text, colon_visible)

    def handle_key(self, event, now_ms):
        if self._disposed or self._closing:
            return True
        runtime = self.runtime
        consumed = runtime.handle_key(event, now_ms)
        if runtime.exit_requested:
            if not self._disposed:
                self._finish()
            return True
        if self._disposed or self._closing:
            return True
        return bool(consumed)

    def handle_back(self, now_ms):
        # The BACK down event was already delivered to on_key in handle_key.
        return False

    def _on_tick(self, now_ms):
        if self._disposed or self._closing:
            return
        runtime = self.runtime
        if runtime is None:
            return
        runtime.tick(now_ms)
        if runtime.exit_requested:
            self._finish()

    def _finish(self):
        if self._closing:
            return
        self._closing = True
        runtime = self.runtime
        navigator = self.navigator
        if navigator is None or navigator.current is not self:
            self._closing = False
            if navigator is None and runtime is not None:
                self._release_runtime()
            return
        error = runtime.error
        time_text = self.status.time_text if self.status else CLOCK_FALLBACK
        colon_visible = self.status.colon_visible if self.status else True
        # pop() disposes this view, which runs runtime.dispose()/on_exit.
        navigator.pop()
        if error:
            dialog = MessageBoxView(
                time_text=time_text, colon_visible=colon_visible,
                parent_page_name="快应用", header="快应用出错", message=error,
                cancel_label="关闭", confirm_label="确定")
            try:
                navigator.push(dialog, dialog=True,
                               initial_focus=dialog.confirm_button)
            except BaseException:
                if dialog.parent is None and not dialog._disposed:
                    dialog.dispose()
                raise

    def _release_runtime(self):
        runtime = self.runtime
        if self._tick_subscription is not None:
            try:
                self._tick_subscription.dispose()
            except Exception:
                pass
            self._tick_subscription = None
        if runtime is not None:
            runtime.on_exit_request = None
            runtime.ui.on_change = None
            runtime.dispose()

    def dispose(self):
        if self._disposed:
            return
        self._closing = True
        self._release_runtime()
        ContentView.dispose(self)
        self.status = None
        self.layout = None
        self.body = None
        self._input_service = None
        self._time_reader = None
        self.runtime = None
