"""Retained message dialog migrated from the legacy MessageBox page."""
from firefly.controls.basic import Button, TextBlock
from firefly.controls.basic import Border
from firefly.controls import ContentView, Grid, GridLength, StackPanel
from .status_bar import CLOCK_FALLBACK, StatusBar
from firefly.core.text_layout import wrap_text


class MessageBoxView(ContentView):
    """A full-screen dialog whose buttons run zero-argument callbacks.

    The caller pushes it with initial_focus set to ``confirm_button`` so the
    primary action starts focused.  A BACK key acts like Cancel.  After a
    callback runs, the dialog pops itself if it is still the top page.
    """

    __slots__ = (
        "status",
        "header", "message", "cancel_label", "confirm_label",
        "on_confirm", "on_cancel", "cancel_button",
        "confirm_button", "actions",
        "layout", "message_lines",
    )

    def __init__(self, time_text=CLOCK_FALLBACK, colon_visible=True,
                 parent_page_name="Parent", header="Header", message="Message",
                 cancel_label="取消", confirm_label="确定",
                 on_confirm=None, on_cancel=None):
        for callback, name in ((on_confirm, "on_confirm"), (on_cancel, "on_cancel")):
            if callback is not None and not callable(callback):
                raise TypeError("%s must be callable or None" % name)
        for value, name in ((header, "header"), (message, "message"),
                            (cancel_label, "cancel_label"),
                            (confirm_label, "confirm_label"),
                            (parent_page_name, "parent_page_name")):
            if not isinstance(value, str):
                raise TypeError("%s must be a string" % name)
        self.header = header
        self.message = message
        self.cancel_label = cancel_label
        self.confirm_label = confirm_label
        self.on_confirm = on_confirm
        self.on_cancel = on_cancel
        ContentView.__init__(self, "消息")
        self.layout = self.add(Grid(
            rows=(GridLength.auto(), GridLength.auto(), GridLength.auto(),
                  GridLength.star(), GridLength.auto()), row_spacing=8))
        self.status = self.layout.add(StatusBar(
            time_text, colon_visible=colon_visible, page_name=self.title,
            show_back=True, parent_page_name=parent_page_name), row=0)
        from firefly import themes as _theme
        foreground = _theme.color("on-background")
        header_block = self.layout.add(TextBlock(header, font="regular20", color=foreground,
                                  height=29, margin=(8, 0, 8, 0)), row=1)
        header_block.bind_theme(header_block.color, "on-background")
        self.message_lines = self.layout.add(StackPanel(
            margin=(8, 0, 8, 0)), row=2)
        for line in wrap_text(message, "regular14", 304):
            if line:
                line_block = self.message_lines.add(TextBlock(
                    line, font="regular14", color=foreground, height=20))
                line_block.bind_theme(line_block.color, "on-background")
            else:
                # Blank source lines still occupy one line of vertical space.
                self.message_lines.add(Border(height=20, background=None))
        self.layout.add(Border(background=None), row=3)
        self.actions = self.layout.add(Grid(
            rows=(GridLength.star(),),
            columns=(GridLength.star(), GridLength.star()), column_spacing=8,
            margin=(8, 0, 8, 8)), row=4)
        self.cancel_button = self.actions.add(Button(
            cancel_label, style="default", icon="left", glyph="cancel",
            state="rest", action=self._cancel_action), column=0)
        self.confirm_button = self.actions.add(Button(
            confirm_label, style="primary", icon="right", glyph="check",
            state="rest", action=self._confirm_action), column=1)

    def _finish(self, callback, result):
        if self._disposed:
            return result
        if callback is not None:
            callback()
        navigator = self.navigator
        if (navigator is not None and navigator.current is self
                and not self._disposed):
            navigator.pop()
        return result

    def set_clock(self, time_text, colon_visible=True):
        if self._disposed:
            return None
        return self.status.set_clock(time_text, colon_visible)

    def _cancel_action(self, now_ms):
        return self._cancel()

    def _confirm_action(self, now_ms):
        return self._confirm()

    def _cancel(self):
        return self._finish(self.on_cancel, "cancel")

    def _confirm(self):
        return self._finish(self.on_confirm, "confirm")

    def handle_back(self, now_ms):
        self._cancel()
        return True

    def dispose(self):
        if self._disposed:
            return
        # Stop callbacks before the base class tears down the child controls.
        self.on_confirm = None
        self.on_cancel = None
        self.cancel_button = None
        self.confirm_button = None
        self.actions = None
        ContentView.dispose(self)
        self.status = None
        self.layout = None
        self.message_lines = None
