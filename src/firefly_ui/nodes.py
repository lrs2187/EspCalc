"""Immutable descriptions for the small declarative Firefly UI tree.

Views are plain functions or view() methods returning these nodes.  They do
not own MicroPython drivers or mutate pixels; Runtime and render_tree turn
the description into focus state, layout and a framebuffer.
"""


class Node:
    def __init__(self, x=0, y=0, width=None, height=None, key=None):
        self.x = x
        self.y = y
        self.width = width
        self.height = height
        self.key = key


class Box(Node):
    """A rectangle, optionally laying out children in a line or as an overlay.

    direction: free | vertical | horizontal
    align: cross-axis alignment (start | center | end | stretch)
    justify: main-axis alignment (start | center | end | between)
    """

    def __init__(self, children=None, width=None, height=None, x=0, y=0,
                 background=None, direction='free', gap=0, padding=0,
                 align='start', justify='start', key=None):
        Node.__init__(self, x, y, width, height, key)
        self.children = list(children or ())
        self.background = background
        self.direction = direction
        self.gap = gap
        self.padding = padding
        self.align = align
        self.justify = justify


class Text(Node):
    def __init__(self, content, font='regular14', color=None, x=0, y=0,
                 width=None, height=None, align='left', key=None):
        Node.__init__(self, x, y, width, height, key)
        self.content = content
        self.font = font
        self.color = color
        self.align = align


class Icon(Node):
    """A small monochrome icon glyph rendered from the bundled icon font."""

    def __init__(self, glyph='arrow_right', color=None, x=0, y=0,
                 width=16, height=16, key=None):
        Node.__init__(self, x, y, width, height, key)
        self.glyph = glyph
        self.color = color


class Image(Node):
    """A generated image asset (alpha + RGB565), never the full font/bitmap source."""

    def __init__(self, source='logo', x=0, y=0, width=32, height=32, key=None):
        Node.__init__(self, x, y, width, height, key)
        self.source = source


class Button(Node):
    """Material-style pill button (Fluent icons, Figma 2026-12-20 colours).

    style: default | primary
    icon: none | left | right
    state: rest | focused | disabled | auto
    'auto' lets Runtime own the focused state (the control must have a key).
    Primary and default disabled variants share the neutral disabled look;
    default rest/focused use the filled control container, without an outline.
    """

    def __init__(self, label='Button', style='default', icon='none',
                 state='rest', action=None, x=0, y=0, width=180, height=28,
                 key=None, glyph='arrow_right'):
        Node.__init__(self, x, y, width, height, key)
        self.label = label
        self.style = style
        self.icon = icon
        self.state = state
        self.action = action
        self.glyph = glyph


class TextField(Node):
    """Figma TextField: 32 px rounded well with optional icon, label and value.

    state: rest | focused | disabled | auto (Runtime owns auto focus).
    icon names index _assets.ICONS; None hides the leading icon.  label may be
    empty to hide it.  width defaults to the 198 px component width; screens
    may stretch it (the Menu instance is 304 px wide).
    """

    def __init__(self, value='Text', label='Label', state='rest', action=None,
                 icon='settings', x=0, y=0, width=198, height=32, key=None):
        Node.__init__(self, x, y, width, height, key)
        self.value = value
        self.label = label
        self.state = state
        self.action = action
        self.icon = icon


class InputSelect(Node):
    """Figma InputSelect option chip (33 px high; 4 px or pill corners)."""

    def __init__(self, label='你好', selected=False, x=0, y=0, width=None,
                 height=33, key=None):
        Node.__init__(self, x, y, width, height, key)
        self.label = label
        self.selected = selected


class Spacer(Node):
    """A flexible gap inside a Box with horizontal/vertical direction."""

    def __init__(self, flex=1, key=None):
        Node.__init__(self, key=key)
        self.flex = flex
