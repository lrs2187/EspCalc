"""AST nodes.  Every node remembers its half-open atom span."""


class Number:
    __slots__ = ("value", "start", "end")

    def __init__(self, value, start, end):
        self.value = value
        self.start = start
        self.end = end


class Ans:
    __slots__ = ("start", "end")

    def __init__(self, start, end):
        self.start = start
        self.end = end


class Unary:
    __slots__ = ("op", "operand", "start", "end", "op_index")

    def __init__(self, op, operand, start, end, op_index):
        self.op = op
        self.operand = operand
        self.start = start
        self.end = end
        self.op_index = op_index


class Binary:
    __slots__ = ("op", "left", "right", "start", "end", "op_index")

    def __init__(self, op, left, right, start, end, op_index):
        self.op = op
        self.left = left
        self.right = right
        self.start = start
        self.end = end
        self.op_index = op_index
