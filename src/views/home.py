"""Retained Home page; it composes its status bar and opens its child pages."""
from firefly.controls.basic import Button, TextBlock
from firefly.controls import ContentView, StackPanel
from .common.status_bar import CLOCK_FALLBACK, StatusBar
from .menu import MenuView

WELCOME = "欢迎使用 ESP32-S3 Calc!"
# label, leading glyph, Figma style and the action handled by this view.
# Home deliberately uses only the primary call-to-action and neutral rows.
HOME_ENTRIES = (
    ("计算器", "calculator", "primary", "calculator"),
    ("主菜单", "apps_list", "default", "menu"),
    ("快应用", "apps", "default", "apps"),
    ("设置", "settings", "default", "settings"),
)


def _validate_clock(time_text):
    if not isinstance(time_text, str) or len(time_text) != 5 or time_text[2] != ':':
        raise ValueError("status clock must be formatted as HH:MM or --:--")
    for index, char in enumerate(time_text):
        if index == 2:
            continue
        if not (('0' <= char <= '9') or (char == '-' and index in (0, 1, 3, 4))):
            raise ValueError("status clock must be formatted as HH:MM or --:--")
    if time_text != '--:--':
        if int(time_text[:2]) > 23 or int(time_text[3:]) > 59:
            raise ValueError("status clock is outside 00:00..23:59")


def _button_action(view, action_name):
    def invoke(now_ms):
        return view.handle_action(action_name, now_ms)
    return invoke


class HomeView(ContentView):
    """Retained Home tree; it pushes its own child pages via the navigator."""
    __slots__ = ("status", "action_handler", "layout", "body", "buttons",
                 "_input_service", "_settings", "_time_reader", "_backlight")

    def __init__(self, time_text, colon_visible=True, on_action=None,
                 input_service=None, settings=None, time_reader=None,
                 backlight=None):
        from firefly import themes as _theme
        if on_action is not None and not callable(on_action):
            raise TypeError("on_action must be callable or None")
        self._input_service = input_service
        self._settings = settings
        self._time_reader = time_reader
        if backlight is not None and not callable(backlight):
            raise TypeError("backlight must be callable or None")
        self._backlight = backlight
        ContentView.__init__(self, '主页')
        self.layout = self.add(StackPanel(spacing=8))
        self.status = self.layout.add(StatusBar(
            time_text, colon_visible=colon_visible, page_name=self.title,
            show_back=False))
        # The status bar and body are two rows of one vertical stack.
        self.body = self.layout.add(StackPanel(spacing=8, margin=(8, 0, 8, 0)))
        welcome = self.body.add(TextBlock(WELCOME, font='regular16',
                                color=_theme.color('on-background'),
                                height=23, align='center'))
        welcome.bind_theme(welcome.color, 'on-background')
        buttons = []
        for label, glyph, style, action_name in HOME_ENTRIES:
            buttons.append(self.body.add(Button(
                label, style=style, icon='left', glyph=glyph, state='rest',
                action=_button_action(self, action_name))))
        self.buttons = tuple(buttons)
        self.action_handler = on_action

    def set_clock(self, time_text, colon_visible=True):
        if self._disposed:
            return None
        return self.status.set_clock(time_text, colon_visible)

    def set_action_handler(self, handler):
        """Set handler(action_name, now_ms) or None; actions otherwise no-op."""
        if handler is not None and not callable(handler):
            raise TypeError("action handler must be callable or None")
        self.action_handler = handler

    def handle_action(self, action_name, now_ms):
        opened = False
        if action_name == "menu":
            opened = self._open_menu()
        elif action_name == "settings":
            opened = self._open_settings()
        elif action_name == "apps":
            opened = self._open_apps()
        elif action_name == "calculator":
            opened = self._open_calculator()
        handler = self.action_handler
        if handler is not None:
            handler(action_name, now_ms)
        return opened or handler is not None

    def _open_menu(self):
        navigator = self.navigator
        if navigator is None:
            return False
        menu = MenuView(
            input_service=self._input_service,
            parent_page_name=self.title,
            time_text=self.status.time_text,
            colon_visible=self.status.colon_visible,
            settings=self._settings)
        try:
            navigator.push(menu, initial_focus=menu.field)
        except BaseException:
            if menu.parent is None and not menu._disposed:
                menu.dispose()
            raise
        return True

    def _open_apps(self):
        navigator = self.navigator
        if navigator is None:
            return False
        from .quickapps import QuickAppsView
        view = QuickAppsView(
            parent_page_name=self.title,
            time_text=self.status.time_text,
            colon_visible=self.status.colon_visible,
            input_service=self._input_service,
            time_reader=self._time_reader)
        try:
            if view.focus_control is not None:
                navigator.push(view, initial_focus=view.focus_control)
            else:
                navigator.push(view)
        except BaseException:
            if view.parent is None and not view._disposed:
                view.dispose()
            raise
        return True

    def _open_calculator(self):
        navigator = self.navigator
        if navigator is None:
            return False
        from .calculator import CalculatorView
        view = CalculatorView(
            parent_page_name=self.title,
            time_text=self.status.time_text,
            colon_visible=self.status.colon_visible)
        try:
            navigator.push(view)
        except BaseException:
            if view.parent is None and not view._disposed:
                view.dispose()
            raise
        return True

    def _open_settings(self):
        navigator = self.navigator
        if navigator is None:
            return False
        from .settings_views.home import SettingsHomeView
        view = SettingsHomeView(
            parent_page_name=self.title,
            time_text=self.status.time_text,
            colon_visible=self.status.colon_visible,
            settings=self._settings, backlight=self._backlight)
        try:
            navigator.push(view, initial_focus=view.theme_button)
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
        self.body = None
        self.buttons = ()
        self._input_service = None
        self._settings = None
        self._time_reader = None
        self._backlight = None


def build_home(time_text, colon_visible=True, on_action=None,
               input_service=None, settings=None, time_reader=None,
               backlight=None):
    return HomeView(time_text, colon_visible=colon_visible, on_action=on_action,
                    input_service=input_service, settings=settings,
                    time_reader=time_reader, backlight=backlight)
