"""Quick-app sample: live clock laid out like Figma Applications/Clock."""
from quickapps.ui import Border, Button, ContentView, StackPanel, TextBlock, theme_color


class ClockView(ContentView):
    """The clock page: a 164 px time slot above a 28 px exit button."""

    __slots__ = ("_time_block", "_last")

    def __init__(self, ctx):
        ContentView.__init__(self)
        self._time_block = TextBlock(
            ctx.clock.time_text(), font='regular32',
            color=theme_color('on-background'), height=42, align='center',
            vertical_alignment='center')
        self._time_block.bind_theme(self._time_block.color, 'on-background')
        self._last = ''
        # The 164 px time slot fills the column above the bottom button;
        # the 42 px text line is vertically centred inside the slot.
        time_slot = Border(height=164)
        time_slot.add(self._time_block)
        layout = StackPanel(padding=8, spacing=8)
        layout.add(time_slot)
        layout.add(Button('退出', action=lambda now_ms: ctx.system.exit()))
        self.add(layout)
        self.update(ctx)

    def update(self, ctx):
        text = ctx.clock.time_text()
        if text != self._last:
            self._last = text
            self._time_block.text.set(text)


_view = None


def on_start(ctx):
    global _view
    _view = ClockView(ctx)
    ctx.set_view(_view)


def on_key(ctx, event):
    if event.kind == 'down' and str(event.key).lower() == 'exe':
        ctx.system.exit()
        return True
    return False


def on_tick(ctx):
    if _view is not None:
        _view.update(ctx)


def on_exit(ctx):
    global _view
    _view = None
