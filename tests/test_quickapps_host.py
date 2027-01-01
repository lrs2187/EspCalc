#!/usr/bin/env python3
"""Host contract tests for quick apps (API v1): manifest, loader, runtime and views."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

import native_host  # noqa: E402
from firefly import InputService  # noqa: E402
from firefly import themes as _theme  # noqa: E402
from firefly.constants import KeyKind  # noqa: E402
from firefly.controls import FocusWrapper, NavigationView  # noqa: E402
from firefly.controls.basic import Button  # noqa: E402
from firefly.core import FocusManager, KeyEvent, KeyEventKind, RGB565Surface  # noqa: E402
from firefly.core import assets as _assets  # noqa: E402
from firefly.core import font as fonts  # noqa: E402
from firefly.core.control import flatten_controls  # noqa: E402
from firefly.native import NativeRenderer  # noqa: E402
from firefly.native.scene import compile_controls  # noqa: E402
from quickapps import ui as quick_ui  # noqa: E402
from quickapps.context import QuickAppClock, QuickAppUI  # noqa: E402
from quickapps.loader import LoaderError, discover_apps, load_app  # noqa: E402
from quickapps.manifest import (DEFAULT_ICON, MAX_MANIFEST_BYTES, ManifestError,  # noqa: E402
    parse_icon, parse_manifest, read_manifest)
from quickapps.runtime import QuickAppRuntime  # noqa: E402
from views.common.message_box import MessageBoxView  # noqa: E402
from views.home import build_home  # noqa: E402
from views.quickapps import QuickAppView, QuickAppsView  # noqa: E402

APPS_DIR = ROOT / "resources" / "apps"
FONT_DIR = ROOT / "resources" / "fonts" / "EspCalcSans"
ICON_PATH = ROOT / "resources" / "fonts" / "FluentSystemIcons" / "FluentSystemIcons-Regular.ttf"

BASE = {"id": "demo", "name": "演示", "version": "1.0.0", "entry": "main.py", "api": 1}


class SilentKeyboard:
    def __init__(self):
        self.polls = []

    def poll(self, now_ms=None):
        return self.polls.pop(0) if self.polls else []

    def close(self):
        pass


def write_app(root, dirname, source, **overrides):
    """Create one app directory with manifest.json and main.py under root."""
    directory = Path(root) / dirname
    directory.mkdir(parents=True, exist_ok=True)
    payload = dict(BASE)
    payload.update(overrides)
    (directory / "manifest.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    if source is not None:
        (directory / payload["entry"]).write_text(source, encoding="utf-8")
    return directory


def make_runtime(directory, time_reader=None):
    manifest = read_manifest(str(Path(directory) / "manifest.json"),
                             directory=str(directory))
    app = load_app(manifest, str(directory))
    return QuickAppRuntime(app, time_reader=time_reader)


class ManifestTests(unittest.TestCase):
    def test_valid_manifest_bytes_and_default_icon(self):
        text = json.dumps(BASE, ensure_ascii=False)
        manifest = parse_manifest(text.encode("utf-8"), directory="/sd/apps/demo")
        self.assertEqual((manifest.id, manifest.name, manifest.version, manifest.entry,
                          manifest.api, manifest.icon, manifest.directory),
                         ("demo", "演示", "1.0.0", "main.py", 1, DEFAULT_ICON,
                          "/sd/apps/demo"))
        self.assertEqual(DEFAULT_ICON, 0xF133)
        self.assertEqual(parse_manifest(dict(BASE)).icon, DEFAULT_ICON)

    def test_icon_accepts_escape_single_character_and_integer(self):
        self.assertEqual(parse_icon("\\uF20A"), 0xF20A)
        self.assertEqual(parse_icon("\\uf2dd"), 0xF2DD)
        self.assertEqual(parse_icon(chr(0xF6A9)), 0xF6A9)
        self.assertEqual(parse_icon(0xE000), 0xE000)
        self.assertEqual(parse_icon(0xF8FF), 0xF8FF)
        payload = dict(BASE)
        payload["icon"] = "\\uF20A"
        self.assertEqual(parse_manifest(payload).icon, 0xF20A)
        raw = json.dumps(payload)
        self.assertEqual(parse_manifest(raw).icon, 0xF20A)
        for bad in (True, False, 1.5, None, [], {}, "", "apps", "\\uF20",
                    "\\x20A", 0xDFFF, 0xF900, 0, 0x41, 0x1F600):
            with self.subTest(bad=bad):
                with self.assertRaises(ManifestError):
                    parse_icon(bad)

    def test_required_fields_are_reported_by_name(self):
        for field in ("id", "name", "version", "entry", "api"):
            payload = dict(BASE)
            del payload[field]
            with self.subTest(field=field):
                with self.assertRaises(ManifestError) as caught:
                    parse_manifest(payload)
                self.assertIn(field, str(caught.exception))

    def test_field_validation_rejects_bad_values(self):
        cases = [
            {"id": "Demo"}, {"id": "1demo"}, {"id": "a b"}, {"id": ""},
            {"id": "a" * 33}, {"id": 7},
            {"name": ""}, {"name": "a" * 13}, {"name": " name"}, {"name": 5},
            {"version": ""}, {"version": "1" * 17}, {"version": "1.0 "},
            {"entry": "main"}, {"entry": "a.pyc"}, {"entry": ".py"},
            {"entry": "../main.py"}, {"entry": "sub/main.py"}, {"entry": "main.py\\x"},
            {"entry": 3},
            {"api": True}, {"api": 2}, {"api": "1"}, {"api": 0},
        ]
        for change in cases:
            payload = dict(BASE)
            payload.update(change)
            with self.subTest(change=change):
                with self.assertRaises(ManifestError):
                    parse_manifest(payload)
        self.assertEqual(parse_manifest(dict(BASE, id="a0_b-c")).id, "a0_b-c")
        self.assertEqual(parse_manifest(dict(BASE, name="a" * 12)).name, "a" * 12)
        self.assertEqual(parse_manifest(dict(BASE, entry="a.py")).entry, "a.py")

    def test_json_bytes_and_size_errors(self):
        for data in ("not json", "[]", b"\xff\xfe", 5, None):
            with self.subTest(data=data):
                with self.assertRaises(ManifestError):
                    parse_manifest(data)
        padded = json.dumps(BASE) + " " * (MAX_MANIFEST_BYTES + 1)
        with self.assertRaises(ManifestError):
            parse_manifest(padded)
        self.assertEqual(parse_manifest(json.dumps(BASE)).id, "demo")

    def test_read_manifest_file_and_missing_file(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        path = Path(holder.name) / "manifest.json"
        path.write_text(json.dumps(BASE, ensure_ascii=False), encoding="utf-8")
        manifest = read_manifest(str(path), directory=holder.name)
        self.assertEqual(manifest.id, "demo")
        with self.assertRaises(ManifestError):
            read_manifest(str(Path(holder.name) / "missing.json"))
        path.write_text("x" * (MAX_MANIFEST_BYTES + 1), encoding="utf-8")
        with self.assertRaises(ManifestError):
            read_manifest(str(path))


class LoaderTests(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name)

    def test_sample_apps_discover_sorted_with_icons(self):
        apps, errors = discover_apps(str(APPS_DIR))
        self.assertEqual(errors, [])
        self.assertEqual([app.id for app in apps], ["clock"])
        self.assertEqual([app.name for app in apps], ["时钟"])
        self.assertEqual([app.icon for app in apps], [0xF2DD])
        self.assertTrue(all(app.version == "1.0.0" for app in apps))
        self.assertEqual(apps[0].entry_path, str(APPS_DIR) + "/clock/main.py")

    def test_load_executes_utf8_entry_in_isolated_namespace(self):
        directory = write_app(self.root, "ok", "# 中文注释\ndef on_start(ctx):\n    pass\n")
        manifest = read_manifest(str(directory / "manifest.json"), directory=str(directory))
        before = list(sys.path)
        app = load_app(manifest, str(directory))
        self.assertEqual(app.namespace["__name__"], "quickapp_demo")
        self.assertEqual(app.namespace["__file__"], str(directory) + "/main.py")
        self.assertEqual(sys.path, before)
        self.assertTrue(callable(app.namespace["on_start"]))

    def test_load_errors_are_loader_errors(self):
        directory = write_app(self.root, "syntax", "def broken(:\n")
        manifest = read_manifest(str(directory / "manifest.json"), directory=str(directory))
        with self.assertRaises(LoaderError):
            load_app(manifest, str(directory))
        directory = write_app(self.root, "missing", None)
        manifest = read_manifest(str(directory / "manifest.json"), directory=str(directory))
        with self.assertRaises(LoaderError):
            load_app(manifest, str(directory))
        directory = write_app(self.root, "badcb", "on_start = 5\n")
        manifest = read_manifest(str(directory / "manifest.json"), directory=str(directory))
        with self.assertRaises(LoaderError) as caught:
            load_app(manifest, str(directory))
        self.assertIn("on_start", str(caught.exception))
        directory = write_app(self.root, "gbk", None)
        (directory / "main.py").write_bytes(b"# \xb2\xe2\xca\xd4\n")
        manifest = read_manifest(str(directory / "manifest.json"), directory=str(directory))
        with self.assertRaises(LoaderError):
            load_app(manifest, str(directory))

    def test_discover_skips_bad_and_duplicate_entries_but_keeps_good_ones(self):
        good = "def on_start(ctx):\n    pass\n"
        write_app(self.root, "a_good", good, id="first", name="甲乙")
        write_app(self.root, "b_good", good, id="second", name="丙丁", icon=0xF6A9)
        write_app(self.root, "c_dup", good, id="first", name="重复")
        write_app(self.root, "d_nolife", "def on_key(ctx, event):\n    pass\n")
        write_app(self.root, "e_raises", "raise RuntimeError('import boom')\n")
        (self.root / "f_nomanifest").mkdir()
        (self.root / "stray.txt").write_text("x", encoding="utf-8")
        broken = self.root / "g_badjson"
        broken.mkdir()
        (broken / "manifest.json").write_text("{", encoding="utf-8")
        apps, errors = discover_apps(str(self.root))
        self.assertEqual([app.id for app in apps], ["second", "demo", "first"])
        self.assertEqual([app.name for app in apps], sorted(["甲乙", "丙丁", "演示"]))
        self.assertEqual(len(errors), 4)
        joined = "\n".join(errors)
        self.assertIn("c_dup: duplicate app id", joined)
        self.assertIn("e_raises:", joined)
        self.assertIn("f_nomanifest:", joined)
        self.assertIn("g_badjson:", joined)
        self.assertTrue(any(app.icon == 0xF6A9 for app in apps))

    def test_discover_missing_root_is_empty(self):
        self.assertEqual(discover_apps(str(self.root / "absent")), ([], []))


class StorageTests(unittest.TestCase):
    def test_storage_roundtrip_is_unicode_and_scoped_to_data_dir(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        from quickapps.storage import QuickAppStorage
        storage = QuickAppStorage(holder.name)
        self.assertEqual(storage.list_names(), [])
        self.assertIsNone(storage.read("count.txt"))
        self.assertEqual(storage.read("count.txt", "0"), "0")
        self.assertFalse(storage.exists("count.txt"))
        self.assertEqual(storage.write("count.txt", "十二"), "十二")
        self.assertTrue(storage.exists("count.txt"))
        self.assertEqual((Path(holder.name) / "data" / "count.txt").read_bytes(),
                         "十二".encode("utf-8"))
        self.assertEqual(storage.read("count.txt"), "十二")
        self.assertEqual(QuickAppStorage(holder.name).read("count.txt"), "十二")
        storage.write("a.txt", "1")
        self.assertEqual(storage.list_names(), ["a.txt", "count.txt"])
        self.assertTrue(storage.delete("a.txt"))
        self.assertFalse(storage.delete("a.txt"))
        self.assertFalse(storage.exists("a.txt"))
        self.assertEqual(storage.list_names(), ["count.txt"])

    def test_storage_rejects_escaping_names_and_non_strings(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        from quickapps.storage import QuickAppStorage
        storage = QuickAppStorage(holder.name)
        for name in ("", ".", "..", "a/b", "a\\b", "a b", "a" * 65, None, 5):
            with self.subTest(name=name):
                with self.assertRaises((TypeError, ValueError)):
                    storage.write(name, "x")
        with self.assertRaises(TypeError):
            storage.write("ok.txt", 5)
        self.assertFalse((Path(holder.name) / "data" / "ok.txt").exists())


TRACE_SOURCE = "\n".join([
    "from quickapps.ui import ContentView, TextBlock, theme_color",
    "seen = []",
    "def on_start(ctx):",
    "    seen.append(('start', ctx.id, ctx.name, ctx.version, ctx.api))",
    "    view = ContentView('trace')",
    "    view.add(TextBlock('ready', color=theme_color('on-background')))",
    "    ctx.set_view(view)",
    "def on_key(ctx, event):",
    "    seen.append(('key', str(event.key), event.kind, ctx.keys.last, ctx.keys.kind, ctx.clock.now_ms(), ctx.clock.time_text()))",
    "def on_tick(ctx):",
    "    seen.append(('tick', ctx.clock.now_ms(), ctx.clock.time_text()))",
    "def on_exit(ctx):",
    "    seen.append(('exit',))",
    "",
])


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name)

    def test_lifecycle_success_delivers_context_keys_clock_and_exit_once(self):
        directory = write_app(self.root, "trace", TRACE_SOURCE)
        runtime = make_runtime(directory, time_reader=lambda now: ("12:00" if now < 100 else "12:01", now % 2 == 0))
        self.addCleanup(runtime.dispose)
        self.assertIsNone(runtime.ui.view)
        self.assertTrue(runtime.start())
        self.assertTrue(runtime.start())
        self.assertTrue(runtime.started and runtime.running)
        seen = runtime.app.namespace["seen"]
        self.assertEqual(seen, [("start", "demo", "演示", "1.0.0", 1)])
        view = runtime.ui.view
        self.assertIsInstance(view, quick_ui.ContentView)
        self.assertEqual(view.title, "trace")
        self.assertIsInstance(view.children[0], quick_ui.TextBlock)
        self.assertEqual(view.children[0].text.value, "ready")
        self.assertFalse(hasattr(runtime.context, "ui"))
        self.assertEqual(runtime.clock.time_text(), "12:00")
        self.assertFalse(runtime.handle_key(KeyEvent(KeyKind.OK), 50))
        self.assertEqual((runtime.keys.last, runtime.keys.kind), ("ok", "down"))
        self.assertIn(("key", "ok", "down", "ok", "down", 50, "12:00"), seen)
        self.assertTrue(runtime.tick(1000))
        self.assertIn(("tick", 1000, "12:01"), seen)
        self.assertFalse(runtime.exit_requested)
        runtime.context.system.exit()
        self.assertTrue(runtime.exit_requested)
        self.assertEqual(runtime.exit_reason, "user")
        self.assertFalse(runtime.tick(2000))
        self.assertFalse(runtime.handle_key(KeyEvent(KeyKind.OK), 2000))
        self.assertTrue(runtime.ui.view is view)
        runtime.dispose()
        self.assertTrue(runtime.disposed and not runtime.running)
        self.assertEqual(seen[-1], ("exit",))
        self.assertEqual(seen.count(("exit",)), 1)
        runtime.dispose()
        self.assertEqual(seen.count(("exit",)), 1)
        self.assertIsNone(runtime.ui.on_change)
        self.assertIsNone(runtime.ui.view)
        self.assertTrue(view._disposed)
        self.assertTrue(runtime.start())

    def test_context_exposes_set_view_without_legacy_ui(self):
        directory = write_app(self.root, "empty", "# no callbacks\n")
        runtime = make_runtime(directory)
        self.addCleanup(runtime.dispose)
        ctx = runtime.context
        self.assertFalse(hasattr(ctx, "ui"))
        self.assertTrue(callable(ctx.set_view))
        page = quick_ui.ContentView()
        self.assertTrue(ctx.set_view(page))
        self.assertIs(runtime.ui.view, page)
        with self.assertRaises(TypeError):
            ctx.set_view(quick_ui.TextBlock("not a page"))
        self.assertIs(runtime.ui.view, page)

    def test_error_in_on_start_prevents_start_and_skips_on_exit(self):
        directory = write_app(self.root, "starterr", "\n".join([
            "exits = []",
            "def on_start(ctx):",
            "    raise ValueError('boom')",
            "def on_exit(ctx):",
            "    exits.append(1)",
            "",
        ]))
        runtime = make_runtime(directory)
        self.addCleanup(runtime.dispose)
        self.assertFalse(runtime.start())
        self.assertFalse(runtime.started)
        self.assertFalse(runtime.running)
        self.assertTrue(runtime.exit_requested)
        self.assertEqual(runtime.exit_reason, "error")
        self.assertEqual(runtime.error, "ValueError: boom")
        runtime.dispose()
        self.assertEqual(runtime.app.namespace["exits"], [])

    def test_error_in_on_key_or_on_tick_sets_exit_and_error(self):
        for phase, body, call in (
            ("key", "def on_key(ctx, event):\n    raise RuntimeError('key boom')\n",
             lambda runtime: runtime.handle_key(KeyEvent(KeyKind.OK), 10)),
            ("tick", "def on_tick(ctx):\n    raise RuntimeError('tick boom')\n",
             lambda runtime: runtime.tick(10)),
        ):
            with self.subTest(phase=phase):
                directory = write_app(self.root, phase, "\n".join([
                    "exits = []",
                    "def on_start(ctx):",
                    "    pass",
                    "def on_exit(ctx):",
                    "    exits.append(1)",
                    body,
                    "",
                ]))
                runtime = make_runtime(directory)
                self.assertTrue(runtime.start())
                self.assertTrue(call(runtime))
                self.assertTrue(runtime.exit_requested)
                self.assertEqual(runtime.exit_reason, "error")
                self.assertTrue(runtime.error.startswith("RuntimeError: "))
                self.assertIn(phase + " boom", runtime.error)
                runtime.dispose()
                self.assertEqual(runtime.app.namespace["exits"], [])

    def test_missing_lifecycle_callbacks_are_allowed_and_ui_change_is_notified(self):
        directory = write_app(self.root, "empty", "# no callbacks\n")
        runtime = make_runtime(directory)
        self.addCleanup(runtime.dispose)
        changes = []
        runtime.ui.on_change = lambda: changes.append(runtime.ui.view)
        self.assertTrue(runtime.start())
        self.assertFalse(runtime.handle_key(KeyEvent(KeyKind.OK), 10))
        self.assertTrue(runtime.tick(20))
        self.assertEqual(changes, [])
        page = quick_ui.ContentView()
        page.add(quick_ui.TextBlock("hello"))
        self.assertTrue(runtime.ui.set_view(page))
        self.assertEqual(changes, [page])
        self.assertFalse(runtime.ui.set_view(page))
        self.assertEqual(changes, [page])


class ContextTests(unittest.TestCase):
    def test_ui_set_view_validates_replaces_and_disposes(self):
        ui = QuickAppUI()
        changes = []
        ui.on_change = lambda: changes.append(ui.view)
        self.assertIsNone(ui.view)
        for removed in ("line", "clear", "lines", "max_lines"):
            self.assertFalse(hasattr(ui, removed))
        self.assertFalse(hasattr(ui, "set_root"))
        self.assertFalse(hasattr(ui, "root"))
        first = quick_ui.ContentView()
        child = quick_ui.TextBlock("x")
        first.add(child)
        self.assertTrue(ui.set_view(first))
        self.assertEqual(changes, [first])
        self.assertFalse(ui.set_view(first))
        self.assertEqual(len(changes), 1)
        for bad in (object(), "text", 5, quick_ui.TextBlock("not a page")):
            with self.subTest(bad=bad):
                with self.assertRaises(TypeError):
                    ui.set_view(bad)
        attached = quick_ui.ContentView()
        attached.add(quick_ui.ContentView())
        with self.assertRaises(ValueError):
            ui.set_view(attached.children[0])
        self.assertIs(ui.view, first)
        second = quick_ui.ContentView()
        self.assertTrue(ui.set_view(second))
        self.assertEqual(changes, [first, second])
        self.assertTrue(first._disposed)
        self.assertTrue(ui.set_view(None))
        self.assertIsNone(ui.view)
        self.assertTrue(second._disposed)
        dead = quick_ui.ContentView()
        dead.dispose()
        with self.assertRaises(ValueError):
            ui.set_view(dead)
        last = quick_ui.ContentView()
        ui.set_view(last)
        ui.dispose()
        self.assertIsNone(ui.view)
        self.assertTrue(last._disposed)
        self.assertIsNone(ui.on_change)

    def test_ui_wraps_actions_and_isolates_errors(self):
        ui = QuickAppUI()
        errors = []
        ui.on_error = errors.append
        seen = []
        good = quick_ui.Button("go", action=lambda now: seen.append(now) or "ok")
        bad = quick_ui.Button("bad", action=lambda now: 1 / 0)
        page = quick_ui.ContentView()
        page.add(good)
        page.add(bad)
        self.assertTrue(ui.set_view(page))
        self.assertEqual(good.action(7), "ok")
        self.assertEqual(seen, [7])
        self.assertFalse(bad.action(8))
        self.assertEqual(len(errors), 1)
        self.assertIsInstance(errors[0], ZeroDivisionError)

    def test_clock_fallbacks(self):
        clock = QuickAppClock()
        self.assertEqual((clock.now_ms(), clock.time_text()), (0, "--:--"))
        clock._now_ms = 77
        clock.time_reader = lambda now: ("09:30", now == 77)
        self.assertEqual(clock.time_text(), "09:30")
        for reader in (lambda now: (), lambda now: None, lambda now: 1 / 0):
            clock.time_reader = reader
            self.assertEqual(clock.time_text(), "--:--")


class LauncherViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = native_host.HostNativeModule()
        fonts.install_ttf_fonts(str(FONT_DIR), backend=cls.native)

    @classmethod
    def tearDownClass(cls):
        fonts.uninstall_ttf_fonts()

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name)
        shutil.copytree(APPS_DIR / "clock", self.root / "clock")
        self.fm = FocusManager()
        self.nav = NavigationView(self.fm)
        self.wrapper = FocusWrapper(self.fm)
        self.wrapper.add(self.nav)
        self.addCleanup(self.wrapper.dispose)
        self.service = InputService(SilentKeyboard())
        self.time_reader = lambda now: ("12:34", True) if now < 1000 else ("12:35", False)

    def make_launcher(self, root=None):
        view = QuickAppsView(time_text="12:34", input_service=self.service,
                             time_reader=self.time_reader,
                             apps_root=str(self.root if root is None else root))
        self.addCleanup(view.dispose)
        return view

    def open_launcher(self):
        view = self.make_launcher()
        self.nav.push(view, initial_focus=view.focus_control)
        return view

    def test_launcher_lists_clock_button_and_icon(self):
        launcher = self.open_launcher()
        self.assertEqual([app.id for app in launcher.apps], ["clock"])
        self.assertEqual([button.label.value for button in launcher.buttons], ["时钟"])
        self.assertEqual([button.glyph for button in launcher.buttons], [0xF2DD])
        self.assertEqual(launcher.errors, ())
        self.assertIs(launcher.focus_control, launcher.buttons[0])
        self.assertIs(self.fm.focused, launcher.buttons[0])
        self.assertEqual(launcher.status.page_name, "快应用")
        self.assertEqual(launcher.notice.text.value, "共 1 个快应用，加载失败 0 个")

    def test_launcher_matches_applications_view_layout(self):
        launcher = self.make_launcher()
        launcher.measure(320, 240)
        launcher.arrange(0, 0, 320, 240)
        self.assertEqual(launcher.layout.bounds, (0, 0, 320, 240))
        self.assertEqual(launcher.status.bounds, (0, 0, 320, 24))
        self.assertEqual(launcher.viewport.bounds, (0, 24, 320, 216))
        self.assertEqual(launcher.body.padding.value, (8, 8, 8, 8))
        self.assertEqual(launcher.body.spacing.value, 8)
        self.assertEqual((launcher.notice.font, launcher.notice.align),
                         ("regular14", "left"))
        self.assertEqual(launcher.notice.color.value, _theme.color("on-background"))
        self.assertEqual(launcher.notice.bounds, (8, 32, 304, 20))
        self.assertEqual([button.bounds for button in launcher.buttons],
                         [(8, 60, 304, 28)])
        self.assertEqual(launcher.body.children[0], launcher.notice)

    def test_clock_matches_clock_view_layout_and_exit_button_works(self):
        launcher = self.open_launcher()
        self.assertTrue(launcher.buttons[0].activate(10))
        view = self.nav.current
        self.assertIsInstance(view, QuickAppView)
        self.assertEqual(self.nav.depth, 2)
        model = view.runtime
        self.assertEqual(model.app.id, "clock")
        page = model.ui.view
        self.assertIsInstance(page, quick_ui.ContentView)
        self.assertEqual(type(page).__name__, "ClockView")
        self.assertFalse(hasattr(model.context, "ui"))
        self.assertEqual(list(view.body.children), [page])
        layout = page.children[0]
        self.assertIsInstance(layout, quick_ui.StackPanel)
        self.assertIsInstance(layout.children[0], quick_ui.Border)
        time_slot = layout.children[0]
        value = time_slot.children[0]
        button = layout.children[1]
        self.assertIsInstance(value, quick_ui.TextBlock)
        self.assertIsInstance(button, quick_ui.Button)
        self.assertEqual(view.title, "时钟")
        self.assertEqual(layout.padding.value, (8, 8, 8, 8))
        self.assertEqual(layout.spacing.value, 8)
        self.assertEqual((value.font, value.align, value.vertical_alignment.value),
                         ("regular32", "center", "center"))
        self.assertEqual(value.color.value, _theme.color("on-background"))
        self.assertEqual(value.text.value, "12:34")
        self.assertEqual(button.label.value, "退出")
        self.assertEqual(button.icon, "none")
        self.assertIs(self.fm.focused, button)
        view.measure(320, 240)
        view.arrange(0, 0, 320, 240)
        self.assertEqual(view.layout.bounds, (0, 0, 320, 240))
        self.assertEqual(view.status.bounds, (0, 0, 320, 24))
        self.assertEqual(view.body.bounds, (0, 24, 320, 216))
        self.assertEqual(page.bounds, (0, 24, 320, 216))
        self.assertEqual(layout.bounds, (0, 24, 320, 216))
        self.assertEqual(time_slot.bounds, (8, 32, 304, 164))
        self.assertEqual(value.bounds, (8, 93, 304, 42))
        self.assertEqual(button.bounds, (8, 204, 304, 28))
        # OK activates the focused Firefly Button; its action exits immediately.
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.OK), 20))
        self.assertIs(self.nav.current, launcher)
        self.assertEqual(self.nav.depth, 1)
        self.assertTrue(view._disposed)
        self.assertTrue(model.disposed)
        self.assertTrue(page._disposed)
        self.assertIs(self.fm.focused, launcher.buttons[0])
        # Reopen and verify the legacy EXE shortcut still exits via on_key.
        self.assertTrue(launcher.buttons[0].activate(30))
        reopened = self.nav.current
        self.assertIsInstance(reopened, QuickAppView)
        reopened_page = reopened.runtime.ui.view
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.EXE), 40))
        self.assertIs(self.nav.current, launcher)
        self.assertTrue(reopened._disposed)
        self.assertTrue(reopened.runtime is None)
        self.assertTrue(reopened_page._disposed)
        self.assertIs(self.fm.focused, launcher.buttons[0])

    def test_clock_app_ticks_and_back_pops_without_error(self):
        launcher = self.open_launcher()
        launcher.buttons[0].activate(10)
        view = self.nav.current
        self.assertIsInstance(view, QuickAppView)
        runtime = view.runtime
        page = runtime.ui.view
        self.assertIsInstance(page, quick_ui.ContentView)
        self.assertEqual(list(view.body.children), [page])
        layout = page.children[0]
        self.assertIsInstance(layout, quick_ui.StackPanel)
        self.assertIsInstance(layout.children[0], quick_ui.Border)
        value = layout.children[0].children[0]
        self.assertEqual(value.text.value, "12:34")
        self.assertIsInstance(layout.children[1], quick_ui.Button)
        self.assertIs(self.fm.focused, layout.children[1])
        self.assertEqual(len(self.service._ticks), 1)
        self.service.pump(500)
        self.assertEqual(runtime.clock.now_ms(), 500)
        self.assertEqual(value.text.value, "12:34")
        self.service.pump(1500)
        self.assertEqual(value.text.value, "12:35")
        self.assertIs(self.nav.current, view)
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.BACK), 1600))
        self.assertIs(self.nav.current, launcher)
        self.assertEqual(self.nav.depth, 1)
        self.assertTrue(view._disposed)
        self.assertEqual(len(self.service._ticks), 0)
        self.assertIsInstance(self.nav.current, QuickAppsView)
        self.service.pump(2000)

    def test_on_start_error_shows_dialog_and_returns_to_launcher(self):
        write_app(self.root, "starterr", "def on_start(ctx):\n    raise ValueError('boom')\n",
                  id="starterr", name="坏启动")
        launcher = self.open_launcher()
        bad = [app for app in launcher.apps if app.id == "starterr"]
        self.assertEqual(len(bad), 1)
        self.assertTrue(launcher.open_app(bad[0]))
        dialog = self.nav.current
        self.assertIsInstance(dialog, MessageBoxView)
        self.assertEqual(dialog.header, "应用启动失败")
        self.assertEqual(dialog.message, "ValueError: boom")
        self.assertIs(self.fm.focused, dialog.confirm_button)
        self.assertEqual(self.nav.depth, 2)
        self.nav.pop()
        self.assertIs(self.nav.current, launcher)
        self.assertEqual(self.nav.depth, 1)

    def test_runtime_error_in_on_key_pops_app_and_shows_error_dialog(self):
        write_app(self.root, "badkey", "\n".join([
            "from quickapps.ui import ContentView, TextBlock",
            "def on_start(ctx):",
            "    page = ContentView()",
            "    page.add(TextBlock('ready'))",
            "    ctx.set_view(page)",
            "def on_key(ctx, event):",
            "    raise RuntimeError('key boom')",
            "def on_exit(ctx):",
            "    ctx.storage.write('exit.txt', 'ran')",
            "",
        ]), id="badkey", name="按键错误")
        launcher = self.open_launcher()
        bad = [app for app in launcher.apps if app.id == "badkey"][0]
        self.assertTrue(launcher.open_app(bad))
        view = self.nav.current
        self.assertIsInstance(view, QuickAppView)
        runtime = view.runtime
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.OK), 30))
        dialog = self.nav.current
        self.assertIsInstance(dialog, MessageBoxView)
        self.assertEqual(dialog.header, "快应用出错")
        self.assertEqual(dialog.message, "RuntimeError: key boom")
        self.assertTrue(view._disposed)
        self.assertTrue(runtime.disposed)
        self.assertEqual(self.nav.depth, 2)
        self.assertIs(self.nav.views[0], launcher)
        self.assertFalse((self.root / "badkey" / "data" / "exit.txt").exists())
        self.nav.pop()
        self.assertIs(self.nav.current, launcher)

    def test_back_and_exe_are_delivered_to_on_key(self):
        write_app(self.root, "echo", "\n".join([
            "from quickapps.ui import ContentView, TextBlock",
            "def on_start(ctx):",
            "    page = ContentView()",
            "    page.add(TextBlock('echo'))",
            "    ctx.set_view(page)",
            "def on_key(ctx, event):",
            "    if event.kind == 'down':",
            "        ctx.storage.write('last.txt', str(event.key))",
            "        if str(event.key) == 'ok':",
            "            ctx.system.exit()",
            "            return True",
            "        if str(event.key) == 'back':",
            "            return False",
            "        return True",
            "    return False",
            "",
        ]), id="echo", name="回显")
        launcher = self.open_launcher()
        app = [item for item in launcher.apps if item.id == "echo"][0]
        self.assertTrue(launcher.open_app(app))
        view = self.nav.current
        self.assertIsInstance(view, QuickAppView)
        last = self.root / "echo" / "data" / "last.txt"
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.UP), 10))
        self.assertEqual(last.read_text(encoding="utf-8"), "up")
        self.assertIs(self.nav.current, view)
        self.fm.handle_key(KeyEvent(KeyKind.BACK, KeyEventKind.UP), 11)
        self.assertIs(self.nav.current, view)
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.BACK), 12))
        self.assertEqual(last.read_text(encoding="utf-8"), "back")
        self.assertIs(self.nav.current, launcher)
        self.assertEqual(self.nav.depth, 1)
        self.assertTrue(launcher.open_app(app))
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.OK), 20))
        self.assertEqual(last.read_text(encoding="utf-8"), "ok")
        self.assertIs(self.nav.current, launcher)
        self.assertEqual(self.nav.depth, 1)

    def test_button_action_replaces_view_and_focus_moves_to_new_button(self):
        write_app(self.root, "swap", "\n".join([
            "from quickapps.ui import Button, ContentView, StackPanel, TextBlock",
            "def on_start(ctx):",
            "    def open_second(now_ms):",
            "        body = StackPanel()",
            "        body.add(TextBlock('second'))",
            "        body.add(Button('exit', action=lambda now: ctx.system.exit()))",
            "        second = ContentView()",
            "        second.add(body)",
            "        ctx.set_view(second)",
            "    body = StackPanel()",
            "    body.add(Button('open', action=open_second))",
            "    first = ContentView()",
            "    first.add(body)",
            "    ctx.set_view(first)",
            "",
        ]), id="swap", name="换页")
        launcher = self.open_launcher()
        app = [item for item in launcher.apps if item.id == "swap"][0]
        self.assertTrue(launcher.open_app(app))
        view = self.nav.current
        model = view.runtime
        first = model.ui.view
        self.assertIsInstance(first, quick_ui.ContentView)
        self.assertIs(self.fm.focused, first.children[0].children[0])
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.OK), 10))
        second = model.ui.view
        self.assertIsNot(second, first)
        self.assertTrue(first._disposed)
        self.assertEqual(list(view.body.children), [second])
        exit_button = second.children[0].children[1]
        self.assertIs(self.fm.focused, exit_button)
        self.assertIs(self.nav.current, view)
        self.assertIsNone(model.error)
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.EXE), 11))
        self.assertIs(self.nav.current, launcher)
        self.assertTrue(view._disposed and model.disposed)
        self.assertTrue(second._disposed)
        self.assertIn(self.fm.focused, launcher.buttons)

    def test_replacing_view_without_focusables_clears_stale_focus(self):
        write_app(self.root, "plain", "\n".join([
            "from quickapps.ui import Button, ContentView, TextBlock",
            "def on_start(ctx):",
            "    def show_plain(now_ms):",
            "        plain = ContentView()",
            "        plain.add(TextBlock('only text'))",
            "        ctx.set_view(plain)",
            "    first = ContentView()",
            "    first.add(Button('plain', action=show_plain))",
            "    ctx.set_view(first)",
            "",
        ]), id="plain", name="纯文本")
        launcher = self.open_launcher()
        app = [item for item in launcher.apps if item.id == "plain"][0]
        self.assertTrue(launcher.open_app(app))
        view = self.nav.current
        self.assertIsNotNone(self.fm.focused)
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.OK), 10))
        self.assertIsNone(self.fm.focused)
        self.assertIs(self.fm.scope_root, view)
        self.assertIsInstance(view.runtime.ui.view.children[0], quick_ui.TextBlock)
        # No focusable control remains; the key bubbles to the scope root safely.
        self.assertFalse(self.fm.handle_key(KeyEvent(KeyKind.OK), 11))
        self.assertIs(self.nav.current, view)

    def test_button_action_error_pops_app_shows_dialog_and_disposes_view(self):
        write_app(self.root, "badact", "\n".join([
            "from quickapps.ui import Button, ContentView",
            "def on_start(ctx):",
            "    page = ContentView()",
            "    page.add(Button('bad', action=boom))",
            "    ctx.set_view(page)",
            "def boom(now_ms):",
            "    raise RuntimeError('action boom')",
            "",
        ]), id="badact", name="动作错误")
        launcher = self.open_launcher()
        app = [item for item in launcher.apps if item.id == "badact"][0]
        self.assertTrue(launcher.open_app(app))
        view = self.nav.current
        model = view.runtime
        page = model.ui.view
        self.assertIs(self.fm.focused, page.children[0])
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.OK), 10))
        dialog = self.nav.current
        self.assertIsInstance(dialog, MessageBoxView)
        self.assertEqual(dialog.header, "快应用出错")
        self.assertEqual(dialog.message, "RuntimeError: action boom")
        self.assertIs(self.fm.focused, dialog.confirm_button)
        self.assertTrue(view._disposed and model.disposed)
        self.assertEqual(model.exit_reason, "error")
        self.assertTrue(page._disposed)
        self.assertIs(self.nav.views[0], launcher)

    def test_consuming_on_key_wins_over_focused_button_action(self):
        write_app(self.root, "guard", "\n".join([
            "from quickapps.ui import Button, ContentView",
            "def on_start(ctx):",
            "    page = ContentView()",
            "    page.add(Button('action', action=lambda now: ctx.storage.write('action.txt', 'ran')))",
            "    ctx.set_view(page)",
            "def on_key(ctx, event):",
            "    if event.kind == 'down' and str(event.key).lower() == 'ok':",
            "        ctx.storage.write('key.txt', 'ok')",
            "        return True",
            "    return False",
            "",
        ]), id="guard", name="拦截")
        launcher = self.open_launcher()
        app = [item for item in launcher.apps if item.id == "guard"][0]
        self.assertTrue(launcher.open_app(app))
        view = self.nav.current
        button = view.runtime.ui.view.children[0]
        self.assertIs(self.fm.focused, button)
        self.assertTrue(self.fm.handle_key(KeyEvent(KeyKind.OK), 10))
        self.assertEqual((self.root / "guard" / "data" / "key.txt").read_text(encoding="utf-8"), "ok")
        self.assertFalse((self.root / "guard" / "data" / "action.txt").exists())
        self.assertIs(self.fm.focused, button)
        self.assertIs(self.nav.current, view)

    def test_empty_launcher_and_broken_apps_are_reported(self):
        empty_root = self.root / "empty"
        empty_root.mkdir()
        launcher = self.make_launcher(empty_root)
        self.assertEqual((launcher.apps, launcher.errors, launcher.buttons), ((), (), ()))
        self.assertIsNone(launcher.focus_control)
        self.assertEqual(list(launcher.body.children), [launcher.notice])
        self.assertEqual(launcher.notice.text.value, "共 0 个快应用，加载失败 0 个")
        self.nav.push(launcher)
        broken_root = self.root / "broken"
        (broken_root / "bad").mkdir(parents=True)
        (broken_root / "bad" / "manifest.json").write_text("{", encoding="utf-8")
        broken = self.make_launcher(broken_root)
        self.assertEqual(broken.apps, ())
        self.assertEqual(len(broken.errors), 1)
        self.assertEqual(list(broken.body.children), [broken.notice])
        self.assertEqual(broken.notice.text.value, "共 0 个快应用，加载失败 1 个")
        self.assertIsNone(broken.focus_control)

    def test_home_apps_action_opens_launcher_and_back_restores_home_focus(self):
        home = build_home("12:34")
        self.addCleanup(home.dispose)
        self.nav.push(home, initial_focus=home.buttons[2])
        self.assertEqual(home.buttons[2].label.value, "快应用")
        self.assertTrue(home.handle_action("apps", 0))
        launcher = self.nav.current
        self.assertIsInstance(launcher, QuickAppsView)
        self.assertEqual(self.nav.depth, 2)
        self.assertEqual(launcher.status.parent_page_name, "主页")
        self.assertTrue(self.nav.handle_key(KeyEvent(KeyKind.BACK), 10))
        self.assertIs(self.nav.current, home)
        self.assertIs(self.fm.focused, home.buttons[2])


class RenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = native_host.HostNativeModule()

    def setUp(self):
        self.runtime = fonts.install_ttf_fonts(str(FONT_DIR), backend=self.native)
        self.addCleanup(fonts.uninstall_ttf_fonts)

    def arrange(self, view):
        view.measure(320, 240)
        view.arrange(0, 0, 320, 240)
        return view

    def render(self, view):
        surface = RGB565Surface(320, 240)
        NativeRenderer(self.native).render(view, surface)
        return bytes(surface.pixels)

    def make_launcher(self):
        view = QuickAppsView(time_text="12:34", apps_root=str(APPS_DIR))
        self.addCleanup(view.dispose)
        return view

    def test_install_icon_font_adds_only_the_icon_face_and_keeps_text(self):
        self.assertEqual(sorted(self.runtime.faces), ["regular"])
        self.assertTrue(ICON_PATH.is_file(), str(ICON_PATH))
        self.assertTrue(fonts.install_icon_font(self.runtime, str(ICON_PATH), backend=self.native))
        self.assertEqual(sorted(self.runtime.faces), ["icons", "regular"])
        self.assertTrue(any("weight=icons" in line for line in self.runtime.diagnostics))
        self.assertTrue(any("TTF_FONT_READY weight=icons" in line for line in self.runtime.diagnostics))
        icon = self.runtime.glyph(fonts.ICON_FONT, chr(0xF2DD))
        self.assertIsNotNone(icon)
        self.assertGreater(icon[0], 0)
        self.assertGreater(icon[1], 0)
        self.assertGreater(sum(icon[5]), 0)
        self.assertIsNotNone(self.runtime.glyph("regular16", "A"))
        count = len(self.runtime.diagnostics)
        face = self.runtime.faces["icons"]
        self.assertTrue(fonts.install_icon_font(self.runtime, str(ICON_PATH), backend=self.native))
        self.assertEqual(len(self.runtime.diagnostics), count)
        self.assertIs(self.runtime.faces["icons"], face)

    def test_install_icon_font_failure_is_non_fatal_and_closed_runtime_refuses(self):
        before = dict(self.runtime.faces)
        count = len(self.runtime.diagnostics)
        self.assertFalse(fonts.install_icon_font(self.runtime, str(ROOT / "missing.ttf"), backend=self.native))
        self.assertEqual(self.runtime.faces, before)
        self.assertEqual(len(self.runtime.diagnostics), count + 1)
        self.assertIn("TTF_FONT_UNAVAILABLE weight=icons", self.runtime.diagnostics[-1])
        closed = fonts.FontRuntime(self.native)
        closed.close()
        self.assertFalse(fonts.install_icon_font(closed, str(ICON_PATH), backend=self.native))
        self.assertEqual(closed.faces, {})
        fonts.uninstall_ttf_fonts()
        with self.assertRaises(ValueError):
            fonts.install_icon_font(None, str(ICON_PATH), backend=self.native)

    def test_default_runtime_argument_uses_installed_runtime(self):
        self.assertTrue(fonts.install_icon_font(path=str(ICON_PATH)))
        self.assertIn("icons", fonts.get_runtime().faces)

    def test_launcher_compiles_manifest_icons_through_icon_face(self):
        self.assertTrue(fonts.install_icon_font(self.runtime, str(ICON_PATH), backend=self.native))
        view = self.arrange(self.make_launcher())
        rows, glyphs, images, theme = compile_controls(view)
        controls = flatten_controls(view)
        buttons = [(row, control) for row, control in zip(rows, controls) if isinstance(control, Button)]
        self.assertEqual([control.glyph for row, control in buttons], [0xF2DD])
        for row, control in buttons:
            glyph = glyphs[row[12]]
            self.assertEqual(glyph, fonts.resolve_glyph(fonts.ICON_FONT, chr(control.glyph)))
            self.assertGreater(glyph[0], 0)
            self.assertGreater(sum(glyph[5]), 0)
        pixels = self.render(view)
        self.assertEqual(len(pixels), 320 * 240 * 2)
        self.assertGreater(len(set(pixels)), 4)

    def test_launcher_falls_back_to_baked_apps_icon_when_icon_face_absent(self):
        with self.assertRaises(ValueError):
            fonts.resolve_glyph(fonts.ICON_FONT, chr(0xF2DD))
        view = self.arrange(self.make_launcher())
        rows, glyphs, images, theme = compile_controls(view)
        controls = flatten_controls(view)
        buttons = [(row, control) for row, control in zip(rows, controls) if isinstance(control, Button)]
        self.assertEqual(len(buttons), 1)
        for row, control in buttons:
            self.assertEqual(glyphs[row[12]], _assets.ICONS["apps"])
        self.assertGreater(len(set(self.render(view))), 4)

    def test_clock_foreground_renders_designed_layout(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        directory = Path(holder.name) / "clock"
        shutil.copytree(APPS_DIR / "clock", directory)
        runtime = make_runtime(directory, time_reader=lambda now: ("12:34", True))
        self.assertTrue(runtime.start())
        view = QuickAppView(runtime, time_text="12:34", parent_page_name="快应用",
                             input_service=None, time_reader=lambda now: ("12:34", True))
        self.addCleanup(view.dispose)
        self.arrange(view)
        page = runtime.ui.view
        self.assertIsInstance(page, quick_ui.ContentView)
        self.assertEqual(list(view.body.children), [page])
        layout = page.children[0]
        self.assertIsInstance(layout, quick_ui.StackPanel)
        time_slot = layout.children[0]
        self.assertIsInstance(time_slot, quick_ui.Border)
        value = time_slot.children[0]
        button = layout.children[1]
        self.assertIsInstance(button, quick_ui.Button)
        self.assertEqual(value.text.value, "12:34")
        self.assertEqual(value.font, "regular32")
        self.assertEqual(value.vertical_alignment.value, "center")
        self.assertEqual(button.label.value, "退出")
        self.assertEqual(button.icon, "none")
        self.assertEqual(time_slot.bounds, (8, 32, 304, 164))
        self.assertEqual(value.bounds, (8, 93, 304, 42))
        self.assertEqual(button.bounds, (8, 204, 304, 28))
        pixels = self.render(view)
        self.assertGreater(len(set(pixels)), 4)
        self.assertTrue(runtime.tick(2000))
        self.assertTrue(button.activate(10))
        self.assertTrue(runtime.exit_requested)

if __name__ == "__main__":
    unittest.main()
