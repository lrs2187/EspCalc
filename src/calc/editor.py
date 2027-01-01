"""Atom-based linear expression editor (cursor sits between atoms)."""

from .atoms import Atom, OPERATORS

KIND_DIGIT = "digit"
KIND_DOT = "dot"
KIND_OP = "op"
KIND_LPAREN = "lparen"
KIND_RPAREN = "rparen"
KIND_ANS = "ans"


class ExpressionEditor:
    """Editable atom list plus a cursor index in ``0..len(atoms)``.

    The buffer may hold an incomplete expression; only evaluation parses it.
    """

    __slots__ = ("atoms", "cursor")

    def __init__(self, atoms=None, cursor=None):
        self.atoms = list(atoms) if atoms is not None else []
        if cursor is None:
            cursor = len(self.atoms)
        self.cursor = max(0, min(int(cursor), len(self.atoms)))

    @property
    def text(self):
        return "".join(atom.text for atom in self.atoms)

    def __len__(self):
        return len(self.atoms)

    def set_content(self, atoms, cursor=None):
        self.atoms = list(atoms)
        if cursor is None:
            cursor = len(self.atoms)
        self.cursor = max(0, min(int(cursor), len(self.atoms)))

    def clear(self):
        self.atoms = []
        self.cursor = 0

    def insert_digit(self, ch):
        if len(ch) != 1 or ch < "0" or ch > "9":
            raise ValueError("invalid digit")
        self.atoms.insert(self.cursor, Atom(KIND_DIGIT, ch))
        self.cursor += 1

    def _number_around_cursor_has_dot(self):
        atoms = self.atoms
        i = self.cursor - 1
        while i >= 0 and atoms[i].kind in (KIND_DIGIT, KIND_DOT):
            if atoms[i].kind == KIND_DOT:
                return True
            i -= 1
        i = self.cursor
        while i < len(atoms) and atoms[i].kind in (KIND_DIGIT, KIND_DOT):
            if atoms[i].kind == KIND_DOT:
                return True
            i += 1
        return False

    def insert_dot(self):
        """Insert a decimal point; at a non-number boundary insert ``0.``."""
        if self._number_around_cursor_has_dot():
            return False
        if self.cursor > 0 and self.atoms[self.cursor - 1].kind == KIND_DIGIT:
            self.atoms.insert(self.cursor, Atom(KIND_DOT, "."))
            self.cursor += 1
        else:
            self.atoms[self.cursor:self.cursor] = [
                Atom(KIND_DIGIT, "0"), Atom(KIND_DOT, ".")]
            self.cursor += 2
        return True

    def insert_operator(self, op):
        """Insert an operator, replacing a trailing operator run if needed.

        ``-`` may directly follow ``+ × ÷`` as a unary sign (``2×-3``).
        A second consecutive ``-`` is ignored.  Other operators replace the
        whole operator run immediately left of the cursor (``2+-×`` → ``2×``).
        """
        if op not in OPERATORS:
            raise ValueError("invalid operator")
        if op == "-":
            if (self.cursor > 0 and self.atoms[self.cursor - 1].kind == KIND_OP
                    and self.atoms[self.cursor - 1].text == "-"):
                return False
            self.atoms.insert(self.cursor, Atom(KIND_OP, op))
            self.cursor += 1
            return True
        start = self.cursor
        while start > 0 and self.atoms[start - 1].kind == KIND_OP:
            start -= 1
        self.atoms[start:self.cursor] = [Atom(KIND_OP, op)]
        self.cursor = start + 1
        return True

    def insert_lparen(self):
        self.atoms.insert(self.cursor, Atom(KIND_LPAREN, "("))
        self.cursor += 1

    def insert_rparen(self):
        self.atoms.insert(self.cursor, Atom(KIND_RPAREN, ")"))
        self.cursor += 1

    def insert_ans(self):
        self.atoms.insert(self.cursor, Atom(KIND_ANS, "Ans"))
        self.cursor += 1

    def backspace(self):
        if self.cursor == 0:
            return False
        del self.atoms[self.cursor - 1]
        self.cursor -= 1
        return True

    def move_left(self):
        if self.cursor == 0:
            return False
        self.cursor -= 1
        return True

    def move_right(self):
        if self.cursor >= len(self.atoms):
            return False
        self.cursor += 1
        return True

    def home(self):
        if self.cursor == 0:
            return False
        self.cursor = 0
        return True

    def end(self):
        if self.cursor == len(self.atoms):
            return False
        self.cursor = len(self.atoms)
        return True
