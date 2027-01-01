"""Retained editor view bound to a per-focus InputMethodSession."""
from firefly.core.control import Control
from firefly.core.input import KeyEventKind
from firefly.core.property import Invalidation
from firefly.input_method.session import InputMethodSession
from firefly.controls.basic import Border, TextBlock
from firefly.controls.canvas import Canvas
from firefly.controls import ContentView, StackPanel
from .message_box import MessageBoxView
from .status_bar import CLOCK_FALLBACK, StatusBar
from firefly import themes as _theme
from firefly.input_method.layout import (
    INPUT_CANDIDATE_Y, INPUT_CANDIDATE_GAP, INPUT_CANDIDATE_HEIGHT,
    INPUT_CARET_DROP, INPUT_CARET_GAP, INPUT_CARET_HEIGHT, INPUT_CARET_WIDTH,
    INPUT_COMPOSITION_Y, INPUT_CONTENT_X, INPUT_CONTENT_WIDTH,
    INPUT_DIVIDER_HEIGHT, INPUT_DIVIDER_Y, INPUT_LINE_HEIGHT,
    INPUT_MAX_LINES, INPUT_TEXT_Y, candidate_window,
)

CLEAR_HEADER = "清空文本？"
CLEAR_MESSAGE = "是否清空全部输入内容？"
CLEAR_CANCEL = "取消"
CLEAR_CONFIRM = "清空"
SAVE_EXIT_HEADER = "保存并退出？"
SAVE_EXIT_MESSAGE = "是否保存当前修改并退出？"
SAVE_EXIT_KEEP = "继续编辑"
SAVE_EXIT_CONFIRM = "保存并退出"
DISCARD_HEADER = "放弃修改？"
DISCARD_MESSAGE = "当前修改尚未确定，返回将丢失这些修改。"
DISCARD_KEEP = "继续编辑"
DISCARD_CONFIRM = "放弃修改"


