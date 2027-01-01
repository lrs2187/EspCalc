"""Compile retained controls to the clipped native engine scene descriptor."""

# Keep these values in sync with the Kinds in firefly_engine.h.
KIND_BOX = 0
KIND_TEXT = 1
KIND_ICON = 2
KIND_IMAGE = 3
KIND_BUTTON = 4
KIND_SPACER = 5
KIND_OTHER = 6
KIND_TEXTFIELD = 7
KIND_INPUTSELECT = 8
KIND_CHECKBOX = 9
KIND_SWITCH = 10


def theme_tokens():
    """Populate ff_theme's fixed slots from canonical Figma roles, then geometry.

    ff_theme keeps its C ABI names. Its outline slot receives outline-variant,
    outline_variant receives outline, focus receives secondary, control_container
    receives surface-variant and field_label receives on-surface-variant.
    """
    from .. import themes as _theme
    return (_theme.color("background"), _theme.color("on-surface"),
            _theme.color("on-primary"), _theme.color("primary"),
            _theme.color("outline-variant"), _theme.color("outline"),
            _theme.color("secondary"), _theme.BUTTON_WIDTH, _theme.BUTTON_HEIGHT,
            _theme.FOCUS_OUTSET, _theme.color("surface-variant"),
            _theme.color("on-surface-variant"))


