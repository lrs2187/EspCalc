"""PySide6 desktop key console for EspCalc's RAM-only serial key bridge.

Serial I/O and protocol handling live in controller.py.  This module is only the
desktop presentation layer: QPA paints native system widgets around the custom
physical-keypad canvas, turns all 50 physical keys into real accessible
QAbstractButtons, and appends controller events to two Maple Mono log panes.

Bound keys (23, including the KEY8 page_up and KEY14 page_down scroll keys) are
sent with the firmware-facing role commands D/U.  Unbound keys (27) are NOT
dimmed or locally rejected: pressing one sends the physical K down/up commands
with role=None.  The real firmware main.py then prints HOME_KEY_IGNORED; the
GUI reports that expected result explicitly and never fabricates a UI_KEY or
UI action.  The binding table comes from src/core/keyboard.py, not this docstring.
"""
from __future__ import annotations

import math
import os
import re
import sys
import time
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractItemView, QAbstractSpinBox, QApplication, QComboBox,
    QFrame, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
    QSizePolicy, QTextEdit, QVBoxLayout, QWidget,
)

from . import __version__
from . import layout
from .catalog import CatalogError, load_catalog
from .controller import (
    ACTIVE, CONNECTING, DISCONNECTED, DISCONNECTING, RECOVERING, Event, SerialController,
)
from .protocol import BAUD_CHOICES, DEFAULT_BAUD, DEFAULT_PORT

# Keypad: colours sampled from the Figma Board mock.  All surrounding widgets
# use QPA's untouched system style, palette and font.  Hover is a lighter tonal
# step; a pressed or held key sinks to a deeper graphite so even an unlabelled
# key gives clear feedback.
PANEL = "#5A5A5A"
FRAME = "#5A5A5A"
KEY_ACTIVE = "#8E8E93"
KEY_HOVER = "#A0A0A5"
KEY_PRESSED = "#454548"
KEY_GLYPH = "#FFFFFF"
KEY_CAPTION = "#FFFFFF"
KEY_FOCUS = "#FFFFFF"

#: Monospace family used by both log panes (the UI chrome stays in the sans stack).
LOG_FONT_FAMILY = "Maple Mono NF CN"
_LOG_FONT_FILENAME = "MapleMono-NF-CN-Regular.ttf"
_log_font_ready: bool | None = None


def _ensure_log_font() -> bool:
    """Register the per-user Maple Mono NF CN file when Qt's font dir misses it."""
    global _log_font_ready
    if _log_font_ready is not None:
        return _log_font_ready
    if LOG_FONT_FAMILY in QFontDatabase.families():
        _log_font_ready = True
        return True
    local = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    windir = os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows"
    for directory in (os.path.join(local, "Microsoft", "Windows", "Fonts"), os.path.join(windir, "Fonts")):
        path = os.path.join(directory, _LOG_FONT_FILENAME)
        if not os.path.isfile(path):
            continue
        font_id = QFontDatabase.addApplicationFont(path)
        if font_id >= 0 and LOG_FONT_FAMILY in QFontDatabase.applicationFontFamilies(font_id):
            _log_font_ready = True
            return True
    _log_font_ready = LOG_FONT_FAMILY in QFontDatabase.families()
    return _log_font_ready

#: Seconds the GUI waits for graceful disconnect + Ctrl-D recovery on window close.
CLOSE_GRACE_SECONDS = 6.0
TICK_MS = 20
MAX_LOG_LINES = 4000

class PortListingError(RuntimeError):
    """Raised when the serial port list cannot be obtained."""


@dataclass(frozen=True)
class PortOption:
    device: str
    description: str = ""
    hwid: str = ""

    @property
    def label(self) -> str:
        desc = (self.description or "").strip()
        if desc and desc.upper() != self.device.upper():
            return "%s — %s" % (self.device, desc)
        return self.device


def _natural_key(text: str):
    return [(0, int(part)) if part.isdigit() else (1, part) for part in re.split(r"(\d+)", text.lower()) if part]


def list_serial_ports() -> list[PortOption]:
    """Enumerate serial ports without opening any of them (uses pyserial)."""
    try:
        from serial.tools import list_ports
    except Exception as exc:  # pragma: no cover - host dependency
        raise PortListingError(
            "pyserial is not installed in this Python (%s). Use the project venv or 'pip install pyserial'." % exc
        ) from exc
    try:
        found = list(list_ports.comports())
    except Exception as exc:  # pragma: no cover - host dependency
        raise PortListingError("Could not list serial ports: %s" % exc) from exc
    options = [PortOption(str(p.device), str(getattr(p, "description", "") or ""), str(getattr(p, "hwid", "") or ""))
               for p in found]
    options.sort(key=lambda option: _natural_key(option.device))
    return options


def choose_default_port(options: list[PortOption], preferred: str = DEFAULT_PORT) -> str:
    """Pick the preferred port when present, else an Espressif CDC port, else the first port."""
    if not options:
        return preferred
    devices = [option.device for option in options]
    if preferred in devices:
        return preferred
    for option in options:
        haystack = ("%s %s" % (option.description, option.hwid)).lower()
        if "vid:pid=303a" in option.hwid.lower() or "espressif" in haystack or "usb jtag" in haystack:
            return option.device
    return devices[0]


def _cjk(text: str) -> bool:
    return any("\u3400" <= ch <= "\u9fff" for ch in text)


def _rounded_path(rect: QRectF, radius: float, pill: str | None = None) -> QPainterPath:
    """Rounded rectangle; top/bottom pill halves keep two square ends."""
    path = QPainterPath()
    if pill == "top":
        path.setFillRule(Qt.FillRule.WindingFill)
        path.addRoundedRect(rect, radius, radius)
        path.addRect(QRectF(rect.left(), rect.top() + radius, rect.width(), max(0.0, rect.height() - radius)))
    elif pill == "bottom":
        path.setFillRule(Qt.FillRule.WindingFill)
        path.addRoundedRect(rect, radius, radius)
        path.addRect(QRectF(rect.left(), rect.top(), rect.width(), max(0.0, rect.height() - radius)))
    else:
        path.addRoundedRect(rect, radius, radius)
    return path


def _qt_hotkey_map() -> dict[int, str]:
    """Qt key codes and their logical keysyms (shared map in layout.py)."""
    m = {getattr(Qt.Key, "Key_%d" % n): str(n) for n in range(10)}
    m.update({
        Qt.Key.Key_Up: "Up", Qt.Key.Key_Down: "Down", Qt.Key.Key_Left: "Left", Qt.Key.Key_Right: "Right",
        Qt.Key.Key_Return: "Return", Qt.Key.Key_Enter: "KP_Enter", Qt.Key.Key_Escape: "Escape",
        Qt.Key.Key_PageUp: "PageUp", Qt.Key.Key_PageDown: "PageDown",
        Qt.Key.Key_Backspace: "BackSpace", Qt.Key.Key_S: "s", Qt.Key.Key_A: "a", Qt.Key.Key_C: "c", Qt.Key.Key_X: "x",
    })
    return m


QT_HOTKEYS = _qt_hotkey_map()


