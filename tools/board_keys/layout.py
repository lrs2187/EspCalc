"""Reference keypad geometry and keyboard shortcuts (pure stdlib, no Tk).

The coordinates below use the 688 x 811 reference image pixel space.  The Tk
view scales them uniformly; tests can reason about the layout without a display.
Geometry and legends follow docs/assets/keyboard-pcb-layout.png and the ALPHA
Figma legends in docs/design/keymap.md.  Which tiles are enabled is NEVER
decided here: the GUI derives that from core.keyboard.KEY_ROLES via catalog.py.
"""
from __future__ import annotations

from dataclasses import dataclass

REF_WIDTH = 688
REF_HEIGHT = 811
DEFAULT_SCALE = 0.82


@dataclass(frozen=True)
class Tile:
    """One physical key: geometry in reference pixels and its printed legend."""

    key: int
    x: int
    y: int
    w: int
    h: int
    radius: int = 15
    caption: str | None = None       # small legend printed above the key
    primary: str | None = None       # large printed glyph / word
    icon: str | None = None          # vector icon drawn instead of primary
    pill: str | None = None          # "top" / "bottom" halves of the tall scroll key

    @property
    def key_name(self) -> str:
        return "KEY%d" % self.key

    @property
    def role_key(self) -> str:
        return "KEY%d" % self.key

    def contains(self, ref_x: float, ref_y: float) -> bool:
        return self.x <= ref_x < self.x + self.w and self.y <= ref_y < self.y + self.h


def _main_rows() -> list[Tile]:
    cols_x = (60, 179, 297, 416, 534)
    cols_w = (80, 79, 80, 79, 80)
    rows_y = (435, 522, 609, 696)
    # (primary, caption) for KEY33..KEY52 in physical order.
    legends = (
        ("7", "中英"), ("8", "ABC"), ("9", "DEF"), ("DEL", None), ("AC", None),
        ("4", "GHI"), ("5", "JKL"), ("6", "MNO"), ("×", "%"), ("÷", "Abs"),
        ("1", "PQRS"), ("2", "TUV"), ("3", "WXYZ"), ("+", None), ("−", None),
        ("0", "π  X"), (".", "∠  Y"), (None, "i  Z"), (None, None), ("EXE", "≈"),
    )
    tiles: list[Tile] = []
    for index, (primary, caption) in enumerate(legends):
        row, col = divmod(index, 5)
        tiles.append(Tile(
            key=33 + index, x=cols_x[col], y=rows_y[row], w=cols_w[col], h=64,
            radius=16, primary=primary, caption=caption,
        ))
    return tiles


def _build_tiles() -> tuple[Tile, ...]:
    tiles: list[Tile] = []
    # Top system row (row 0 of the 9 x 6 switch matrix).
    tiles += [
        Tile(3, 68, 40, 64, 48, icon="shift", caption="SHIFT"),
        Tile(4, 163, 40, 64, 48, icon="alpha", caption="ALPHA"),
        Tile(5, 305, 40, 64, 48, icon="up"),
        Tile(7, 447, 40, 64, 48, icon="menu", caption="菜单"),
        # Tall right-hand pill: page-up (KEY8) on top, page-down (KEY14) below.
        Tile(8, 542, 40, 64, 80, radius=16, icon="double_up", pill="top"),
        Tile(14, 542, 120, 64, 80, radius=16, icon="double_down", pill="bottom"),
    ]
    # Interleaved left/right arrows (row 0, cols 3 and 4 on the PCB).
    tiles += [
        Tile(6, 368, 96, 64, 48, icon="right"),
        Tile(11, 242, 96, 64, 48, icon="left"),
    ]
    # Second system row.
    tiles += [
        Tile(9, 68, 151, 64, 48, icon="back", caption="返回"),
        Tile(10, 163, 151, 64, 48, icon="ok", caption="确定"),
        Tile(12, 305, 151, 64, 48, icon="down"),
        Tile(13, 447, 151, 64, 48, icon="gear", caption="设置"),
    ]
    # Three rows of six symbol keys with no printed legend.
    for row in range(3):
        for col, x in enumerate((68, 163, 258, 353, 447, 542)):
            tiles.append(Tile(15 + row * 6 + col, x, 222 + row * 71, 64, 48))
    tiles += _main_rows()
    tiles.sort(key=lambda tile: tile.key)
    return tuple(tiles)


TILES: tuple[Tile, ...] = _build_tiles()
TILES_BY_KEY: dict[int, Tile] = {tile.key: tile for tile in TILES}

# Host keyboard shortcuts.  Keys are logical keysyms (normalised; single letters
# are lower-case so Shift+S still reaches the SHIFT key).  Every firmware role
# has at least one shortcut; roles not listed here would stay click-only.
HOTKEYS: dict[str, str] = {
    "0": "digit0", "1": "digit1", "2": "digit2", "3": "digit3", "4": "digit4",
    "5": "digit5", "6": "digit6", "7": "digit7", "8": "digit8", "9": "digit9",
    "Up": "up", "Down": "down", "Left": "left", "Right": "right",
    "PageUp": "page_up", "PageDown": "page_down",
    "Return": "ok", "KP_Enter": "ok", "Escape": "back", "BackSpace": "del",
    "s": "shift", "a": "alpha", "c": "ac", "x": "exe",
}
HOTKEY_BY_ROLE: dict[str, str] = {}
for _keysym, _role in HOTKEYS.items():
    if _role not in HOTKEY_BY_ROLE:
        HOTKEY_BY_ROLE[_role] = "Enter" if _keysym in ("Return", "KP_Enter") else _keysym
HOTKEY_BY_ROLE = HOTKEY_BY_ROLE


def normalize_keysym(keysym: str) -> str:
    """Return a HOTKEYS lookup key for a key name (1, a, Up, Return...)."""
    if len(keysym) == 1:
        return keysym.lower()
    return keysym


def role_for_hotkey(keysym: str) -> str | None:
    return HOTKEYS.get(normalize_keysym(keysym))


def hit_test(ref_x: float, ref_y: float) -> Tile | None:
    """Return the tile under a point expressed in reference-image pixels."""
    for tile in TILES:
        if tile.contains(ref_x, ref_y):
            return tile
    return None


def scaled_size(scale: float = DEFAULT_SCALE) -> tuple[int, int]:
    return int(round(REF_WIDTH * scale)), int(round(REF_HEIGHT * scale))


def describe_tile(tile: Tile, role: str | None, *, hold: bool = False) -> str:
    """Human-readable hint for the hover/footer strip."""
    parts = [tile.key_name]
    if role:
        parts.append(role)
        hotkey = HOTKEY_BY_ROLE.get(role)
        if hotkey:
            parts.append("hotkey %s" % hotkey)
        if hold:
            action = "hold sends D %s; release sends U %s" % (role, role)
        else:
            action = "tap or press sends D + U %s (bound key)" % role
        return "  ·  ".join(parts) + "   —   " + action
    legend = tile.primary or tile.caption
    if legend:
        parts.append(legend)
    parts.append("UNBOUND (role=None) — still clickable")
    if hold:
        action = "hold sends K down, release sends K up; firmware echoes HOME_KEY_IGNORED, no UI action"
    else:
        action = "tap or press still sends K down + up; firmware echoes HOME_KEY_IGNORED, no UI action"
    return "  ·  ".join(parts) + "   —   " + action
