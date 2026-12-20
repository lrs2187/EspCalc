"""Reusable Figma MessageBox screen (frame 30:274, 320 x 240).

Header, message, labels and callbacks are supplied by the calling screen.
The Figma example (Header / Message / 取消 / 确定) is the default content.
The StatusBar PageName is always 消息; only its parent title is injected by
navigation.
"""
from . import theme as _theme
from .nodes import Box, Button, Text
from .status_bar import CLOCK_FALLBACK, StatusBar
from .text_layout import wrap_text

MESSAGE_SCREEN_WIDTH = 320
MESSAGE_SCREEN_HEIGHT = 240
MESSAGE_CONTENT_X = 8
MESSAGE_CONTENT_WIDTH = 304
MESSAGE_HEADER_Y = 32
MESSAGE_HEADER_HEIGHT = 29
MESSAGE_TEXT_Y = 69
MESSAGE_LINE_HEIGHT = 20
MESSAGE_BUTTON_Y = 204
MESSAGE_BUTTON_HEIGHT = 28
MESSAGE_BUTTON_WIDTH = 148
MESSAGE_CANCEL_X = 8
MESSAGE_CONFIRM_X = 164
MESSAGE_CANCEL_KEY = "message-cancel"
MESSAGE_CONFIRM_KEY = "message-confirm"
MESSAGE_PAGE_NAME = "消息"


def build_message_box(time_text=CLOCK_FALLBACK, colon_visible=True,
                      parent_page_name="Parent",
                      header="Header", message="Message",
                      cancel_label="取消", confirm_label="确定",
                      on_cancel=None, on_confirm=None, interactive=False,
                      cancel_glyph="cancel", confirm_glyph="check"):
    """Build a generic message dialog with primary confirm / default cancel.

    Rest renders the Figma example (confirm focused).  Interactive auto states
    are focusable by Runtime; the navigator gives message-confirm first focus.
    """
    for label, name in ((header, "header"), (message, "message"),
                        (cancel_label, "cancel_label"), (confirm_label, "confirm_label"),
                        (parent_page_name, "parent_page_name")):
        if not isinstance(label, str):
            raise TypeError("%s must be a string" % name)
    fg = _theme.color("on_surface")
    children = [
        StatusBar(time_text, colon_visible=colon_visible, page_name=MESSAGE_PAGE_NAME,
                  show_back=True, parent_page_name=parent_page_name),
        Text(header, font="regular20", color=fg, x=MESSAGE_CONTENT_X,
             y=MESSAGE_HEADER_Y, width=MESSAGE_CONTENT_WIDTH,
             height=MESSAGE_HEADER_HEIGHT, key="message-header"),
    ]
    for index, line in enumerate(wrap_text(message, "regular14", MESSAGE_CONTENT_WIDTH)):
        if line:
            children.append(Text(line, font="regular14", color=fg,
                                 x=MESSAGE_CONTENT_X, y=MESSAGE_TEXT_Y + index * MESSAGE_LINE_HEIGHT,
                                 width=MESSAGE_CONTENT_WIDTH, height=20,
                                 key="message-line-%d" % index))
    children.extend([
        Button(cancel_label, style="default", icon="right", glyph=cancel_glyph,
               state="auto" if interactive else "rest", action=on_cancel,
               x=MESSAGE_CANCEL_X, y=MESSAGE_BUTTON_Y, width=MESSAGE_BUTTON_WIDTH,
               height=MESSAGE_BUTTON_HEIGHT, key=MESSAGE_CANCEL_KEY),
        Button(confirm_label, style="primary", icon="right", glyph=confirm_glyph,
               state="auto" if interactive else "focused", action=on_confirm,
               x=MESSAGE_CONFIRM_X, y=MESSAGE_BUTTON_Y, width=MESSAGE_BUTTON_WIDTH,
               height=MESSAGE_BUTTON_HEIGHT, key=MESSAGE_CONFIRM_KEY),
    ])
    return Box(width=MESSAGE_SCREEN_WIDTH, height=MESSAGE_SCREEN_HEIGHT,
               background=_theme.color("background"), key="message-box",
               children=children)
