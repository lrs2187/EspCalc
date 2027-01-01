"""Per-app key/value text storage living next to the app on the SD card."""
import os

_NAME_CHARS = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-"


class QuickAppStorage:
    """Plain text files under <app directory>/data/.

    Every app only sees its own data directory.  File names are a single
    safe path component (letters, digits, dot, underscore, hyphen).
    """

    __slots__ = ("directory", "_base")

    def __init__(self, directory):
        if not isinstance(directory, str) or not directory:
            raise ValueError("storage directory must be a non-empty path")
        self.directory = directory.rstrip("/")
        self._base = self.directory + "/data"

    def _path(self, name):
        if not isinstance(name, str):
            raise TypeError("storage name must be a string")
        if not name or len(name) > 64:
            raise ValueError("storage name must be 1..64 characters")
        if name == "." or name == "..":
            raise ValueError("storage name must not be %r" % name)
        for ch in name:
            if ch not in _NAME_CHARS:
                raise ValueError(
                    "storage name may only contain letters, digits, '.', '_' and '-'")
        return self._base + "/" + name

    def _ensure(self):
        try:
            os.stat(self._base)
            return
        except OSError:
            pass
        try:
            os.mkdir(self._base)
        except OSError:
            # Another writer may have created it; confirm it exists.
            os.stat(self._base)

    def exists(self, name):
        path = self._path(name)
        try:
            os.stat(path)
            return True
        except OSError:
            return False

    def read(self, name, default=None):
        path = self._path(name)
        try:
            handle = open(path, "rb")
        except OSError:
            return default
        try:
            return handle.read().decode("utf-8")
        except (OSError, UnicodeError):
            return default
        finally:
            handle.close()

    def write(self, name, value):
        if not isinstance(value, str):
            raise TypeError("storage value must be a string")
        path = self._path(name)
        self._ensure()
        payload = value.encode("utf-8")
        handle = open(path, "wb")
        try:
            handle.write(payload)
        finally:
            handle.close()
        return value

    def delete(self, name):
        path = self._path(name)
        try:
            os.remove(path)
            return True
        except OSError:
            return False

    def list_names(self):
        try:
            names = os.listdir(self._base)
        except OSError:
            return []
        return sorted(names)
