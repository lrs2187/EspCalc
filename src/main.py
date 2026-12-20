"""EspCalc device entry: Splash hold >=1000 ms, then interactive Home.

MicroPython executes /main.py after boot.py.  The source tree is flat-uploaded
(src/main.py -> /main.py, src/firefly_ui -> /firefly_ui, ...).  This shell owns
the board event loop: RTC seconds blink the status colon; the proven 9 x 6
matrix is scanned here and debounced events are passed to the Firefly Runtime.
"""
import gc
import os
import time

from core import ST7789
from core.storage import mount_sd, release_sd, SD_PATH
from core.keyboard import MatrixKeyboard, DEBOUNCE_MS, KEY_ROLES, home_logical_key
from core.rtc import PCF8563
from firefly_ui import (Surface, render_tree, Runtime, Navigator, StatusBar,
                        CLOCK_FALLBACK, STATUS_HEIGHT, STATUS_CLOCK_REGION_WIDTH,
                        STATUS_CLOCK_REGION_X)
from firefly_ui.fonts import (install_ttf_fonts, install_prebaked_fonts,
                             TTF_DIR as FLASH_TTF_DIR, SD_TTF_DIR, PREBAKED_PATH)
from mini_apps.splash import SplashApp, MIN_VISIBLE_MS
from mini_apps.home import HomeApp
from mini_apps.navigation import HomePage

LOG_PATH = '/splash_timing.log'
LOOP_IDLE_MS = 5
STATUS_REGION_WIDTH = STATUS_CLOCK_REGION_WIDTH
BLINK_LOG_LIMIT = 8


def _now():
    return time.ticks_ms()


def _since(start):
    return time.ticks_diff(time.ticks_ms(), start)


def _save_log(lines):
    text = '\n'.join(lines) + '\n'
    print(text, end='')
    try:
        with open(LOG_PATH, 'w') as handle:
            handle.write(text)
        print('SPLASH_LOG ' + LOG_PATH)
    except OSError as exc:
        print('SPLASH_LOG_FAILED %s: %s' % (type(exc).__name__, exc))


def _confirm_ota_boot():
    """Confirm a newly selected OTA image so the bootloader will not roll it back."""
    try:
        import esp32
        esp32.Partition.mark_app_valid_cancel_rollback()
        return 'confirmed'
    except (ImportError, OSError) as exc:
        # A normal non-pending boot is already confirmed; OTA is optional.
        return 'not_pending: %s' % type(exc).__name__


def _sample_clock(clock, unavailable=None):
    """Return (HH:MM or fallback, source, detail, seconds or None); read-only."""
    if clock is None:
        return CLOCK_FALLBACK, 'fallback', unavailable or 'RTC not initialised', None
    try:
        reading = clock.read()
        return reading.hhmm(), 'rtc', repr(reading), reading.seconds
    except (OSError, ValueError) as exc:
        return CLOCK_FALLBACK, 'fallback', '%s: %s' % (type(exc).__name__, exc), None


def _colon_visible(text, seconds):
    """Even RTC seconds -> colon on, odd -> off. Unknown time stays steady."""
    if text == CLOCK_FALLBACK or seconds is None:
        return True
    return (seconds & 1) == 0


