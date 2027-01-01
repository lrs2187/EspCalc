r"""manifest.json parsing for EspCalc quick apps (API version 1).

A quick app lives in /sd/apps/<directory>/ and ships a manifest.json plus
a Python entry module.  The manifest is deliberately tiny:

    {
      "id": "clock",
      "name": "\u65f6\u949f",
      "version": "1.0.0",
      "entry": "main.py",
      "api": 1,
      "icon": "\\uF2DD"
    }

"icon" is a Fluent System Icons codepoint, written either as a JSON
\uXXXX escape (which json.loads turns into one character), as the six
character text \\uXXXX, or as an integer.  Only the Basic Multilingual
Plane Private Use Area (U+E000..U+F8FF) can be written as \uXXXX and is
accepted here; the default is the Fluent "apps" icon.
"""
import json

QUICKAPP_API_VERSION = 1
DEFAULT_ICON = 0xF133  # FluentSystemIcons apps_20_regular
MANIFEST_NAME = "manifest.json"
MAX_MANIFEST_BYTES = 8192
ICON_MIN = 0xE000
ICON_MAX = 0xF8FF
_ID_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789_-"
_HEX_CHARS = "0123456789abcdefABCDEF"


class ManifestError(ValueError):
    """Raised when a manifest.json cannot be accepted by the host."""


class QuickAppManifest:
    """Validated, immutable description of one quick app."""

    __slots__ = ("id", "name", "version", "entry", "api", "icon", "directory")

    def __init__(self, id, name, version, entry, api, icon, directory=None):
        self.id = id
        self.name = name
        self.version = version
        self.entry = entry
        self.api = api
        self.icon = icon
        self.directory = directory

    def __repr__(self):
        return "QuickAppManifest(id=%r, name=%r, version=%r)" % (
            self.id, self.name, self.version)


def parse_icon(value):
    """Normalise a manifest icon field to an integer Fluent codepoint."""
    if isinstance(value, bool):
        raise ManifestError("manifest field icon must be a Fluent codepoint")
    if isinstance(value, int):
        codepoint = value
    elif isinstance(value, str):
        if len(value) == 1:
            codepoint = ord(value)
        elif (len(value) == 6 and value[0] == "\\" and value[1] == "u"
              and all(ch in _HEX_CHARS for ch in value[2:])):
            codepoint = int(value[2:], 16)
        else:
            raise ManifestError(
                "manifest field icon must be one character or \\uXXXX, got %r"
                % (value,))
    else:
        raise ManifestError("manifest field icon must be a string or integer")
    if codepoint < ICON_MIN or codepoint > ICON_MAX:
        raise ManifestError(
            "manifest field icon %04X is outside the Fluent BMP range"
            " E000..F8FF" % codepoint)
    return codepoint


def _required(payload, key):
    if key not in payload:
        raise ManifestError("manifest.json is missing required field: %s" % key)
    return payload[key]


def _parse_id(value):
    if not isinstance(value, str):
        raise ManifestError("manifest field id must be a string")
    if not value or len(value) > 32:
        raise ManifestError("manifest field id must be 1..32 characters")
    if value[0] < "a" or value[0] > "z":
        raise ManifestError("manifest field id must start with a-z: %r" % value)
    for ch in value:
        if ch not in _ID_CHARS:
            raise ManifestError(
                "manifest field id may only contain a-z, 0-9, _ and -: %r"
                % value)
    return value


def _parse_text(payload, key, max_len):
    value = _required(payload, key)
    if not isinstance(value, str):
        raise ManifestError("manifest field %s must be a string" % key)
    if not value or len(value) > max_len:
        raise ManifestError(
            "manifest field %s must be 1..%d characters" % (key, max_len))
    if value != value.strip():
        raise ManifestError(
            "manifest field %s must not start or end with whitespace" % key)
    return value


def _parse_entry(value):
    if not isinstance(value, str):
        raise ManifestError("manifest field entry must be a string")
    if len(value) <= 3 or not value.endswith(".py"):
        raise ManifestError(
            "manifest field entry must name a .py file: %r" % (value,))
    if "/" in value or "\\" in value or ".." in value:
        raise ManifestError(
            "manifest field entry must stay inside the app directory: %r"
            % (value,))
    return value


def _parse_api(value):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ManifestError("manifest field api must be an integer")
    if value != QUICKAPP_API_VERSION:
        raise ManifestError(
            "unsupported quick app api %d (host supports %d)"
            % (value, QUICKAPP_API_VERSION))
    return value


def parse_manifest(data, directory=None):
    """Parse manifest text/bytes or a decoded mapping into a manifest.

    Raises ManifestError with a readable reason for any invalid field.
    """
    if isinstance(data, bytes):
        try:
            data = data.decode("utf-8")
        except Exception as exc:
            raise ManifestError("manifest.json is not valid UTF-8: %s" % exc)
    if isinstance(data, str):
        if len(data) > MAX_MANIFEST_BYTES:
            raise ManifestError("manifest.json is larger than %d bytes"
                                % MAX_MANIFEST_BYTES)
        try:
            payload = json.loads(data)
        except Exception as exc:
            raise ManifestError("manifest.json is not valid JSON: %s" % exc)
    elif isinstance(data, dict):
        payload = data
    else:
        raise ManifestError("manifest must be JSON text or a mapping")
    if not isinstance(payload, dict):
        raise ManifestError("manifest.json must contain a JSON object")
    app_id = _parse_id(_required(payload, "id"))
    name = _parse_text(payload, "name", 12)
    version = _parse_text(payload, "version", 16)
    entry = _parse_entry(_required(payload, "entry"))
    api = _parse_api(_required(payload, "api"))
    if "icon" in payload:
        icon = parse_icon(payload["icon"])
    else:
        icon = DEFAULT_ICON
    return QuickAppManifest(app_id, name, version, entry, api, icon,
                            directory=directory)


def read_manifest(path, directory=None):
    """Read and validate a manifest.json file from the filesystem."""
    try:
        handle = open(path, "rb")
    except OSError as exc:
        raise ManifestError("cannot open manifest %s: %s" % (path, exc))
    try:
        data = handle.read(MAX_MANIFEST_BYTES + 1)
    except OSError as exc:
        raise ManifestError("cannot read manifest %s: %s" % (path, exc))
    finally:
        handle.close()
    if len(data) > MAX_MANIFEST_BYTES:
        raise ManifestError("manifest.json is larger than %d bytes"
                            % MAX_MANIFEST_BYTES)
    return parse_manifest(data, directory=directory)
