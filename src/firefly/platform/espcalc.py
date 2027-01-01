from ..constants import KeyKind
from ..core.input import IKeyboard, KeyEvent, KeyEventKind

_ROLE_TO_KIND = {
    "shift": KeyKind.SHIFT,
    "alpha": KeyKind.ALPHA,
    "up": KeyKind.UP,
    "right": KeyKind.RIGHT,
    "back": KeyKind.BACK,
    "ok": KeyKind.OK,
    "left": KeyKind.LEFT,
    "down": KeyKind.DOWN,
    "page_up": KeyKind.PAGE_UP,
    "page_down": KeyKind.PAGE_DOWN,
    "digit0": KeyKind.DIGIT_0,
    "digit1": KeyKind.DIGIT_1,
    "digit2": KeyKind.DIGIT_2,
    "digit3": KeyKind.DIGIT_3,
    "digit4": KeyKind.DIGIT_4,
    "digit5": KeyKind.DIGIT_5,
    "digit6": KeyKind.DIGIT_6,
    "digit7": KeyKind.DIGIT_7,
    "digit8": KeyKind.DIGIT_8,
    "digit9": KeyKind.DIGIT_9,
    "del": KeyKind.DEL,
    "ac": KeyKind.AC,
    "exe": KeyKind.EXE,
    "settings": KeyKind.SETTINGS,
    "menu": KeyKind.MENU,
    "ans": KeyKind.ANS,
    "var": KeyKind.VAR,
    "func": KeyKind.FUNC,
    "catalog": KeyKind.CATALOG,
    "tools": KeyKind.TOOLS,
    "integral": KeyKind.INTEGRAL,
    "x": KeyKind.X,
    "frac": KeyKind.FRAC,
    "sqrt": KeyKind.SQRT,
    "pow": KeyKind.POW,
    "square": KeyKind.SQUARE,
    "log": KeyKind.LOG,
    "neg": KeyKind.NEG,
    "sin": KeyKind.SIN,
    "cos": KeyKind.COS,
    "tan": KeyKind.TAN,
    "lparen": KeyKind.LPAREN,
    "rparen": KeyKind.RPAREN,
    "mul": KeyKind.MUL,
    "div": KeyKind.DIV,
    "add": KeyKind.ADD,
    "sub": KeyKind.SUB,
    "dot": KeyKind.DOT,
    "exp10": KeyKind.EXP10,
    "format": KeyKind.FORMAT,
}

_RAW_KIND_TO_EVENT_KIND = {
    "down": KeyEventKind.DOWN,
    "up": KeyEventKind.UP,
}


class EspCalcKeyboard(IKeyboard):
    """Adapt the EspCalc scanner's raw tuples to KeyEvent values.

    The scanner and the serial key bridge share this tuple-shaped interface.
    Keys without a logical role are not emitted; pages ignore roles they do
    not consume.
    """

    __slots__ = ("keyboard",)

    def __init__(self, keyboard=None):
        if keyboard is None:
            from core.keyboard import MatrixKeyboard
            keyboard = MatrixKeyboard()
        self.keyboard = keyboard

    def poll(self, now_ms=None):
        events = []
        for kind, cell, key_number, role in self.keyboard.poll(now_ms):
            event_kind = _RAW_KIND_TO_EVENT_KIND.get(kind)
            key = _ROLE_TO_KIND.get(role)
            if event_kind is None or key is None:
                continue
            events.append(KeyEvent(key, event_kind))
        return events

    def close(self):
        self.keyboard.close()
