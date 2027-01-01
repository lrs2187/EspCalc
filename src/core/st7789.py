"""ESPCalc's 2.8-inch ST7789 panel as a 320 x 240 landscape display.

This is the only layer that touches SPI/Pin for the LCD.  Firefly UI hands it
an RGB565 or RGB666 Surface; applications never address the panel directly.  By default
it owns machine.SPI(1).  A board configuration that must share SCK/MOSI with
the microSD card can instead pass the native SharedSPI transport as `bus`,
after the SD card has initialized SPI3 on those pins.
Wiring (docs/hardware/pinout.md): SCK IO18, MOSI IO6, CS IO16, DC IO17,
RESET IO7, backlight enable IO8 (active high through AO3400A).
"""
import time
import machine


class ST7789:
    WIDTH = 320
    HEIGHT = 240
    SPI_HZ = 10_000_000
    # Landcape with origin at the portrait bottom-left (180 degrees from the
    # first 0x60 attempt, which the hardware check reported upside down).
    _MADCTL_LANDSCAPE = 0xA0
    PIXEL_FORMATS = {'rgb565': b'\x55', 'rgb666': b'\x66'}

    def __init__(self, spi_id=1, baudrate=SPI_HZ, bus=None, pixel_format='rgb565'):
        if pixel_format not in self.PIXEL_FORMATS:
            raise ValueError('unsupported pixel format: %s' % (pixel_format,))
        self.width = self.WIDTH
        self.height = self.HEIGHT
        self.baudrate = baudrate
        self.pixel_format = pixel_format
        # Keep the backlight off until a frame is in GRAM: no white flash.
        self.bl = machine.Pin(8, machine.Pin.OUT, value=0)
        self.cs = machine.Pin(16, machine.Pin.OUT, value=1)
        self.dc = machine.Pin(17, machine.Pin.OUT, value=1)
        self.rst = machine.Pin(7, machine.Pin.OUT, value=1)
        # `bus` is an already-initialized shared SPI transport (board-only);
        # keep its owner/SD card alive for as long as this display uses it.
        self.spi = bus if bus is not None else machine.SPI(
            spi_id, baudrate=baudrate, polarity=0, phase=0,
            sck=machine.Pin(18), mosi=machine.Pin(6),
            firstbit=machine.SPI.MSB)
        self.backlight_on = False
        self._init_panel()

    @staticmethod
    def _be16(value):
        return bytes(((value >> 8) & 255, value & 255))

    def _command(self, cmd, data=None):
        self.cs.value(0)
        self.dc.value(0)
        self.spi.write(bytes((cmd,)))
        if data is not None:
            self.dc.value(1)
            self.spi.write(data)
        self.cs.value(1)

    def _reset(self):
        self.rst.value(1)
        time.sleep_ms(10)
        self.rst.value(0)
        time.sleep_ms(20)
        self.rst.value(1)
        time.sleep_ms(150)

    def _init_panel(self):
        self._reset()
        self._command(0x01)                    # SWRESET
        time.sleep_ms(150)
        self._command(0x11)                    # SLPOUT
        time.sleep_ms(120)
        self._command(0x3A, self.PIXEL_FORMATS[self.pixel_format])  # COLMOD: RGB565/RGB666
        self._command(0x36, bytes((self._MADCTL_LANDSCAPE,)))
        self._command(0xB2, b'\x0c\x0c\x00\x33\x33')  # PORCTRL
        self._command(0xB7, b'\x35')           # GCTRL
        self._command(0xBB, b'\x19')           # VCOMS
        self._command(0xC0, b'\x2c')           # LCMCTRL
        self._command(0xC2, b'\x01')           # VDVVRHEN
        self._command(0xC3, b'\x12')           # VRHS
        self._command(0xC4, b'\x20')           # VDVS
        self._command(0xC6, b'\x0f')           # FRCTRL2
        self._command(0xD0, b'\xa4\xa1')       # PWCTRL1
        self._command(0xE0, b'\xd0\x04\x0d\x11\x13\x2b\x3f\x54\x4c\x18\x0d\x0b\x1f\x23')
        self._command(0xE1, b'\xd0\x04\x0c\x11\x13\x2c\x3f\x44\x51\x2f\x1f\x1f\x20\x23')
        self._command(0x20)                    # INVOFF: required by this panel
        self._command(0x13)                    # NORON
        self._command(0x29)                    # DISPON
        time.sleep_ms(50)

    def set_backlight(self, on=True):
        self.backlight_on = bool(on)
        self.bl.value(1 if on else 0)

    def show(self, surface):
        """Copy a full pixel Surface to GRAM.  The old frame stays visible
        throughout this CPU-to-display transfer; backlight state is unchanged.
        """
        if surface.width != self.width or surface.height != self.height:
            raise ValueError('ST7789 expects a 320 x 240 surface')
        self.cs.value(0)
        self.dc.value(0)
        self.spi.write(b'\x2a')  # CASET
        self.dc.value(1)
        self.spi.write(self._be16(0) + self._be16(self.width - 1))
        self.cs.value(1)
        self.cs.value(0)
        self.dc.value(0)
        self.spi.write(b'\x2b')  # RASET
        self.dc.value(1)
        self.spi.write(self._be16(0) + self._be16(self.height - 1))
        self.cs.value(1)
        self.cs.value(0)
        self.dc.value(0)
        self.spi.write(b'\x2c')  # RAMWR
        self.dc.value(1)
        self.spi.write(surface.pixels)
        self.cs.value(1)

    def show_region(self, surface, x, y):
        """Replace only a rectangular window, leaving all other GRAM intact.

        surface contains just the w*h replacement pixels in row-major
        RGB565 (2-byte) or RGB666 (3-byte) order.  The shell uses this for the small status clock so blinking does
        not redraw the whole Home screen or stall the key scanner.
        """
        w, h = surface.width, surface.height
        if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > self.width or y + h > self.height:
            raise ValueError('status region is outside the 320 x 240 panel')
        self._command(0x2a, self._be16(x) + self._be16(x + w - 1))
        self._command(0x2b, self._be16(y) + self._be16(y + h - 1))
        self.cs.value(0)
        self.dc.value(0)
        self.spi.write(b'\x2c')
        self.dc.value(1)
        self.spi.write(surface.pixels)
        self.cs.value(1)
