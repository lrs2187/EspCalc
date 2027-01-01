"""Retained Splash page matching the existing Figma design asset."""
from firefly.controls.basic import Image, TextBlock
from firefly.controls.canvas import Canvas

MIN_VISIBLE_MS = 1000


class SplashView(Canvas):
    """The boot brand page; the device shell owns its minimum visible hold."""
    __slots__ = ("title", "status", "image", "brand")

    def __init__(self):
        from firefly import themes as _theme
        Canvas.__init__(self, width=320, height=240,
                         background=_theme.color('background'))
        self.bind_theme(self.background, 'background')
        self.title = self.place(TextBlock(
            'ESP32-S3 Calc', font='regular32', color=_theme.color('on-background'),
            width=208, height=46, align='center'), 16, 16)
        self.title.bind_theme(self.title.color, 'on-background')
        self.status = self.place(TextBlock(
            '启动中...', font='regular24', color=_theme.color('secondary'),
            width=92, height=35), 16, 189)
        self.status.bind_theme(self.status.color, 'secondary')
        self.image = self.place(Image('logo', width=32, height=32), 230, 192)
        self.brand = self.place(TextBlock(
            'lrsgzs', font='regular14', color=_theme.color('secondary'),
            width=38, height=20, align='right'), 266, 198)
        self.brand.bind_theme(self.brand.color, 'secondary')


def build_splash():
    return SplashView()