class InputMethodView(ContentView):
    """Present session state with retained controls and request dialogs.

    The view owns its per-focus session: disposing the view explicitly
    detaches the session subscription, tick registration, dialog handler and
    owned controls.  Input events call the session; they never rebuild a tree.
    """
    __slots__ = (
        "status",
        "_layout", "_body",
        "session", "_line_controls", "_caret",
        "_composition", "_candidate_strip", "_chips_sig", "_dialog",
        "_session_subscription", "_tick_subscription",
    )

    def __init__(self, session, parent_page_name="Parent",
                 clock_text=CLOCK_FALLBACK, colon_visible=True,
                 input_service=None):
        if not isinstance(session, InputMethodSession):
            raise TypeError("session must be an InputMethodSession")
        if session._disposed:
            raise ValueError("session is already disposed")
        if input_service is not None and not callable(
                getattr(input_service, "add_tick", None)):
            raise TypeError("input_service must provide add_tick")
        self.session = session
        title = (session.page_name if session.page_name is not None
                 else "输入法")
        self._dialog = None
        ContentView.__init__(self, title)
        self._layout = self.add(StackPanel(spacing=8))
        self.status = self._layout.add(StatusBar(
            clock_text, colon_visible=colon_visible, page_name=self.title,
            show_back=True, parent_page_name=parent_page_name))
        canvas_height = (INPUT_CANDIDATE_Y + INPUT_CANDIDATE_HEIGHT
                         - INPUT_TEXT_Y)
        self._body = self._layout.add(Canvas(
            height=canvas_height, margin=(INPUT_CONTENT_X, 0, INPUT_CONTENT_X, 0)))
        foreground = _theme.color("on-background")
        row, column = session.cursor_line_column()
        self.status.set_indicators(session.indicators())
        self.status.set_line_number(row + 1)
        lines = session._lines()
        top = session.scroll_top
        self._line_controls = []
        for offset in range(INPUT_MAX_LINES):
            index = top + offset
            line = lines[index] if index < len(lines) else ""
            control = self._body.place(TextBlock(
                line, font="regular16", color=foreground,
                width=INPUT_CONTENT_WIDTH, height=23),
                0, offset * INPUT_LINE_HEIGHT)
            control.bind_theme(control.color, "on-background")
            self._line_controls.append(control)
        visible = top <= row < top + INPUT_MAX_LINES
        caret_x = column + INPUT_CARET_GAP
        caret_y = (row - top) * INPUT_LINE_HEIGHT + INPUT_CARET_DROP
        self._caret = self._body.place(Border(
            width=INPUT_CARET_WIDTH,
            height=INPUT_CARET_HEIGHT,
            background=_theme.color("primary") if visible else None),
            caret_x, caret_y)
        divider = self._body.place(Border(
            width=INPUT_CONTENT_WIDTH, height=INPUT_DIVIDER_HEIGHT,
            background=_theme.color("outline-variant")),
            0, INPUT_DIVIDER_Y - INPUT_TEXT_Y)
        divider.bind_theme(divider.background, "outline-variant")
        self._composition = self._body.place(TextBlock(
            session.composition, font="regular16", color=foreground,
            width=INPUT_CONTENT_WIDTH, height=23),
            0, INPUT_COMPOSITION_Y - INPUT_TEXT_Y)
        self._composition.bind_theme(self._composition.color, "on-background")
        self._candidate_strip = self._body.place(StackPanel(
            orientation="horizontal", spacing=INPUT_CANDIDATE_GAP,
            width=INPUT_CONTENT_WIDTH, height=INPUT_CANDIDATE_HEIGHT),
            0, INPUT_CANDIDATE_Y - INPUT_TEXT_Y)
        self._chips_sig = None
        self._sync_candidates()
        self._tick_subscription = (
            input_service.add_tick(self._on_tick)
            if input_service is not None else None)
        self._session_subscription = session.subscribe(self._on_session_changed)
        session._dialog_handler = self._dialog_requested

    def set_clock(self, time_text, colon_visible=True):
        if self._disposed:
            return None
        return self.status.set_clock(time_text, colon_visible)

    def _theme_changed(self):
        Control._theme_changed(self)
        # Only the visible caret takes the primary role; a hidden caret keeps
        # its None background so a theme switch never makes it appear.
        caret = self._caret
        if (not self._disposed and caret is not None
                and caret.background.value is not None):
            try:
                primary = _theme.color("primary")
            except KeyError:
                return
            caret.background.set(primary)

    def _on_session_changed(self, session):
        if not self._disposed:
            self._sync_from_session()

    def _sync_candidates(self):
        session = self.session
        candidates = tuple(session.candidates)
        selected = session.selected_index
        signature = (candidates, selected)
        if signature == self._chips_sig:
            return
        strip = self._candidate_strip
        for child in tuple(strip.children):
            strip.remove(child)
            child.dispose()
        self._chips_sig = signature
        if not candidates:
            return
        for index, label, unused_x, width in candidate_window(candidates, selected):
            strip.add(InputSelectChip(label, index == selected,
                                      width=width))

    def _sync_from_session(self):
        session = self.session
        if session is None:
            return
        lines = session._lines()
        top = session.scroll_top
        count = len(lines)
        for offset, control in enumerate(self._line_controls):
            index = top + offset
            value = lines[index] if index < count else ""
            if control.text.value != value:
                control.text.set(value)
        row, column = session.cursor_line_column()
        self.status.set_indicators(session.indicators())
        self.status.set_line_number(row + 1)
        if top <= row < top + INPUT_MAX_LINES:
            caret_position = (column + INPUT_CARET_GAP,
                              (row - top) * INPUT_LINE_HEIGHT + INPUT_CARET_DROP)
            if self._body.position(self._caret) != caret_position:
                self._body.place(self._caret, caret_position[0], caret_position[1])
            self._caret.background.set(_theme.color("primary"))
        else:
            self._caret.background.set(None)
        self._composition.text.set(session.composition)
        self._sync_candidates()

    def handle_key(self, event, now_ms):
        if self._disposed or event.kind != KeyEventKind.DOWN:
            return False
        session = self.session
        if session is None:
            return False
        return session.handle_key(str(event.key).lower(), now_ms)

    def handle_back(self, now_ms):
        session = self.session
        if self._disposed or session is None:
            return False
        return session.handle_back()

    def _on_tick(self, now_ms):
        session = self.session
        if self._disposed or session is None:
            return False
        navigator = self.navigator
        if navigator is not None and navigator.current is not self:
            return False
        expired = session.tick(now_ms)
        if expired:
            # Expiry clears only private multi-tap state, so no displayed
            # Property changed.  Schedule a repaint of the caret's line anyway;
            # the revision pulse notifies every view of the input session.
            row, unused_column = session.cursor_line_column()
            offset = row - session.scroll_top
            if 0 <= offset < len(self._line_controls):
                self._line_controls[offset]._invalidate(Invalidation.AFFECTS_RENDER)
            else:
                self._invalidate(Invalidation.AFFECTS_RENDER)
        return expired

    def _dialog_requested(self, session, kind):
        if self._disposed or session is not self.session:
            return
        old = self._dialog
        if old is not None:
            if old.parent is None or old._disposed:
                self._dialog = None
            else:
                return
        if kind == "clear":
            header = CLEAR_HEADER
            message = CLEAR_MESSAGE
            cancel = CLEAR_CANCEL
            confirm = CLEAR_CONFIRM
            callback = self._confirm_clear
        elif kind == "save_exit":
            header = SAVE_EXIT_HEADER
            message = SAVE_EXIT_MESSAGE
            cancel = SAVE_EXIT_KEEP
            confirm = SAVE_EXIT_CONFIRM
            callback = self._confirm_save_exit
        elif kind == "discard":
            header = DISCARD_HEADER
            message = DISCARD_MESSAGE
            cancel = DISCARD_KEEP
            confirm = DISCARD_CONFIRM
            callback = self._confirm_discard
        else:
            raise ValueError("unknown editor dialog: %s" % kind)
        navigator = self.navigator
        if navigator is None:
            if kind == "clear":
                session.clear_draft()
            elif kind == "save_exit":
                session.save_and_exit()
            else:
                session.discard_changes()
            return
        dialog = MessageBoxView(
            self.status.time_text, self.status.colon_visible,
            parent_page_name=self.title,
            header=header, message=message, cancel_label=cancel,
            confirm_label=confirm, on_confirm=callback,
            on_cancel=self._dialog_cancelled)
        self._dialog = dialog
        try:
            navigator.push(dialog, dialog=True,
                           initial_focus=dialog.confirm_button)
        except BaseException:
            self._dialog = None
            if dialog.parent is None and not dialog._disposed:
                dialog.dispose()
            raise

    def _dialog_cancelled(self):
        self._dialog = None
        return "cancel"

    def _confirm_clear(self):
        return self._confirm_dialog("clear")

    def _confirm_save_exit(self):
        return self._confirm_dialog("save_exit")

    def _confirm_discard(self):
        return self._confirm_dialog("discard")

    def _confirm_dialog(self, kind):
        session = self.session
        dialog = self._dialog
        self._dialog = None
        navigator = self.navigator
        if session is None or self._disposed:
            return True
        if (dialog is not None and navigator is not None
                and navigator.current is dialog):
            navigator.pop()
        if self._disposed:
            return True
        if kind == "clear":
            session.clear_draft()
        elif kind == "save_exit":
            session.save_and_exit()
            if navigator is not None and navigator.current is self:
                navigator.pop()
        elif kind == "discard":
            session.discard_changes()
            if navigator is not None and navigator.current is self:
                navigator.pop()
        else:
            raise ValueError("unknown editor dialog: %s" % kind)
        return True

    def dispose(self):
        if self._disposed:
            return
        self._disposed = True
        tick = self._tick_subscription
        self._tick_subscription = None
        if tick is not None:
            tick.dispose()
        subscription = self._session_subscription
        self._session_subscription = None
        if subscription is not None:
            subscription.dispose()
        dialog = self._dialog
        self._dialog = None
        if dialog is not None:
            if dialog.parent is None:
                dialog.dispose()
            else:
                dialog.on_confirm = None
                dialog.on_cancel = None
        session = self.session
        self.session = None
        if session is not None:
            session.dispose()
        # _disposed is already set to reject reentrant callbacks, so release
        # the retained shell directly instead of returning through the guard.
        self._dispose_contents()
        self.status = None
        self._layout = None
        self._body = None
        self._line_controls = ()
        self._caret = None
        self._composition = None
        self._candidate_strip = None


def InputSelectChip(label, selected, width=None):
    from firefly.controls.fields import InputSelect
    return InputSelect(label, selected=selected, width=width,
                       height=INPUT_CANDIDATE_HEIGHT)
