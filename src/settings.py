"""Persistent user settings: SD card first, internal Flash VFS fallback.

The document is JSON::

    {"version": 1, "data": {"menu_field_value": "Text"}}

Reads try the SD copy, then the internal copy, then ``defaults``.  Saves try
the SD copy first and fall back to the internal copy when the SD path cannot
be written, verified, or replaced.  There is no revision counter: an SD file
edited externally is taken as-is.

Each save writes a sibling ``.tmp`` file, parses it back, and only then
replaces the live file.  If a power loss leaves a valid ``.tmp`` behind while
the live file is missing or unreadable, the next load recovers from it.
"""
import json
import os

SD_SETTINGS_PATH = "/sd/settings.json"
FLASH_SETTINGS_PATH = "/settings.json"
SETTINGS_VERSION = 1
MENU_FIELD_KEY = "menu_field_value"
THEME_KEY = "theme"
THEME_DEFAULT = "light"
THEME_ORDER = ("light", "dark", "dark-hc", "blue-lt", "blue-dt")
THEME_LABELS = {
    "light": "Light",
    "dark": "Dark",
    "dark-hc": "Dark High Contrast",
    "blue-lt": "Blue LT",
    "blue-dt": "Blue DT",
}
DEFAULT_SETTINGS = {MENU_FIELD_KEY: "Text"}


def normalize_theme(value):
    """Return a supported theme name, falling back to the default."""
    if isinstance(value, str) and value in THEME_ORDER:
        return value
    return THEME_DEFAULT


def read_theme_name(settings):
    """Read the persisted theme name without mutating the store."""
    if settings is None:
        return THEME_DEFAULT
    try:
        data = settings.load()
    except Exception:
        return THEME_DEFAULT
    if not isinstance(data, dict):
        return THEME_DEFAULT
    return normalize_theme(data.get(THEME_KEY))


def apply_saved_theme(settings):
    """Select the persisted theme (falling back to the default) and return it."""
    from firefly import themes
    name = read_theme_name(settings)
    try:
        themes.set_theme(name)
    except KeyError:
        name = THEME_DEFAULT
        themes.set_theme(name)
    return name


class SettingsStore:
    """Versioned JSON settings stored on SD first, falling back to Flash."""

    __slots__ = ("sd_path", "flash_path", "defaults", "version", "source",
                 "error")

    def __init__(self, defaults=None, sd_path=SD_SETTINGS_PATH,
                 flash_path=FLASH_SETTINGS_PATH, version=SETTINGS_VERSION):
        if defaults is None:
            defaults = DEFAULT_SETTINGS
        self.defaults = dict(defaults)
        self.sd_path = sd_path
        self.flash_path = flash_path
        self.version = version
        self.source = None
        self.error = None

    def _document_data(self, document):
        if not isinstance(document, dict):
            return None, "document is not an object"
        version = document.get("version")
        if isinstance(version, bool) or version != self.version:
            return None, "unsupported version %r" % (version,)
        data = document.get("data")
        if not isinstance(data, dict):
            return None, "data is not an object"
        return dict(data), None

    def _read_json(self, path):
        try:
            with open(path, "r") as handle:
                document = json.loads(handle.read())
        except Exception as exc:
            return None, "%s (%s: %s)" % (path, type(exc).__name__, exc)
        data, error = self._document_data(document)
        if data is None:
            return None, "%s (%s)" % (path, error)
        return data, None

    def _read_candidate(self, path):
        data, error = self._read_json(path)
        if data is not None:
            return data, None
        recovered, unused = self._read_json(path + ".tmp")
        if recovered is not None:
            return recovered, None
        return None, error

    def load(self):
        """Return merged settings data and record the source that was used."""
        errors = []
        for source, path in (("sd", self.sd_path),
                             ("flash", self.flash_path)):
            data, error = self._read_candidate(path)
            if data is not None:
                merged = dict(self.defaults)
                merged.update(data)
                self.source = source
                self.error = None
                return merged
            errors.append("%s %s" % (source, error))
        self.source = "default"
        self.error = "; ".join(errors)
        return dict(self.defaults)

    def _write(self, path, document):
        tmp_path = path + ".tmp"
        try:
            with open(tmp_path, "w") as handle:
                handle.write(json.dumps(document))
            with open(tmp_path, "r") as handle:
                written = json.loads(handle.read())
            data, error = self._document_data(written)
            if data is None or written != document:
                raise ValueError(
                    "settings read-back mismatch: %s" % (error or "data differs"))
            try:
                os.remove(path)
            except OSError:
                pass
            os.rename(tmp_path, path)
        except BaseException:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            raise

    def save(self, data):
        """Write data to SD first, then Flash; return (source, error)."""
        document = {"version": self.version, "data": dict(data)}
        errors = []
        for source, path in (("sd", self.sd_path),
                             ("flash", self.flash_path)):
            try:
                self._write(path, document)
            except Exception as exc:
                errors.append("%s %s (%s: %s)" % (
                    source, path, type(exc).__name__, exc))
                continue
            self.source = source
            self.error = None
            return source, None
        self.error = "; ".join(errors)
        return None, self.error
