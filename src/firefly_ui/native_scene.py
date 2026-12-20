"""Compile a Firefly node tree into the compact native scene descriptor.

The declarative Python nodes remain the public source of truth.  This module is
the single place that knows how to flatten them for the C engine: node rows are
in document (pre-order) order and reference children, sibling, glyph runs and
images by index.  The descriptor is plain tuples of ints/bytes so the thin
MicroPython binding needs no attribute lookups or imports of Python modules.
"""
from . import _assets
from . import fonts as _fonts
from .nodes import Box, Text, Icon, Image, Button, Spacer, TextField, InputSelect
from . import theme as _theme
from .theme import BUTTON_WIDTH, BUTTON_HEIGHT, FOCUS_OUTSET
from .text_value import single_line

# Keep these values in sync with the enums in firefly_engine.h.
KIND_BOX = 0
KIND_TEXT = 1
KIND_ICON = 2
KIND_IMAGE = 3
KIND_BUTTON = 4
KIND_SPACER = 5
KIND_OTHER = 6
KIND_TEXTFIELD = 7
KIND_INPUTSELECT = 8

def theme_tokens():
    """ff_theme field order: active semantic colours, then geometry tokens."""
    return (_theme.color("background"), _theme.color("on_surface"),
            _theme.color("on_primary"), _theme.color("primary"),
            _theme.color("outline"), _theme.color("outline_variant"),
            _theme.color("focus"), BUTTON_WIDTH, BUTTON_HEIGHT, FOCUS_OUTSET,
            _theme.color("control_container"))


