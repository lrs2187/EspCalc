"""Concrete pages of the EspCalc demo: Home -> Menu -> tools/dialogs.

Generic widgets live in firefly_ui; this module only owns demo state and
wires callbacks to the generic Navigator.  Only Main menu is implemented on
Home; calculator/apps/settings keep their placeholder action names.
"""
from firefly_ui.input_method import (build_input_method, INPUT_CONTENT_WIDTH,
                                    INPUT_MAX_LINES, INPUT_MAX_TEXT_LINES,
                                    INPUT_DEFAULT_CANDIDATES,
                                    INPUT_DEFAULT_SELECTED, INPUT_DEFAULT_TEXT,
                                    INPUT_DEFAULT_COMPOSITION)
from firefly_ui.text_layout import caret_position, move_cursor_vertical, wrap_text
from firefly_ui.key_input import TextKeyboard, monotonic_ms, LANGUAGE_CHINESE
from firefly_ui.t9_input import PinyinComposer
from firefly_ui.message_box import (build_message_box, MESSAGE_CONFIRM_KEY,
                                   MESSAGE_CANCEL_KEY, MESSAGE_PAGE_NAME)
from mini_apps.home import build_home
from mini_apps.menu import MenuApp

HOME_PAGE_NAME = "主页"
DIALOG_PAGE_NAME = MESSAGE_PAGE_NAME
INPUT_METHOD_PAGE_NAME = "输入法"


class HomePage:
    title = HOME_PAGE_NAME
    initial_focus = None

    def __init__(self):
        self.navigator = None

    def build(self, time_text, colon_visible=True, parent_title=None):
        return build_home(time_text, colon_visible=colon_visible, interactive=True,
                          actions={"menu": self._open_menu})

    def _open_menu(self):
        self.navigator.push(MenuApp())
        return "menu"


# Save-and-exit confirmation shown as a generic MessageBox (page name 消息).
SAVE_EXIT_HEADER = "保存并退出？"
SAVE_EXIT_MESSAGE = "是否保存当前修改并退出？"
SAVE_EXIT_KEEP_LABEL = "继续编辑"
SAVE_EXIT_CONFIRM_LABEL = "保存并退出"
# AC asks first; confirming clears the draft but stays in the editor.
CLEAR_HEADER = "清空文本？"
CLEAR_MESSAGE = "是否清空全部输入内容？"
CLEAR_CANCEL_LABEL = "取消"
CLEAR_CONFIRM_LABEL = "清空"


