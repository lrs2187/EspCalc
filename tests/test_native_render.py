"""On-board regression for the Firefly native layout and render engine.

Run through tests/board_runner.py on firmware built with native/firefly_native.
The low-level primitives and the whole-frame layout/render API are checked
against the pure-Python implementation.  Published RGB565 screen goldens catch
geometry, focus, glyph, image and blending regressions in the C path.
"""
import binascii
import gc
import hashlib

import firefly_native as native
import firefly_ui.surface as surface_backend
from firefly_ui import (Surface, Runtime, StatusBar, layout_tree, render_tree,
                        STATUS_CLOCK_REGION_WIDTH, STATUS_HEIGHT)
from firefly_ui.theme import BACKGROUND, PRIMARY, ON_SURFACE, OUTLINE, FOCUS
from mini_apps.home import build_home
from mini_apps.splash import build_splash

# Explicit golden clock for this regression image.  On boot main.py supplies
# the live PCF8563 reading instead; the layout is the same for any valid HH:MM.
GOLDEN_TIME = "19:42"


def same_or_die(label, actual, expected):
    if bytes(actual) != bytes(expected):
        mismatch = sum(a != b for a, b in zip(actual, expected))
        raise AssertionError("%s differs in %d bytes" % (label, mismatch))
    print("NATIVE_PARITY PASS %s bytes=%d" % (label, len(actual)))


def digest(surface):
    return binascii.hexlify(hashlib.sha256(surface.pixels).digest()).decode()


def layout_signature(box):
    out = []

    def walk(item):
        out.append((item.x, item.y, item.width, item.height))
        for child in item.children:
            walk(child)

    walk(box)
    return tuple(out)


def checked_render(source, width, height):
    """Render once and prove the native whole-frame call, not Python paint."""
    before = native.stats()
    result = render_tree(source, width, height)
    after = native.stats()
    if after != (before[0] + 1, before[1]):
        raise AssertionError("unexpected native counters around render: %r -> %r" % (before, after))
    return result


