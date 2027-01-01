"""EspCalc device entry: retained Splash hold >=1000 ms, then retained Home.

MicroPython executes /main.py after boot.py.  The source tree is flat-uploaded
(src/main.py -> /main.py, src/firefly -> /firefly, ...).  Hardware setup stays
here; startup.DeviceShell owns the EspCalc startup and board event loop.
application receives RTC and 9 x 6 keyboard events through platform adapters.
Concrete pages live in views and framework controls in firefly.
"""
import gc
import os
import time

from core import ST7789
from core.storage import mount_sd, release_sd, SD_PATH
from core.keyboard import MatrixKeyboard, DEBOUNCE_MS, KEY_ROLES
from core.rtc import PCF8563
from views.common.status_bar import CLOCK_FALLBACK
from views.splash import MIN_VISIBLE_MS
from firefly.core.font import (install_ttf_fonts, install_icon_font,
                             install_prebaked_fonts, ICON_TTF_PATH,
                             TTF_DIR as FLASH_TTF_DIR, SD_TTF_DIR, PREBAKED_PATH)
from startup import DeviceShell, IdleKeyboard
from settings import SettingsStore
from firefly.platform.st7789 import DisplayST7789
from firefly import themes as firefly_themes
from firefly.platform.espcalc import EspCalcKeyboard

LOG_PATH = '/splash_timing.log'
LOOP_IDLE_MS = 5
# Display pixel format. RGB666 is available for experiments; RGB565 is the default.
DISPLAY_PIXEL_FORMAT = 'rgb565'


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


