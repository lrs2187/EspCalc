"""Minimal ST7789 SPI display smoke test for the EspCalc 2.8-inch panel.

Run through tests/board_runner.py over the USB raw REPL. Uses hardware SPI2
(MicroPython SPI id=1) and the EspCalc N16R8 schematic pins. The panel has no
MISO/SDO connection, so this script can prove the SPI transactions complete
but the final picture needs visual confirmation.
"""
import gc
import machine
import time

SCK, MOSI = 18, 6
CS, DC, RST, BL = 16, 17, 7, 8
WIDTH, HEIGHT = 240, 320
SPI_HZ = 10_000_000

def be16(x):
    return bytes(((x >> 8) & 255, x & 255))

gc.collect()
# Backlight starts off while the controller is reset and configured.
bl = machine.Pin(BL, machine.Pin.OUT, value=0)
cs = machine.Pin(CS, machine.Pin.OUT, value=1)
dc = machine.Pin(DC, machine.Pin.OUT, value=1)
rst = machine.Pin(RST, machine.Pin.OUT, value=1)
spi = machine.SPI(1, baudrate=SPI_HZ, polarity=0, phase=0, sck=machine.Pin(SCK), mosi=machine.Pin(MOSI), firstbit=machine.SPI.MSB)
print('DISPLAY_INIT pins: sck=IO%d mosi=IO%d cs=IO%d dc=IO%d rst=IO%d bl=IO%d' % (SCK, MOSI, CS, DC, RST, BL))
print('DISPLAY_INIT spi=1 baud=%d w=%d h=%d' % (SPI_HZ, WIDTH, HEIGHT))

def command(cmd, data=None):
    cs.value(0)
    dc.value(0)
    spi.write(bytes((cmd,)))
    if data is not None:
        dc.value(1)
        spi.write(data)
    cs.value(1)

def reset_panel():
    rst.value(1)
    time.sleep_ms(10)
    rst.value(0)
    time.sleep_ms(20)
    rst.value(1)
    time.sleep_ms(150)

def init_panel():
    reset_panel()
    command(0x01)                      # SWRESET
    time.sleep_ms(150)
    command(0x11)                      # SLPOUT
    time.sleep_ms(120)
    command(0x3A, b'\x55')             # 16-bit RGB565 pixels
    command(0x36, b'\x00')             # portrait, top-to-bottom refresh
    command(0xB2, b'\x0c\x0c\x00\x33\x33')  # PORCTRL
    command(0xB7, b'\x35')             # GCTRL
    command(0xBB, b'\x19')             # VCOMS
    command(0xC0, b'\x2c')             # LCMCTRL
    command(0xC2, b'\x01')             # VDVVRHEN
    command(0xC3, b'\x12')             # VRHS
    command(0xC4, b'\x20')             # VDVS
    command(0xC6, b'\x0f')             # FRCTRL2
    command(0xD0, b'\xa4\xa1')         # PWCTRL1
    command(0xE0, b'\xd0\x04\x0d\x11\x13\x2b\x3f\x54\x4c\x18\x0d\x0b\x1f\x23')  # positive gamma
    command(0xE1, b'\xd0\x04\x0c\x11\x13\x2c\x3f\x44\x51\x2f\x1f\x1f\x20\x23')  # negative gamma
    command(0x20)                      # INVOFF: this panel otherwise shows a black white quadrant
    command(0x13)                      # NORON
    command(0x29)                      # DISPON
    time.sleep_ms(50)

def set_window(x0, y0, x1, y1):
    command(0x2A, be16(x0) + be16(x1))  # CASET inclusive pixel columns
    command(0x2B, be16(y0) + be16(y1))  # RASET inclusive pixel rows
    command(0x2C)                       # RAMWR

def fill_rect(x, y, w, h, color):
    set_window(x, y, x + w - 1, y + h - 1)
    pixel = be16(color)
    row = pixel * w
    cs.value(0)
    dc.value(1)
    for _ in range(h):
        spi.write(row)
    cs.value(1)

try:
    init_panel()
    print('PANEL_INIT_COMMANDS_SENT')
    # High-contrast four-quadrant test card. RGB565: red, green, blue, white.
    fill_rect(0, 0, 120, 160, 0xF800)
    fill_rect(120, 0, 120, 160, 0x07E0)
    fill_rect(0, 160, 120, 160, 0x001F)
    fill_rect(120, 160, 120, 160, 0xFFFF)
    print('FRAMEBUFFER_WRITTEN pixels=%d bytes=%d' % (WIDTH * HEIGHT, WIDTH * HEIGHT * 2))
    bl.value(1)
    dc.value(1)
    cs.value(1)
    time.sleep_ms(100)
    print('BACKLIGHT on GPIO%d=1' % BL)
    print('EXPECTED_VISUAL top-left=RED top-right=GREEN bottom-left=BLUE bottom-right=WHITE')
    print('RESULT DISPLAY_RAN VISUAL_CONFIRMATION_REQUIRED')
except Exception as exc:
    bl.value(0)
    print('RESULT FAIL %s: %s' % (type(exc).__name__, exc))
    raise