"""Quick-app sample: live clock laid out like Figma Applications/Clock."""
from quickapps.ui import Border, Button, StackPanel, TextBlock, theme_color

_time_block = None
_last = ''


def _update(ctx):
    global _last
    text = ctx.clock.time_text()
    if text != _last:
        _last = text
        _time_block.text.set(text)


def _exit(ctx):
    ctx.system.exit()


def on_start(ctx):
    global _time_block, _last
    _time_block = TextBlock(
        ctx.clock.time_text(), font='regular32',
        color=theme_color('on-background'), height=42, align='center',
        vertical_alignment='center')
    _time_block.bind_theme(_time_block.color, 'on-background')
    _last = ''
    # Clock: the 164 px time slot fills the content column above a 28 px
    # bottom button; the 42 px text line is vertically centred in the slot.
    time_slot = Border(height=164)
    time_slot.add(_time_block)
    root = StackPanel(padding=8, spacing=8)
    root.add(time_slot)
    root.add(Button('退出', action=lambda now_ms: _exit(ctx)))
    ctx.ui.set_root(root)
    _update(ctx)


def on_key(ctx, event):
    if event.kind == 'down' and str(event.key).lower() == 'exe':
        ctx.system.exit()
        return True
    return False


def on_tick(ctx):
    _update(ctx)
