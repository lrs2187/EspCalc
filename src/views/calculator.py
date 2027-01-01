"""Retained linear calculator page built around calc.Calculator."""
from calc import Calculator, MODE_EDIT
from firefly.controls import ContentView, Canvas, StackPanel
from firefly.controls.basic import Border, TextBlock, measure_text
from firefly.constants import KeyKind
from firefly.core.input import KeyEventKind
from firefly import themes as _theme
from .common.message_box import MessageBoxView
from .common.status_bar import CLOCK_FALLBACK, StatusBar

# CalculatorView measures and positions in the 320x216 content slot below
# the 24 px status bar (Figma node 56:632).
CONTENT_WIDTH = 320
CONTENT_HEIGHT = 216
PAGE_MARGIN = 8
EXPRESSION_WIDTH = CONTENT_WIDTH - PAGE_MARGIN * 2
EXPRESSION_TOP = PAGE_MARGIN
RESULT_TOP = 185
LINE_HEIGHT = 23
CARET_TOP = 3
CARET_HEIGHT = 18
CARET_WIDTH = 1
# The rightmost pixel column stays free so a caret at the end is visible.
CARET_END_MARGIN = 1
FONT = "regular16"
STATUS_INDICATORS = ("has_up", "has_down", "shift", "alpha")
DIGIT_KEYS = {
    KeyKind.DIGIT_0: "0", KeyKind.DIGIT_1: "1", KeyKind.DIGIT_2: "2",
    KeyKind.DIGIT_3: "3", KeyKind.DIGIT_4: "4", KeyKind.DIGIT_5: "5",
    KeyKind.DIGIT_6: "6", KeyKind.DIGIT_7: "7", KeyKind.DIGIT_8: "8",
    KeyKind.DIGIT_9: "9",
}
OPERATOR_KEYS = {
    KeyKind.ADD: "+", KeyKind.SUB: "-", KeyKind.MUL: "×", KeyKind.DIV: "÷",
    KeyKind.NEG: "-",
}


class _ExpressionViewport(Canvas):
    """Horizontal window; text and caret slide left behind this clip."""
    __slots__ = ()

    def _clip_bounds(self):
        return self.bounds


