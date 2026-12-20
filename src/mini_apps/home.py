"""Home view matching Figma node 30:226 (320 x 240).

The four entries are real, focusable Firefly Button nodes.  A shell may pass
an action mapping to open implemented screens; the other actions remain
placeholder names. Home itself only renders the state supplied by the caller.
"""
from firefly_ui import Box, Button, Text, StatusBar, theme as _theme

WELCOME = "欢迎使用 ESP32-S3 Calc!"
HOME_BUTTON_WIDTH = 304
HOME_ENTRIES = (
    ("home-calculator", "计算器", "calculator", "primary", "calculator", 63),
    ("home-menu", "主菜单", "apps_list", "default", "menu", 99),
    ("home-apps", "快应用", "apps", "default", "apps", 135),
    ("home-settings", "设置", "settings", "default", "settings", 171),
)


def build_home(time_text, colon_visible=True, interactive=False, actions=None):
    """Build Home with the supplied clock display, e.g. RTC's ``17:28``.

    The shell reads a clock and passes its formatted value; the status band is
    the shared Firefly StatusBar rather than a Home-specific hard-coded time.
    """
    children = [
        StatusBar(time_text, colon_visible=colon_visible),
        Text(WELCOME, font="regular16", color=_theme.color("on_surface"), x=8, y=32,
             width=304, height=23, align="center", key="welcome"),
    ]
    for key, label, glyph, style, action, y in HOME_ENTRIES:
        children.append(Button(
            label, style=style, icon="left", glyph=glyph,
            state="auto" if interactive else "rest",
            action=actions.get(action, action) if actions is not None else action,
            x=8, y=y, width=HOME_BUTTON_WIDTH, height=28, key=key,
        ))
    return Box(width=320, height=240, background=_theme.color("background"),
               key="home", children=children)


class HomeApp:
    """Home description driven by a shell-provided clock display value."""

    def __init__(self, time_text, colon_visible=True, interactive=False):
        self.time_text = time_text
        self.colon_visible = colon_visible
        self.interactive = interactive

    def view(self):
        return build_home(self.time_text, colon_visible=self.colon_visible,
                          interactive=self.interactive)