class InputMethodApp:
    """Editable InputMethod with custom page name, caret and staged actions.

    Back first clears an active composition/candidate strip. Without one, a
    changed draft asks whether to discard it. OK inserts the selected candidate
    at the caret and stays; without candidates it asks to save and exit. EXE
    also inserts the selected candidate and stays when candidates are present;
    without candidates it inserts a newline at the caret. Left/Right select
    candidates when present, otherwise they move the caret; Up/Down always
    move across visual lines.
    Shift/Alpha are software latches, digits multi-tap in alpha, DEL deletes
    before the caret and AC asks to clear the draft.  Only active latches are
    passed to the status bar.  The keyboard lives for this editor session and
    starts in English with all four indicators hidden.  In Chinese + Alpha
    digits choose concrete pinyin letters exactly like English multi-tap.
    Same-digit taps replace the last chosen letter, other digits append one.
    Only words spelling those exact letters are offered (frequency ordered);
    Left/Right choose a candidate, OK or EXE inserts it at the caret, DEL
    removes the last letter, and Back cancels the uncommitted composition.

    Six visual lines fit in the text viewport; a draft may grow to
    INPUT_MAX_TEXT_LINES. page_up/page_down (physical KEY8/KEY14) move the
    viewport by one page and carry the caret through the same rows. Typing,
    deletion, Up/Down and horizontal caret movement automatically follow the
    caret, shifting the viewport only when its row would otherwise be hidden.
    """

    title = INPUT_METHOD_PAGE_NAME
    initial_focus = None

    def __init__(self, on_commit=None, text=INPUT_DEFAULT_TEXT,
                 composition=INPUT_DEFAULT_COMPOSITION,
                 candidates=INPUT_DEFAULT_CANDIDATES,
                 selected_index=INPUT_DEFAULT_SELECTED,
                 page_name=None, cursor=None, clock=None, t9_search=None):
        if on_commit is not None and not callable(on_commit):
            raise TypeError("on_commit must be callable or None")
        if clock is not None and not callable(clock):
            raise TypeError("clock must be callable or None")
        if page_name is not None and not isinstance(page_name, str):
            raise TypeError("page_name must be a string or None")
        if isinstance(candidates, (str, bytes)):
            raise TypeError("candidates must be an iterable of labels")
        self.candidates = tuple(candidates)
        for label in self.candidates:
            if not isinstance(label, str) or not label:
                raise ValueError("candidate labels must be non-empty strings")
        if self.candidates:
            if not isinstance(selected_index, int) or isinstance(selected_index, bool) or not 0 <= selected_index < len(self.candidates):
                raise ValueError("selected_index outside candidates")
            self.selected_index = selected_index
        else:
            self.selected_index = None
        if not isinstance(text, str) or not isinstance(composition, str):
            raise TypeError("text and composition must be strings")
        if cursor is None:
            cursor = len(text)
        if not isinstance(cursor, int) or isinstance(cursor, bool) or not 0 <= cursor <= len(text):
            raise ValueError("cursor outside input text")
        self.title = INPUT_METHOD_PAGE_NAME if page_name is None else page_name
        self.on_commit = on_commit
        self.text = text
        self.original_text = text
        self.composition = composition
        self.cursor = cursor
        self.scroll_top = 0
        self.navigator = None
        self._dialog = None
        self.clock = monotonic_ms if clock is None else clock
        self.keyboard = TextKeyboard()
        self.pinyin = PinyinComposer(t9_search)
        # Compatibility alias for existing editor clients/tests.
        self.t9 = self.pinyin
        self._follow_cursor(reset=True)

    @property
    def indicators(self):
        return self.keyboard.indicators

    @property
    def dirty(self):
        return self.text != self.original_text

    @property
    def composing(self):
        return bool(self.composition or self.candidates)

    @property
    def current_line(self):
        """One-based visual line containing the caret (same value as Ln)."""
        return caret_position(self.text, "regular16", INPUT_CONTENT_WIDTH, self.cursor)[0] + 1

    def _follow_cursor(self, reset=False):
        """Scroll minimally so the caret's row is inside the six-line viewport."""
        lines = wrap_text(self.text, "regular16", INPUT_CONTENT_WIDTH)
        row = self.current_line - 1
        page = INPUT_MAX_LINES
        max_top = max(0, len(lines) - page)
        top = 0 if reset else self.scroll_top
        if top > max_top:
            top = max_top
        if row < top:
            top = row
        elif row >= top + page:
            top = row - page + 1
        self.scroll_top = max(0, min(top, max_top))
        return self.scroll_top

    def _clear_composition(self):
        self.pinyin.clear()
        self.composition = ""
        self.candidates = ()
        self.selected_index = None

    def _insert(self, fragment):
        candidate = self.text[:self.cursor] + fragment + self.text[self.cursor:]
        if len(wrap_text(candidate, "regular16", INPUT_CONTENT_WIDTH)) > INPUT_MAX_TEXT_LINES:
            return False
        self.text = candidate
        self.cursor += len(fragment)
        self._follow_cursor()
        return True

    def _replace_pending(self, ch):
        """Change the letter produced by the previous same-digit tap in place."""
        start = self.cursor - 1
        if start < 0:
            return False
        candidate = self.text[:start] + ch + self.text[self.cursor:]
        if len(wrap_text(candidate, "regular16", INPUT_CONTENT_WIDTH)) > INPUT_MAX_TEXT_LINES:
            return False
        self.text = candidate
        self._follow_cursor()
        return True

    def _delete_backward(self):
        if self.cursor > 0:
            self.text = self.text[:self.cursor - 1] + self.text[self.cursor:]
            self.cursor -= 1
            self._follow_cursor()
        return True

    def _select(self, step):
        if self.pinyin.active:
            self.pinyin.select(step)
            self._sync_pinyin()
            return
        self.selected_index = (self.selected_index + step) % len(self.candidates)

    def _sync_pinyin(self):
        self.composition = self.pinyin.composition
        self.candidates = self.pinyin.candidates
        self.selected_index = self.pinyin.selected_index

    def _insert_candidate(self):
        if not self._insert(self.candidates[self.selected_index]):
            return True
        self._clear_composition()
        return True

    def _dialog_cancelled(self):
        self._dialog = None
        return "cancel"

    def _request_clear(self):
        """AC: ask before deleting the draft; cancel returns to editing."""
        if not self.text and not self.composition:
            return True
        if self.navigator is None:
            self._clear_draft()
            return True
        dialog = MessageBoxApp(
            header=CLEAR_HEADER, message=CLEAR_MESSAGE,
            cancel_label=CLEAR_CANCEL_LABEL, confirm_label=CLEAR_CONFIRM_LABEL,
            on_confirm=self._clear_draft, on_cancel=self._dialog_cancelled)
        self._dialog = dialog
        self.navigator.push(dialog)
        return True

    def _clear_draft(self):
        self.text = ""
        self.cursor = 0
        self._follow_cursor(reset=True)
        self._clear_composition()
        navigator = self.navigator
        if navigator is not None and self._dialog is not None and navigator.current is self._dialog:
            navigator.back()
        self._dialog = None
        return True

    def tick(self, now_ms=None):
        """Expire a multi-tap cycle after 500 ms even when no key arrives."""
        if now_ms is None:
            now_ms = self.clock()
        return self.keyboard.expire(now_ms)

    def _request_save_exit(self):
        if self.navigator is None:
            # Headless callers have no page stack on which to show the prompt.
            if self.on_commit is not None:
                self.on_commit(self.text)
            return True
        dialog = MessageBoxApp(
            header=SAVE_EXIT_HEADER, message=SAVE_EXIT_MESSAGE,
            cancel_label=SAVE_EXIT_KEEP_LABEL, confirm_label=SAVE_EXIT_CONFIRM_LABEL,
            on_confirm=self._save_and_exit, on_cancel=self._dialog_cancelled)
        self._dialog = dialog
        self.navigator.push(dialog)
        return True

    def _save_and_exit(self):
        if self.on_commit is not None:
            self.on_commit(self.text)
        navigator = self.navigator
        if navigator is not None:
            if self._dialog is not None and navigator.current is self._dialog:
                navigator.back()
            if navigator.current is self:
                navigator.back()
        self._dialog = None
        return True

    def _discard_changes(self):
        navigator = self.navigator
        if navigator is None:
            return
        if self._dialog is not None and navigator.current is self._dialog:
            navigator.back()  # close the confirmation dialog
        if navigator.current is self:
            navigator.back()  # leave the editor without committing
        self._dialog = None
        self.text = self.original_text
        self.cursor = len(self.text)
        self._follow_cursor(reset=True)
        self._clear_composition()
        self.keyboard.reset()

    def handle_back(self):
        # Back is a non-digit action: it ends any in-place letter cycle first.
        self.keyboard.clear_pending()
        navigator = self.navigator
        if navigator is None:
            return False
        if self.composing:
            self._clear_composition()
            return True
        if not self.dirty:
            return navigator.back()
        dialog = MessageBoxApp(
            header="放弃修改？", message="当前修改尚未确定，返回将丢失这些修改。",
            cancel_label="继续编辑", confirm_label="放弃修改",
            on_confirm=self._discard_changes, on_cancel=self._dialog_cancelled)
        self._dialog = dialog
        navigator.push(dialog)
        return True

    def build(self, time_text, colon_visible=True, parent_title=None):
        return build_input_method(time_text, colon_visible=colon_visible,
                                  parent_page_name=parent_title if parent_title is not None else "Parent",
                                  page_name=self.title, text=self.text,
                                  composition=self.composition, candidates=self.candidates,
                                  selected_index=(self.selected_index if self.selected_index is not None else 0),
                                  caret=True, cursor=self.cursor,
                                  indicators=self.indicators,
                                  scroll_top=self.scroll_top)

    def _page(self, direction):
        """Scroll one viewport; carry the caret so it stays on the new page."""
        page = INPUT_MAX_LINES
        self._follow_cursor()
        line_count = len(wrap_text(self.text, "regular16", INPUT_CONTENT_WIDTH))
        max_top = max(0, line_count - page)
        target = max(0, min(self.scroll_top + direction * page, max_top))
        if target != self.scroll_top:
            steps = abs(target - self.scroll_top)
            self.scroll_top = target
            for _ in range(steps):
                self.cursor = move_cursor_vertical(self.text, "regular16",
                                                   INPUT_CONTENT_WIDTH, self.cursor, direction)
            self._follow_cursor()
            return True
        # Already at the first/last page: PageUp/PageDown can still move the
        # caret within that boundary page, stopping at the document edge.
        for _ in range(page):
            moved = move_cursor_vertical(self.text, "regular16",
                                         INPUT_CONTENT_WIDTH, self.cursor, direction)
            if moved == self.cursor:
                break
            self.cursor = moved
            self._follow_cursor()
        return True

    def handle_key(self, key):
        if not isinstance(key, str):
            return False
        key = key.lower()
        action = self.keyboard.press(key, self.clock())
        if action is not None:
            kind = action[0]
            if kind in ("insert", "replace"):
                char = action[1]
                manual_pinyin = (self.keyboard.alpha and self.keyboard.language == LANGUAGE_CHINESE
                                 and len(char) == 1 and "a" <= char.lower() <= "z")
                if manual_pinyin:
                    if kind == "insert":
                        accepted = self.pinyin.append(char)
                    else:
                        accepted = self.pinyin.replace(char)
                    if not accepted:
                        self.keyboard.clear_pending()
                    self._sync_pinyin()
                    return True
                if kind == "insert":
                    if self.pinyin.active:
                        if self._insert(char):
                            self._clear_composition()
                    elif not self._insert(char):
                        self.keyboard.clear_pending()
                    return True
                self._replace_pending(char)
                return True
            if kind == "delete":
                if self.pinyin.active:
                    self.pinyin.backspace()
                    self._sync_pinyin()
                    return True
                return self._delete_backward()
            if kind == "clear":
                return self._request_clear()
            if (kind == "language" or (kind == "mode" and key == "alpha")) and self.pinyin.active:
                self._clear_composition()
                return True
            return True  # mode or language latch changed
        if key in ("left", "prev"):
            if self.candidates:
                self._select(-1)
            elif self.cursor > 0:
                self.cursor -= 1
                self._follow_cursor()
            return True
        if key in ("right", "next"):
            if self.candidates:
                self._select(1)
            elif self.cursor < len(self.text):
                self.cursor += 1
                self._follow_cursor()
            return True
        if key == "up":
            self.cursor = move_cursor_vertical(self.text, "regular16", INPUT_CONTENT_WIDTH, self.cursor, -1)
            self._follow_cursor()
            return True
        if key == "down":
            self.cursor = move_cursor_vertical(self.text, "regular16", INPUT_CONTENT_WIDTH, self.cursor, 1)
            self._follow_cursor()
            return True
        if key == "page_up":
            return self._page(-1)
        if key == "page_down":
            return self._page(1)
        if key == "exe" and self.candidates:
            return self._insert_candidate()
        if key in ("exe", "newline"):
            self._insert("\n")
            return True
        if key in ("ok", "enter"):
            if self.candidates:
                return self._insert_candidate()
            return self._request_save_exit()
        return False