def run(live=True):
    """Draw Splash, hold >=1000 ms, then draw Home with the live RTC clock.

    live=True (boot default) also starts the RTC colon keyboard loop. live=False
    performs only the measured first Home frame for render/timing diagnostics.
    """
    boot = _now()
    gc.collect()
    firefly_themes.set_pixel_format(DISPLAY_PIXEL_FORMAT)
    print('ESPCALC_FIREFLY_BOOT 1')
    print('OTA_BOOT ' + _confirm_ota_boot())
    # The SD and LCD share SCK GPIO18 and MOSI GPIO6.  Give the card ownership
    # of SPI3 first, then attach the LCD as a second device on that same host.
    # If there is no card, retain the original private-SPI display path.
    storage = None
    shared_bus = None
    bus_name = 'private'
    storage, sd_error = mount_sd(SD_PATH)
    if storage is not None:
        try:
            info = storage.info()
            sv = os.statvfs(SD_PATH)
            print('SD_STORAGE_READY path=%s capacity_bytes=%d sector_bytes=%d free_bytes=%d' % (SD_PATH, info[0], info[1], sv[0] * sv[3]))
            from firefly_native import SharedSPI
            shared_bus = SharedSPI(baudrate=ST7789.SPI_HZ)
            display = ST7789(bus=shared_bus, pixel_format=DISPLAY_PIXEL_FORMAT)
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
        display = ST7789(pixel_format=DISPLAY_PIXEL_FORMAT)
    print('DISPLAY_READY landscape=%dx%d spi_hz=%d bus=%s pixel_format=%s' % (display.width, display.height, display.baudrate, bus_name, firefly_themes.pixel_format()))
    clock = None
    unavailable = None
    try:
        clock = PCF8563()
    except (OSError, ValueError) as exc:
        unavailable = '%s: %s' % (type(exc).__name__, exc)

    def _read_time(now_ms):
        text, _source, _detail, seconds = _sample_clock(clock, unavailable)
        return text, _colon_visible(text, seconds)

    def _open_keyboard():
        try:
            raw_keyboard = MatrixKeyboard()
        except Exception as exc:
            print('HOME_KEYBOARD UNAVAILABLE %s: %s' % (type(exc).__name__, exc))
            return IdleKeyboard()
        keymap = ','.join('KEY%d:%s' % (key, KEY_ROLES[key]) for key in sorted(KEY_ROLES))
        print('HOME_KEYBOARD READY debounce_ms=%d rows=%d cols=%d keymap=%s' % (DEBOUNCE_MS, 9, 6, keymap))
        return EspCalcKeyboard(raw_keyboard)

    def _idle_keyboard():
        return IdleKeyboard()

    def _focus_name(control):
        if control is None:
            return 'none'
        label = getattr(control, 'label', None)
        if label is not None:
            return getattr(label, 'value', label)
        return type(control).__name__

    shell = None
    t9_warm = None
    settings = SettingsStore()
    try:
        # The panel adapter is only a thin IDisplay port; the retained shell
        # owns Splash, the app stack and the long-lived event loop.
        shell = DeviceShell(
            DisplayST7789(display), _open_keyboard if live else _idle_keyboard,
            _read_time, initial_time=CLOCK_FALLBACK, initial_colon=True,
            renderer=None, clock=_now, now_ms=_now, backlight=display.set_backlight,
            settings=settings)
        shell.show_splash()
        splash_render_ms = shell.timings['splash_render_ms']
        print('SPLASH_RENDERED ms=%d' % splash_render_ms)
        print('SPLASH_VISIBLE min_ms=%d' % MIN_VISIBLE_MS)

        # Keep the existing fonts and fallback order while the live Splash
        # stays in GRAM. Its load time counts toward the minimum visible hold.
        # Offset-read lazily: no font bytes are copied into RAM.  First try the
        # trimmed face in internal Flash VFS (English/symbols/3755 common Han).
        # Only if it cannot be opened, try the full face on SD.  Baked masks stay
        # the first choice at glyph resolution and the fallback for every boot
        # without a usable TTF.
        font_load_started = _now()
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
        # Fluent icons for quick-app manifest codepoints.  Installed into the
        # same runtime as a separate 'icons' face; failure leaves the baked
        # apps icon as the fallback and never blocks boot.
        if ttf_runtime is not None:
            try:
                before = len(ttf_runtime.diagnostics)
                icon_ready = install_icon_font(ttf_runtime, ICON_TTF_PATH)
                for line in ttf_runtime.diagnostics[before:]:
                    print(line)
                print('FIREFLY_ICON_FONT ready=%d path=%s' % (int(bool(icon_ready)), ICON_TTF_PATH))
            except Exception as exc:
                print('TTF_FONT_UNAVAILABLE icons %s: %s' % (type(exc).__name__, exc))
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
        font_load_ms = _since(font_load_started)
        shell.timings['splash_font_load_ms'] = font_load_ms
        print('SPLASH_FONT_LOADED ms=%d' % font_load_ms)
        hold_before_render_ms = shell.hold_splash()

        # The hold is complete. Keep Splash in GRAM while sampling RTC and
        # building/laying out the retained Home stack off screen.
        clock_text, clock_source, clock_detail, clock_seconds = _sample_clock(clock, unavailable)
        colon = _colon_visible(clock_text, clock_seconds)
        print('HOME_CLOCK source=%s text=%s seconds=%s colon=%d detail=%s' % (
            clock_source, clock_text, clock_seconds, int(colon), clock_detail))
        shell.initial_time = clock_text
        shell.initial_colon = colon
        app = shell.start_home()
        shell.present_home()
        timings = shell.timings
        visible_lower_bound_ms = timings['visible_lower_bound_ms']
        boot_to_next_frame_ms = _since(boot)
        passed = visible_lower_bound_ms >= MIN_VISIBLE_MS

        initial_focus_name = _focus_name(app.focus_manager.focused)
        lines = [
            'ESPCALC_FIREFLY_BOOT 1',
            'FIREFLY_UI retained',
            'SPLASH_MIN_VISIBLE_MS %d' % MIN_VISIBLE_MS,
            'SPLASH_NEXT_SCREEN home',
            'HOME_CLOCK_SOURCE %s' % clock_source,
            'HOME_CLOCK_TEXT %s' % clock_text,
            'HOME_CLOCK_SECONDS %s' % clock_seconds,
            'HOME_INITIAL_COLON_VISIBLE %d' % int(colon),
            'HOME_INTERACTIVE %d' % int(live),
            'HOME_INITIAL_FOCUS %s' % initial_focus_name,
            'SPLASH_RENDER_MS %d' % splash_render_ms,
            'SPLASH_FONT_LOAD_MS %d' % timings['splash_font_load_ms'],
            'SPLASH_HELD_BEFORE_NEXT_RENDER_MS %d' % hold_before_render_ms,
            'SPLASH_NEXT_RENDER_MS %d' % timings['home_build_ms'],
            'SPLASH_VISIBLE_LOWER_BOUND_MS %d' % visible_lower_bound_ms,
            'SPLASH_NEXT_FRAME_SHOWN_MS %d' % timings['home_first_frame_ms'],
            'SPLASH_TOTAL_UNTIL_NEXT_FRAME_MS %d' % timings['total_until_next_frame_ms'],
            'SPLASH_BOOT_TO_NEXT_FRAME_MS %d' % boot_to_next_frame_ms,
            'RESULT %s SPLASH_VISIBLE_MS>=%d' % ('PASS' if passed else 'FAIL', MIN_VISIBLE_MS),
        ]
        _save_log(lines)
        if not passed:
            raise RuntimeError('splash hold below minimum')
        if not live:
            return True

        # Home has been presented and input is interactive.  Let the idle T9
        # worker warm its dictionary now instead of on the first editor key.
        try:
            from firefly.input_method import t9_input as t9_warm
            if t9_warm.start_default_pinyin_prewarm():
                print('T9_PREWARM_STARTED')
        except Exception as exc:
            print('T9_PREWARM_UNAVAILABLE %s: %s' % (type(exc).__name__, exc))
        print('HOME_LOOP retained idle_ms=%d' % LOOP_IDLE_MS)
        previous_time = (app.time_text, app.colon_visible)
        previous_focus = app.focus_manager.focused
        previous_action = app.last_action
        while True:
            pump_started = _now()
            shell.pump(pump_started)
            pump_us = _since(pump_started)
            host = app.ui_host
            current_time = (app.time_text, app.colon_visible)
            current_focus = app.focus_manager.focused
            current_action = app.last_action
            regions = host.last_regions if host.last_regions is not None else ()
            presented = host.present_count
            if current_action != previous_action:
                print('HOME_ACTION action=%s focus=%s pump_us=%d' % (
                    current_action[0], _focus_name(current_focus), pump_us))
            if current_focus is not previous_focus:
                print('HOME_FOCUS from=%s to=%s regions=%d presents=%d pump_us=%d' % (
                    _focus_name(previous_focus), _focus_name(current_focus),
                    len(regions), presented, pump_us))
            if current_time != previous_time:
                print('HOME_CLOCK_REFRESH text=%s colon=%d regions=%d presents=%d pump_us=%d' % (
                    current_time[0], int(current_time[1]), len(regions), presented, pump_us))
            previous_time = current_time
            previous_focus = current_focus
            previous_action = current_action
            time.sleep_ms(LOOP_IDLE_MS)
    finally:
        if t9_warm is not None:
            try:
                t9_warm.stop_default_pinyin_prewarm()
            except Exception:
                pass
        if shell is not None:
            shell.dispose()


def main():
    try:
        return run()
    except Exception as exc:
        # Avoid leaving a stale lit frame if initialisation failed.
        print('RESULT FAIL FIREFLY_BOOT %s: %s' % (type(exc).__name__, exc))
        raise


if __name__ == '__main__':
    main()
