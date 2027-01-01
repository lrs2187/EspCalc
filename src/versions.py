"""Software versions shown in Settings and on the About page."""

UI_VERSION = "0.4.0"
FIREFLY_VERSION = "0.4.0"
# Fallbacks keep host previews/tests deterministic; the board reports the
# firmware and MicroPython versions it is actually running.
FIRMWARE_FALLBACK = UI_VERSION
MICROPYTHON_FALLBACK = UI_VERSION


def _native_version():
    try:
        import firefly_native
        value = firefly_native.version()
    except Exception:
        return None
    if isinstance(value, str) and value:
        return value
    return None


def _micropython_version():
    try:
        import sys
        implementation = sys.implementation
    except Exception:
        return None
    if getattr(implementation, "name", None) != "micropython":
        return None
    version = getattr(implementation, "version", None)
    if version is None:
        return None
    try:
        return "%d.%d.%d" % (version[0], version[1], version[2])
    except Exception:
        return None


def read_versions():
    """Return the four About-page version values as display strings."""
    return {
        "ui": UI_VERSION,
        "firmware": _native_version() or FIRMWARE_FALLBACK,
        "micropython": _micropython_version() or MICROPYTHON_FALLBACK,
        "firefly": FIREFLY_VERSION,
    }


__all__ = [
    "UI_VERSION", "FIREFLY_VERSION", "FIRMWARE_FALLBACK",
    "MICROPYTHON_FALLBACK", "read_versions",
]
