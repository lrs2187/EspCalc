"""Test menu screen from Figma frame 30:283 and its live demo page.

The StatusBar PageName is always 主菜单; its Back hint is injected from the
actual previous page title (主页 when opened from Home).  The TextField and
message Button are real auto-focusable controls when interactive=True.
"""
from firefly_ui import Box, Button, TextField, theme as _theme
from firefly_ui.status_bar import CLOCK_FALLBACK, StatusBar

MENU_PAGE_NAME = "主菜单"
MENU_FIELD_KEY = "menu-field"
MENU_MESSAGE_KEY = "menu-message"
MENU_FIELD_LABEL = "测试"
MENU_FIELD_VALUE = "Text"
MENU_MESSAGE_LABEL = "测试消息"


def build_menu(time_text=CLOCK_FALLBACK, colon_visible=True, interactive=False,
               field_value=MENU_FIELD_VALUE, field_label=MENU_FIELD_LABEL,
               message_label=MENU_MESSAGE_LABEL, parent_page_name="Parent",
               on_field=None, on_message=None):
    """Build the 320 x 240 test menu with caller-supplied callbacks."""
    if not isinstance(field_value, str) or not isinstance(field_label, str):
        raise TypeError("field value and label must be strings")
    if not isinstance(message_label, str):
        raise TypeError("message label must be a string")
    return Box(
        width=320, height=240, background=_theme.color("background"), key="menu",
        children=[
            StatusBar(time_text, colon_visible=colon_visible, page_name=MENU_PAGE_NAME,
                      show_back=True, parent_page_name=parent_page_name,
                      clock_font="regular16"),
            TextField(field_value, label=field_label,
                      state="auto" if interactive else "rest", action=on_field,
                      icon="settings", x=8, y=32, width=304, height=32,
                      key=MENU_FIELD_KEY),
            Button(message_label, style="default", icon="none",
                   state="auto" if interactive else "rest", action=on_message,
                   x=8, y=72, width=304, height=28, key=MENU_MESSAGE_KEY),
        ],
    )


class MenuApp:
    """Stateful test menu: field editing and message dialog are navigable."""

    title = MENU_PAGE_NAME
    initial_focus = None

    def __init__(self, field_value=MENU_FIELD_VALUE, field_label=MENU_FIELD_LABEL,
                 message_label=MENU_MESSAGE_LABEL):
        self.field_value = field_value
        self.field_label = field_label
        self.message_label = message_label
        self.message_result = None
        self.navigator = None

    def build(self, time_text, colon_visible=True, parent_title=None):
        return build_menu(time_text, colon_visible=colon_visible, interactive=True,
                          field_value=self.field_value, field_label=self.field_label,
                          message_label=self.message_label,
                          parent_page_name=parent_title if parent_title is not None else "Parent",
                          on_field=self._edit_field, on_message=self._show_message)

    def _edit_field(self):
        from .navigation import InputMethodApp
        # The field editor is titled with the field's label and opens with no
        # active composition/candidates; existing text and newlines are kept.
        self.navigator.push(InputMethodApp(on_commit=self._commit_field,
                                           text=self.field_value, composition="",
                                           candidates=(), page_name=self.field_label))
        return "edit-field"

    def _commit_field(self, value):
        self.field_value = value

    def _show_message(self):
        from .navigation import MessageBoxApp
        self.navigator.push(MessageBoxApp(on_confirm=self._message_confirmed,
                                          on_cancel=self._message_cancelled))
        return "show-message"

    def _message_confirmed(self):
        self.message_result = "confirm"

    def _message_cancelled(self):
        self.message_result = "cancel"
