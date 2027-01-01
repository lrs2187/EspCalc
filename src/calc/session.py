"""Calculator session: the EDIT/RESULT state machine above the editor."""

from .atoms import Atom, OPERATORS
from .editor import ExpressionEditor
from .parser import parse
from .evaluator import evaluate
from .formatting import format_result
from .errors import CalcError

MODE_EDIT = "edit"
MODE_RESULT = "result"


class HistoryEntry:
    __slots__ = ("atoms", "value")

    def __init__(self, atoms, value):
        self.atoms = tuple(atoms)
        self.value = value

    @property
    def text(self):
        return "".join(atom.text for atom in self.atoms)


class Calculator:
    """Linear calculator session; UI draws ``text`` and ``result_text``.

    ``error`` holds the CalcError of the last failed EXE and its position
    is where the cursor was moved.  Editing clears the error line; navigation
    and history recall do not evaluate.
    """

    __slots__ = ("editor", "mode", "ans", "result_text", "error",
                 "history", "_hist_index", "_draft")

    def __init__(self):
        self.editor = ExpressionEditor()
        self.mode = MODE_EDIT
        self.ans = None
        self.result_text = None
        self.error = None
        self.history = []
        self._hist_index = None
        self._draft = None

    @property
    def text(self):
        return self.editor.text

    @property
    def cursor(self):
        return self.editor.cursor

    def _reset_history_browse(self):
        self._hist_index = None
        self._draft = None

    def _clear_output(self):
        self.result_text = None
        self.error = None

    def _discard_for_new_expression(self):
        self.editor.clear()
        self.mode = MODE_EDIT
        self._clear_output()
        self._reset_history_browse()

    def _resume_edit_from_result(self):
        # Cursor restarts at the end of the previous expression.
        self.mode = MODE_EDIT
        self._clear_output()
        self.editor.end()
        self._reset_history_browse()

    def _edited(self):
        self._clear_output()
        self._reset_history_browse()

    def insert_digit(self, ch):
        if len(ch) != 1 or ch < "0" or ch > "9":
            raise ValueError("invalid digit")
        if self.mode == MODE_RESULT:
            self._discard_for_new_expression()
        self.editor.insert_digit(ch)
        self._edited()

    def insert_dot(self):
        if self.mode == MODE_RESULT:
            self._discard_for_new_expression()
        self.editor.insert_dot()
        self._edited()

    def insert_operator(self, op):
        if op not in OPERATORS:
            raise ValueError("invalid operator")
        if self.mode == MODE_RESULT:
            if self.ans is None:
                self.editor.clear()
            else:
                self.editor.set_content([Atom("ans", "Ans")])
            self.mode = MODE_EDIT
        self.editor.insert_operator(op)
        self._edited()

    def insert_lparen(self):
        if self.mode == MODE_RESULT:
            self._discard_for_new_expression()
        self.editor.insert_lparen()
        self._edited()

    def insert_rparen(self):
        if self.mode == MODE_RESULT:
            self._discard_for_new_expression()
        self.editor.insert_rparen()
        self._edited()

    def insert_ans(self):
        if self.mode == MODE_RESULT:
            self._discard_for_new_expression()
        self.editor.insert_ans()
        self._edited()

    def backspace(self):
        if self.mode == MODE_RESULT:
            self._resume_edit_from_result()
            self.editor.backspace()
        elif self.editor.backspace():
            self._edited()

    def move_left(self):
        if self.mode == MODE_RESULT:
            self._resume_edit_from_result()
            self.editor.move_left()
        else:
            self.editor.move_left()

    def move_right(self):
        if self.mode == MODE_RESULT:
            self._resume_edit_from_result()
        self.editor.move_right()

    def home(self):
        if self.mode == MODE_RESULT:
            self._resume_edit_from_result()
            self.editor.home()
        else:
            self.editor.home()

    def end(self):
        if self.mode == MODE_RESULT:
            self._resume_edit_from_result()
        self.editor.end()

    def clear(self):
        self.editor.clear()
        self.mode = MODE_EDIT
        self._clear_output()
        self._reset_history_browse()

    def evaluate(self):
        """EXE: parse and evaluate the current buffer.  Returns the value or None."""
        if self.mode == MODE_RESULT:
            return self.ans
        self._reset_history_browse()
        atoms = tuple(self.editor.atoms)
        try:
            node = parse(self.editor.atoms)
            value = evaluate(node, self.ans)
        except CalcError as error:
            self.error = error
            self.result_text = error.message
            self.mode = MODE_EDIT
            length = len(self.editor.atoms)
            position = error.position
            if position < 0:
                position = 0
            elif position > length:
                position = length
            self.editor.cursor = position
            return None
        self.ans = value
        self.error = None
        self.result_text = format_result(value)
        self.mode = MODE_RESULT
        self.history.append(HistoryEntry(atoms, value))
        return value

    def _load_history(self, index):
        self.editor.set_content(self.history[index].atoms)
        self.mode = MODE_EDIT
        self._clear_output()

    def can_history_prev(self):
        """Whether pressing Up now would recall an older history entry."""
        if not self.history:
            return False
        if self._hist_index is None:
            return True
        return self._hist_index > 0

    def can_history_next(self):
        """Whether pressing Down now would move to newer history or the draft."""
        return self._hist_index is not None

    def history_prev(self):
        """Load an older evaluated expression; the current buffer is kept as draft."""
        if not self.history:
            return False
        if self._hist_index is None:
            self._draft = tuple(self.editor.atoms)
            index = len(self.history) - 1
        elif self._hist_index > 0:
            index = self._hist_index - 1
        else:
            return False
        self._hist_index = index
        self._load_history(index)
        return True

    def history_next(self):
        if self._hist_index is None:
            return False
        index = self._hist_index + 1
        if index >= len(self.history):
            draft = self._draft if self._draft is not None else ()
            self._hist_index = None
            self._draft = None
            self.editor.set_content(draft)
            self.mode = MODE_EDIT
            self._clear_output()
            return True
        self._hist_index = index
        self._load_history(index)
        return True
