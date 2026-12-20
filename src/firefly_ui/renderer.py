"""Layout and painting for Firefly UI nodes.  Shared by device and preview."""
from . import _assets
from . import fonts as _fonts
from . import theme as _theme
from .theme import BUTTON_WIDTH, BUTTON_HEIGHT
from .nodes import Box, Text, Icon, Image, Button, Spacer, TextField, InputSelect
from . import surface as _surface_backend
from .surface import Surface
from .native_scene import compile_scene
from .text_value import single_line


class LayoutBox:
    __slots__ = ('node', 'x', 'y', 'width', 'height', 'children')

    def __init__(self, node, x, y, width, height):
        self.node = node
        self.x = x
        self.y = y
        self.width = width
        self.height = height
        self.children = []


def measure_text(text, font):
    width = 0
    for ch in text:
        width += _fonts.resolve_glyph(font, ch)[4]
    return width


def text_height(font):
    return _assets.FONT_METRICS[font][0]


def _intrinsic(node):
    if isinstance(node, Text):
        return measure_text(node.content, node.font), text_height(node.font)
    if isinstance(node, Button):
        return (node.width or BUTTON_WIDTH, node.height or BUTTON_HEIGHT)
    if isinstance(node, TextField):
        return (node.width or 198, node.height or 32)
    if isinstance(node, InputSelect):
        width = node.width if node.width is not None else measure_text(node.label, 'regular16') + 18
        return (width, node.height or 33)
    if isinstance(node, Spacer):
        return 0, 0
    return (node.width or 0), (node.height or 0)


def _layout_node(node, x, y, width, height, box):
    box.x = x
    box.y = y
    box.width = width
    box.height = height
    if not isinstance(node, Box):
        return
    if node.direction == 'free':
        for child in node.children:
            cw, ch = _intrinsic(child)
            cw = child.width or cw
            ch = child.height or ch
            cb = LayoutBox(child, x + child.x, y + child.y, cw, ch)
            _layout_node(child, cb.x, cb.y, cb.width, cb.height, cb)
            box.children.append(cb)
        return
    pad = node.padding
    inner_x = x + pad
    inner_y = y + pad
    inner_w = max(0, width - 2 * pad)
    inner_h = max(0, height - 2 * pad)
    horizontal = node.direction == 'horizontal'
    main_available = inner_w if horizontal else inner_h
    cross_available = inner_h if horizontal else inner_w
    gaps = node.gap * max(0, len(node.children) - 1)
    fixed = 0
    total_flex = 0
    sizes = []
    for child in node.children:
        cw, ch = _intrinsic(child)
        cw = child.width if child.width is not None else cw
        ch = child.height if child.height is not None else ch
        if isinstance(child, Spacer) or (horizontal and child.width is None) or ((not horizontal) and child.height is None):
            # Only Spacer flexes; ordinary nodes use explicit or intrinsic size.
            pass
        if isinstance(child, Spacer):
            sizes.append([None, None])
            total_flex += child.flex or 1
        else:
            sizes.append([cw, ch])
            fixed += cw if horizontal else ch
    remaining = max(0, main_available - fixed - gaps)
    pos = inner_x if horizontal else inner_y
    extra_gap = 0
    if total_flex:
        cursor = pos
        for i, child in enumerate(node.children):
            cb = sizes[i]
            if isinstance(child, Spacer):
                main_size = remaining * (child.flex or 1) // total_flex
                cross_size = 0
            else:
                main_size = cb[0] if horizontal else cb[1]
                cross_size = cb[1] if horizontal else cb[0]
            if horizontal:
                cb_w, cb_h = main_size, (cross_size or cross_available)
                cy_off = 0
                if not isinstance(child, Spacer) and child.height is None and node.align in ('center', 'end'):
                    cy_off = 0
                cx, cy = cursor, inner_y + cy_off
            else:
                cb_w, cb_h = (cross_size or cross_available), main_size
                cx, cy = inner_x, cursor
            cc = LayoutBox(child, cx, cy, cb_w, cb_h)
            _layout_node(child, cx, cy, cb_w, cb_h, cc)
            box.children.append(cc)
            cursor += main_size + node.gap
        return
    # Fixed-size children: apply justify on main axis and align on cross axis.
    if node.justify == 'center':
        pos += remaining // 2
    elif node.justify == 'end':
        pos += remaining
    elif node.justify == 'between' and len(node.children) > 1:
        extra_gap = remaining // (len(node.children) - 1)
    for i, child in enumerate(node.children):
        cw, ch = sizes[i]
        main_size = cw if horizontal else ch
        cross_size = ch if horizontal else cw
        cross_pos = (inner_y if horizontal else inner_x)
        if node.align == 'center':
            cross_pos += (cross_available - cross_size) // 2
        elif node.align == 'end':
            cross_pos += cross_available - cross_size
        if horizontal:
            cx, cy, cb_w, cb_h = pos, cross_pos, cw, (cross_size or inner_h)
        else:
            cx, cy, cb_w, cb_h = cross_pos, pos, (cross_size or inner_w), ch
        cc = LayoutBox(child, cx, cy, cb_w, cb_h)
        _layout_node(child, cx, cy, cb_w, cb_h, cc)
        box.children.append(cc)
        pos += main_size + node.gap + extra_gap


