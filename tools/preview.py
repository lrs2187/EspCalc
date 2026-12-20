#!/usr/bin/env python3
"""Desktop preview for Firefly UI: Splash, Home, Menu, InputMethod and MessageBox.

Uses the same declarative nodes, layout, baked glyph/icon masks and RGB565
framebuffer as the ESP32; only PNG encoding is host-specific.  Requires Pillow.
It never opens a serial port or changes board state.
"""
from pathlib import Path
import argparse
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from PIL import Image

from firefly_ui import build_input_method, build_message_box, render_tree
from mini_apps.splash import build_splash, MIN_VISIBLE_MS
from mini_apps.home import build_home
from mini_apps.menu import build_menu

SCENES = {
    "splash": "splash.png",
    "home": "home.png",
    "menu": "menu.png",
    "input-method": "input-method.png",
    "message-box": "message-box.png",
}
DEFAULT_OUT = SCENES  # backward-compatible name used by tooling/tests


def rgb565_to_image(surface):
    """Give every packed 565 pixel a displayable 8-bit RGB triple."""
    out = bytearray(surface.width * surface.height * 3)
    i = 0
    for at in range(0, len(surface.pixels), 2):
        c = (surface.pixels[at] << 8) | surface.pixels[at + 1]
        r, g, b = (c >> 11) & 31, (c >> 5) & 63, c & 31
        out[i] = (r << 3) | (r >> 2)
        out[i + 1] = (g << 2) | (g >> 4)
        out[i + 2] = (b << 3) | (b >> 2)
        i += 3
    return Image.frombytes("RGB", (surface.width, surface.height), bytes(out))


def render_scene(scene, time_text=None, indicators=None):
    if scene == "splash":
        return render_tree(build_splash(), 320, 240)
    builders = {"home": build_home, "menu": build_menu,
                "input-method": build_input_method, "message-box": build_message_box}
    if scene not in builders:
        raise ValueError("unknown scene: %s" % scene)
    # The desktop preview supplies a clock just as the board shell supplies one
    # from its RTC. --time is handy for deterministic design review.
    if time_text is None:
        time_text = time.strftime("%H:%M")
    if indicators is None:
        return render_tree(builders[scene](time_text), 320, 240)
    if scene != "input-method":
        raise ValueError("indicators are only supported by input-method")
    return render_tree(build_input_method(time_text, indicators=indicators), 320, 240)


def save_preview(surface, path, scale=1):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    im = rgb565_to_image(surface)
    if scale != 1:
        im = im.resize((im.width * scale, im.height * scale), Image.Resampling.NEAREST)
    im.save(path)
    return im


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", choices=tuple(DEFAULT_OUT), help="UI screen to render")
    parser.add_argument("--out", type=Path, help="PNG output path (default under design/ui/previews)")
    parser.add_argument("--scale", type=int, default=2, help="integer nearest-neighbour zoom (default 2)")
    parser.add_argument("--time", dest="time_text", metavar="HH:MM",
                        help="clock for timed screens (default: host local time)")
    parser.add_argument("--indicators", metavar="NAMES",
                        help="input-method only: comma-separated active indicators, e.g. english,shift,alpha")
    args = parser.parse_args()
    if args.scale < 1:
        parser.error("--scale must be >= 1")
    indicators = None if args.indicators is None else tuple(args.indicators.split(","))
    surface = render_scene(args.scene, args.time_text, indicators)
    out = args.out or (ROOT / "design" / "ui" / "previews" / DEFAULT_OUT[args.scene])
    save_preview(surface, out, args.scale)
    print("PREVIEW_OK scene=%s pixel_size=%dx%d scale=%d file=%s" % (
        args.scene, surface.width, surface.height, args.scale, out))
    if args.scene == "splash":
        print("NOTE splash minimum visible time is %d ms and is enforced by device main.py." % MIN_VISIBLE_MS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
