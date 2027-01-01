"""Minimal mutable RGB565/RGB666 framebuffers for the retained Firefly host."""


class RGB565Surface:
    __slots__ = ("width", "height", "pixels")

    def __init__(self, width, height, background=None):
        if width <= 0 or height <= 0:
            raise ValueError("surface dimensions must be positive")
        self.width = width
        self.height = height
        self.pixels = bytearray(width * height * 2)
        if background is not None:
            self.fill(background)

    def fill(self, color):
        pattern = bytes(((color >> 8) & 0xff, color & 0xff))
        self.pixels[:] = pattern * (self.width * self.height)

    def crop(self, x, y, width, height):
        """Copy a rectangle into a small surface for show_region upload."""
        if x < 0 or y < 0 or width <= 0 or height <= 0 or x + width > self.width or y + height > self.height:
            raise ValueError("crop rectangle must be inside the surface")
        result = RGB565Surface(width, height)
        for row in range(height):
            source = ((y + row) * self.width + x) * 2
            target = row * width * 2
            result.pixels[target:target + width * 2] = self.pixels[source:source + width * 2]
        return result


Surface = RGB565Surface


class RGB666Surface:
    """ST7789 18-bit/pixel surface: three bytes per pixel, 6-bit colour left-aligned."""
    __slots__ = ("width", "height", "pixels")

    def __init__(self, width, height, background=None):
        if width <= 0 or height <= 0:
            raise ValueError("surface dimensions must be positive")
        self.width = width
        self.height = height
        self.pixels = bytearray(width * height * 3)
        if background is not None:
            self.fill(background)

    def fill(self, color):
        pattern = bytes(((color >> 16) & 0xfc, (color >> 8) & 0xfc, color & 0xfc))
        self.pixels[:] = pattern * (self.width * self.height)

    def crop(self, x, y, width, height):
        """Copy a rectangle into a small surface for show_region upload."""
        if x < 0 or y < 0 or width <= 0 or height <= 0 or x + width > self.width or y + height > self.height:
            raise ValueError("crop rectangle must be inside the surface")
        result = RGB666Surface(width, height)
        for row in range(height):
            source = ((y + row) * self.width + x) * 3
            target = row * width * 3
            result.pixels[target:target + width * 3] = self.pixels[source:source + width * 3]
        return result
