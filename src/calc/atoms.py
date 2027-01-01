"""Smallest editable units of a calculator expression.

The editor manipulates atoms; the parser turns atoms into an AST; the
evaluator only sees the AST.  MathIO will later contribute its own atoms
(for example one ``sin(`` atom) and reuse the same parser and evaluator.
"""

KIND_DIGIT = "digit"
KIND_DOT = "dot"
KIND_OP = "op"
KIND_LPAREN = "lparen"
KIND_RPAREN = "rparen"
KIND_ANS = "ans"

OPERATORS = ("+", "-", "×", "÷")


class Atom:
    """One editable unit.  Atoms are treated as immutable."""

    __slots__ = ("kind", "text")

    def __init__(self, kind, text):
        self.kind = kind
        self.text = text

    def __repr__(self):
        return "Atom(%r, %r)" % (self.kind, self.text)
