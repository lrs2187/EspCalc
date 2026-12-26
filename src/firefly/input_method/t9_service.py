"""UI-free owner of the T9 multi-tap and pinyin input engines."""


class T9Service:
    """Translate key roles into editing actions and expose IME indicators.

    The service owns no controls, layout, or display state.  An editor session
    asks it to press or expire a key and mirrors the resulting composition and
    candidates into retained controls.
    """
    __slots__ = ("keyboard", "pinyin")

    def __init__(self, search=None, keyboard=None, pinyin=None):
        from .key_input import TextKeyboard
        from .t9_input import acquire_default_pinyin_composer
        self.keyboard = keyboard if keyboard is not None else TextKeyboard()
        self.pinyin = (pinyin if pinyin is not None
                       else acquire_default_pinyin_composer(search))

    @property
    def language(self):
        return self.keyboard.language

    @property
    def shift(self):
        return self.keyboard.shift

    @property
    def alpha(self):
        return self.keyboard.alpha

    @property
    def indicators(self):
        return tuple(self.keyboard.indicators)

    @property
    def active(self):
        return bool(self.pinyin.active)

    @property
    def composition(self):
        return self.pinyin.composition

    @property
    def candidates(self):
        return tuple(self.pinyin.candidates)

    @property
    def selected_index(self):
        return self.pinyin.selected_index

    @property
    def pending(self):
        """Whether a background lookup is still waiting for its result."""
        return bool(getattr(self.pinyin, "pending", False))

    def press(self, key, now_ms):
        return self.keyboard.press(key, now_ms)

    def expire(self, now_ms):
        return self.keyboard.expire(now_ms)

    def clear_pending(self):
        return self.keyboard.clear_pending()

    def reset(self):
        self.keyboard.reset()
        self.pinyin.clear()

    def append(self, letter):
        return self.pinyin.append(letter)

    def replace(self, letter):
        return self.pinyin.replace(letter)

    def backspace(self):
        return self.pinyin.backspace()

    def select(self, step):
        return self.pinyin.select(step)

    def clear_composition(self):
        self.pinyin.clear()

    def poll(self):
        poll = getattr(self.pinyin, "poll", None)
        return poll() if poll is not None else False

    def dispose(self):
        close = getattr(self.pinyin, "close", None)
        if close is not None:
            close()
