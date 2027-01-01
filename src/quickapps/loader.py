"""Discovery and loading of quick apps on the SD card.

Layout: /sd/apps/<directory>/manifest.json + entry module.  A broken app is
reported in the discovery error list and never prevents other apps from
loading.
"""
import os
import sys

from .manifest import MANIFEST_NAME, ManifestError, QuickAppManifest, read_manifest

APPS_ROOT = "/sd/apps"
LIFECYCLE = ("on_start", "on_key", "on_tick", "on_exit")


class LoaderError(ValueError):
    """Raised when an app manifest is valid but its entry cannot be loaded."""


class QuickApp:
    """A validated manifest plus its executed entry namespace."""

    __slots__ = ("manifest", "directory", "namespace", "entry_path")

    def __init__(self, manifest, directory, namespace, entry_path):
        self.manifest = manifest
        self.directory = directory
        self.namespace = namespace
        self.entry_path = entry_path

    @property
    def id(self):
        return self.manifest.id

    @property
    def name(self):
        return self.manifest.name

    @property
    def version(self):
        return self.manifest.version

    @property
    def icon(self):
        return self.manifest.icon


def load_app(manifest, directory):
    """Execute an app's entry module in its own namespace and return QuickApp."""
    if not isinstance(manifest, QuickAppManifest):
        raise TypeError("load_app needs a QuickAppManifest")
    path = directory.rstrip("/") + "/" + manifest.entry
    try:
        handle = open(path, "rb")
    except OSError as exc:
        raise LoaderError("cannot open entry %s: %s" % (manifest.entry, exc))
    try:
        source = handle.read().decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise LoaderError("cannot read entry %s: %s" % (manifest.entry, exc))
    finally:
        handle.close()
    namespace = {"__name__": "quickapp_" + manifest.id, "__file__": path}
    inserted = False
    if directory not in sys.path:
        sys.path.insert(0, directory)
        inserted = True
    try:
        code = compile(source, path, "exec")
        exec(code, namespace)
    except Exception as exc:
        raise LoaderError(
            "failed to load entry %s: %s: %s"
            % (manifest.entry, type(exc).__name__, exc))
    finally:
        if inserted:
            try:
                sys.path.remove(directory)
            except ValueError:
                pass
    for name in LIFECYCLE:
        callback = namespace.get(name)
        if callback is not None and not callable(callback):
            raise LoaderError("%s must be callable when defined" % name)
    return QuickApp(manifest, directory, namespace, path)


def discover_apps(root=APPS_ROOT):
    """Scan root for apps; return (apps sorted by name, error strings)."""
    apps = []
    errors = []
    try:
        names = os.listdir(root)
    except OSError:
        return apps, errors
    seen_ids = {}
    for entry in sorted(names):
        directory = root.rstrip("/") + "/" + entry
        try:
            mode = os.stat(directory)[0]
        except OSError:
            continue
        if (mode & 0x4000) == 0:
            continue
        manifest_path = directory + "/" + MANIFEST_NAME
        try:
            manifest = read_manifest(manifest_path, directory=directory)
        except ManifestError as exc:
            errors.append("%s: %s" % (entry, exc))
            continue
        if manifest.id in seen_ids:
            errors.append(
                "%s: duplicate app id %r (already used by %s)"
                % (entry, manifest.id, seen_ids[manifest.id]))
            continue
        try:
            app = load_app(manifest, directory)
        except LoaderError as exc:
            errors.append("%s: %s" % (entry, exc))
            continue
        seen_ids[manifest.id] = entry
        apps.append(app)
    apps.sort(key=lambda app: app.name)
    return apps, errors