def compile_scene(root, focused_key=None):
    """Return ``(nodes, glyphs, images, theme)`` for the native engine.

    ``focused_key`` resolves Button(state="auto") exactly as Runtime does in
    the reference renderer.  Validation happens before the native module sees
    the descriptor (Button variants/states, font glyphs and asset names).
    """
    rows = []
    glyphs = []
    images = []

    def append_glyph(g):
        glyphs.append((g[0], g[1], g[2], g[3], g[4], g[5]))
        return len(glyphs) - 1

    def append_text_run(text, font):
        metrics = _assets.FONT_METRICS[font]
        start = len(glyphs)
        for ch in text:
            # Prefer the baked subset (stable goldens and no SD access); any
            # other character is rasterized on demand by the full TTF.
            append_glyph(_fonts.resolve_glyph(font, ch))
        return start, len(text), metrics[0], metrics[1]

    def add(node):
        kind = KIND_OTHER
        row = None
        if isinstance(node, Box):
            direction = 1 if node.direction == "horizontal" else (2 if node.direction != "free" else 0)
            align = {"center": 1, "end": 2}.get(node.align, 0)
            justify = {"center": 1, "end": 2, "between": 3}.get(node.justify, 0)
            kind = KIND_BOX
            row = [kind, node.x, node.y, node.width, node.height, -1, -1,
                   node.background, direction, node.gap, node.padding, align, justify]
        elif isinstance(node, Text):
            start, count, font_height, bias = append_text_run(node.content, node.font)
            text_align = 1 if node.align == "center" else (2 if node.align == "right" else 0)
            kind = KIND_TEXT
            row = [kind, node.x, node.y, node.width, node.height, -1, -1,
                   node.color, text_align, start, count, font_height, bias]
        elif isinstance(node, Icon):
            glyph_index = append_glyph(_assets.ICONS[node.glyph])
            kind = KIND_ICON
            row = [kind, node.x, node.y, node.width, node.height, -1, -1,
                   node.color, glyph_index]
        elif isinstance(node, Image):
            image_index = len(images)
            images.append(_assets.IMAGES[node.source])
            kind = KIND_IMAGE
            row = [kind, node.x, node.y, node.width, node.height, -1, -1, image_index]
        elif isinstance(node, Button):
            style, icon = node.style, node.icon
            if style == "default":
                style_code = 0
            elif style == "primary":
                style_code = 1
            else:
                raise ValueError("unknown button variant: %s/%s" % (style, icon))
            if icon == "none":
                icon_code = 0
            elif icon == "left":
                icon_code = 1
            elif icon == "right":
                icon_code = 2
            else:
                raise ValueError("unknown button variant: %s/%s" % (style, icon))
            state = node.state
            if state == "auto":
                state = "focused" if focused_key is not None and focused_key == node.key else "rest"
            if state == "rest":
                state_code = 0
            elif state == "focused":
                state_code = 1
            elif state == "disabled":
                state_code = 2
            else:
                raise ValueError("unknown button state: %s" % state)
            start, count, font_height, bias = append_text_run(node.label, "regular16")
            glyph_index = append_glyph(_assets.ICONS[node.glyph]) if icon_code else -1
            kind = KIND_BUTTON
            row = [kind, node.x, node.y, node.width, node.height, -1, -1,
                   style_code, icon_code, state_code, start, count, glyph_index,
                   font_height, bias, 1 if node.label == "Button" else 0]
        elif isinstance(node, TextField):
            state = node.state
            if state == "auto":
                state = "focused" if focused_key is not None and focused_key == node.key else "rest"
            state_code = {"rest": 0, "focused": 1, "disabled": 2}.get(state)
            if state_code is None:
                raise ValueError("unknown text field state: %s" % state)
            value_start, value_count, value_height, value_bias = append_text_run(single_line(node.value), "regular16")
            if node.label:
                label_start, label_count, label_height, label_bias = append_text_run(node.label, "regular14")
                label_color = _theme.color("field_label")
            else:
                label_start, label_count, label_height, label_bias = -1, 0, 0, 0
                label_color = -1
            icon_index = append_glyph(_assets.ICONS[node.icon]) if node.icon is not None else -1
            kind = KIND_TEXTFIELD
            row = [kind, node.x, node.y, node.width or 198, node.height or 32, -1, -1,
                   _theme.color("on_surface") if state_code == 2 else _theme.color("field_container"),
                   _theme.color("on_surface"), state_code,
                   value_start, value_count, icon_index, value_height, value_bias,
                   8, -1, 0, label_start, label_count, label_height, label_bias, label_color]
        elif isinstance(node, InputSelect):
            if not isinstance(node.selected, bool):
                raise ValueError("input select selected must be a bool")
            if not isinstance(node.label, str) or not node.label:
                raise ValueError("input select label must be a non-empty string")
            start, count, font_height, bias = append_text_run(node.label, "regular16")
            if node.width is not None:
                width = node.width
            else:
                width = 18
                for ch in node.label:
                    width += _fonts.resolve_glyph("regular16", ch)[4]
            kind = KIND_INPUTSELECT
            row = [kind, node.x, node.y, width, node.height or 33, -1, -1,
                   _theme.color("primary") if node.selected else _theme.color("control_container"),
                   _theme.color("on_primary") if node.selected else _theme.color("select_default_foreground"),
                   0, start, count, -1, font_height, bias, 100 if node.selected else 4,
                   _theme.color("select_outline") if node.selected else _theme.color("field_outline"),
                   1, -1, 0, 0, 0, -1]
        elif isinstance(node, Spacer):
            kind = KIND_SPACER
            row = [kind, node.x, node.y, node.width, node.height, -1, -1, node.flex]
        else:
            row = [kind, node.x, node.y, node.width, node.height, -1, -1]
        index = len(rows)
        if row is None:
            # All Firefly node kinds are handled above; keep Unknown non-Box safe.
            raise RuntimeError("unreachable Firefly node kind")
        rows.append(row)
        if kind == KIND_BOX:
            previous = -1
            for child in node.children:
                child_index = add(child)
                if previous < 0:
                    rows[index][5] = child_index
                else:
                    rows[previous][6] = child_index
                previous = child_index
        return index

    add(root)
    return tuple(rows), tuple(glyphs), tuple(images), theme_tokens()