def _run_home_live(display, frame, runtime, clock, unavailable, clock_text,
                   clock_source, clock_detail, clock_seconds, keyboard,
                   navigator=None):
    """Single event loop: sample RTC, dirty-update the clock, then poll keys.

    Only the 48 x 24 right-hand status-clock region is rendered/transferred on
    a colon or minute change, so the 1 Hz blink does not run a full-screen
    render or stall the key scanner.  The region is rendered as a clock-only
    StatusBar at the same width: its right-aligned digits land at the same
    pixels as the full page band.  Navigator updates only the live page's
    clock (preserving page state); key/focus changes refresh the whole frame.
    """
    status_frame = Surface(STATUS_REGION_WIDTH, STATUS_HEIGHT)
    shown_text = clock_text
    shown_source = clock_source
    shown_detail = clock_detail
    shown_seconds = clock_seconds
    shown_colon = _colon_visible(clock_text, clock_seconds)
    blink_logs = 0
    try:
        while True:
            text, source, detail, seconds = _sample_clock(clock, unavailable)
            colon = _colon_visible(text, seconds)
            if text != shown_text or colon != shown_colon:
                t = _now()
                if navigator is not None:
                    navigator.update_clock(text, colon, redraw=False)
                else:
                    runtime.set_view(HomeApp(text, colon_visible=colon,
                                              interactive=True).view(), redraw=False)
                render_tree(StatusBar(text, width=STATUS_REGION_WIDTH,
                                      colon_visible=colon, page_name=None),
                            STATUS_REGION_WIDTH, STATUS_HEIGHT, status_frame)
                render_ms = _since(t)
                t = _now()
                display.show_region(status_frame, STATUS_CLOCK_REGION_X, 0)
                show_ms = _since(t)
                if text != shown_text or source != shown_source:
                    print('HOME_CLOCK_REFRESH text=%s source=%s colon=%d render_ms=%d show_ms=%d detail=%s' % (
                        text, source, int(colon), render_ms, show_ms, detail))
                elif blink_logs < BLINK_LOG_LIMIT:
                    print('HOME_BLINK seconds=%s visible=%d render_ms=%d show_ms=%d' % (
                        seconds, int(colon), render_ms, show_ms))
                    blink_logs += 1
                shown_text, shown_source, shown_detail = text, source, detail
                shown_seconds, shown_colon = seconds, colon
            if navigator is not None:
                # Alpha multi-tap ends after 500 ms even without another key.
                # The pending state is internal (the letter is already in the
                # draft), so expiry needs no repaint.
                navigator.tick()
            if keyboard is not None:
                for kind, cell, key, role in keyboard.poll():
                    name = 'KEY%d' % key if key is not None else 'UNUSED'
                    if kind != 'down':
                        continue
                    if role is None:
                        print('HOME_KEY_IGNORED key=%s cell=%d role=none' % (name, cell))
                        continue
                    # The keyboard module owns the physical key policy: arrows
                    # map to logical navigation; KEY9 Back, KEY10 OK and KEY52
                    # EXE are forwarded for the Navigator/page to interpret.
                    logical = home_logical_key(role)
                    before = runtime.focused_key
                    before_revision = runtime.revision
                    before_page = navigator.current.title if navigator is not None else 'home'
                    t = _now()
                    if navigator is not None:
                        handled = navigator.handle_key(logical)
                    else:
                        handled = runtime.handle_key(logical)
                    render_ms = _since(t)
                    t = _now()
                    if runtime.revision != before_revision:
                        display.show(frame)
                    show_ms = _since(t)
                    page_now = navigator.current.title if navigator is not None else 'home'
                    print('UI_KEY key=%s role=%s logical=%s from=%s to=%s from_page=%s to_page=%s handled=%s render_ms=%d show_ms=%d revision=%d' % (
                        name, role, logical, before, runtime.focused_key, before_page, page_now,
                        handled, render_ms, show_ms, runtime.revision))
                    if logical in ('enter', 'ok'):
                        print('HOME_ACTION key=%s role=%s action=%s focus=%s' % (
                            name, role, runtime.last_action, runtime.focused_key))
                    elif runtime.focused_key != before:
                        print('HOME_FOCUS key=%s role=%s from=%s to=%s handled=%s render_ms=%d show_ms=%d revision=%d' % (
                            name, role, before, runtime.focused_key, handled,
                            render_ms, show_ms, runtime.revision))
            time.sleep_ms(LOOP_IDLE_MS)
    finally:
        if keyboard is not None:
            keyboard.close()


