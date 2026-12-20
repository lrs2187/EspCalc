"""EspCalc Board Keys: desktop serial key console for the live firmware UI.

See README.md in this directory.  The protocol/catalog/bridge layers are pure
host Python; the desktop console needs PySide6 (Qt 6) and pyserial.
"""

__all__ = ["catalog", "protocol", "controller", "gui", "layout", "device_script"]
__version__ = "2.1.0"
