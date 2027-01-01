#!/usr/bin/env python3
"""Host integration tests for the retained EspCalc application and page composition."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(HERE))

import native_host  # noqa: E402
from firefly import KeyKind  # noqa: E402
from firefly.core import KeyEvent, RGB565Surface  # noqa: E402
from firefly.controls import ContentView, StackPanel, TextBlock  # noqa: E402
from views.home import HomeView, build_home  # noqa: E402
from views.menu import MenuView  # noqa: E402
from views.common.input_method import (InputMethodView, CLEAR_HEADER,
    CLEAR_MESSAGE, CLEAR_CANCEL, CLEAR_CONFIRM, SAVE_EXIT_HEADER,
    SAVE_EXIT_MESSAGE, SAVE_EXIT_KEEP, SAVE_EXIT_CONFIRM, DISCARD_HEADER,
    DISCARD_MESSAGE, DISCARD_KEEP, DISCARD_CONFIRM)  # noqa: E402
from views.common.message_box import MessageBoxView  # noqa: E402
from app import EspCalcApp
from firefly.input_method.session import InputMethodSession as EditorSession
from firefly.native import NativeRenderer
from settings import MENU_FIELD_KEY, SettingsStore

class ScriptedKeyboard:
    def __init__(self):
        self.polls = []
        self.times = []
        self.closed = 0

    def poll(self, now_ms=None):
        self.times.append(now_ms)
        return self.polls.pop(0) if self.polls else []

    def close(self):
        self.closed += 1


class RecordingDisplay:
    def __init__(self):
        self.calls = []

    def show(self, surface):
        self.calls.append(('show', 0, 0, surface.width, surface.height, bytes(surface.pixels)))

    def show_region(self, surface, x, y):
        self.calls.append(('region', x, y, surface.width, surface.height, bytes(surface.pixels)))


def sha(data):
    return hashlib.sha256(data).hexdigest()


_REFERENCE_BACKEND = None

def retained_full_frame(root, width=320, height=240):
    """Render an independent, freshly built retained page with the real C engine."""
    global _REFERENCE_BACKEND
    if _REFERENCE_BACKEND is None:
        _REFERENCE_BACKEND = native_host.HostNativeModule()
    root.measure(width, height)
    root.arrange(0, 0, width, height)
    surface = RGB565Surface(width, height)
    NativeRenderer(_REFERENCE_BACKEND).render(root, surface)
    frame = bytes(surface.pixels)
    root.dispose()
    return frame


def reference_home_frame(time_text='19:42', colon=True, down=False):
    root = build_home(time_text, colon_visible=colon)
    if down:
        root.buttons[0].state.set('rest')
        root.buttons[1].state.set('focused')
    else:
        root.buttons[0].state.set('focused')
    return retained_full_frame(root)


def reference_menu_frame(time_text='19:42', colon=True, field_value='Text', down=False, interactive=True):
    root = MenuView(time_text=time_text, colon_visible=colon, field_value=field_value, parent_page_name='主页')
    if down:
        root.field.state = 'rest'
        root.message_button.state.set('focused')
    else:
        root.field.state = 'focused'
    return retained_full_frame(root)


def reference_editor_frame(time_text='19:42', colon=True, parent='主菜单', page_name='Label',
                        text='Text', cursor=None, composition='', candidates=(), selected_index=None):
    if cursor is None:
        cursor = len(text)
    session = EditorSession(text=text, cursor=cursor, composition=composition,
        candidates=candidates, selected_index=selected_index, page_name=page_name)
    root = InputMethodView(session, parent_page_name=parent, clock_text=time_text,
        colon_visible=colon)
    try:
        return retained_full_frame(root)
    finally:
        session.dispose()


def reference_message_frame(time_text='19:42', colon=True, parent='主菜单',
                         header='Header', message='Message', cancel='取消', confirm='确定'):
    root = MessageBoxView(time_text, colon_visible=colon, parent_page_name=parent,
        header=header, message=message, cancel_label=cancel, confirm_label=confirm)
    root.confirm_button.state.set('focused')
    return retained_full_frame(root)

def crop(frame, x, y, width, height):
    result = bytearray()
    for row in range(y, y + height):
        start = (row * 320 + x) * 2
        result.extend(frame[start:start + width * 2])
    return bytes(result)


class ContentViewTests(unittest.TestCase):
    def test_concrete_pages_share_the_control_and_compose_their_status_bar(self):
        self.assertTrue(issubclass(HomeView, ContentView))
        self.assertTrue(issubclass(MenuView, ContentView))
        self.assertTrue(issubclass(InputMethodView, ContentView))
        self.assertTrue(issubclass(MessageBoxView, ContentView))
        home = build_home('19:42')
        self.addCleanup(home.dispose)
        self.assertEqual(home.title, '主页')
        self.assertIs(home.children[0].children[0], home.status)
        self.assertEqual(home.status.page_name, '主页')
        self.assertIs(home.status.parent, home.children[0])
        with self.assertRaises(AttributeError):
            home.title = 'changed'

    def test_generic_content_view_owns_added_body_controls_only(self):
        view = ContentView('测试页')
        self.addCleanup(view.dispose)
        panel = StackPanel(margin=(8, 0, 8, 0))
        body = panel.add(TextBlock('内容', height=20, font='regular16'))
        view.add(panel)
        view.measure(320, 240)
        view.arrange(0, 0, 320, 240)
        self.assertEqual(view.title, '测试页')
        self.assertEqual(tuple(view.bounds), (0, 0, 320, 240))
        self.assertEqual(view.children, [panel])
        self.assertIs(body.parent, panel)
        self.assertEqual(tuple(body.bounds), (8, 0, 304, 20))
        self.assertFalse(hasattr(view, "status"))
        self.assertFalse(hasattr(view, "set_clock"))
        with self.assertRaises(AttributeError):
            view.set_clock('19:43', False)
        with self.assertRaises(TypeError):
            ContentView('测试页', time_text='19:42', colon_visible=True,
                        parent_page_name='主页', show_back=True)
        with self.assertRaises(TypeError):
            ContentView(123)


class AppHostTests(unittest.TestCase):
    def setUp(self):
        self.backend = native_host.HostNativeModule()
        self.keyboard = ScriptedKeyboard()
        self.display = RecordingDisplay()
        self.app = None
        self.reading = [('19:42', True)]

    def tearDown(self):
        if self.app is not None:
            self.app.dispose()
            self.app.stop()

    def make(self, time_reader=None, settings=None):
        self.app = EspCalcApp(self.keyboard, self.display,
            renderer=NativeRenderer(self.backend), clock=lambda: 0,
            time_text='19:42', colon_visible=True, time_reader=time_reader,
            settings=settings)
        self.app.start()
        return self.app

    def press(self, key, now):
        self.keyboard.polls.append([KeyEvent(key)])
        return self.app.pump(now)

    def frame(self):
        return bytes(self.app.ui_host.surface.pixels)

    def assert_last_show(self, expected):
        call = self.display.calls[-1]
        self.assertEqual(call, ('show', 0, 0, 320, 240, expected))

    def assert_last_region(self, expected, rect):
        call = self.display.calls[-1]
        self.assertEqual(call[:2], ('region', rect[0]))
        self.assertEqual(call[1:5], rect)
        self.assertEqual(call[5], crop(expected, *rect))

    def reach_menu(self):
        self.make()
        self.app.pump(1000)
        self.press(KeyKind.DOWN, 1001)
        self.press(KeyKind.OK, 1002)
        self.assertIsInstance(self.app.navigation.current, MenuView)
        return self.app.navigation.current

    def reach_editor(self, field_value='Text'):
        menu = self.reach_menu()
        if field_value != 'Text':
            menu.field.value.set(field_value)
            self.app.pump(1002)
            self.app.ui_host.flush(1002)
        self.press(KeyKind.OK, 1003)
        editor = self.app.navigation.current
        self.assertIsInstance(editor, InputMethodView)
        return menu, editor

    def test_home_focus_menu_push_and_shared_now(self):
        app = self.make()
        self.assertIsInstance(app.home, HomeView)
        self.assertEqual(app.home.title, '主页')
        self.assertEqual(app.focus_manager.focused, app.home.buttons[0])
        self.assertEqual(app.ui_host.layout_count, 1)
        self.assertEqual(self.display.calls, [])
        logs = []
        app.input_service.add_tick(lambda now: logs.append(('tick', now)))
        app.input_service.add_hook(lambda event, now: logs.append((event.key, now)) or False, -10)
        app.pump(1000)
        focused = reference_home_frame()
        self.assertEqual(sha(focused), '9026f2b9f79dba873f6d34311ccb7d4a200148783f09b10c0558dbc7a206281a')
        self.assert_last_show(focused)
        self.assertEqual(app.ui_host.layout_count, 2)
        self.assertEqual(logs, [('tick', 1000)])
        # DOWN moves focus from calculator to menu; only the two focus rings change.
        self.press(KeyKind.DOWN, 1001)
        down_frame = reference_home_frame(down=True)
        self.assertEqual(sha(down_frame), 'ab627eee83b59bfd097398732052281de3257995020a429a2451807ae6c3f032')
        self.assertEqual(app.focus_manager.focused, app.home.buttons[1])
        self.assertEqual(app.home.buttons[0].state.value, 'rest')
        self.assertEqual(app.home.buttons[1].state.value, 'focused')
        self.assertEqual(self.frame(), down_frame)
        self.assertEqual(app.ui_host.last_present_reason, 'region')
        self.assertEqual(len(self.display.calls), 3)
        self.assertEqual(self.display.calls[1][1:5], (5, 60, 310, 34))
        self.assertEqual(self.display.calls[2][1:5], (5, 96, 310, 34))
        self.assertEqual(self.display.calls[1][5], crop(down_frame, 5, 60, 310, 34))
        self.assertEqual(self.display.calls[2][5], crop(down_frame, 5, 96, 310, 34))
        self.assertEqual(logs, [('tick', 1000), ('tick', 1001), (KeyKind.DOWN, 1001)])
        self.assertIsNone(app.last_action)
        # The menu action observes the same pump timestamp and installs its page synchronously.
        self.press(KeyKind.OK, 1002)
        self.assertEqual(app.last_action, ('menu', 1002))
        menu = app.navigation.current
        self.assertIsInstance(menu, MenuView)
        self.assertEqual(app.navigation.depth, 2)
        self.assertEqual(tuple(app.navigation.views), (app.home, menu))
        self.assertIsNone(app.home.parent)
        self.assertIs(menu.parent, app.navigation)
        self.assertEqual(menu.title, '主菜单')
        self.assertEqual(menu.status.page_name, '主菜单')
        self.assertEqual(menu.field.state, 'focused')
        self.assertEqual(app.focus_manager.focused, menu.field)
        menu_frame = reference_menu_frame()
        self.assertEqual(sha(menu_frame), '1570a92410004f7aa9cf13b75734676c5b8110436175a2765eac941bbbf56a93')
        self.assert_last_show(menu_frame)
        self.assertEqual(self.frame(), menu_frame)
        self.assertEqual(self.keyboard.times, [1000, 1001, 1002])
        self.assertEqual(logs[-1], (KeyKind.OK, 1002))

    def test_edit_save_cycle_dialogs_and_focus_restoration(self):
        app = self.make()
        self.assertIs(app.home.navigator, app.navigation)
        app.pump(1000)
        self.press(KeyKind.DOWN, 1001)
        self.press(KeyKind.OK, 1002)
        menu = app.navigation.current
        menu_frame = self.frame()
        self.assertIs(menu.navigator, app.navigation)
        self.press(KeyKind.OK, 1003)
        editor = app.navigation.current
        view = app.root
        self.assertIsInstance(editor, InputMethodView)
        session = editor.session
        self.assertEqual(editor.title, 'Label')
        self.assertEqual(editor.status.page_name, 'Label')
        self.assertEqual(session.text, 'Text')
        self.assertEqual(app.navigation.depth, 3)
        self.assertIsNone(menu.parent)
        self.assertIs(editor.parent, app.navigation)
        self.assertIs(editor.navigator, app.navigation)
        self.assertIs(menu.navigator, app.navigation)
        self.assertIsNone(app.focus_manager.focused)
        initial = reference_editor_frame()
        self.assertEqual(self.frame(), initial)
        self.assert_last_show(initial)
        self.press(KeyKind.DIGIT_2, 1100)
        self.assertEqual(session.text, 'Text2')
        expected = reference_editor_frame(text='Text2', cursor=5)
        self.assertEqual(self.frame(), expected)
        self.assertEqual(app.ui_host.last_present_reason, 'region')
        self.assertEqual(self.display.calls[-1][1:5], (8, 32, 304, 23))
        self.assertEqual(self.display.calls[-1][5], crop(expected, 8, 32, 304, 23))
        self.press(KeyKind.DIGIT_2, 1200)
        expected = reference_editor_frame(text='Text22', cursor=6)
        self.assertEqual(session.text, 'Text22')
        self.assertEqual(self.frame(), expected)
        editor_frame = expected
        self.press(KeyKind.OK, 1300)
        dialog = app.navigation.current
        self.assertIsInstance(dialog, MessageBoxView)
        self.assertEqual(app.navigation.depth, 4)
        self.assertIs(dialog.navigator, app.navigation)
        self.assertEqual((dialog.header, dialog.message, dialog.cancel_label, dialog.confirm_label),
            (SAVE_EXIT_HEADER, SAVE_EXIT_MESSAGE, SAVE_EXIT_KEEP, SAVE_EXIT_CONFIRM))
        self.assertEqual(dialog.title, '消息')
        self.assertEqual(dialog.status.parent_page_name, 'Label')
        self.assertEqual(app.focus_manager.focused, dialog.confirm_button)
        self.assertEqual(dialog.confirm_button.state.value, 'focused')
        dialog_frame = reference_message_frame(parent='Label', header=SAVE_EXIT_HEADER,
            message=SAVE_EXIT_MESSAGE, cancel=SAVE_EXIT_KEEP, confirm=SAVE_EXIT_CONFIRM)
        self.assertEqual(self.frame(), dialog_frame)
        self.assert_last_show(dialog_frame)
        self.press(KeyKind.BACK, 1400)
        self.assertIs(app.navigation.current, editor)
        self.assertEqual(app.navigation.depth, 3)
        self.assertTrue(dialog._disposed)
        self.assertIsNone(dialog.parent)
        self.assertIsNone(dialog.navigator)
        self.assertIs(editor.navigator, app.navigation)
        self.assertEqual(session.text, 'Text22')
        self.assertEqual(self.frame(), editor_frame)
        self.press(KeyKind.OK, 1450)
        dialog = app.navigation.current
        self.assertIsInstance(dialog, MessageBoxView)
        self.press(KeyKind.OK, 1500)
        self.assertIs(app.navigation.current, menu)
        self.assertEqual(app.navigation.depth, 2)
        self.assertTrue(dialog._disposed)
        self.assertTrue(editor._disposed)
        self.assertIsNone(dialog.navigator)
        self.assertIsNone(editor.navigator)
        self.assertIs(menu.navigator, app.navigation)
        self.assertIs(app.focus_manager.focused, menu.field)
        self.assertEqual(menu.field.state, 'focused')
        self.assertEqual(menu.field_value, 'Text22')
        self.assertEqual(menu.field.value.value, 'Text22')
        self.assertEqual(app.last_action, ('menu', 1002))
        committed = reference_menu_frame(field_value='Text22')
        self.assertEqual(self.frame(), committed)
        self.assert_last_show(committed)
        self.press(KeyKind.BACK, 1600)
        self.assertIs(app.navigation.current, app.home)
        self.assertEqual(app.navigation.depth, 1)
        self.assertIs(app.focus_manager.focused, app.home.buttons[1])
        self.assertIs(app.home.navigator, app.navigation)
        self.assertIsNone(menu.navigator)
        self.assertEqual(app.home.buttons[1].state.value, 'focused')
        self.assertEqual(self.frame(), reference_home_frame(down=True))
        self.assertNotEqual(self.frame(), menu_frame)
        ui_host = app.ui_host
        home = app.home
        app.dispose()
        self.assertEqual(self.keyboard.closed, 1)
        self.assertIsNone(app.keyboard)
        self.assertIsNone(app.ui_host)
        self.assertTrue(ui_host._disposed)
        self.assertEqual(app.root.children, [])
        self.assertEqual(app.navigation.depth, 0)
        self.assertEqual(app.focus_manager.scope_depth, 0)
        self.assertEqual(len(app.input_service._ticks), 0)
        self.assertTrue(home._disposed)
        self.assertTrue(menu._disposed)
        self.assertTrue(editor._disposed)
        self.assertIsNone(home.navigator)
        calls = len(self.display.calls)
        app.dispose()
        self.assertEqual(self.keyboard.closed, 1)
        self.assertEqual(len(self.display.calls), calls)

    def test_clear_cancel_and_confirm_keep_editor_alive(self):
        app = self.make()
        app.pump(1000)
        self.press(KeyKind.DOWN, 1001)
        self.press(KeyKind.OK, 1002)
        self.press(KeyKind.OK, 1003)
        editor = app.navigation.current
        session = editor.session
        self.press(KeyKind.DIGIT_2, 1100)
        self.assertEqual(session.text, 'Text2')
        dirty_frame = self.frame()
        self.press(KeyKind.AC, 1200)
        dialog = app.navigation.current
        self.assertIsInstance(dialog, MessageBoxView)
        self.assertEqual((dialog.header, dialog.message, dialog.cancel_label, dialog.confirm_label),
            (CLEAR_HEADER, CLEAR_MESSAGE, CLEAR_CANCEL, CLEAR_CONFIRM))
        self.assertEqual(app.focus_manager.focused, dialog.confirm_button)
        d_frame = reference_message_frame(parent='Label', header=CLEAR_HEADER, message=CLEAR_MESSAGE,
            cancel=CLEAR_CANCEL, confirm=CLEAR_CONFIRM)
        self.assertEqual(self.frame(), d_frame)
        self.press(KeyKind.BACK, 1300)
        self.assertIs(app.navigation.current, editor)
        self.assertEqual(app.navigation.depth, 3)
        self.assertEqual(session.text, 'Text2')
        self.assertEqual(self.frame(), dirty_frame)
        self.press(KeyKind.AC, 1400)
        dialog = app.navigation.current
        self.assertIsInstance(dialog, MessageBoxView)
        self.press(KeyKind.OK, 1500)
        self.assertIs(app.navigation.current, editor)
        self.assertEqual(app.navigation.depth, 3)
        self.assertEqual(session.text, '')
        self.assertEqual(session.cursor, 0)
        self.assertTrue(session.dirty)
        expected = reference_editor_frame(text='', cursor=0)
        self.assertEqual(self.frame(), expected)
        self.assert_last_show(expected)
        calls = len(self.display.calls)
        self.press(KeyKind.AC, 1600)
        self.assertIs(app.navigation.current, editor)
        self.assertEqual(len(self.display.calls), calls)
        self.assertEqual(self.keyboard.closed, 0)

    def test_discard_dialog_confirms_original_value_and_cancels_safely(self):
        app = self.make()
        app.pump(1000)
        self.press(KeyKind.DOWN, 1001)
        self.press(KeyKind.OK, 1002)
        menu = app.navigation.current
        menu_frame = self.frame()
        self.press(KeyKind.OK, 1003)
        editor = app.navigation.current
        self.press(KeyKind.DIGIT_2, 1100)
        edited_frame = self.frame()
        self.assertEqual(editor.session.text, 'Text2')
        self.press(KeyKind.BACK, 1200)
        dialog = app.navigation.current
        self.assertIsInstance(dialog, MessageBoxView)
        self.assertEqual((dialog.header, dialog.message, dialog.cancel_label, dialog.confirm_label),
            (DISCARD_HEADER, DISCARD_MESSAGE, DISCARD_KEEP, DISCARD_CONFIRM))
        self.assertEqual(app.focus_manager.focused, dialog.confirm_button)
        expected = reference_message_frame(parent='Label', header=DISCARD_HEADER,
            message=DISCARD_MESSAGE, cancel=DISCARD_KEEP, confirm=DISCARD_CONFIRM)
        self.assertEqual(self.frame(), expected)
        self.press(KeyKind.BACK, 1300)
        self.assertIs(app.navigation.current, editor)
        self.assertEqual(editor.session.text, 'Text2')
        self.assertEqual(editor.session.candidates, ())
        self.assertEqual(self.frame(), edited_frame)
        self.press(KeyKind.BACK, 1400)
        dialog = app.navigation.current
        self.assertIsInstance(dialog, MessageBoxView)
        self.press(KeyKind.OK, 1500)
        self.assertIs(app.navigation.current, menu)
        self.assertEqual(app.navigation.depth, 2)
        self.assertTrue(dialog._disposed)
        self.assertTrue(editor._disposed)
        self.assertEqual(menu.field_value, 'Text')
        self.assertEqual(menu.field.value.value, 'Text')
        self.assertIs(app.focus_manager.focused, menu.field)
        self.assertEqual(menu.field.state, 'focused')
        self.assertEqual(self.frame(), menu_frame)
        self.assert_last_show(menu_frame)

    def test_message_dialog_confirm_cancel_and_focus_restore(self):
        app = self.make()
        app.pump(1000)
        self.press(KeyKind.DOWN, 1001)
        self.press(KeyKind.OK, 1002)
        menu = app.navigation.current
        self.press(KeyKind.DOWN, 1100)
        self.assertIs(app.focus_manager.focused, menu.message_button)
        self.assertEqual(menu.message_button.state.value, 'focused')
        self.assertEqual(menu.field.state, 'rest')
        expected_menu = reference_menu_frame(down=True)
        self.assertEqual(sha(expected_menu), '625caa28cafef05059d2a9aaf4f41e6e6a6b96b1187eaada475f0127fb70baf0')
        self.assertEqual(self.frame(), expected_menu)
        # Losing focus must clear the field's ring outside its own bounds.
        self.assertEqual([call[1:5] for call in self.display.calls[-2:]],
            [(5, 29, 310, 34), (5, 65, 310, 34)])
        self.press(KeyKind.OK, 1200)
        dialog = app.navigation.current
        self.assertIsInstance(dialog, MessageBoxView)
        self.assertEqual(app.navigation.depth, 3)
        self.assertEqual(tuple(app.navigation.views), (app.home, menu, dialog))
        self.assertIs(menu.parent, app.navigation)
        self.assertEqual((dialog.header, dialog.message, dialog.cancel_label, dialog.confirm_label),
            ('Header', 'Message', '取消', '确定'))
        self.assertEqual(dialog.status.parent_page_name, '主菜单')
        self.assertIs(app.focus_manager.focused, dialog.confirm_button)
        self.assertTrue(getattr(dialog, 'on_confirm') is not None)
        dialog_frame = reference_message_frame()
        self.assertEqual(self.frame(), dialog_frame)
        self.assert_last_show(dialog_frame)
        self.press(KeyKind.OK, 1300)
        self.assertIs(app.navigation.current, menu)
        self.assertEqual(app.navigation.depth, 2)
        self.assertTrue(dialog._disposed)
        self.assertEqual(menu.message_result, 'confirm')
        self.assertIs(app.focus_manager.focused, menu.message_button)
        self.assertEqual(menu.message_button.state.value, 'focused')
        self.assertEqual(self.frame(), expected_menu)
        self.assert_last_show(expected_menu)
        self.press(KeyKind.OK, 1400)
        dialog = app.navigation.current
        self.assertIsInstance(dialog, MessageBoxView)
        self.press(KeyKind.BACK, 1500)
        self.assertIs(app.navigation.current, menu)
        self.assertTrue(dialog._disposed)
        self.assertEqual(menu.message_result, 'cancel')
        self.assertIs(app.focus_manager.focused, menu.message_button)
        self.assertEqual(self.frame(), expected_menu)
        self.assert_last_show(expected_menu)
        # Moving focus back onto the field draws the ring in the same enlarged
        # dirty rectangles and produces exactly the fresh full frame again.
        self.press(KeyKind.UP, 1600)
        self.assertIs(app.focus_manager.focused, menu.field)
        self.assertEqual(menu.field.state, 'focused')
        self.assertEqual(menu.message_button.state.value, 'rest')
        self.assertEqual(self.frame(), reference_menu_frame())
        self.assertEqual(sorted(call[1:5] for call in self.display.calls[-2:]),
            [(5, 29, 310, 34), (5, 65, 310, 34)])

    def test_menu_checkbox_and_switch_toggle_through_focus_keyboard(self):
        menu = self.reach_menu()
        app = self.app
        self.assertIs(app.focus_manager.focused, menu.field)
        self.press(KeyKind.DOWN, 1003)
        self.assertIs(app.focus_manager.focused, menu.message_button)
        self.press(KeyKind.DOWN, 1004)
        self.assertIs(app.focus_manager.focused, menu.checkbox)
        self.assertEqual(menu.message_button.state.value, 'rest')
        self.assertEqual(menu.checkbox.state.value, 'focused')
        self.assertFalse(menu.checkbox.selected.value)

        def reference(focused, checkbox=False, switch=False):
            root = MenuView(time_text='19:42', colon_visible=True, parent_page_name='主页',
                            checkbox_selected=checkbox, switch_selected=switch)
            control = getattr(root, focused)
            control.state.set('focused')
            return retained_full_frame(root)

        self.assertEqual(self.frame(), reference('checkbox'))
        self.press(KeyKind.OK, 1005)
        self.assertTrue(menu.checkbox.selected.value)
        self.assertEqual(menu.checkbox.state.value, 'focused')
        self.assertEqual(self.frame(), reference('checkbox', checkbox=True))
        self.press(KeyKind.DOWN, 1006)
        self.assertIs(app.focus_manager.focused, menu.switch)
        self.assertEqual(menu.checkbox.state.value, 'rest')
        self.assertEqual(menu.switch.state.value, 'focused')
        self.assertEqual(self.frame(), reference('switch', checkbox=True))
        self.press(KeyKind.OK, 1007)
        self.assertTrue(menu.switch.selected.value)
        self.assertEqual(self.frame(), reference('switch', checkbox=True, switch=True))
        self.press(KeyKind.OK, 1008)
        self.assertFalse(menu.switch.selected.value)
        self.assertEqual(self.frame(), reference('switch', checkbox=True))

    def test_time_reader_updates_existing_clocks_only_in_dirty_rectangles(self):
        app = self.make(time_reader=lambda now: self.reading[0])
        app.pump(1000)
        self.assertEqual((app.time_text, app.colon_visible), ('19:42', True))
        initial_calls = len(self.display.calls)
        self.reading[0] = ('19:43', False)
        app.pump(1100)
        expected = reference_home_frame('19:43', colon=False)
        self.assertEqual(self.frame(), expected)
        self.assert_last_region(expected, (272, 0, 48, 24))
        self.assertEqual((app.time_text, app.colon_visible), ('19:43', False))
        calls = len(self.display.calls)
        renders = app.ui_host.render_count
        app.pump(1200)
        self.assertEqual(len(self.display.calls), calls)
        self.assertEqual(app.ui_host.render_count, renders)
        self.reading[0] = ('19:43', True)
        app.pump(1300)
        expected = reference_home_frame('19:43', colon=True)
        self.assertEqual(self.frame(), expected)
        self.assert_last_region(expected, (272, 0, 48, 24))
        self.assertEqual(app.time_text, '19:43')
        self.assertTrue(app.colon_visible)
        self.assertEqual(app.home.status.clock.text.value, '19:43')
        # The same tick feeds time and key handlers from one captured now.
        self.reading[0] = ('19:44', True)
        self.press(KeyKind.DOWN, 1400)
        self.assertEqual(app.time_text, '19:44')
        self.assertEqual(app.home.buttons[0].state.value, 'rest')
        self.assertEqual(app.home.buttons[1].state.value, 'focused')
        self.assertEqual(self.frame(), reference_home_frame('19:44', colon=True, down=True))
        self.press(KeyKind.OK, 1500)
        self.assertIsInstance(app.navigation.current, MenuView)
        self.assertEqual(self.frame(), reference_menu_frame('19:44', colon=True))
        self.press(KeyKind.OK, 1600)
        editor = app.navigation.current
        self.assertIsInstance(editor, InputMethodView)
        self.reading[0] = ('19:45', False)
        app.pump(1700)
        expected = reference_editor_frame('19:45', colon=False, parent='主菜单', page_name='Label', text='Text')
        self.assertEqual(self.frame(), expected)
        self.assertEqual(app.time_text, '19:45')
        self.assertFalse(app.colon_visible)
        # Clean editor: BACK pops it immediately, with no dialog; hidden menu had been updated.
        self.press(KeyKind.BACK, 1800)
        self.assertIsInstance(app.navigation.current, MenuView)
        self.assertEqual(self.frame(), reference_menu_frame('19:45', colon=False))
        self.press(KeyKind.BACK, 1900)
        self.assertIs(app.navigation.current, app.home)
        self.assertEqual(self.frame(), reference_home_frame('19:45', colon=False, down=True))
        self.assertEqual(self.keyboard.times[-4:], [1600, 1700, 1800, 1900])
        self.assertGreater(len(self.display.calls), initial_calls + 4)

    def test_menu_field_persists_through_settings_store(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        sd = root / 'sd' / 'settings.json'
        flash = root / 'flash' / 'settings.json'
        sd.parent.mkdir()
        flash.parent.mkdir()

        def make_store():
            return SettingsStore(sd_path=str(sd), flash_path=str(flash))

        app = self.make(settings=make_store())
        app.pump(1000)
        self.press(KeyKind.DOWN, 1001)
        self.press(KeyKind.OK, 1002)
        menu = app.navigation.current
        self.assertIsInstance(menu, MenuView)
        self.assertEqual((menu.field_value, menu.settings_source), ('Text', 'default'))
        self.assertFalse(sd.exists())
        self.press(KeyKind.OK, 1003)
        self.assertIsInstance(app.navigation.current, InputMethodView)
        self.press(KeyKind.DIGIT_2, 1100)
        self.press(KeyKind.OK, 1200)
        self.assertIsInstance(app.navigation.current, MessageBoxView)
        self.press(KeyKind.OK, 1300)
        self.assertIs(app.navigation.current, menu)
        self.assertEqual(menu.field_value, 'Text2')
        self.assertEqual(menu.save_result, ('sd', None))
        self.assertEqual(json.loads(sd.read_text()),
            {'version': 1, 'data': {MENU_FIELD_KEY: 'Text2'}})
        self.assertFalse(flash.exists())
        self.assertEqual(self.frame(), reference_menu_frame(field_value='Text2'))
        # Pop the menu and enter it again: the new page reads the stored value.
        self.press(KeyKind.BACK, 1400)
        self.assertIs(app.navigation.current, app.home)
        self.press(KeyKind.OK, 1500)
        reopened = app.navigation.current
        self.assertIsInstance(reopened, MenuView)
        self.assertIsNot(reopened, menu)
        self.assertEqual((reopened.field_value, reopened.settings_source),
                         ('Text2', 'sd'))
        self.assertEqual(self.frame(), reference_menu_frame(field_value='Text2'))
        # A fresh app with a fresh store is the reboot path.
        self.app.dispose()
        self.app.stop()
        self.app = None
        app = self.make(settings=make_store())
        app.pump(2000)
        self.press(KeyKind.DOWN, 2001)
        self.press(KeyKind.OK, 2002)
        rebooted = app.navigation.current
        self.assertIsInstance(rebooted, MenuView)
        self.assertEqual((rebooted.field_value, rebooted.settings_source),
                         ('Text2', 'sd'))
        self.assertEqual(self.frame(), reference_menu_frame(field_value='Text2'))


if __name__ == '__main__':
    unittest.main()
