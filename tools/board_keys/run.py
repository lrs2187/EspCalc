"""Direct launcher: python tools\board_keys\run.py [--port COM4] [--baud 115200]."""
import os
import sys

_TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)

from board_keys.gui import main

if __name__ == "__main__":
    raise SystemExit(main())