class KeyTileButton(QAbstractButton):
    """Invisible accessible button overlaying one painted keypad tile.

    The parent KeypadCanvas paints every tile; this real QWidget gives all 50
    keys native mouse handling, tooltips, focus rings and accessibility names.
    It is never disabled: even firmware-unbound keys accept clicks.
    """

    def __init__(self, keypad: "KeypadCanvas", tile: layout.Tile) -> None:
        super().__init__(keypad)
        self.keypad = keypad
        self.tile = tile
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.pressed.connect(self._pressed)
        self.released.connect(self._released)
        self.setToolTip(keypad.app.tile_tooltip(tile))
        self.setAccessibleName(keypad.app.tile_accessible_name(tile))
        self.setAccessibleDescription(keypad.app.tile_hint(tile))

    def paintEvent(self, event) -> None:  # painted by KeypadCanvas underneath
        return

    def enterEvent(self, event) -> None:
        self.keypad._hover_changed(self.tile, True)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.keypad._hover_changed(self.tile, False)
        super().leaveEvent(event)

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        self.keypad.app._set_hovered_tile(self.tile)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self.keypad.update()

    def _pressed(self) -> None:
        self.keypad.app._on_tile_pressed(self.tile, "pointer")

    def _released(self) -> None:
        self.keypad.app._on_tile_released(self.tile, "pointer")


class KeypadCanvas(QWidget):
    """QPainter-rendered keypad in the reference image's 688x811 coordinate space."""

    def __init__(self, app: "BoardKeysApp", scale: float) -> None:
        super().__init__(app)
        self.app = app
        self.scale = float(scale)
        self.setObjectName("keypadCanvas")
        w, h = layout.scaled_size(scale)
        self.setFixedSize(w, h)
        self.setAccessibleName("EspCalc 实体键盘")
        self.setAccessibleDescription("与实体 9×6 矩阵对应的 50 个可访问按键。%d 个绑定按键发送各自的固件角色；%d 个未绑定按键仍可点击，并发送 role 为 none 的物理 KEY 编号。" % (len(app.catalog.specs), len(app.catalog.unbound)))
        self._hovered_key: int | None = None
        self._role_by_key = {spec.key: spec.role for spec in app.catalog.specs}
        self.buttons: dict[int, KeyTileButton] = {}
        for tile in layout.TILES:
            button = KeyTileButton(self, tile)
            button.setGeometry(round(tile.x * scale), round(tile.y * scale), round(tile.w * scale), round(tile.h * scale))
            self.buttons[tile.key] = button
        self.buttons[43].setFocus()  # a sensible starting point for Tab navigation

    def _hover_changed(self, tile: layout.Tile, entered: bool) -> None:
        if entered:
            self._hovered_key = tile.key
            self.app._set_hovered_tile(tile)
        elif self._hovered_key == tile.key:
            self._hovered_key = None
            self.app._set_hovered_tile(None)
        self.update()

    def tile_fill(self, tile: layout.Tile) -> str:
        button = self.buttons.get(tile.key)
        if button is not None and button.isDown():
            return KEY_PRESSED
        if self.app._is_tile_held(tile.key) or self.app._is_tile_flashing(tile.key):
            return KEY_PRESSED
        if self._hovered_key == tile.key:
            return KEY_HOVER
        return KEY_ACTIVE

    # ------------------------------------------------------------------ painting
    def _pen(self, colour: str, width: float | None = None) -> QPen:
        pen = QPen(QColor(colour))
        pen.setWidthF(width if width is not None else max(1.6, 4.1 * self.scale))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        return pen

    def _draw_polyline(self, painter: QPainter, points: list[tuple[float, float]], width: float | None = None,
                       colour: str = KEY_GLYPH) -> None:
        painter.setPen(self._pen(colour, width))
        path = QPainterPath()
        path.moveTo(QPointF(points[0][0], points[0][1]))
        for x, y in points[1:]:
            path.lineTo(QPointF(x, y))
        painter.drawPath(path)

    def _draw_chevron(self, painter: QPainter, cx: float, cy: float, direction: str,
                      half_w: float = 13.0, half_h: float = 6.8, colour: str = KEY_GLYPH) -> None:
        s = self.scale
        hw, hh = half_w * s, half_h * s
        if direction == "up":
            pts = [(cx - hw, cy + hh), (cx, cy - hh), (cx + hw, cy + hh)]
        elif direction == "down":
            pts = [(cx - hw, cy - hh), (cx, cy + hh), (cx + hw, cy - hh)]
        elif direction == "left":
            pts = [(cx + hh, cy - hw), (cx - hh, cy), (cx + hh, cy + hw)]
        else:
            pts = [(cx - hh, cy - hw), (cx + hh, cy), (cx - hh, cy + hw)]
        self._draw_polyline(painter, pts, colour=colour)

    def _draw_icon(self, painter: QPainter, name: str, cx: float, cy: float, fill: str,
                   colour: str = KEY_GLYPH) -> None:
        s = self.scale
        painter.setPen(Qt.PenStyle.NoPen)
        if name == "shift":
            pts = [(cx, cy - 16 * s), (cx + 17 * s, cy + 3 * s), (cx + 9 * s, cy + 3 * s),
                   (cx + 9 * s, cy + 15 * s), (cx - 9 * s, cy + 15 * s), (cx - 9 * s, cy + 3 * s),
                   (cx - 17 * s, cy + 3 * s)]
            painter.setBrush(QColor(colour))
            painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))
        elif name == "alpha":
            font = QFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont).family())
            font.setPixelSize(max(8, round(52 * s)))
            font.setWeight(QFont.Weight.Normal)
            painter.setFont(font)
            painter.setPen(QColor(colour))
            painter.drawText(QRectF(cx - 30 * s, cy - 24 * s + 1 * s, 60 * s, 48 * s), Qt.AlignmentFlag.AlignCenter, "T")
        elif name in ("up", "down", "left", "right"):
            self._draw_chevron(painter, cx, cy, name, colour=colour)
        elif name in ("double_up", "double_down"):
            direction = "up" if name == "double_up" else "down"
            for dy in (-5.6, 7.0):
                self._draw_chevron(painter, cx, cy + dy * s, direction, half_w=12.0, half_h=6.1, colour=colour)
        elif name == "ok":
            r = 14.3 * s
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(self._pen(colour, max(2.0, 3.5 * s)))
            painter.drawEllipse(QPointF(cx, cy), r, r)
            self._draw_polyline(painter, [(cx - 6.3 * s, cy + 0.3 * s), (cx - 1.9 * s, cy + 4.9 * s), (cx + 6.9 * s, cy - 5.6 * s)], colour=colour)
        elif name == "menu":
            for dy in (-10.5, 0.0, 10.5):
                yy = cy + dy * s
                dot = 3.2 * s
                dx = cx - 15.5 * s
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(colour))
                painter.drawEllipse(QPointF(dx, yy), dot, dot)
                self._draw_polyline(painter, [(cx - 6 * s, yy), (cx + 16 * s, yy)], colour=colour)
        elif name == "back":
            tip_x, tip_y = cx - 12.0 * s, cy - 5.0 * s
            self._draw_polyline(painter, [(cx - 6.2 * s, cy - 11.6 * s), (tip_x, tip_y), (cx - 6.2 * s, cy + 1.8 * s)], colour=colour)
            path = QPainterPath()
            path.moveTo(QPointF(tip_x, tip_y))
            path.cubicTo(QPointF(cx + 0.8 * s, cy - 5.0 * s), QPointF(cx + 7.8 * s, cy - 4.0 * s), QPointF(cx + 10.2 * s, cy + 0.2 * s))
            path.cubicTo(QPointF(cx + 13.2 * s, cy + 5.0 * s), QPointF(cx + 8.6 * s, cy + 12.0 * s), QPointF(cx + 2.0 * s, cy + 12.0 * s))
            path.lineTo(QPointF(cx - 12.0 * s, cy + 12.0 * s))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(self._pen(colour))
            painter.drawPath(path)
        elif name == "gear":
            teeth = 8
            spacing = 2 * math.pi / teeth
            half_tip = math.radians(10.6)
            outer_r, root_r = 15.6 * s, 11.4 * s
            pts = []
            for i in range(128):
                angle = 2 * math.pi * i / 128
                delta = abs(((angle + spacing / 2) % spacing) - spacing / 2)
                radius = outer_r if delta <= half_tip else root_r
                pts.append(QPointF(cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colour))
            painter.drawPolygon(QPolygonF(pts))
            hole = 5.1 * s
            painter.setBrush(QColor(fill))
            painter.drawEllipse(QPointF(cx, cy), hole, hole)


    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        s = self.scale
        # Flat graphite surface and grey keycaps from the Figma Board mock.
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(FRAME))
        painter.drawPath(_rounded_path(QRectF(20 * s, 0, 634 * s, 800 * s), 46 * s))
        panel_rect = QRectF(36 * s, 8 * s, 602 * s, 772 * s)
        painter.setBrush(QColor(PANEL))
        painter.drawPath(_rounded_path(panel_rect, 30 * s))

        for tile in layout.TILES:
            x1, y1 = tile.x * s, tile.y * s
            rect = QRectF(x1, y1, tile.w * s, tile.h * s)
            fill = self.tile_fill(tile)
            r = max(1.0, tile.radius * s)
            painter.setBrush(QColor(fill))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPath(_rounded_path(rect, r, tile.pill))

            button = self.buttons.get(tile.key)
            if button is not None and button.hasFocus():
                focus_pen = QPen(QColor(KEY_FOCUS))
                focus_pen.setWidthF(max(1.7, 2.2 * s))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(focus_pen)
                inset = 2.2 * s
                painter.drawPath(_rounded_path(rect.adjusted(inset, inset, -inset, -inset), max(1.0, r - inset), tile.pill))

            cx, cy = x1 + tile.w * s / 2.0, y1 + tile.h * s / 2.0
            if tile.pill == "top":
                cy -= 11 * s
            elif tile.pill == "bottom":
                cy += 11 * s
            if tile.icon:
                self._draw_icon(painter, tile.icon, cx, cy, fill, colour=KEY_GLYPH)
            elif tile.primary is not None:
                font = QFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont).family())
                if tile.primary.isdigit() or tile.primary == ".":
                    font.setPixelSize(max(8, round(58 * s)))
                elif tile.primary in ("×", "÷", "+", "−"):
                    font.setPixelSize(max(8, round(47 * s)))
                else:
                    font.setPixelSize(max(8, round(41 * s)))
                font.setWeight(QFont.Weight.Normal)
                painter.setFont(font)
                painter.setPen(QColor(KEY_GLYPH))
                ty = cy + (3 * s if tile.primary == "." else 0.0)
                painter.drawText(QRectF(cx - 60 * s, ty - 32 * s, 120 * s, 64 * s), Qt.AlignmentFlag.AlignCenter, tile.primary)
            if tile.caption:
                font = QFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont).family())
                font.setPixelSize(max(7, round(15.5 * s)))
                font.setWeight(QFont.Weight.Normal)
                painter.setFont(font)
                painter.setPen(QColor(KEY_CAPTION))
                baseline_y = (tile.y - 6) * s
                painter.drawText(QRectF(cx - 55 * s, baseline_y - 20 * s, 110 * s, 20 * s),
                                 Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, tile.caption)
        painter.end()


