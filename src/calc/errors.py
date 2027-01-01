"""Error types for the calculator core."""

KIND_SYNTAX = "syntax"
KIND_DIV_ZERO = "div_zero"
KIND_OVERFLOW = "overflow"
KIND_UNDEFINED = "undefined"

MESSAGES = {
    KIND_SYNTAX: "语法错误",
    KIND_DIV_ZERO: "除数不能为零",
    KIND_OVERFLOW: "数值溢出",
    KIND_UNDEFINED: "Ans 未定义",
}


class CalcError(Exception):
    """Calculation error carrying the atom position to place the cursor at."""

    def __init__(self, kind, position=0, message=None):
        if message is None:
            message = MESSAGES.get(kind, "计算错误")
        # MicroPython's Exception base has no callable __init__ attribute;
        # the attributes below are all the calculator consumes.
        self.kind = kind
        self.position = position
        self.message = message

    def __str__(self):
        return self.message
