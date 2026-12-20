"""Own the microSD card and the SPI3 host shared with the ST7789 panel.

The card driver initializes the bus (slot 2 = SPI3 on this port).  When a
card is mounted, main creates firefly_native.SharedSPI as a second device on
that bus and keeps this card object alive for the whole UI session.  Without
a card, nothing here is retained and the LCD falls back to its old private
machine.SPI bus.
"""
import gc
import machine
import os

SD_PATH = "/sd"
SD_HZ = 4_000_000
MISO, MOSI, SCK, CS = 48, 6, 18, 9


def mount_sd(path=SD_PATH, freq=SD_HZ):
    """Return (card, None) on success or (None, diagnostic) on failure.

    Any partial mount/device is released before returning the diagnostic, so
    the caller can safely fall back to a private LCD bus.
    """
    gc.collect()
    card = None
    mounted = False
    try:
        card = machine.SDCard(slot=2, width=1, miso=MISO, mosi=MOSI,
                              sck=SCK, cs=CS, freq=freq)
        os.mount(card, path)
        mounted = True
        return card, None
    except Exception as exc:
        if mounted:
            try:
                os.umount(path)
            except Exception:
                pass
        if card is not None:
            try:
                card.deinit()
            except Exception:
                pass
        return None, "%s: %s" % (type(exc).__name__, exc)


def release_sd(card, path=SD_PATH):
    """Unmount and release a card. Only call with no LCD device still attached."""
    if card is None:
        return
    try:
        os.umount(path)
    finally:
        try:
            card.deinit()
        finally:
            gc.collect()
