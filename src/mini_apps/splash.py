"""Splash view matching Figma node 29:134 (320 x 240)."""
from firefly_ui import Box, Text, Image, theme as _theme

MIN_VISIBLE_MS = 1000


def build_splash():
    return Box(width=320, height=240, background=_theme.color('background'), children=[
        Text('ESP32-S3 Calc', font='regular32', color=_theme.color('on_surface'),
             x=16, y=16, width=208, height=46, align='center', key='title'),
        Text('启动中...', font='regular24', color=_theme.color('on_surface_variant'),
             x=16, y=189, width=92, height=35, key='status'),
        Image('logo', x=230, y=192, width=32, height=32, key='brand-logo'),
        Text('lrsgzs', font='regular14', color=_theme.color('on_surface_variant'),
             x=266, y=198, width=38, height=20, align='right', key='brand-name'),
    ], key='splash')


class SplashApp:
    """Read-only splash description; the shell enforces MIN_VISIBLE_MS."""

    def view(self):
        return build_splash()