def main():
    version = native.version()
    print("NATIVE_VERSION %s" % version)
    if version != "0.3.1-native-font":
        raise AssertionError("unexpected native version")
    if surface_backend._native is not native:
        raise AssertionError("Firefly did not select the native backend")
    print("NATIVE_BACKEND_ACTIVE True")

    # Force the pure-Python path only for this small reference surface.
    saved = surface_backend._native
    surface_backend._native = None
    try:
        ref = Surface(37, 23, BACKGROUND)
        for args in [(-4, -2, 15, 10, PRIMARY), (30, 15, 20, 20, 0xF800),
                     (-10, -10, 5, 5, 0x07E0), (39, 3, 2, 2, 0x001F),
                     (3, 3, 0, 4, 0xFFFF), (5, 5, 7, -1, 0xFFFF)]:
            ref.fill_rect(*args)
        mask = bytes((((i * 37 + 11) & 255) if i % 5 else 0) for i in range(160))
        ref.draw_mask(-4, -2, 13, 9, mask, 2, PRIMARY, 173)
        for args in [(3, 2, 25, 13, PRIMARY, 255), (-3, 4, 20, 11, ON_SURFACE, 97),
                     (0, 0, 14, 14, FOCUS, 255)]:
            ref.fill_pill(*args)
        for args in [(4, 3, 27, 15, 2, OUTLINE, 255), (5, 4, 22, 12, 1, OUTLINE, 255),
                     (2, 3, 30, 17, 3, FOCUS, 173)]:
            ref.pill_ring(*args)
    finally:
        surface_backend._native = saved

    actual = Surface(37, 23, BACKGROUND)
    for args in [(-4, -2, 15, 10, PRIMARY), (30, 15, 20, 20, 0xF800),
                 (-10, -10, 5, 5, 0x07E0), (39, 3, 2, 2, 0x001F),
                 (3, 3, 0, 4, 0xFFFF), (5, 5, 7, -1, 0xFFFF)]:
        actual.fill_rect(*args)
    actual.draw_mask(-4, -2, 13, 9, mask, 2, PRIMARY, 173)
    for args in [(3, 2, 25, 13, PRIMARY, 255), (-3, 4, 20, 11, ON_SURFACE, 97),
                 (0, 0, 14, 14, FOCUS, 255)]:
        actual.fill_pill(*args)
    for args in [(4, 3, 27, 15, 2, OUTLINE, 255), (5, 4, 22, 12, 1, OUTLINE, 255),
                 (2, 3, 30, 17, 3, FOCUS, 173)]:
        actual.pill_ring(*args)
    same_or_die("clipped_clear_fill_rect_draw_mask_pill_ring", actual.pixels, ref.pixels)
    del ref, actual, mask
    gc.collect()

    # Public layout_tree() must call ff_layout once and rebuild the same boxes.
    home_view = build_home(GOLDEN_TIME)
    surface_backend._native = None
    try:
        expected_layout = layout_signature(layout_tree(home_view, 320, 240))
    finally:
        surface_backend._native = saved
    before = native.stats()
    native_layout = layout_tree(home_view, 320, 240)
    after = native.stats()
    if after != (before[0], before[1] + 1):
        raise AssertionError("unexpected native counters around layout: %r -> %r" % (before, after))
    if layout_signature(native_layout) != expected_layout:
        raise AssertionError("native layout rectangles differ from pure Python")
    print("NATIVE_LAYOUT_PARITY PASS nodes=%d" % len(expected_layout))
    del native_layout
    gc.collect()

    # Runtime owns focus: constructing it draws the first auto-focused button in
    # one native frame; later focus changes reuse the surface and repaint once.
    before = native.stats()
    interactive_runtime = Runtime(build_home(GOLDEN_TIME, interactive=True), 320, 240)
    after = native.stats()
    if after != (before[0] + 1, before[1]):
        raise AssertionError("unexpected native counters around Runtime: %r -> %r" % (before, after))
    interactive_home = interactive_runtime.surface
    clock_on = checked_render(StatusBar("17:35", width=STATUS_CLOCK_REGION_WIDTH, page_name=None),
                              STATUS_CLOCK_REGION_WIDTH, STATUS_HEIGHT)
    clock_off = checked_render(StatusBar("17:35", width=STATUS_CLOCK_REGION_WIDTH, colon_visible=False,
                                         page_name=None), STATUS_CLOCK_REGION_WIDTH, STATUS_HEIGHT)
    cases = [
        ("splash", build_splash(), 320, 240,
         "3b1c7736686d77aff13d8d3c0c97beaf5eb99067933fc7ee146ac77d446279f8"),
        ("home", home_view, 320, 240,
         "70d37e6021e93211aefa1df058f51b17ba3ee63fdd36c9757eab6b6c6e20634b"),
        ("home-interactive", interactive_home, 320, 240,
         "363f1febf13a3b9570b5d70348acf01c9ebfe06f9fba544492c4f1fec208c94a"),
        ("clock", clock_on, STATUS_CLOCK_REGION_WIDTH, STATUS_HEIGHT,
         "3db3c9af40d53786de02e2197ff89875b3fd393e3b5da0cfec65ca033934facd"),
        ("clock-blink", clock_off, STATUS_CLOCK_REGION_WIDTH, STATUS_HEIGHT,
         "05a59d3f03f475eecd039695f2c1648852464db1f1246a0ddda5960c12af523b"),
    ]
    for name, source, width, height, expected in cases:
        s = source if isinstance(source, Surface) else checked_render(source, width, height)
        got = digest(s)
        print("NATIVE_GOLDEN %s sha256=%s bytes=%d" % (name, got, len(s.pixels)))
        if got != expected:
            raise AssertionError("%s RGB565 golden differs" % name)
        if source is not s:
            del s
        del source
        gc.collect()

    # Change auto-focus and repaint through the same C scene compiler path.
    before = native.stats()
    if not interactive_runtime.handle_key("down"):
        raise AssertionError("interactive home did not consume Down")
    after = native.stats()
    if after != (before[0] + 1, before[1]):
        raise AssertionError("focus change did not issue exactly one native render")
    focused_digest = digest(interactive_runtime.surface)
    if (interactive_runtime.focused_key != "home-menu" or
            focused_digest != "a5b28147110a5f5329b6e24dc2a6e570fde0fa82c18d901d54ec730e563a241b"):
        raise AssertionError("native auto-focus redraw differs from the golden")
    print("NATIVE_FOCUS PASS key=%s render_calls=%d layout_calls=%d" %
          (interactive_runtime.focused_key, native.stats()[0], native.stats()[1]))
    print("NATIVE_COUNTERS render_calls=%d layout_calls=%d" % native.stats())
    print("RESULT PASS FIREFLY_NATIVE_LAYOUT_RENDER_PARITY_AND_5_GOLDEN_SURFACES")


main()