class MessageBoxApp:
    """Generic dialog page; buttons run callbacks then return to the caller."""

    title = DIALOG_PAGE_NAME
    initial_focus = MESSAGE_CONFIRM_KEY

    def __init__(self, header="Header", message="Message",
                 cancel_label="取消", confirm_label="确定",
                 on_confirm=None, on_cancel=None):
        for callback, name in ((on_confirm, "on_confirm"), (on_cancel, "on_cancel")):
            if callback is not None and not callable(callback):
                raise TypeError("%s must be callable or None" % name)
        self.header = header
        self.message = message
        self.cancel_label = cancel_label
        self.confirm_label = confirm_label
        self.on_confirm = on_confirm
        self.on_cancel = on_cancel
        self.navigator = None

    def build(self, time_text, colon_visible=True, parent_title=None):
        return build_message_box(time_text, colon_visible=colon_visible,
                                 parent_page_name=parent_title if parent_title is not None else "Parent",
                                 header=self.header, message=self.message,
                                 cancel_label=self.cancel_label, confirm_label=self.confirm_label,
                                 on_cancel=self._cancel, on_confirm=self._confirm, interactive=True)

    def _finish(self, callback, result):
        if callback is not None:
            callback()
        if self.navigator is not None and self.navigator.current is self:
            self.navigator.back()
        return result

    def _cancel(self):
        return self._finish(self.on_cancel, "cancel")

    def _confirm(self):
        return self._finish(self.on_confirm, "confirm")

    def handle_back(self):
        self._cancel()
        return True
