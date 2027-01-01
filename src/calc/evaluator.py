"""AST evaluation with double precision floats (use a double build on ESP32)."""

from math import isfinite

from .errors import CalcError, KIND_SYNTAX, KIND_DIV_ZERO, KIND_OVERFLOW, KIND_UNDEFINED
from .nodes import Number, Ans, Unary, Binary


def evaluate(node, ans=None):
    if isinstance(node, Number):
        return node.value
    if isinstance(node, Ans):
        if ans is None:
            raise CalcError(KIND_UNDEFINED, node.start)
        return ans
    if isinstance(node, Unary):
        value = evaluate(node.operand, ans)
        if node.op == "-":
            value = -value
        return value
    if isinstance(node, Binary):
        left = evaluate(node.left, ans)
        right = evaluate(node.right, ans)
        op = node.op
        try:
            if op == "+":
                value = left + right
            elif op == "-":
                value = left - right
            elif op == "×":
                value = left * right
            elif op == "÷":
                if right == 0.0:
                    raise CalcError(KIND_DIV_ZERO, node.op_index)
                value = left / right
            else:
                raise CalcError(KIND_SYNTAX, node.op_index)
        except OverflowError:
            raise CalcError(KIND_OVERFLOW, node.op_index)
        if not isfinite(value):
            raise CalcError(KIND_OVERFLOW, node.op_index)
        return value
    raise CalcError(KIND_SYNTAX, getattr(node, "start", 0))