def layout_tree(root, width, height):
    backend = _surface_backend._native
    if backend is not None:
        # The C engine computes every LayoutBox rectangle in one pass.  Only
        # the thin result tree is rebuilt in Python for the public return type.
        rects = backend.layout(compile_scene(root), width, height)
        return _native_layout_boxes(root, rects)
    rw = root.width if root.width is not None else width
    rh = root.height if root.height is not None else height
    box = LayoutBox(root, root.x, root.y, rw, rh)
    _layout_node(root, root.x, root.y, rw, rh, box)
    return box


def _native_layout_boxes(root, rects):
    """Rebind native pre-order rectangles to the public LayoutBox tree."""
    iterator = iter(rects)

    def rebuild(node):
        x, y, width, height = next(iterator)
        box = LayoutBox(node, x, y, width, height)
        if isinstance(node, Box):
            for child in node.children:
                box.children.append(rebuild(child))
        return box

    return rebuild(root)


def draw_text(surface, text, font, x, y, color=None, opacity=255,
              align='left', box_width=None):
    if color is None:
        color = _theme.color("on_surface")
    metrics = _assets.FONT_METRICS[font]
    bias = metrics[1]
    total = measure_text(text, font)
    origin = x
    if box_width is not None:
        if align == 'center':
            origin = x + (box_width - total + 1) // 2
        elif align == 'right':
            origin = x + box_width - total
    pen = origin
    for ch in text:
        g = _fonts.resolve_glyph(font, ch)
        w, h, xoff, yoff, advance, mask = g
        if w > 0 and h > 0:
            surface.draw_mask(pen + xoff, y + yoff + bias, w, h, mask, 0, color, opacity)
        pen += advance
    return total


def _draw_icon(surface, glyph, x, y, color, opacity=255):
    g = _assets.ICONS[glyph]
    w, h, xoff, yoff, advance, mask = g
    surface.draw_mask(x + xoff, y + yoff, w, h, mask, 0, color, opacity)


def _fill_pill(surface, x, y, w, h, color, opacity=255):
    """Blit precomputed solid spans; blend only curved antialias edges."""
    if _surface_backend._native is not None:
        _surface_backend._native.fill_pill(surface.pixels, surface.width, surface.height,
                                            x, y, w, h, color, opacity)
        return
    rows = _assets.PILL_ROWS.get((w, h))
    if rows is None:
        surface.fill_pill(x, y, w, h, color, opacity)
        return
    pixels = surface.pixels
    sw = surface.width
    sh = surface.height
    pair = bytes((color >> 8, color & 255))
    for dy, row in enumerate(rows):
        yy = y + dy
        if yy < 0 or yy >= sh:
            continue
        start, end, partials = row
        if end > start:
            x0 = x + start
            x1 = x + end
            if x0 < 0:
                x0 = 0
            if x1 > sw:
                x1 = sw
            if x1 > x0:
                at = (yy * sw + x0) * 2
                if opacity == 255:
                    pixels[at:at + (x1 - x0) * 2] = pair * (x1 - x0)
                else:
                    for px in range(x0, x1):
                        surface._blend_pixel((yy * sw + px) * 2, color, opacity)
        for dx, p in partials:
            xx = x + dx
            if 0 <= xx < sw:
                alpha = p if opacity == 255 else (p * opacity + 127) // 255
                if alpha == 255:
                    at = (yy * sw + xx) * 2
                    pixels[at] = pair[0]
                    pixels[at + 1] = pair[1]
                elif alpha:
                    surface._blend_pixel((yy * sw + xx) * 2, color, alpha)