class CalculatorView(ContentView):
    """Linear expression editor with a right-aligned result line."""
    __slots__ = ("session", "status", "layout", "canvas", "viewport",
                 "expression", "result", "caret", "parent_page_name",
                 "_dialog")

    def __init__(self, time_text=CLOCK_FALLBACK, colon_visible=True,
                 parent_page_name="主页"):
        ContentView.__init__(self, "计算器")
        self.session = Calculator()
        self.parent_page_name = parent_page_name
        self._dialog = None
        self.layout = self.add(StackPanel(spacing=0))
        self.status = self.layout.add(StatusBar(
            time_text, colon_visible=colon_visible, page_name=self.title,
            show_back=True, parent_page_name=parent_page_name,
            indicators=STATUS_INDICATORS,
            dimmed=("has_up", "has_down")))
        self.canvas = self.layout.add(Canvas(width=CONTENT_WIDTH,
                                           height=CONTENT_HEIGHT))
        foreground = _theme.color("on-background")
        self.viewport = self.canvas.add(_ExpressionViewport(
            width=EXPRESSION_WIDTH, height=RESULT_TOP - EXPRESSION_TOP))
        self.canvas.place(self.viewport, PAGE_MARGIN, EXPRESSION_TOP)
        self.expression = self.viewport.add(TextBlock(
            "", font=FONT, color=foreground, height=LINE_HEIGHT))
        self.expression.bind_theme(self.expression.color, "on-background")
        self.caret = self.viewport.add(Border(
            width=CARET_WIDTH, height=CARET_HEIGHT,
            background=_theme.color("primary")))
        self.caret.bind_theme(self.caret.background, "primary")
        self.result = self.canvas.add(TextBlock(
            "", font=FONT, color=foreground, width=EXPRESSION_WIDTH,
            height=LINE_HEIGHT, align="right"))
        self.canvas.place(self.result, PAGE_MARGIN, RESULT_TOP)
        self.result.bind_theme(self.result.color, "on-background")
        self._sync()

    def set_clock(self, time_text, colon_visible=True):
        if self._disposed:
            return None
        return self.status.set_clock(time_text, colon_visible)

    def _sync(self):
        """Mirror session state into the retained controls."""
        session = self.session
        self.expression.text.set(session.text)
        self.result.text.set(session.result_text or "")
        cursor = session.cursor
        prefix = "".join(atom.text for atom in session.editor.atoms[:cursor])
        caret_x = measure_text(prefix, FONT)
        scroll = max(0, caret_x - (EXPRESSION_WIDTH - CARET_END_MARGIN))
        self.viewport.place(self.expression, -scroll, 0)
        self.viewport.place(self.caret, caret_x - scroll, CARET_TOP)
        dimmed = []
        if not session.can_history_prev():
            dimmed.append("has_up")
        if not session.can_history_next():
            dimmed.append("has_down")
        self.status.set_dimmed(dimmed)

    def handle_page_key(self, event, now_ms):
        """Claim PageUp/PageDown as caret jump before the global page repeat."""
        if self._disposed or event.kind != KeyEventKind.DOWN:
            return False
        key = str(event.key).lower()
        if key in (KeyKind.PAGE_UP, "pageup", "previous_page"):
            self.session.home()
        elif key in (KeyKind.PAGE_DOWN, "pagedown", "next_page"):
            self.session.end()
        else:
            return False
        self._sync()
        return True

    def handle_key(self, event, now_ms):
        if self._disposed or event.kind != KeyEventKind.DOWN:
            return False
        key = str(event.key).lower()
        session = self.session
        if key in DIGIT_KEYS:
            session.insert_digit(DIGIT_KEYS[key])
        elif key in OPERATOR_KEYS:
            session.insert_operator(OPERATOR_KEYS[key])
        elif key == KeyKind.DOT:
            session.insert_dot()
        elif key == KeyKind.LPAREN:
            session.insert_lparen()
        elif key == KeyKind.RPAREN:
            session.insert_rparen()
        elif key == KeyKind.ANS:
            session.insert_ans()
        elif key == KeyKind.DEL:
            session.backspace()
        elif key == KeyKind.AC:
            session.clear()
        elif key == KeyKind.LEFT:
            session.move_left()
        elif key == KeyKind.RIGHT:
            session.move_right()
        elif key == KeyKind.UP:
            session.history_prev()
        elif key == KeyKind.DOWN:
            session.history_next()
        elif key in (KeyKind.EXE, KeyKind.OK):
            session.evaluate()
        else:
            # Shift/Alpha layers and function, variable, catalog and format
            # keys are not part of the linear core yet.
            return False
        self._sync()
        return True

    def handle_back(self, now_ms):
        """Ask before leaving when evaluated history would be lost."""
        if self._disposed or self._dialog is not None:
            return True
        navigator = self.navigator
        if navigator is None:
            return False
        if not self.session.history:
            if navigator.current is self:
                navigator.pop()
            return True
        dialog = MessageBoxView(
            time_text=self.status.time_text,
            colon_visible=self.status.colon_visible,
            parent_page_name=self.title, header="丢弃历史记录？",
            message="返回主页将丢弃这些记录。",
            cancel_label="取消", confirm_label="丢弃并返回",
            on_confirm=self._confirm_discard,
            on_cancel=self._cancel_discard)
        self._dialog = dialog
        try:
            # Cancel is the focused choice so OK cannot discard by accident.
            navigator.push(dialog, dialog=True,
                           initial_focus=dialog.cancel_button)
        except BaseException:
            self._dialog = None
            if dialog.parent is None and not dialog._disposed:
                dialog.dispose()
            raise
        return True

    def _cancel_discard(self):
        """Dialog cancelled (button or BACK): forget the closed dialog."""
        if not self._disposed:
            self._dialog = None

    def _confirm_discard(self):
        """Confirm callback: drop the dialog, then leave the calculator."""
        if self._disposed:
            return
        navigator = self.navigator
        dialog = self._dialog
        self._dialog = None
        if navigator is None:
            return
        if dialog is not None and navigator.current is dialog:
            navigator.pop()
        if navigator.current is self:
            navigator.pop()

    def dispose(self):
        if self._disposed:
            return
        dialog = self._dialog
        self._dialog = None
        if dialog is not None and not dialog._disposed:
            dialog.dispose()
        ContentView.dispose(self)
        self.session = None
        self.status = None
        self.layout = None
        self.canvas = None
        self.viewport = None
        self.expression = None
        self.result = None
        self.caret = None
        self.parent_page_name = None