def compile_controls(root):
    """Return (nodes, glyphs, images, theme) in legacy native row format.

    The retained layout owns absolute Control.bounds.  For the native paint
    pass every control becomes a root-level free-layout node in pre-order:
    its background/own content is painted in the same order as a real tree.
    The original parent/child relation is intentionally not sent to ff_layout
    (all bounds are already final); ff_layout is only the painter's input.
    """
    from ..core import assets as _assets
    from ..core import font as _fonts
    from .. import themes as _theme
    from ..core.text_value import single_line
    from ..core.control import flatten_controls, effective_clips
    from ..controls.basic import (BUTTON_ICONS, BUTTON_STYLES, CONTROL_STATES,
        SWITCH_ICONS, Border, Button, CheckBox, Image, Switch, TextBlock)
    from ..controls.fields import Icon, TextField, InputSelect

    controls = flatten_controls(root)
    if not controls:
        raise ValueError("root must be a Control")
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
            append_glyph(_fonts.resolve_glyph(font, ch))
        return start, len(text), metrics[0], metrics[1]

    def icon_glyph(value):
        # Baked glyph names remain the default; an integer is a Fluent
        # codepoint from a quick-app manifest resolved through the icon TTF.
        if isinstance(value, int) and not isinstance(value, bool):
            try:
                return _fonts.resolve_glyph(_fonts.ICON_FONT, chr(value))
            except ValueError:
                # Icon face unavailable (old bundle) or unmapped codepoint:
                # degrade to the always-baked apps icon.
                return _assets.ICONS['apps']
        return _assets.ICONS[value]

    count = len(controls)
    for index, control in enumerate(controls):
        bounds = control.bounds
        if bounds is None:
            raise ValueError("control must be arranged before rendering")
        x, y, width, height = bounds
        first_child = 1 if index == 0 and count > 1 else -1
        next_sibling = index + 1 if index > 0 and index + 1 < count else -1
        if isinstance(control, Border):
            background = control.background.value
            row = [KIND_BOX, x, y, width, height, first_child, next_sibling,
                   -1 if background is None else background, 0, 0, 0, 0, 0]
        elif isinstance(control, TextBlock):
            start, glyph_count, font_height, bias = append_text_run(control.text.value, control.font)
            text_align = 1 if control.align == 'center' else (2 if control.align == 'right' else 0)
            color = control.color.value
            row = [KIND_TEXT, x, y, width, height, first_child, next_sibling,
                   -1 if color is None else color, text_align, start, glyph_count,
                   font_height, bias]
        elif isinstance(control, Button):
            if control.style not in BUTTON_STYLES:
                raise ValueError("unknown button style: %s" % control.style)
            style_code = BUTTON_STYLES.index(control.style)
            if control.icon not in BUTTON_ICONS:
                raise ValueError("unknown button icon: %s" % control.icon)
            icon_code = BUTTON_ICONS.index(control.icon)
            if control.state.value not in CONTROL_STATES:
                raise ValueError("unknown button state: %s" % control.state.value)
            state_code = CONTROL_STATES.index(control.state.value)
            start, glyph_count, font_height, bias = append_text_run(control.label.value, 'regular16')
            if icon_code:
                if control.glyph is None:
                    raise ValueError('button with an icon requires a glyph')
                glyph_index = append_glyph(icon_glyph(control.glyph))
            else:
                glyph_index = -1
            if icon_code in (3, 4):
                if control.trailing_glyph is None:
                    raise ValueError('button with two icons requires a trailing glyph')
                right_glyph_index = append_glyph(icon_glyph(control.trailing_glyph))
            else:
                right_glyph_index = -1
            row = [KIND_BUTTON, x, y, width, height, first_child, next_sibling,
                   style_code, icon_code, state_code, start, glyph_count, glyph_index,
                   font_height, bias, 1 if control.label.value == 'Button' else 0,
                   right_glyph_index]
            if icon_code == 4:
                trailing_label = control.trailing_label.value
                if not isinstance(trailing_label, str):
                    raise ValueError('button with two labels requires a trailing label')
                trailing_start, trailing_count, trailing_height, trailing_bias = append_text_run(
                    trailing_label, 'regular14')
                # Disabled normalizes both styles to the neutral on-surface-variant
                # trailing label, as Figma's Primary/BothLabel/Disabled shows.
                trailing_color = (_theme.color('on-surface-variant')
                                  if style_code == 0 or state_code == 2
                                  else _theme.color('primary-container'))
                # BothLabel appends its second text frame and colour after the
                # legacy 17 columns; the other Button variants keep that prefix.
                row += [trailing_start, trailing_count, trailing_height,
                        trailing_bias, trailing_color]
        elif isinstance(control, CheckBox):
            if control.state.value not in CONTROL_STATES:
                raise ValueError("unknown checkbox state: %s" % control.state.value)
            state_code = CONTROL_STATES.index(control.state.value)
            selected = 1 if control.selected.value else 0
            start, glyph_count, font_height, bias = append_text_run(control.label.value, 'regular16')
            glyph_index = append_glyph(_assets.CHECK_MARK) if selected else -1
            row = [KIND_CHECKBOX, x, y, width, height, first_child, next_sibling,
                   selected, 0, state_code, start, glyph_count, glyph_index,
                   font_height, bias, 0, -1]
        elif isinstance(control, Switch):
            if control.state.value not in CONTROL_STATES:
                raise ValueError("unknown switch state: %s" % control.state.value)
            state_code = CONTROL_STATES.index(control.state.value)
            if control.icon not in SWITCH_ICONS:
                raise ValueError("unknown switch icon: %s" % control.icon)
            icon_code = SWITCH_ICONS.index(control.icon)
            selected = 1 if control.selected.value else 0
            start, glyph_count, font_height, bias = append_text_run(control.label.value, 'regular16')
            if icon_code:
                if control.glyph is None:
                    raise ValueError("switch with a leading icon requires a glyph")
                glyph_index = append_glyph(_assets.ICONS[control.glyph])
            else:
                glyph_index = -1
            row = [KIND_SWITCH, x, y, width, height, first_child, next_sibling,
                   selected, icon_code, state_code, start, glyph_count, glyph_index,
                   font_height, bias, 0, -1]
        elif isinstance(control, Icon):
            glyph_index = append_glyph(_assets.ICONS[control.glyph])
            color = control.color.value
            row = [KIND_ICON, x, y, width, height, first_child, next_sibling,
                   -1 if color is None else color, glyph_index]
        elif isinstance(control, Image):
            images.append(_assets.IMAGES[control.source.value])
            row = [KIND_IMAGE, x, y, width, height, first_child, next_sibling,
                   len(images) - 1]
        elif isinstance(control, TextField):
            state_code = {'rest': 0, 'focused': 1, 'disabled': 2}.get(control.state)
            if state_code is None:
                raise ValueError('unknown text field state: %s' % control.state)
            value = single_line(control.value.value)
            value_start, value_count, value_height, value_bias = append_text_run(value, 'regular16')
            label = control.label.value
            if label:
                label_start, label_count, label_height, label_bias = append_text_run(label, 'regular14')
                label_color = _theme.color('on-surface-variant')
            else:
                label_start, label_count, label_height, label_bias = -1, 0, 0, 0
                label_color = -1
            icon_index = append_glyph(_assets.ICONS[control.icon]) if control.icon is not None else -1
            row = [KIND_TEXTFIELD, x, y, width, height, first_child, next_sibling,
                   _theme.color('on-surface') if state_code == 2 else _theme.color('surface-variant'),
                   _theme.color('on-surface'), state_code,
                   value_start, value_count, icon_index, value_height, value_bias,
                   8, -1, 0, label_start, label_count, label_height, label_bias, label_color]
        elif isinstance(control, InputSelect):
            if control.width.value is None:
                raise ValueError('input select must be measured before rendering')
            start, glyph_count, font_height, bias = append_text_run(control.label.value, 'regular16')
            selected = control.selected.value
            row = [KIND_INPUTSELECT, x, y, width, height, first_child, next_sibling,
                   _theme.color('primary') if selected else _theme.color('surface-variant'),
                   _theme.color('on-primary') if selected else _theme.color('on-surface-variant'),
                   0, start, glyph_count, -1, font_height, bias, 100 if selected else 4,
                   _theme.color('outline') if selected else _theme.color('outline-variant'),
                   1, -1, 0, 0, 0, -1]
        else:
            raise TypeError("unsupported retained control: %s" % type(control).__name__)
        rows.append(row)
    return tuple(rows), tuple(glyphs), tuple(images), theme_tokens()


def compile_node_clips(root, width, height):
    """Return one effective clip per compiled row, in flatten order.

    A control may narrow its own subtree through ``_clip_bounds()`` (the basic
    class returns None).  Children inherit the intersection, so a viewport clip
    also constrains descendants with their own clips.  Empty rectangles use a
    zero width/height, which the native painter treats as a hidden subtree.
    """
    from ..core.control import flatten_controls, effective_clips

    if width <= 0 or height <= 0:
        raise ValueError("node clips need positive surface dimensions")
    controls = flatten_controls(root)
    if not controls:
        raise ValueError("root must be a Control")
    return effective_clips(controls, width, height)
