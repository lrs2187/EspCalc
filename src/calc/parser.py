"""Tokenize atoms into numbers/operators and build a precedence-correct AST.

Grammar (only the linear subset for now)::

    expr    := term (('+' | '-') term)*
    term    := factor (('×' | '÷') factor)*
    factor  := ('+' | '-') factor | primary
    primary := number | 'Ans' | '(' expr ')'

Unclosed ``(`` are accepted at end of input only; the buffer is never
rewritten.  Parsing is split from evaluation so MathIO can reuse the AST.
"""

from math import isfinite

from .errors import CalcError, KIND_SYNTAX, KIND_OVERFLOW
from .nodes import Number, Ans, Unary, Binary


def tokenize(atoms):
    """Return tokens as ``(kind, value, start, end)`` tuples."""
    tokens = []
    i = 0
    n = len(atoms)
    while i < n:
        atom = atoms[i]
        kind = atom.kind
        if kind == "digit" or kind == "dot":
            start = i
            parts = []
            dots = 0
            digits = 0
            while i < n and atoms[i].kind in ("digit", "dot"):
                if atoms[i].kind == "dot":
                    dots += 1
                else:
                    digits += 1
                parts.append(atoms[i].text)
                i += 1
            if dots > 1 or digits == 0:
                raise CalcError(KIND_SYNTAX, start)
            try:
                value = float("".join(parts))
            except (ValueError, OverflowError):
                raise CalcError(KIND_SYNTAX, start)
            if not isfinite(value):
                raise CalcError(KIND_OVERFLOW, start)
            tokens.append(("number", value, start, i))
            continue
        if kind == "op":
            if atom.text not in ("+", "-", "×", "÷"):
                raise CalcError(KIND_SYNTAX, i)
            tokens.append(("op", atom.text, i, i + 1))
        elif kind == "lparen":
            tokens.append(("lparen", "(", i, i + 1))
        elif kind == "rparen":
            tokens.append(("rparen", ")", i, i + 1))
        elif kind == "ans":
            tokens.append(("ans", "Ans", i, i + 1))
        else:
            raise CalcError(KIND_SYNTAX, i)
        i += 1
    return tokens


class _Parser:
    __slots__ = ("tokens", "pos", "eof")

    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0
        self.eof = tokens[-1][3] if tokens else 0

    def peek(self):
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return None

    def advance(self):
        token = self.tokens[self.pos]
        self.pos += 1
        return token

    def parse_expression(self):
        node = self.parse_term()
        while True:
            token = self.peek()
            if token is not None and token[0] == "op" and token[1] in ("+", "-"):
                self.advance()
                right = self.parse_term()
                node = Binary(token[1], node, right, node.start, right.end, token[2])
            else:
                break
        return node

    def parse_term(self):
        node = self.parse_factor()
        while True:
            token = self.peek()
            if token is not None and token[0] == "op" and token[1] in ("×", "÷"):
                self.advance()
                right = self.parse_factor()
                node = Binary(token[1], node, right, node.start, right.end, token[2])
            else:
                break
        return node

    def parse_factor(self):
        token = self.peek()
        if token is not None and token[0] == "op" and token[1] in ("+", "-"):
            self.advance()
            operand = self.parse_factor()
            return Unary(token[1], operand, token[2], operand.end, token[2])
        return self.parse_primary()

    def parse_primary(self):
        token = self.peek()
        if token is None:
            raise CalcError(KIND_SYNTAX, self.eof)
        kind = token[0]
        if kind == "number":
            self.advance()
            return Number(token[1], token[2], token[3])
        if kind == "ans":
            self.advance()
            return Ans(token[2], token[3])
        if kind == "lparen":
            self.advance()
            inner = self.parse_expression()
            token = self.peek()
            if token is None:
                # Auto-close unclosed parentheses at end of input only.
                return inner
            if token[0] == "rparen":
                self.advance()
                return inner
            raise CalcError(KIND_SYNTAX, token[2])
        raise CalcError(KIND_SYNTAX, token[2])


def parse_tokens(tokens):
    if not tokens:
        raise CalcError(KIND_SYNTAX, 0)
    parser = _Parser(tokens)
    node = parser.parse_expression()
    token = parser.peek()
    if token is not None:
        raise CalcError(KIND_SYNTAX, token[2])
    return node


def parse(atoms):
    return parse_tokens(tokenize(atoms))