def run(live=True):
    """Draw Splash, hold >=1000 ms, then draw Home with the live RTC clock.

    live=True (boot default) also starts the RTC colon keyboard loop. live=False
    performs only the measured first Home frame for render/timing diagnostics.
    """
    boot = _now()
    gc.collect()
    print('ESPCALC_FIREFLY_BOOT 1')
    print('OTA_BOOT ' + _confirm_ota_boot())
    # The SD and LCD share SCK GPIO18 and MOSI GPIO6.  Give the card ownership
    # of SPI3 first, then attach the LCD as a second device on that same host.
    # If there is no card, retain the original private-SPI display path.
    storage = None
    shared_bus = None
    bus_name = 'private'
    storage, sd_error = mount_sd(SD_PATH)
    # Offset-read lazily: no font bytes are copied into RAM.  First try the
    # trimmed face in internal Flash VFS (English/symbols/3755 common Han).
    # Only if it cannot be opened, try the full face on SD.  Baked masks stay
    # the first choice at glyph resolution and the fallback for every boot
    # without a usable TTF.
    ttf_runtime = None
    ttf_source = 'unavailable'
    try:
        ttf_runtime = install_ttf_fonts(FLASH_TTF_DIR)
        for line in ttf_runtime.diagnostics:
            print(line)
        if ttf_runtime.faces:
            ttf_source = 'flash_trimmed'
        else:
            ttf_runtime = install_ttf_fonts(SD_TTF_DIR)
            for line in ttf_runtime.diagnostics:
                print(line)
            if ttf_runtime.faces:
                ttf_source = 'sd_full_fallback'
        print('FIREFLY_FONT_RUNTIME faces=%d cache_limit_bytes=%d source=%s' % (
            len(ttf_runtime.faces), ttf_runtime.max_cache_bytes, ttf_source))
    except Exception as exc:
        print('TTF_FONT_UNAVAILABLE runtime %s: %s' % (type(exc).__name__, exc))
    # Common regular16 Han comes from a compact table on board Flash.  It is
    # independent of the card and never replaces the full TTF coverage.
    prebaked_font = None
    try:
        prebaked_font = install_prebaked_fonts()
        print('PREBAKED_FONT_READY path=%s px=%d glyphs=%d bytes=%d packed_bytes=%d' % (
            prebaked_font.path, prebaked_font.px, prebaked_font.glyph_count,
            prebaked_font.size, prebaked_font.data_bytes))
    except Exception as exc:
        print('PREBAKED_FONT_UNAVAILABLE path=%s %s: %s' % (
            PREBAKED_PATH, type(exc).__name__, exc))
    if storage is not None:
        try:
            info = storage.info()
            sv = os.statvfs(SD_PATH)
            print('SD_STORAGE_READY path=%s capacity_bytes=%d sector_bytes=%d free_bytes=%d' % (SD_PATH, info[0], info[1], sv[0] * sv[3]))
            from firefly_native import SharedSPI
            shared_bus = SharedSPI(baudrate=ST7789.SPI_HZ)
            display = ST7789(bus=shared_bus)
            bus_name = 'shared'
        except Exception as exc:
            print('DISPLAY_SHARED_SPI_FAILED %s: %s' % (type(exc).__name__, exc))
            display = None
            if shared_bus is not None:
                try:
                    shared_bus.deinit()
                except Exception:
                    pass
                shared_bus = None
            try:
                release_sd(storage, SD_PATH)
            except Exception:
                pass
            storage = None
    else:
        print('SD_STORAGE_UNAVAILABLE %s' % sd_error)
    if storage is None:
        display = ST7789()
    print('DISPLAY_READY landscape=%dx%d spi_hz=%d bus=%s' % (display.width, display.height, display.baudrate, bus_name))
    frame = Surface(320, 240)
    clock = None
    unavailable = None
    try:
        clock = PCF8563()
    except (OSError, ValueError) as exc:
        unavailable = '%s: %s' % (type(exc).__name__, exc)

    t = _now()
    splash = SplashApp()
    render_tree(splash.view(), 320, 240, frame)
    splash_render_ms = _since(t)
    print('SPLASH_RENDERED ms=%d' % splash_render_ms)

    # Copy while the backlight is still off, then reveal a complete first frame.
    t = _now()
    display.show(frame)
    splash_upload_ms = _since(t)
    display.set_backlight(True)
    visible_start = _now()
    print('SPLASH_VISIBLE min_ms=%d upload_ms=%d' % (MIN_VISIBLE_MS, splash_upload_ms))

    while _since(visible_start) < MIN_VISIBLE_MS:
        time.sleep_ms(1)
    hold_before_render_ms = _since(visible_start)

    # The hold is complete. Render into the off-screen buffer while Splash is
    # still in GRAM; the old page remains visible during this work.
    clock_text, clock_source, clock_detail, clock_seconds = _sample_clock(clock, unavailable)
    colon = _colon_visible(clock_text, clock_seconds)
    print('HOME_CLOCK source=%s text=%s seconds=%s colon=%d detail=%s' % (
        clock_source, clock_text, clock_seconds, int(colon), clock_detail))
    t = _now()
    runtime = None
    navigator = None
    home = HomeApp(clock_text, colon_visible=colon, interactive=live)
    if live:
        # Navigator owns the screen stack; Runtime owns focus inside each page.
        home_page = HomePage()
        runtime = Runtime(home_page.build(clock_text, colon), 320, 240, frame)
        navigator = Navigator(runtime, clock_text, colon, root=home_page, adopt=True)
    else:
        render_tree(home.view(), 320, 240, frame)
    next_render_ms = _since(t)

    # Lower bound: both endpoints are measured on the board monotonic tick.
    # Splash is fully visible from visible_start until this next commit begins.
    t_commit = _now()
    visible_lower_bound_ms = time.ticks_diff(t_commit, visible_start)
    display.show(frame)
    next_frame_shown_ms = _since(t_commit)
    total_until_next_frame_ms = _since(visible_start)
    boot_to_next_frame_ms = _since(boot)

    passed = visible_lower_bound_ms >= MIN_VISIBLE_MS
    lines = [
        'ESPCALC_FIREFLY_BOOT 1',
        'SPLASH_MIN_VISIBLE_MS %d' % MIN_VISIBLE_MS,
        'SPLASH_NEXT_SCREEN home',
        'HOME_CLOCK_SOURCE %s' % clock_source,
        'HOME_CLOCK_TEXT %s' % clock_text,
        'HOME_CLOCK_SECONDS %s' % clock_seconds,
        'HOME_INITIAL_COLON_VISIBLE %d' % int(colon),
        'HOME_INTERACTIVE %d' % int(live),
        'HOME_INITIAL_FOCUS %s' % (runtime.focused_key if runtime is not None else 'none'),
        'SPLASH_RENDER_MS %d' % splash_render_ms,
        'SPLASH_UPLOAD_MS %d' % splash_upload_ms,
        'SPLASH_HELD_BEFORE_NEXT_RENDER_MS %d' % hold_before_render_ms,
        'SPLASH_NEXT_RENDER_MS %d' % next_render_ms,
        'SPLASH_VISIBLE_LOWER_BOUND_MS %d' % visible_lower_bound_ms,
        'SPLASH_NEXT_FRAME_SHOWN_MS %d' % next_frame_shown_ms,
        'SPLASH_TOTAL_UNTIL_NEXT_FRAME_MS %d' % total_until_next_frame_ms,
        'SPLASH_BOOT_TO_NEXT_FRAME_MS %d' % boot_to_next_frame_ms,
        'RESULT %s SPLASH_VISIBLE_MS>=%d' % ('PASS' if passed else 'FAIL', MIN_VISIBLE_MS),
    ]
    _save_log(lines)
    if not passed:
        raise RuntimeError('splash hold below minimum')
    if not live:
        return True
    keyboard = None
    try:
        keyboard = MatrixKeyboard()
        keymap = ','.join('KEY%d:%s' % (key, KEY_ROLES[key]) for key in sorted(KEY_ROLES))
        print('HOME_KEYBOARD READY debounce_ms=%d rows=%d cols=%d keymap=%s' % (DEBOUNCE_MS, 9, 6, keymap))
    except Exception as exc:
        print('HOME_KEYBOARD UNAVAILABLE %s: %s' % (type(exc).__name__, exc))
    _run_home_live(display, frame, runtime, clock, unavailable, clock_text,
                   clock_source, clock_detail, clock_seconds, keyboard, navigator)
    return True


def main():
    try:
        return run()
    except Exception as exc:
        # Avoid leaving a stale lit frame if initialisation failed.
        print('RESULT FAIL FIREFLY_BOOT %s: %s' % (type(exc).__name__, exc))
        raise


if __name__ == '__main__':
    main()