def _ring_pill(surface, x, y, w, h, thickness, color, opacity=255):
    if _surface_backend._native is not None:
        _surface_backend._native.pill_ring(surface.pixels, surface.width, surface.height,
                                            x, y, w, h, thickness, color, opacity)
        return
    points = _assets.RING_POINTS.get((w, h, thickness))
    if points is None:
        surface.pill_ring(x, y, w, h, thickness, color, opacity)
        return
    pixels = surface.pixels
    sw = surface.width
    sh = surface.height
    for at_mask, p in points:
        dy, dx = divmod(at_mask, w)
        xx, yy = x + dx, y + dy
        if xx < 0 or xx >= sw or yy < 0 or yy >= sh:
            continue
        alpha = p if opacity == 255 else (p * opacity + 127) // 255
        if alpha == 255:
            at = (yy * sw + xx) * 2
            pixels[at] = color >> 8
            pixels[at + 1] = color & 255
        elif alpha:
            surface._blend_pixel((yy * sw + xx) * 2, color, alpha)


def _draw_image(surface, image, x, y, width, height):
    w, h, rgb, alpha = image
    if width == w and height == h:
        for row in range(h):
            dy = y + row
            if dy < 0 or dy >= surface.height:
                continue
            for col in range(w):
                dx = x + col
                if dx < 0 or dx >= surface.width:
                    continue
                i = row * w + col
                a = alpha[i]
                if a:
                    color = (rgb[i * 2] << 8) | rgb[i * 2 + 1]
                    surface._blend_pixel((dy * surface.width + dx) * 2, color, a)
        return
    # Nearest-neighbour fallback for simple scaled placements.
    for row in range(height):
        dy = y + row
        if dy < 0 or dy >= surface.height:
            continue
        src_row = min(h - 1, row * h // height)
        for col in range(width):
            dx = x + col
            if dx < 0 or dx >= surface.width:
                continue
            src_col = min(w - 1, col * w // width)
            i = src_row * w + src_col
            a = alpha[i]
            if a:
                color = (rgb[i * 2] << 8) | rgb[i * 2 + 1]
                surface._blend_pixel((dy * surface.width + dx) * 2, color, a)


def _paint_button(surface, b, node, state):
    x, y, w, h = b.x, b.y, b.width, b.height
    style, icon = node.style, node.icon
    if style not in ('default', 'primary') or icon not in ('none', 'left', 'right'):
        raise ValueError('unknown button variant: %s/%s' % (style, icon))
    if state not in ('rest', 'focused', 'disabled'):
        raise ValueError('unknown button state: %s' % state)
    if state == 'focused':
        # Figma focus indicator: 2 px pill ring at -3 px, then 1 px gap.
        _ring_pill(surface, x - 3, y - 3, w + 6, h + 6, 2, _theme.color("focus"))
    if state == 'disabled':
        _fill_pill(surface, x, y, w, h, _theme.color("on_surface"), 26)
        text_color, opacity = _theme.color("on_surface"), 97
    else:
        if style == 'primary':
            _fill_pill(surface, x, y, w, h, _theme.color("primary"))
            text_color, opacity = _theme.color("on_primary"), 255
        else:
            _fill_pill(surface, x, y, w, h, _theme.color("control_container"))
            text_color, opacity = _theme.color("on_surface"), 255
    # Figma 2026-12-20: the Regular16 label is centred in its own FILL frame;
    # the 20 px icon keeps its 4 px gap.  A leading icon shifts the frame +32,
    # a trailing icon ends it at w-28; without an icon the whole pill is used.
    total = measure_text(node.label, 'regular16')
    if icon == 'none':
        tx = x + (w - total + 1) // 2
    elif icon == 'left':
        # _draw_icon applies the baked glyph xoff/yoff itself.
        _draw_icon(surface, node.glyph, x + 8, y + 4, text_color, opacity)
        tx = x + 32 + (w - 40 - total + 1) // 2
    elif icon == 'right':
        _draw_icon(surface, node.glyph, x + w - 28, y + 4, text_color, opacity)
        tx = x + 8 + (w - 40 - total + 1) // 2
    else:
        _draw_icon(surface, node.glyph, x + 8, y + 4, text_color, opacity)
        _draw_icon(surface, node.glyph, x + w - 28, y + 4, text_color, opacity)
        tx = x + 32 + (w - 64 - total + 1) // 2
    draw_text(surface, node.label, 'regular16', tx, y + 3, text_color, opacity)


def _fill_round_rect(surface, x, y, w, h, radius, color, opacity=255):
    # Pure path only; native frames are painted by the C scene engine.
    surface.fill_round_rect(x, y, w, h, radius, color, opacity)


def _ring_round_rect(surface, x, y, w, h, radius, thickness, color, opacity=255):
    """Inside rounded outline matching ff_round_rect_ring_rgb565."""
    cx = x + w / 2.0
    cy = y + h / 2.0
    half_w = w / 2.0
    half_h = h / 2.0
    radius = min(radius, half_w, half_h)
    iw = half_w - thickness
    ih = half_h - thickness
    inner_radius = max(0.0, radius - thickness)
    for py in range(max(0, y), min(surface.height, y + h)):
        for px in range(max(0, x), min(surface.width, x + w)):
            outer = surface._round_coverage(px, py, cx, cy, half_w, half_h, radius)
            inner = surface._round_coverage(px, py, cx, cy, iw, ih, inner_radius) if iw > 0 and ih > 0 else 0.0
            cov = outer - inner
            if cov <= 0.0:
                continue
            alpha = int(opacity * cov + 0.5)
            surface._blend_pixel((py * surface.width + px) * 2, color, alpha)


def _paint_textfield(surface, b, node, state):
    if state not in ('rest', 'focused', 'disabled'):
        raise ValueError('unknown text field state: %s' % state)
    on_surface = _theme.color('on_surface')
    if state == 'focused':
        _ring_round_rect(surface, b.x - 3, b.y - 3, b.width + 6, b.height + 6, 11, 2, _theme.color('focus'))
    if state == 'disabled':
        _fill_round_rect(surface, b.x, b.y, b.width, b.height, 8, on_surface, 26)
        opacity = 97
    else:
        _fill_round_rect(surface, b.x, b.y, b.width, b.height, 8, _theme.color('field_container'))
        opacity = 255
    content_x = b.x + (32 if node.icon is not None else 8)
    if node.icon is not None:
        _draw_icon(surface, node.icon, b.x + 8, b.y + 6, on_surface, opacity)
    if node.label:
        draw_text(surface, node.label, 'regular14', content_x, b.y + 6, _theme.color('field_label'), opacity)
        content_x += measure_text(node.label, 'regular14') + 4
    draw_text(surface, single_line(node.value), 'regular16', content_x, b.y + 4, on_surface, opacity)


def _paint_input_select(surface, b, node):
    if not isinstance(node.selected, bool):
        raise ValueError('input select selected must be a bool')
    if not isinstance(node.label, str) or not node.label:
        raise ValueError('input select label must be a non-empty string')
    if node.selected:
        radius, fill, ink, outline = 100, _theme.color('primary'), _theme.color('on_primary'), _theme.color('select_outline')
    else:
        radius, fill, ink, outline = 4, _theme.color('control_container'), _theme.color('select_default_foreground'), _theme.color('field_outline')
    _fill_round_rect(surface, b.x, b.y, b.width, b.height, radius, fill)
    _ring_round_rect(surface, b.x, b.y, b.width, b.height, radius, 1, outline)
    draw_text(surface, node.label, 'regular16', b.x, b.y + 5, ink, align='center', box_width=b.width)


def _paint_box(surface, box, runtime):
    node = box.node
    if isinstance(node, Box):
        if node.background is not None:
            surface.fill_rect(box.x, box.y, box.width, box.height, node.background)
        for child in box.children:
            _paint_box(surface, child, runtime)
    elif isinstance(node, Text):
        draw_text(surface, node.content, node.font, box.x, box.y,
                  node.color if node.color is not None else _theme.color("on_surface"),
                  align=node.align, box_width=box.width if node.align != 'left' else None)
    elif isinstance(node, Icon):
        _draw_icon(surface, node.glyph, box.x, box.y,
                   node.color if node.color is not None else _theme.color("on_surface"))
    elif isinstance(node, Image):
        _draw_image(surface, _assets.IMAGES[node.source], box.x, box.y, box.width, box.height)
    elif isinstance(node, Button):
        state = node.state
        if state == 'auto':
            state = 'focused' if runtime is not None and runtime.focused_key == node.key else 'rest'
        _paint_button(surface, box, node, state)
    elif isinstance(node, TextField):
        state = node.state
        if state == 'auto':
            state = 'focused' if runtime is not None and runtime.focused_key == node.key else 'rest'
        _paint_textfield(surface, box, node, state)
    elif isinstance(node, InputSelect):
        _paint_input_select(surface, box, node)


def render_tree(root, width=320, height=240, surface=None, runtime=None):
    """Lay out and paint a view.  Returns the RGB565 Surface."""
    backend = _surface_backend._native
    if backend is not None:
        # One native call owns the entire frame: layout, clear, fill, masks,
        # pills/rings, images and text.  No per-node Python/C crossings occur.
        if surface is None:
            surface = Surface(width, height)
        focused_key = runtime.focused_key if runtime is not None else None
        backend.render(compile_scene(root, focused_key), width, height,
                       surface.pixels, surface.width, surface.height)
        return surface
    if surface is None:
        surface = Surface(width, height, _theme.color("background"))
    else:
        surface.clear(_theme.color("background"))
    box = layout_tree(root, width, height)
    _paint_box(surface, box, runtime)
    return surface