class BoardKeysApp(QWidget):
    """Main window and Qt event/timer adapter around SerialController."""

    def __init__(self, *, controller: SerialController | None = None,
                 controller_factory: Callable | None = None,
                 port_lister: Callable | None = None,
                 preferred_port: str = DEFAULT_PORT, initial_baud: int = DEFAULT_BAUD,
                 scale: float | None = None, catalog=None, now: Callable[[], str] | None = None) -> None:
        if QApplication.instance() is None:
            raise RuntimeError("Create a QApplication before BoardKeysApp")
        super().__init__()
        self.setObjectName("boardKeysApp")
        self.setWindowTitle("EspCalc 串口按键工具")
        self.scale = float(scale if scale is not None else layout.DEFAULT_SCALE)
        if not (0.4 <= self.scale <= 2.0):
            raise ValueError("scale must be between 0.4 and 2.0")
        self._now = now or (lambda: time.strftime("%H:%M:%S"))
        self.catalog = catalog if catalog is not None else load_catalog()
        self._role_by_key = {spec.key: spec.role for spec in self.catalog.specs}
        self._physical_by_key = dict(self.catalog.physical_by_key)
        self.port_lister = port_lister if port_lister is not None else list_serial_ports
        self.preferred_port = preferred_port or DEFAULT_PORT
        try:
            initial_baud = int(initial_baud)
        except (TypeError, ValueError):
            initial_baud = DEFAULT_BAUD
        self.initial_baud = initial_baud
        self._closed = False
        self._closing = False
        self._in_close_event = False
        self._close_deadline: float | None = None
        self._last_state_level: str | None = None
        self._last_state_text = ""
        self._shown_status: tuple | None = None
        self._ports: list[PortOption] = []
        self._port_labels: dict[str, str] = {}
        self._label_by_device: dict[str, str] = {}
        self._hovered_key: int | None = None
        self._pointer_held_key: int | None = None
        self._hotkey_held_key: int | None = None
        self._keys_down: set[str] = set()
        self._flash_deadlines: dict[int, float] = {}
        self.mode = "tap"

        if controller is not None:
            self.controller = controller
        elif controller_factory is not None:
            self.controller = controller_factory(self._on_controller_event, self.catalog.expected_keymap,
                                                 self.catalog.expected_physical)
        else:
            self.controller = SerialController(
                event_sink=self._on_controller_event, expected_keymap=self.catalog.expected_keymap,
                expected_physical=self.catalog.expected_physical,
            )

        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(TICK_MS)
        self._tick_timer.timeout.connect(self._pump)

        self._build_ui()
        application = QApplication.instance()
        application.installEventFilter(self)
        application.focusChanged.connect(self._on_app_focus_changed)
        self.refresh_ports(keep_selection=False)
        self._sync_controls()
        self._set_hint(self._default_hint(), "muted")

    # ------------------------------------------------------------------- layout
    def _build_ui(self) -> None:
        # QPA owns the chrome: this module installs no stylesheet, custom font
        # or style override. Only the domain-specific keypad is painted.
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 8)
        root.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(12)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("EspCalc 串口按键工具")
        title.setObjectName("appTitle")
        title_font = title.font()
        title_font.setPointSizeF(max(12.0, title_font.pointSizeF() + 6.0))
        title_font.setBold(True)
        title.setFont(title_font)
        subtitle = QLabel("ESP32-S3 串口按键控制台  ·  仅驻留 RAM 的桥接  ·  不写入闪存")
        subtitle.setObjectName("subtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles)
        header.addStretch(1)
        self.status_pill = QFrame()
        self.status_pill.setObjectName("statusPanel")
        self.status_pill.setFrameShape(QFrame.Shape.StyledPanel)
        self.status_pill.setProperty("tone", "idle")
        self.status_pill.setMinimumWidth(360)
        sp = QHBoxLayout(self.status_pill)
        sp.setContentsMargins(12, 6, 12, 6)
        sp.setSpacing(8)
        self.status_dot = QLabel("●")
        self.status_dot.setObjectName("statusDot")
        status_texts = QVBoxLayout()
        status_texts.setSpacing(0)
        self.status_main = QLabel("未连接")
        self.status_main.setObjectName("statusMain")
        status_font = self.status_main.font()
        status_font.setBold(True)
        self.status_main.setFont(status_font)
        self.status_sub = QLabel("选择串口并点击“连接”")
        self.status_sub.setObjectName("statusSub")
        status_texts.addWidget(self.status_main)
        status_texts.addWidget(self.status_sub)
        sp.addWidget(self.status_dot, 0, Qt.AlignmentFlag.AlignVCenter)
        sp.addLayout(status_texts)
        sp.addStretch(1)
        header.addWidget(self.status_pill)
        root.addLayout(header)

        connection = QGroupBox("串口连接")
        connection.setObjectName("connectionGroup")
        tb = QHBoxLayout(connection)
        tb.setContentsMargins(10, 8, 10, 10)
        tb.setSpacing(8)
        tb.addWidget(QLabel("串口："))
        self.port_combo = QComboBox()
        self.port_combo.setMinimumWidth(260)
        self.port_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.port_combo.setAccessibleName("串口选择")
        self.port_combo.activated.connect(self._on_combo_activated)
        tb.addWidget(self.port_combo, 1)
        tb.addSpacing(8)
        tb.addWidget(QLabel("波特率："))
        self.baud_combo = QComboBox()
        for rate in BAUD_CHOICES:
            self.baud_combo.addItem(str(rate))
        if self.baud_combo.findText(str(self.initial_baud)) < 0:
            self.baud_combo.addItem(str(self.initial_baud))
        self.baud_combo.setCurrentText(str(self.initial_baud))
        self.baud_combo.setMinimumWidth(90)
        self.baud_combo.setAccessibleName("波特率选择")
        self.baud_combo.activated.connect(self._on_combo_activated)
        tb.addWidget(self.baud_combo)
        tb.addSpacing(8)
        self.btn_refresh = self._make_button("刷新", "refreshButton")
        self.btn_refresh.clicked.connect(self._on_refresh)
        tb.addWidget(self.btn_refresh)
        self.btn_connect = self._make_button("连接", "connectButton")
        self.btn_connect.clicked.connect(self._on_connect)
        tb.addWidget(self.btn_connect)
        self.btn_disconnect = self._make_button("断开", "disconnectButton")
        self.btn_disconnect.clicked.connect(self._on_disconnect)
        tb.addWidget(self.btn_disconnect)
        self.btn_recover = self._make_button("恢复界面", "recoverButton")
        self.btn_recover.clicked.connect(self._on_recover)
        tb.addWidget(self.btn_recover)
        self.btn_reset = self._make_button("硬件复位", "hardResetButton")
        self.btn_reset.clicked.connect(self._on_hard_reset)
        tb.addWidget(self.btn_reset)
        root.addWidget(connection)

        main = QHBoxLayout()
        main.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(6)
        left.setContentsMargins(0, 0, 0, 0)
        modes = QHBoxLayout()
        modes.setSpacing(6)
        self.btn_mode_tap = QPushButton("点按")
        self.btn_mode_tap.setObjectName("modeTap")
        self.btn_mode_tap.setCheckable(True)
        self.btn_mode_tap.setChecked(True)
        self.btn_mode_tap.clicked.connect(lambda: self._on_mode_click("tap"))
        self.btn_mode_hold = QPushButton("按住")
        self.btn_mode_hold.setObjectName("modeHold")
        self.btn_mode_hold.setCheckable(True)
        self.btn_mode_hold.clicked.connect(lambda: self._on_mode_click("hold"))
        self.btn_release = self._make_button("全部释放", "releaseButton")
        self.btn_release.clicked.connect(self._on_release_all)
        modes.addWidget(self.btn_mode_tap)
        modes.addWidget(self.btn_mode_hold)
        modes.addWidget(self.btn_release)
        modes.addStretch(1)
        self.held_label = QLabel("已按住：无")
        self.held_label.setObjectName("heldLabel")
        self.held_label.setMinimumWidth(102)
        modes.addWidget(self.held_label)
        left.addLayout(modes)
        self.keypad = KeypadCanvas(self, self.scale)
        left.addWidget(self.keypad)
        self.hint_label = QLabel("")
        self.hint_label.setObjectName("hintLabel")
        self.hint_label.setWordWrap(True)
        self.hint_label.setMinimumHeight(36)
        self.hint_label.setFixedWidth(self.keypad.width())
        self.hint_label.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        left.addWidget(self.hint_label)
        left_host = QWidget()
        left_host.setObjectName("keypadPane")
        left_host.setFixedWidth(self.keypad.width())
        left_host.setLayout(left)
        main.addWidget(left_host, 0, Qt.AlignmentFlag.AlignTop)

        right = QVBoxLayout()
        right.setSpacing(8)
        self.board_card, self.board_log, self.btn_clear_board = self._make_log_card(
            "开发板输出", "固件回显  ·  界面事件  ·  确认回执", self._on_clear_board, "boardLog")
        self.send_card, self.send_log, self.btn_clear_send = self._make_log_card(
            "发送日志", "发送命令  ·  ACK 结果  ·  未绑定提示", self._on_clear_send, "sendLog")
        right.addWidget(self.board_card, 1)
        right.addWidget(self.send_card, 1)
        main.addLayout(right, 1)
        root.addLayout(main, 1)

        footer = QHBoxLayout()
        foot_left = QLabel("仅注入 RAM  ·  不写入 Flash / NVS / 板载文件  ·  同一时间仅独占一个 COM 口")
        foot_left.setObjectName("footerLabel")
        self.footer_label = foot_left
        self.footer_right = QLabel("v%s  ·  协议 v2  ·  全部 50 个按键均可点击" % __version__)
        self.footer_right.setObjectName("footerLabel")
        footer.addWidget(foot_left)
        footer.addStretch(1)
        footer.addWidget(self.footer_right)
        root.addLayout(footer)

    def _make_button(self, text: str, object_name: str | None = None) -> QPushButton:
        button = QPushButton(text)
        if object_name:
            button.setObjectName(object_name)
        return button

    def _make_log_card(self, title: str, subtitle: str, on_clear, object_name: str):
        card = QGroupBox(title)
        card.setObjectName(object_name + "Card")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        v = QVBoxLayout(card)
        v.setContentsMargins(10, 8, 10, 10)
        v.setSpacing(6)
        head = QHBoxLayout()
        head.setSpacing(8)
        sub_label = QLabel(subtitle)
        sub_label.setObjectName("logSubtitle")
        clear = self._make_button("清空", "clearButton")
        clear.setAccessibleName("清空%s" % title)
        clear.clicked.connect(on_clear)
        head.addWidget(sub_label)
        head.addStretch(1)
        head.addWidget(clear)
        v.addLayout(head)
        edit = QPlainTextEdit()
        edit.setObjectName(object_name)
        edit.setReadOnly(True)
        edit.setMaximumBlockCount(MAX_LOG_LINES)
        edit.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        _ensure_log_font()
        font = QFont(LOG_FONT_FAMILY)
        font.setFamilies([LOG_FONT_FAMILY, "Cascadia Mono", "Consolas"])
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSize(9)
        edit.setFont(font)
        edit.setMinimumWidth(490)
        edit.setAccessibleName(title)
        v.addWidget(edit, 1)
        return card, edit, clear

    # ------------------------------------------------------------------ ports
    def refresh_ports(self, keep_selection: bool = True) -> None:
        previous = self._selected_port() if keep_selection and self.port_combo.count() else None
        error = None
        options: list[PortOption] = []
        try:
            options = list(self.port_lister() or [])
        except Exception as exc:
            error = str(exc) or exc.__class__.__name__
        self._ports = options
        labels: list[str] = []
        label_to_device: dict[str, str] = {}
        device_to_label: dict[str, str] = {}
        for option in options:
            label = option.label
            if label in label_to_device:
                continue
            label_to_device[label] = option.device
            labels.append(label)
            device_to_label.setdefault(option.device, label)
        if previous and previous in device_to_label:
            target = previous
        elif previous:
            target = previous
        else:
            target = choose_default_port(options, self.preferred_port)
        if target and target not in device_to_label:
            label = "%s（未列出）" % target
            labels.append(label)
            label_to_device[label] = target
            device_to_label[target] = label
        self._port_labels = label_to_device
        self._label_by_device = device_to_label
        self.port_combo.blockSignals(True)
        self.port_combo.clear()
        for label in labels:
            self.port_combo.addItem(label, label_to_device[label])
        if target and target in device_to_label:
            self.port_combo.setCurrentText(device_to_label[target])
        self.port_combo.blockSignals(False)
        if error:
            self._notice("Could not list serial ports: %s" % error, "fail")
            self._notice("You can still pass --port COMx, then click Refresh, Connect or Recover UI.", "info")

    def _selected_port(self) -> str:
        data = self.port_combo.currentData()
        if data:
            return str(data)
        label = self.port_combo.currentText().strip()
        if label in self._port_labels:
            return self._port_labels[label]
        return label.replace("（未列出）", "").strip()

    def _selected_baud(self) -> int:
        text = self.baud_combo.currentText().strip()
        try:
            return int(text) if text else DEFAULT_BAUD
        except ValueError:
            return 0

    # ------------------------------------------------------------- status/sync
    def _status_view(self) -> tuple[str, str, str]:
        state = self.controller.state
        if self._closing:
            return "正在关闭 · 正在释放串口", "正在恢复固件界面，请稍候…", "warn"
        if state == CONNECTING:
            port = self.controller.port or self._selected_port() or "所选串口"
            baud = self.controller.baud or self._selected_baud() or DEFAULT_BAUD
            return "正在连接 · 加载 RAM 桥接", "正在打开 %s @ %s 波特率  ·  上传桥接程序…" % (port, baud), "warn"
        if state == DISCONNECTING:
            return "正在断开 · 恢复界面", "正在释放按键、退出桥接并软重启…", "warn"
        if state == RECOVERING:
            return "正在恢复 · 等待界面", "正在执行 Ctrl-C / Ctrl-D 恢复…", "warn"
        if state == ACTIVE:
            port = self.controller.port or "-"
            baud = self.controller.baud or self._selected_baud()
            rtt = "RTT %s ms" % self.controller.rtt_ms if self.controller.rtt_ms is not None else "RTT -- ms"
            return "已连接 · 桥接运行中", "%s @ %s 波特率  ·  %s" % (port, baud, rtt), "ok"
        if self._last_state_level == "fail":
            return "已断开 · 需要处理", "串口已释放  ·  查看发送日志  ·  然后点击“连接”重试", "bad"
        if self._last_state_level in ("ok", "success"):
            return "已断开 · 界面已恢复", "串口已释放且可用  ·  再次点击“连接”即可开始", "ok"
        return "未连接", "选择串口并点击“连接”", "idle"

    def _update_status(self, force: bool = False) -> None:
        main, sub, palette_name = self._status_view()
        sig = (main, sub, palette_name, self.controller.rtt_ms)
        if not force and sig == self._shown_status:
            return
        self._shown_status = sig
        self.status_pill.setProperty("tone", palette_name)
        self.status_main.setText(main)
        self.status_sub.setText(sub)

    def _held_text(self) -> str | None:
        if self.controller.held_role is not None:
            return self.controller.held_role
        if self.controller.held_key is not None:
            return "KEY%d" % self.controller.held_key
        return None

    def _sync_controls(self) -> None:
        if self._closed:
            return
        state = self.controller.state
        closing = self._closing
        idle = state == DISCONNECTED and not closing
        self._update_status()
        self.btn_connect.setEnabled(idle)
        self.btn_disconnect.setEnabled(state in (CONNECTING, ACTIVE) and not closing)
        self.btn_disconnect.setText("取消" if state == CONNECTING else "断开")
        self.btn_recover.setEnabled(idle)
        self.btn_reset.setEnabled(idle)
        self.btn_refresh.setEnabled(idle)
        self.port_combo.setEnabled(idle)
        self.baud_combo.setEnabled(idle)
        self.btn_mode_tap.setEnabled(not closing)
        self.btn_mode_hold.setEnabled(not closing)
        self.btn_mode_tap.setChecked(self.mode == "tap")
        self.btn_mode_hold.setChecked(self.mode == "hold")
        self.btn_release.setEnabled(state == ACTIVE and not closing)
        held = self._held_text()
        text = "已按住：%s" % held if held else "已按住：无"
        if self.held_label.text() != text:
            self.held_label.setText(text)
        if hasattr(self, "keypad"):
            now = time.monotonic()
            for key, deadline in list(self._flash_deadlines.items()):
                if now >= deadline:
                    self._flash_deadlines.pop(key, None)
            self.keypad.update()

    # --------------------------------------------------------------- hints/logs
    def _default_hint(self) -> str:
        if self._closing:
            return "正在关闭 — 正在释放按住的按键、停止桥接并恢复固件界面…"
        shortcuts = (
            "快捷键：0–9 数字、方向键、PgUp/PgDn 翻页、Enter 确定、Esc 返回\n"
            "Backspace DEL、S/A/C/X = Shift/Alpha/AC/EXE"
        )
        if self.mode == "hold":
            return "按住模式 · 按住按键或快捷键，松开发送抬起；“全部释放”发送 R。\n" + shortcuts
        return "点按模式 · 点击按键或按快捷键，发送按下 + 抬起。\n" + shortcuts

    def _set_hint(self, text: str, tone: str = "muted") -> None:
        # The tone is visible feedback: recovery may print raw-REPL tracebacks
        # while disconnecting, but a final OK state must clear that warning.
        self.hint_label.setProperty("tone", tone or "muted")
        self.hint_label.setText(text)
        self.hint_label.setToolTip(text)

    def tile_hint(self, tile: layout.Tile) -> str:
        role = self._role_by_key.get(tile.key)
        hold = self.mode == "hold"
        parts = [tile.key_name]
        if role:
            parts.append(role)
            hotkey = layout.HOTKEY_BY_ROLE.get(role)
            if hotkey:
                parts.append("快捷键 %s" % hotkey)
            if hold:
                action = "按住发送 D %s；松开发送 U %s" % (role, role)
            else:
                action = "点按或按键发送 D + U %s（绑定按键）" % role
            return "  ·  ".join(parts) + "   —   " + action
        legend = tile.primary or tile.caption
        if legend:
            parts.append(legend)
        parts.append("未绑定（role=None）— 仍可点击")
        if hold:
            action = "按住发送 K 按下，松开 K 抬起；固件回传 HOME_KEY_IGNORED，不会触发界面动作"
        else:
            action = "点按或按键仍会发送 K 按下 + 抬起；固件回传 HOME_KEY_IGNORED，不会触发界面动作"
        return "  ·  ".join(parts) + "   —   " + action

    def tile_accessible_name(self, tile: layout.Tile) -> str:
        legend = tile.primary or tile.caption
        if legend is None or _cjk(legend):
            captions = {"KEY7": "菜单", "KEY8": "上一页", "KEY9": "返回", "KEY10": "确定",
                        "KEY13": "设置", "KEY14": "下一页"}
            legend = captions.get(tile.key_name, legend or "空白键")
        role = self._role_by_key.get(tile.key)
        if role:
            return "%s %s — 绑定按键 %s，可点击" % (tile.key_name, legend, role)
        return "%s %s — 未绑定的物理按键，仍可点击；通过 K 按下和抬起发送" % (tile.key_name, legend)

    def tile_tooltip(self, tile: layout.Tile) -> str:
        role = self._role_by_key.get(tile.key)
        if role:
            return "%s\n绑定角色：%s\n%s" % (tile.key_name, role, self.tile_hint(tile))
        return "%s\n固件角色：无（未绑定）\n%s\n发送 K 按下/抬起 KEY%d；固件回传 HOME_KEY_IGNORED（符合预期）。" % (
            tile.key_name, self.tile_hint(tile), tile.key)

    def _set_hovered_tile(self, tile: layout.Tile | None) -> None:
        self._hovered_key = tile.key if tile is not None else None
        if self._closing:
            return
        if tile is None:
            self._set_hint(self._default_hint(), "muted")
            return
        role = self._role_by_key.get(tile.key)
        self._set_hint(self.tile_hint(tile), "active" if role else "unbound")

    def _append_to_text(self, widget: QPlainTextEdit, text: str, tag: str) -> None:
        if self._closed:
            return
        bar = widget.verticalScrollBar()
        at_bottom = bar.value() >= bar.maximum() - 2
        widget.appendPlainText(text)
        if at_bottom:
            bar.setValue(bar.maximum())
        if self.controller.state == ACTIVE and tag in ("send_ok", "send_tx", "send_fail", "dev_ui", "dev_ignored"):
            self.keypad.update()

    def _append_system(self, message: str, level: str = "info") -> None:
        tag = {"ok": "state_ok", "fail": "state_fail"}.get(level, "state_info")
        self._append_to_text(self.send_log, "%s  %s" % (self._now(), message), tag)

    def _notice(self, message: str, level: str = "info") -> None:
        tag = {"fail": "send_fail", "warn": "send_warn"}.get(level, "send_info")
        self._append_to_text(self.send_log, "%s  %s" % (self._now(), message), tag)

    def _on_controller_event(self, event: Event) -> None:
        if self._closed:
            return
        data = event.data or {}
        ts = self._now()
        if event.kind == "device":
            level = data.get("level", "info")
            tag = {"info": "dev_info", "marker": "dev_marker", "ui": "dev_ui", "error": "dev_error", "ignored": "dev_ignored"}.get(level, "dev_info")
            self._append_to_text(self.board_log, "%s  %s" % (ts, event.text), tag)
            if level == "ignored":
                match = re.search(r"key=(KEY\d+)", event.text)
                keyname = match.group(1) if match else "this key"
                self._notice("UNBOUND  %s was delivered to the firmware with role=None; firmware echoed HOME_KEY_IGNORED. No UI_KEY and no UI action (expected)." % keyname, "warn")
                self._set_hint("未绑定  ·  %s 已发送到固件；固件回传 HOME_KEY_IGNORED，未执行界面动作（符合预期）。" % keyname, "unbound")
            elif level == "error":
                self._set_hint("固件错误 — 请查看开发板输出 / 发送日志了解详情。", "error")
        elif event.kind == "send":
            level = data.get("level", "info")
            tag = {"tx": "send_tx", "ok": "send_ok", "fail": "send_fail", "info": "send_info"}.get(level, "send_info")
            self._append_to_text(self.send_log, "%s  %s" % (ts, event.text), tag)
            if event.text.startswith("ACK") and "UNBOUND" in event.text and " OK " in event.text:
                self._set_hint("桥接已确认未绑定路径 — 正在等待固件回传 HOME_KEY_IGNORED；不会触发界面动作。", "unbound")
            elif level == "fail":
                self._set_hint("操作报告失败 — 请查看发送日志了解原因和重试指引。", "error")
        elif event.kind == "state":
            level = data.get("level", "info")
            self._last_state_level = level
            self._last_state_text = event.text
            if level in ("ok", "success"):
                tag = "state_ok"
                # A recovered session is a clean slate. In particular, raw-REPL
                # tracebacks seen during Ctrl-C/hard-reset must not leave the hint
                # saying "Firmware error" after HOME_INTERACTIVE / UI RESTORED.
                self._set_hint(self._default_hint(), "muted")
            elif level == "fail":
                tag = "state_fail"
                self._set_hint("连接或恢复需要处理 — 请查看发送日志中的重试指引。", "error")
            else:
                tag = "state_info"
            self._append_to_text(self.send_log, "%s  [state]  %s" % (ts, event.text), tag)

    def _on_clear_board(self) -> None:
        self.board_log.clear()
        self.setFocus()

    def _on_clear_send(self) -> None:
        self.send_log.clear()
        self.setFocus()

    # ---------------------------------------------------------- toolbar actions
    def _on_combo_activated(self, index: int = 0) -> None:
        self.setFocus()

    def _on_refresh(self) -> None:
        if self._closing:
            return
        self.setFocus()
        self.refresh_ports(keep_selection=True)
        self._sync_controls()

    def _on_connect(self) -> None:
        if self._closing:
            return
        self.setFocus()
        port = self._selected_port()
        baud = self._selected_baud()
        if not port:
            self._notice("Select a serial port first, then click Connect.", "fail")
            return
        if baud <= 0:
            self._notice("Invalid baud rate: %r. Pick a value from the BAUD list." % self.baud_combo.currentText(), "fail")
            return
        self.controller.connect(port, baud)
        self._sync_controls()

    def _on_disconnect(self) -> None:
        if self._closing:
            return
        self.setFocus()
        self._pointer_held_key = None
        self._hotkey_held_key = None
        self._keys_down.clear()
        self.controller.disconnect()
        self._sync_controls()

    def _on_recover(self) -> None:
        if self._closing:
            return
        self.setFocus()
        port = self._selected_port()
        baud = self._selected_baud()
        if baud <= 0:
            self._notice("Invalid baud rate: %r." % self.baud_combo.currentText(), "fail")
            return
        self._pointer_held_key = None
        self._hotkey_held_key = None
        self._keys_down.clear()
        self.controller.recover(port, baud)
        self._sync_controls()

    def _on_hard_reset(self) -> None:
        if self._closing:
            return
        self.setFocus()
        port = self._selected_port()
        baud = self._selected_baud()
        if baud <= 0:
            self._notice("Invalid baud rate: %r." % self.baud_combo.currentText(), "fail")
            return
        self._pointer_held_key = None
        self._hotkey_held_key = None
        self._keys_down.clear()
        self.controller.hard_reset(port, baud)
        self._sync_controls()

    def _on_mode_click(self, mode: str) -> None:
        if self._closing:
            return
        self.setFocus()
        self.set_mode(mode)

    def set_mode(self, mode: str) -> None:
        if mode not in ("tap", "hold"):
            raise ValueError("mode must be 'tap' or 'hold'")
        if self._closing or mode == self.mode:
            if not self._closing:
                self._sync_controls()
            return
        if self.mode == "hold" and (self.controller.held_role is not None or self.controller.held_key is not None) and self.controller.state == ACTIVE:
            self.controller.release_all()
        self.mode = mode
        self._pointer_held_key = None
        self._hotkey_held_key = None
        self._keys_down.clear()
        self._flash_deadlines.clear()
        self._sync_controls()
        if self._hovered_key is None:
            self._set_hint(self._default_hint(), "muted")
        else:
            tile = layout.TILES_BY_KEY.get(self._hovered_key)
            if tile is not None:
                self._set_hovered_tile(tile)

    def _on_release_all(self) -> None:
        if self._closing:
            return
        self.setFocus()
        if self.controller.state != ACTIVE:
            self._notice("Release all ignored: the bridge is not connected.", "fail")
            return
        self._pointer_held_key = None
        self._hotkey_held_key = None
        self._keys_down.clear()
        self.controller.release_all()
        self._sync_controls()

    # --------------------------------------------------------------- gestures
    def _is_tile_flashing(self, key: int) -> bool:
        deadline = self._flash_deadlines.get(key)
        if deadline is None:
            return False
        if time.monotonic() >= deadline:
            self._flash_deadlines.pop(key, None)
            return False
        return True

    def _is_tile_held(self, key: int) -> bool:
        if self.controller.held_role is not None and self._role_by_key.get(key) == self.controller.held_role:
            return True
        return self.controller.held_key == key

    def _flash(self, key: int) -> None:
        self._flash_deadlines[key] = time.monotonic() + 0.13
        self.keypad.update()

    def _tile_label(self, tile: layout.Tile, role: str | None) -> str:
        if role:
            return "%s (%s)" % (role, tile.key_name)
        return "%s (%s, UNBOUND)" % (tile.key_name, tile.primary or tile.caption or "blank")

    def _send_tile_tap(self, tile: layout.Tile) -> bool:
        if self._closing:
            return False
        key = tile.key
        role = self._role_by_key.get(key)
        if self.controller.state != ACTIVE:
            self._notice("%s not sent: not connected. Select a port and click Connect first." % self._tile_label(tile, role), "fail")
            self._set_hint("尚未连接 — 请先选择串口并点击“连接”，再发送按键。", "error")
            return False
        if role is not None:
            ok = self.controller.tap(role)
            if ok:
                self._flash(key)
                self._set_hint("已发送 %s 按下 + 抬起（D/U 角色路径）。正在等待 ACK 与固件界面回显…" % self._tile_label(tile, role), "active")
            else:
                self._set_hint("按键 %s 未发送 — 请查看发送日志了解原因。" % self._tile_label(tile, role), "error")
        else:
            ok = self.controller.tap_key(key)
            if ok:
                self._flash(key)
                self._set_hint("未绑定 %s  ·  已通过 K 按下 + 抬起发送到固件（role=None）。固件回传 HOME_KEY_IGNORED；不会触发界面动作（符合预期）。" % tile.key_name, "unbound")
            else:
                self._set_hint("按键 %s 未发送 — 请查看发送日志了解原因。" % self._tile_label(tile, role), "error")
        self._sync_controls()
        return ok

    def _begin_hold_tile(self, tile: layout.Tile, source: str) -> bool:
        if self._closing:
            return False
        key = tile.key
        role = self._role_by_key.get(key)
        if self.controller.state != ACTIVE:
            self._notice("%s not held: not connected. Select a port and click Connect first." % self._tile_label(tile, role), "fail")
            self._set_hint("尚未连接 — 请先选择串口并点击“连接”，再发送按键。", "error")
            return False
        if role is not None:
            ok = self.controller.hold_down(role)
            if ok:
                self._set_hint("正在按住 %s（发送 D %s）。松开将发送 U %s。" % (self._tile_label(tile, role), role, role), "active")
        else:
            ok = self.controller.hold_key_down(key)
            if ok:
                self._set_hint("未绑定 %s 已通过 K 按下按住（role=None）。松开将发送 K 抬起；固件回传 HOME_KEY_IGNORED，不会触发界面动作。" % tile.key_name, "unbound")
        if ok:
            if source == "pointer":
                self._pointer_held_key = key
            else:
                self._hotkey_held_key = key
        else:
            self._set_hint("已忽略对 %s 的按住 — 请查看发送日志了解原因。" % self._tile_label(tile, role), "error")
        self._sync_controls()
        return ok

    def _on_tile_pressed(self, tile: layout.Tile, source: str) -> None:
        if self._closing:
            return
        if self.mode == "tap":
            self._send_tile_tap(tile)
        else:
            self._begin_hold_tile(tile, source)

    def _on_tile_released(self, tile: layout.Tile, source: str) -> None:
        if self._closing:
            return
        if source == "pointer":
            key = self._pointer_held_key
            self._pointer_held_key = None
        else:
            key = self._hotkey_held_key
            self._hotkey_held_key = None
        self._end_local_hold(key)

    def _end_local_hold(self, key: int | None) -> None:
        if key is None:
            return
        if self._closing or self._closed:
            return
        role = self._role_by_key.get(key)
        if self.controller.state == ACTIVE and self.mode == "hold":
            held_matches = (role is not None and self.controller.held_role == role) or (role is None and self.controller.held_key == key)
            if held_matches:
                self.controller.hold_up()
        self._sync_controls()

    def _release_local_holds(self) -> None:
        """Never leave the board believing a key is held after focus loss."""
        if self._closing or self._closed:
            return
        self._pointer_held_key = None
        self._hotkey_held_key = None
        self._keys_down.clear()
        if self.controller.state == ACTIVE and (self.controller.held_role is not None or self.controller.held_key is not None):
            self.controller.release_all()
        self._sync_controls()

    def _on_focus_out(self) -> None:
        self._release_local_holds()

    # --------------------------------------------------------------- shortcuts
    def _hotkeys_allowed(self, watched=None) -> bool:
        if self._closing or self._closed:
            return False
        application = QApplication.instance()
        if application is None or application.activePopupWidget() is not None:
            return False
        widget = application.focusWidget()
        if widget is None:
            widget = watched
        if widget is None:
            return True
        if widget is not self and (not hasattr(widget, "window") or widget.window() is not self):
            return False
        if isinstance(widget, (QLineEdit, QPlainTextEdit, QTextEdit, QAbstractSpinBox, QAbstractItemView, QComboBox)):
            return False
        return True

    def _qt_event_role(self, event) -> str | None:
        if event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier):
            return None
        keysym = QT_HOTKEYS.get(event.key())
        if keysym is None:
            return None
        role = layout.role_for_hotkey(keysym)
        if role is None or role not in self._role_by_key.values():
            return None
        return role

    def _on_key_press_event(self, event) -> bool:
        role = self._qt_event_role(event)
        if role is None:
            return False
        if event.isAutoRepeat() or role in self._keys_down:
            return True
        self._keys_down.add(role)
        key = self.catalog.by_role[role].key
        tile = layout.TILES_BY_KEY[key]
        if self.mode == "tap":
            self._send_tile_tap(tile)
        else:
            # Synthetic tiles are never used here: a hotkey only exists for a
            # bound role, so pointer/hotkey local tracking stays consistent.
            ok = self._begin_hold_tile(tile, "hotkey")
            if not ok:
                self._keys_down.discard(role)
        return True

    def _on_key_release_event(self, event) -> bool:
        role = self._qt_event_role(event)
        if role is None:
            return False
        self._keys_down.discard(role)
        if not self._closing and self.mode == "hold":
            key = self.catalog.by_role[role].key
            if self._hotkey_held_key == key:
                self._hotkey_held_key = None
                self._end_local_hold(key)
        return True

    def eventFilter(self, watched, event) -> bool:
        etype = event.type()
        if etype == QEvent.Type.ApplicationDeactivate:
            self._release_local_holds()
            return False
        if etype in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            if watched is self or (hasattr(watched, "window") and watched.window() is self):
                if not self._hotkeys_allowed(watched):
                    return False
                if etype == QEvent.Type.KeyPress:
                    return self._on_key_press_event(event)
                return self._on_key_release_event(event)
        return super().eventFilter(watched, event)

    def _on_app_focus_changed(self, old, new) -> None:
        if new is None and old is not None and not self._closed and not self._closing:
            self._release_local_holds()

    # ------------------------------------------------------------ tick & close
    def _pump(self) -> None:
        if self._closed:
            return
        if self._closing:
            try:
                self.controller.tick()
            except Exception as exc:
                self._last_state_level = "fail"
                self._last_state_text = repr(exc)
            self._sync_controls()
            if self._closed:
                return
            if self.controller.state == DISCONNECTED:
                self._finish_close()
                return
            if self._close_deadline is not None and time.monotonic() >= self._close_deadline:
                self._notice("Close deadline reached; force-closing the serial port. The bridge watchdog restores the UI.", "fail")
                try:
                    self.controller.force_close()
                except Exception:
                    pass
                self._finish_close()
            return
        try:
            self.controller.tick()
        except Exception as exc:
            self._notice("Internal error while polling the serial controller: %r" % (exc,), "fail")
            try:
                self.controller.force_close()
            except Exception:
                pass
        self._sync_controls()

    def _on_close(self) -> None:
        if self._closed or self._closing:
            return
        self._closing = True
        self._pointer_held_key = None
        self._hotkey_held_key = None
        self._keys_down.clear()
        state = self.controller.state
        if state == DISCONNECTED:
            self._finish_close()
            return
        try:
            if state in (ACTIVE, CONNECTING):
                self.controller.disconnect()
        except Exception:
            pass
        self._close_deadline = time.monotonic() + CLOSE_GRACE_SECONDS
        self._set_hint(self._default_hint(), "muted")
        self._sync_controls()

    def _finish_close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._closing = True
        try:
            self._tick_timer.stop()
        except Exception:
            pass
        application = QApplication.instance()
        if application is not None:
            try:
                application.removeEventFilter(self)
            except Exception:
                pass
            try:
                application.focusChanged.disconnect(self._on_app_focus_changed)
            except Exception:
                pass
        try:
            self.controller.force_close()
        except Exception:
            pass
        if not self._in_close_event:
            try:
                self.close()
            except Exception:
                pass
        if application is not None:
            application.quit()

    def closeEvent(self, event) -> None:
        if self._closed:
            event.accept()
            return
        self._in_close_event = True
        try:
            self._on_close()
        finally:
            self._in_close_event = False
        if self._closed:
            event.accept()
        else:
            event.ignore()

    def _center_window(self) -> None:
        """Center the realized window, including its native frame, on its screen.

        Call this after show(): before the window is realized on Windows its
        geometry still reports Qt's placeholder size, not the laid-out dialog.
        """
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        frame = self.frameGeometry()
        frame.moveCenter(available.center())
        self.move(frame.topLeft())

    def run(self) -> int:
        application = QApplication.instance()
        if application is None:
            raise RuntimeError("Create a QApplication before run()")
        self.show()
        self._center_window()
        self._tick_timer.start()
        try:
            return int(application.exec())
        finally:
            self._tick_timer.stop()
            if not self._closed:
                self._closed = True
                try:
                    application.removeEventFilter(self)
                except Exception:
                    pass
                try:
                    self.controller.force_close()
                except Exception:
                    pass


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="board_keys", description="EspCalc PySide6 serial key console (RAM-only bridge).")
    parser.add_argument("--port", default=DEFAULT_PORT, help="preferred serial port (default: %(default)s)")
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUD, help="serial baud rate (default: %(default)s)")
    parser.add_argument("--list-ports", action="store_true", help="list serial ports and exit without opening anything")
    parser.add_argument("--scale", type=float, default=None, help="keypad scale override (default %.2f)" % layout.DEFAULT_SCALE)
    args = parser.parse_args(argv)
    if args.list_ports:
        try:
            ports = list_serial_ports()
        except PortListingError as exc:
            print("board_keys: %s" % exc)
            return 2
        if not ports:
            print("No serial ports reported.")
        for option in ports:
            print("%-8s  %s" % (option.label.split(" — ")[0], option.description or option.label))
            if option.hwid:
                print("          %s" % option.hwid)
        return 0
    try:
        catalog = load_catalog()
    except CatalogError as exc:
        print("board_keys: cannot read firmware key roles: %s" % exc)
        return 2
    application = QApplication.instance() or QApplication(sys.argv[:1])
    window = BoardKeysApp(catalog=catalog, preferred_port=args.port, initial_baud=args.baud,
                          scale=args.scale if args.scale is not None else layout.DEFAULT_SCALE)
    window.run()
    return 0
