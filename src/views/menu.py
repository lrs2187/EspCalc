"""Retained main-menu page: synced form controls and stacked dialogs."""
from firefly.core.input import KeyEventKind
from firefly.input_method.session import InputMethodSession
from firefly.controls.basic import Button, CheckBox, Switch
from firefly.controls import ContentView, StackPanel
from firefly.controls.fields import TextField
from .common.input_method import InputMethodView
from .common.message_box import MessageBoxView
from firefly import themes as _theme
from .common.status_bar import CLOCK_FALLBACK, StatusBar
from settings import MENU_FIELD_KEY

MENU_PAGE_NAME = "主菜单"
MENU_FIELD_LABEL = "Label"
MENU_FIELD_VALUE = "Text"
MENU_MESSAGE_LABEL = "测试消息"
MENU_CHECKBOX_LABEL = "Label"
MENU_SWITCH_LABEL = "Label"


class MenuView(ContentView):
    """The retained main menu: field, message, CheckBox and Switch rows."""

    __slots__ = (
        "status",
        "layout",
        "form",
        "field", "message_button", "checkbox", "switch",
        "field_value", "field_label",
        "message_label", "message_result", "_dialog",
        "_input_service",
        "_settings", "settings_source", "save_result",
    )

    def __init__(self, field_value=MENU_FIELD_VALUE,
                 field_label=MENU_FIELD_LABEL,
                 message_label=MENU_MESSAGE_LABEL,
                 input_service=None, parent_page_name="Parent",
                 time_text=CLOCK_FALLBACK, colon_visible=True,
                 checkbox_label=MENU_CHECKBOX_LABEL, checkbox_selected=False,
                 switch_label=MENU_SWITCH_LABEL, switch_selected=False,
                 settings=None):
        for value, name in ((field_value, "field_value"),
                            (field_label, "field_label"),
                            (message_label, "message_label"),
                            (checkbox_label, "checkbox_label"),
                            (switch_label, "switch_label")):
            if not isinstance(value, str):
                raise TypeError("%s must be a string" % name)
        if settings is not None and (not callable(getattr(settings, "load", None))
                                     or not callable(getattr(settings, "save", None))):
            raise TypeError("settings must provide load and save")
        self._settings = settings
        self.settings_source = None
        self.save_result = None
        if settings is not None:
            stored = settings.load()
            self.settings_source = getattr(settings, "source", None)
            saved = stored.get(MENU_FIELD_KEY) if isinstance(stored, dict) else None
            if isinstance(saved, str):
                field_value = saved
        self.field_value = field_value
        self.field_label = field_label
        self.message_label = message_label
        self.message_result = None
        self._input_service = input_service
        self._dialog = None
        ContentView.__init__(self, MENU_PAGE_NAME)
        self.layout = self.add(StackPanel(spacing=8))
        self.status = self.layout.add(StatusBar(
            time_text, colon_visible=colon_visible, page_name=self.title,
            show_back=True, parent_page_name=parent_page_name))
        self.form = self.layout.add(StackPanel(spacing=8, margin=(8, 0, 8, 0)))
        self.field = self.form.add(TextField(
            field_value, label=field_label, state="rest", icon="settings",
            action=self._edit_field))
        self.message_button = self.form.add(Button(
            message_label, style="default", icon="none", state="rest",
            action=self._show_message))
        self.checkbox = self.form.add(CheckBox(
            checkbox_label, selected=checkbox_selected, state="rest"))
        self.switch = self.form.add(Switch(
            switch_label, selected=switch_selected, state="rest", icon="none"))

    def _edit_field(self, now_ms):
        navigator = self.navigator
        if navigator is None:
            return False
        session = InputMethodSession(
            text=self.field_value, page_name=self.field_label,
            on_commit=self._commit_field, composition="", candidates=())
        view = InputMethodView(
            session, parent_page_name=self.title,
            clock_text=self.status.time_text,
            colon_visible=self.status.colon_visible,
            input_service=self._input_service)
        try:
            navigator.push(view)
        except BaseException:
            if not view._disposed:
                view.dispose()
            raise
        return "edit-field"

    def _commit_field(self, value):
        self.field_value = value
        self.field.value.set(value)
        settings = self._settings
        if settings is None:
            return
        data = dict(settings.load())
        data[MENU_FIELD_KEY] = value
        source, error = settings.save(data)
        self.save_result = (source, error)
        if source is not None:
            self.settings_source = source
            print("SETTINGS_SAVED source=%s key=%s" % (source, MENU_FIELD_KEY))
        else:
            print("SETTINGS_SAVE_FAILED key=%s error=%s" % (MENU_FIELD_KEY, error))

    def _show_message(self, now_ms):
        navigator = self.navigator
        if navigator is None:
            return False
        old = self._dialog
        if old is not None:
            if old.parent is not None and not old._disposed:
                return False
            self._dialog = None
        dialog = MessageBoxView(
            self.status.time_text, self.status.colon_visible,
            parent_page_name=self.title, on_confirm=self._message_confirmed,
            on_cancel=self._message_cancelled)
        self._dialog = dialog
        try:
            navigator.push(dialog, dialog=True,
                           initial_focus=dialog.confirm_button)
        except BaseException:
            self._dialog = None
            if dialog.parent is None and not dialog._disposed:
                dialog.dispose()
            raise
        return "show-message"

    def _message_confirmed(self):
        self.message_result = "confirm"
        self._dialog = None

    def _message_cancelled(self):
        self.message_result = "cancel"
        self._dialog = None

    def set_clock(self, time_text, colon_visible=True):
        if self._disposed:
            return None
        return self.status.set_clock(time_text, colon_visible)

    def dispose(self):
        if self._disposed:
            return
        self._dialog = None
        self._input_service = None
        self._settings = None
        ContentView.dispose(self)
        self.status = None
        self.layout = None
        self.form = None
