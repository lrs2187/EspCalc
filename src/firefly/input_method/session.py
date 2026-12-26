"""Stateful editing session created for each focused input field.

No Control, navigation, or display object is used here.  The view observes the
revision Property and presents dialogs through the optional dialog_handler.
"""
from ..core.property import Invalidation, Property


INPUT_CONTENT_WIDTH = 304
INPUT_LINE_HEIGHT = 22
INPUT_VISIBLE_LINES = 6
INPUT_MAX_TEXT_LINES = 128
_PAGE_LINES = 6


class InputMethodSession:
    """One field's text, cursor, scroll offset, and pending-T9 state."""
    __slots__ = (
        "original_text", "text", "cursor", "scroll_top", "page_name",
        "composition", "candidates", "selected_index", "t9", "on_commit",
        "_dialog_handler", "_revision", "_subscriptions", "_disposed",
    )

    def __init__(self, text='', cursor=None, page_name=None, on_commit=None,
                 t9_search=None, service=None, composition='', candidates=(),
                 selected_index=None, dialog_handler=None):
        if on_commit is not None and not callable(on_commit):
            raise TypeError("on_commit must be callable or None")
        if dialog_handler is not None and not callable(dialog_handler):
            raise TypeError("dialog_handler must be callable or None")
        if page_name is not None and not isinstance(page_name, str):
            raise TypeError("page_name must be a string or None")
        if isinstance(candidates, (str, bytes)):
            raise TypeError("candidates must be an iterable of labels")
        candidates = tuple(candidates)
        for label in candidates:
            if not isinstance(label, str) or not label:
                raise ValueError("candidate labels must be non-empty strings")
        if candidates:
            if (not isinstance(selected_index, int) or isinstance(selected_index, bool)
                    or not 0 <= selected_index < len(candidates)):
                raise ValueError("selected_index outside candidates")
        else:
            selected_index = None
        if not isinstance(text, str) or not isinstance(composition, str):
            raise TypeError("text and composition must be strings")
        if cursor is None:
            cursor = len(text)
        if (not isinstance(cursor, int) or isinstance(cursor, bool)
                or not 0 <= cursor <= len(text)):
            raise ValueError("cursor outside input text")
        self.original_text = text
        self.text = text
        self.cursor = cursor
        self.page_name = page_name
        self.t9 = service if service is not None else T9ServiceFactory(t9_search)
        self.on_commit = on_commit
        self._dialog_handler = dialog_handler
        self.composition = composition
        self.candidates = candidates
        self.selected_index = selected_index
        self.scroll_top = 0
        self._revision = Property(0, Invalidation.NONE)
        self._subscriptions = []
        self._disposed = False
        self._follow_cursor(reset=True)

    @property
    def revision(self):
        return self._revision.value

    @property
    def dirty(self):
        return self.text != self.original_text

    @property
    def composing(self):
        return bool(self.composition or self.candidates)

    def subscribe(self, listener):
        """Observe every state change, including expiry-only repaint pulses."""
        if not callable(listener):
            raise TypeError("listener must be callable")

        def changed(unused_prop, unused_old, unused_new):
            listener(self)

        subscription = self._revision.subscribe(changed)
        self._subscriptions.append(subscription)
        return subscription

    def _changed(self):
        self._revision.set(self._revision.value + 1)

    def _sync_pinyin(self):
        pinyin = self.t9.pinyin
        self.composition = pinyin.composition
        self.candidates = tuple(pinyin.candidates)
        self.selected_index = pinyin.selected_index if self.candidates else None

    def _clear_composition(self):
        self.t9.clear_composition()
        self._sync_pinyin()

    def _lines(self):
        from ..core.text_layout import wrap_text
        return wrap_text(self.text, 'regular16', INPUT_CONTENT_WIDTH)

    def _follow_cursor(self, reset=False):
        from ..core.text_layout import caret_position
        lines = self._lines()
        row, column = caret_position(self.text, 'regular16', INPUT_CONTENT_WIDTH,
                                     self.cursor)
        maximum = len(lines) - INPUT_VISIBLE_LINES
        if maximum < 0:
            maximum = 0
        top = 0 if reset else self.scroll_top
        if top > maximum:
            top = maximum
        if row < top:
            top = row
        elif row >= top + INPUT_VISIBLE_LINES:
            top = row - INPUT_VISIBLE_LINES + 1
        if top < 0:
            top = 0
        elif top > maximum:
            top = maximum
        self.scroll_top = top
        return row, column

    def line_count(self):
        return len(self._lines())

    def cursor_line_column(self):
        from ..core.text_layout import caret_position
        return caret_position(self.text, 'regular16', INPUT_CONTENT_WIDTH, self.cursor)

    def indicators(self):
        return self.t9.indicators

    def _insert(self, fragment):
        changed = self.text[:self.cursor] + fragment + self.text[self.cursor:]
        if len(self._lines_for(changed)) > INPUT_MAX_TEXT_LINES:
            return False
        self.text = changed
        self.cursor += len(fragment)
        self._follow_cursor()
        return True

    def _lines_for(self, text):
        from ..core.text_layout import wrap_text
        return wrap_text(text, 'regular16', INPUT_CONTENT_WIDTH)

    def _replace_pending(self, char):
        changed = self.text[:self.cursor - 1] + char + self.text[self.cursor:]
        if len(self._lines_for(changed)) > INPUT_MAX_TEXT_LINES:
            return False
        self.text = changed
        self._follow_cursor()
        return True

    def _delete_backward(self):
        if self.cursor <= 0:
            return False
        self.text = self.text[:self.cursor - 1] + self.text[self.cursor:]
        self.cursor -= 1
        self._follow_cursor()
        return True

    def _select(self, step):
        if self.t9.active:
            if self.t9.select(step):
                self._sync_pinyin()
                return True
            return False
        if not self.candidates:
            return False
        index = self.selected_index if self.selected_index is not None else 0
        self.selected_index = (index + step) % len(self.candidates)
        return True

    def _insert_candidate(self):
        if self.selected_index is None or not self.candidates:
            return False
        candidate = self.candidates[self.selected_index]
        if self._insert(candidate):
            self._clear_composition()
        return True

    def _move_horizontal(self, delta):
        if delta < 0 and self.candidates:
            if self._select(-1):
                return True
        if delta > 0 and self.candidates:
            if self._select(1):
                return True
        target = self.cursor + delta
        if target < 0 or target > len(self.text):
            return False
        self.cursor = target
        self._follow_cursor()
        return True

    def _move_vertical(self, direction):
        from ..core.text_layout import move_cursor_vertical
        self.cursor = move_cursor_vertical(self.text, 'regular16',
                                           INPUT_CONTENT_WIDTH, self.cursor,
                                           direction)
        self._follow_cursor()

    def _page(self, direction):
        lines = self._lines()
        maximum = len(lines) - INPUT_VISIBLE_LINES
        if maximum < 0:
            maximum = 0
        self._follow_cursor()
        target = self.scroll_top + direction * _PAGE_LINES
        if target < 0:
            target = 0
        elif target > maximum:
            target = maximum
        if target != self.scroll_top:
            steps = abs(target - self.scroll_top)
            self.scroll_top = target
            for unused in range(steps):
                from ..core.text_layout import move_cursor_vertical
                self.cursor = move_cursor_vertical(self.text, 'regular16',
                                                   INPUT_CONTENT_WIDTH, self.cursor,
                                                   direction)
            self._follow_cursor()
        else:
            for unused in range(_PAGE_LINES):
                from ..core.text_layout import move_cursor_vertical
                moved = move_cursor_vertical(self.text, 'regular16',
                                             INPUT_CONTENT_WIDTH, self.cursor,
                                             direction)
                if moved == self.cursor:
                    break
                self.cursor = moved
                self._follow_cursor()
        return True

    def _dialog(self, kind):
        if self._dialog_handler is not None:
            self._dialog_handler(self, kind)
        elif kind == 'clear':
            self.clear_draft()
        elif kind == 'save_exit':
            self.save_and_exit()
        elif kind == 'discard':
            self.discard_changes()

    def _request_clear(self):
        if not self.text and not self.composing:
            return True
        self._dialog('clear')
        return True

    def _request_save_exit(self):
        self._dialog('save_exit')
        return True

    def clear_draft(self):
        self.text = ''
        self.cursor = 0
        self._follow_cursor(reset=True)
        self._clear_composition()
        self._changed()

    def save_and_exit(self):
        if self.on_commit is not None:
            self.on_commit(self.text)
        self._changed()

    def discard_changes(self):
        self.text = self.original_text
        self.cursor = len(self.original_text)
        self._follow_cursor(reset=True)
        self._clear_composition()
        self.t9.reset()
        self._changed()

    def handle_back(self):
        """Return True to remain on the editor, False when the view may pop."""
        self.t9.clear_pending()
        if self.composing:
            self._clear_composition()
            self._changed()
            return True
        if not self.dirty:
            self._changed()
            return False
        self._dialog('discard')
        return True

    def tick(self, now_ms):
        """Expire the multi-tap latch and apply a ready pinyin result."""
        expired = self.t9.expire(now_ms)
        ready = self.t9.poll()
        if ready:
            self._sync_pinyin()
        if expired or ready:
            self._changed()
            return True
        return False

    def handle_key(self, key, now_ms):
        """Apply one logical key; return whether the editor consumed it."""
        if self._disposed or not isinstance(key, str) or not key:
            return False
        key = key.lower()
        action = self.t9.press(key, now_ms)
        handled = True
        pending = self.t9.pending
        if action is not None:
            kind = action[0]
            if kind in ('insert', 'replace'):
                char = action[1]
                manual = (self.t9.alpha and self.t9.language == 'zh'
                          and len(char) == 1 and 'a' <= char.lower() <= 'z')
                if manual:
                    accepted = (self.t9.append(char) if kind == 'insert'
                                else self.t9.replace(char))
                    if not accepted:
                        self.t9.clear_pending()
                    self._sync_pinyin()
                elif kind == 'insert':
                    if self.t9.active:
                        if self._insert(char):
                            self._clear_composition()
                    elif not self._insert(char):
                        self.t9.clear_pending()
                else:
                    self._replace_pending(char)
            elif kind == 'delete':
                if self.t9.active:
                    self.t9.backspace()
                    self._sync_pinyin()
                else:
                    self._delete_backward()
            elif kind == 'clear':
                handled = self._request_clear()
            elif kind == 'language' or (kind == 'mode' and key == 'alpha'):
                if self.t9.active:
                    self._clear_composition()
        elif key in ('left', 'prev') or key in ('right', 'next'):
            delta = -1 if key in ('left', 'prev') else 1
            if pending:
                pass
            elif self.candidates:
                self._select(delta)
            elif delta < 0 and self.cursor > 0:
                self.cursor -= 1
                self._follow_cursor()
            elif delta > 0 and self.cursor < len(self.text):
                self.cursor += 1
                self._follow_cursor()
        elif key in ('up', 'down'):
            if not pending:
                if key == 'up':
                    self._move_vertical(-1)
                else:
                    self._move_vertical(1)
        elif key == 'page_up':
            if not pending:
                self._page(-1)
        elif key == 'page_down':
            if not pending:
                self._page(1)
        elif key == 'exe' and self.candidates:
            if not pending:
                self._insert_candidate()
        elif key in ('exe', 'newline'):
            if not pending:
                self._insert('\n')
        elif key in ('ok', 'enter'):
            if pending:
                pass
            elif self.candidates:
                self._insert_candidate()
            else:
                self._request_save_exit()
        else:
            handled = False
        if handled:
            self._changed()
        return handled

    def dispose(self):
        if self._disposed:
            return
        self._disposed = True
        self.on_commit = None
        self._dialog_handler = None
        subscriptions = self._subscriptions
        self._subscriptions = []
        for subscription in subscriptions:
            subscription.dispose()
        dispose = getattr(self.t9, "dispose", None)
        if dispose is not None:
            dispose()


def T9ServiceFactory(search):
    from .t9_service import T9Service
    return T9Service(search)
