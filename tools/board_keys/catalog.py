"""Read the supported key roles from the firmware source (single source of truth).

The GUI never hard-codes its clickable role list: it imports src/core/keyboard.py
as a throw-away module and derives role -> KEYn/cell from KEY_ROLES + matrix_key().
"""
from __future__ import annotations

from dataclasses import dataclass
import importlib.util
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
KEYBOARD_SOURCE = REPO_ROOT / "src" / "core" / "keyboard.py"


class CatalogError(RuntimeError):
    """src/core/keyboard.py could not be loaded or is inconsistent."""


@dataclass(frozen=True)
class KeySpec:
    key: int
    cell: int
    role: str

    @property
    def key_name(self) -> str:
        return "KEY%d" % self.key


@dataclass(frozen=True)
class PhysicalKey:
    """One populated position of the 9x6 key matrix (bound or unbound)."""
    key: int
    cell: int
    role: str | None = None

    @property
    def key_name(self) -> str:
        return "KEY%d" % self.key

    @property
    def bound(self) -> bool:
        return self.role is not None


@dataclass(frozen=True)
class Catalog:
    specs: tuple[KeySpec, ...]
    source: Path
    physical: tuple[PhysicalKey, ...] = ()

    @property
    def roles(self) -> tuple[str, ...]:
        return tuple(spec.role for spec in self.specs)

    @property
    def by_role(self) -> dict[str, KeySpec]:
        return {spec.role: spec for spec in self.specs}

    @property
    def by_key(self) -> dict[int, KeySpec]:
        return {spec.key: spec for spec in self.specs}

    @property
    def expected_keymap(self) -> dict[str, str]:
        return {spec.key_name: spec.role for spec in self.specs}

    @property
    def expected_keymap_text(self) -> str:
        return ",".join("%s:%s" % (spec.key_name, spec.role) for spec in self.specs)

    @property
    def physical_by_key(self) -> dict[int, PhysicalKey]:
        return {item.key: item for item in self.physical}

    @property
    def expected_physical(self) -> dict[int, int]:
        return {item.key: item.cell for item in self.physical}

    @property
    def expected_physical_text(self) -> str:
        return ",".join("%s:%d" % (item.key_name, item.cell) for item in self.physical)

    @property
    def unbound(self) -> tuple[PhysicalKey, ...]:
        return tuple(item for item in self.physical if item.role is None)


def load_keyboard_module(path: Path = KEYBOARD_SOURCE):
    """Import the firmware keyboard module without touching sys.modules."""
    path = Path(path)
    spec = importlib.util.spec_from_file_location("_board_keys_firmware_keyboard", path)
    if spec is None or spec.loader is None:
        raise CatalogError("cannot load firmware keyboard module from %s" % path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:
        sys.modules.pop(spec.name, None)
        raise CatalogError("failed to load %s: %s: %s" % (path, type(exc).__name__, exc)) from exc
    finally:
        sys.modules.pop(spec.name, None)
    return module


def catalog_from_module(module, source: Path = KEYBOARD_SOURCE) -> Catalog:
    try:
        key_roles = module.KEY_ROLES
        matrix_key = module.matrix_key
        rows = len(module.ROWS)
        cols = len(module.COLS)
    except AttributeError as exc:
        raise CatalogError("firmware keyboard module lacks %s" % exc) from None
    if not isinstance(key_roles, dict) or not key_roles:
        raise CatalogError("KEY_ROLES is missing or empty")
    cells_for_key: dict[int, int] = {}
    for cell in range(rows * cols):
        key = matrix_key(cell)
        if key is None:
            continue
        if key in cells_for_key:
            raise CatalogError("KEY%d maps to more than one matrix cell" % key)
        cells_for_key[key] = cell
    specs: list[KeySpec] = []
    roles_seen: set[str] = set()
    for key in sorted(key_roles):
        role = key_roles[key]
        if not isinstance(role, str) or not role:
            raise CatalogError("KEY%s has an invalid role %r" % (key, role))
        if role in roles_seen:
            raise CatalogError("duplicate role %r in KEY_ROLES" % role)
        if not isinstance(key, int) or key not in cells_for_key:
            raise CatalogError("KEY%s has a role but no matrix cell" % key)
        roles_seen.add(role)
        specs.append(KeySpec(key=int(key), cell=int(cells_for_key[key]), role=role))
    physical = tuple(
        PhysicalKey(key=key, cell=cells_for_key[key], role=key_roles.get(key))
        for key in sorted(cells_for_key)
    )
    return Catalog(specs=tuple(sorted(specs, key=lambda spec: spec.key)), source=Path(source),
                   physical=physical)


def load_catalog(path: Path = KEYBOARD_SOURCE) -> Catalog:
    path = Path(path)
    return catalog_from_module(load_keyboard_module(path), source=path)
