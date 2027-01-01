/* Firefly native UI module for MicroPython.
 *
 * Layout and rasterization live in firefly_engine.c and are shared with the
 * desktop ctypes parity tests.  This binding only validates/marshals the flat
 * scene tuple compiled by firefly.native.scene and re-exports the original
 * low-level RGB565 primitives for compatibility. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include "py/runtime.h"
#include "py/obj.h"
#include "py/stream.h"
#include "firefly_engine.h"
#include "firefly_ttf.h"

/* The ESP32 port compiles this binding twice: the ESP-IDF component has
 * ESP_PLATFORM, while the final micropython.elf translation does not.  Detect
 * the generated sdkconfig instead so both copies expose the same API. */
#if defined(__has_include)
#if __has_include("sdkconfig.h")
#include "sdkconfig.h"
#if defined(CONFIG_IDF_TARGET_ESP32S3)
#include "driver/spi_master.h"
#include "esp_err.h"
#define FF_SHARED_SPI 1
#endif
#endif
#endif

#define VERSION "0.4.0-rgb666"

static unsigned long render_calls = 0;
static unsigned long layout_calls = 0;

static uint8_t *surface_begin_bytes(mp_obj_t obj, mp_buffer_info_t *info, int w, int h, size_t bytes_per_pixel) {
    if (w <= 0 || h <= 0) mp_raise_ValueError(MP_ERROR_TEXT("surface dimensions must be positive"));
    size_t need = (size_t)w * (size_t)h * bytes_per_pixel;
    mp_get_buffer_raise(obj, info, MP_BUFFER_WRITE);
    if (info->len < need) mp_raise_ValueError(MP_ERROR_TEXT("buffer too small for pixel surface"));
    return (uint8_t *)info->buf;
}

static uint8_t *surface_begin(mp_obj_t obj, mp_buffer_info_t *info, int w, int h) {
    return surface_begin_bytes(obj, info, w, h, 2);
}

static uint8_t *surface_begin_rgb666(mp_obj_t obj, mp_buffer_info_t *info, int w, int h) {
    return surface_begin_bytes(obj, info, w, h, 3);
}

static mp_obj_t fn_version(void) {
    return mp_obj_new_str(VERSION, (size_t)strlen(VERSION));
}
static MP_DEFINE_CONST_FUN_OBJ_0(version_obj, fn_version);

static mp_obj_t fn_stats(void) {
    mp_obj_t pair[2] = {
        mp_obj_new_int((mp_int_t)render_calls),
        mp_obj_new_int((mp_int_t)layout_calls),
    };
    return mp_obj_new_tuple(2, pair);
}
static MP_DEFINE_CONST_FUN_OBJ_0(stats_obj, fn_stats);

/* ---- Low-level RGB565 primitives (API-compatible with 0.1.x) ------------ */

/* clear(buf, width, height, color565) */
static mp_obj_t fn_clear(size_t n_args, const mp_obj_t *args) {
    int w = (int)mp_obj_get_int(args[1]), h = (int)mp_obj_get_int(args[2]);
    mp_buffer_info_t bi;
    uint8_t *buf = surface_begin(args[0], &bi, w, h);
    uint32_t color = (uint32_t)mp_obj_get_int(args[3]) & 0xffff;
    ff_clear_rgb565(buf, w, h, color);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(clear_obj, 4, 4, fn_clear);

/* fill_rect(buf, surf_w, surf_h, x, y, w, h, color565) */
static mp_obj_t fn_fill_rect(size_t n_args, const mp_obj_t *args) {
    int sw = (int)mp_obj_get_int(args[1]), sh = (int)mp_obj_get_int(args[2]);
    mp_buffer_info_t bi;
    uint8_t *buf = surface_begin(args[0], &bi, sw, sh);
    int x = (int)mp_obj_get_int(args[3]), y = (int)mp_obj_get_int(args[4]);
    int w = (int)mp_obj_get_int(args[5]), h = (int)mp_obj_get_int(args[6]);
    uint32_t color = (uint32_t)mp_obj_get_int(args[7]) & 0xffff;
    ff_fill_rect_rgb565(buf, sw, sh, x, y, w, h, color);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fill_rect_obj, 8, 8, fn_fill_rect);

/* draw_mask(buf, surf_w, surf_h, x, y, mask_w, mask_h, mask, offset, color565, opacity) */
static mp_obj_t fn_draw_mask(size_t n_args, const mp_obj_t *args) {
    int sw = (int)mp_obj_get_int(args[1]), sh = (int)mp_obj_get_int(args[2]);
    mp_buffer_info_t bi;
    uint8_t *buf = surface_begin(args[0], &bi, sw, sh);
    int x = (int)mp_obj_get_int(args[3]), y = (int)mp_obj_get_int(args[4]);
    int mw = (int)mp_obj_get_int(args[5]), mh = (int)mp_obj_get_int(args[6]);
    uint32_t color = (uint32_t)mp_obj_get_int(args[9]) & 0xffff;
    int opacity = (int)mp_obj_get_int(args[10]);
    if (opacity <= 0 || mw <= 0 || mh <= 0) return mp_const_none;
    if (opacity > 255) opacity = 255;
    mp_buffer_info_t mi;
    mp_get_buffer_raise(args[7], &mi, MP_BUFFER_READ);
    mp_int_t offset_arg = mp_obj_get_int(args[8]);
    if (offset_arg < 0 || (size_t)offset_arg > mi.len) mp_raise_ValueError(MP_ERROR_TEXT("mask out of range"));
    size_t offset = (size_t)offset_arg;
    if ((size_t)mw > (mi.len - offset) / (size_t)mh) mp_raise_ValueError(MP_ERROR_TEXT("mask out of range"));
    ff_draw_mask_rgb565(buf, sw, sh, x, y, mw, mh, (const uint8_t *)mi.buf, offset, color, opacity);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(draw_mask_obj, 11, 11, fn_draw_mask);

/* fill_pill(buf, surf_w, surf_h, x, y, w, h, color565, opacity) */
static mp_obj_t fn_fill_pill(size_t n_args, const mp_obj_t *args) {
    int sw = (int)mp_obj_get_int(args[1]), sh = (int)mp_obj_get_int(args[2]);
    mp_buffer_info_t bi;
    uint8_t *buf = surface_begin(args[0], &bi, sw, sh);
    int x = (int)mp_obj_get_int(args[3]), y = (int)mp_obj_get_int(args[4]);
    int w = (int)mp_obj_get_int(args[5]), h = (int)mp_obj_get_int(args[6]);
    uint32_t color = (uint32_t)mp_obj_get_int(args[7]) & 0xffff;
    int opacity = (int)mp_obj_get_int(args[8]);
    ff_fill_pill_rgb565(buf, sw, sh, x, y, w, h, color, opacity);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(fill_pill_obj, 9, 9, fn_fill_pill);

/* pill_ring(buf, surf_w, surf_h, x, y, w, h, thickness, color565, opacity) */
static mp_obj_t fn_pill_ring(size_t n_args, const mp_obj_t *args) {
    int sw = (int)mp_obj_get_int(args[1]), sh = (int)mp_obj_get_int(args[2]);
    mp_buffer_info_t bi;
    uint8_t *buf = surface_begin(args[0], &bi, sw, sh);
    int x = (int)mp_obj_get_int(args[3]), y = (int)mp_obj_get_int(args[4]);
    int w = (int)mp_obj_get_int(args[5]), h = (int)mp_obj_get_int(args[6]);
    double thickness = (double)mp_obj_get_int(args[7]);
    uint32_t color = (uint32_t)mp_obj_get_int(args[8]) & 0xffff;
    int opacity = (int)mp_obj_get_int(args[9]);
    ff_pill_ring_rgb565(buf, sw, sh, x, y, w, h, thickness, color, opacity);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(pill_ring_obj, 10, 10, fn_pill_ring);

/* ---- Scene descriptor marshalling --------------------------------------- */

static int32_t opt_i32(mp_obj_t obj, int32_t missing) {
    if (obj == mp_const_none) return missing;
    return (int32_t)mp_obj_get_int(obj);
}

static void load_theme(mp_obj_t obj, ff_theme *theme) {
    size_t n;
    mp_obj_t *a;
    mp_obj_get_array(obj, &n, &a);
    if (n != 12) mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: theme must have 12 fields"));
    theme->background = (int32_t)mp_obj_get_int(a[0]);
    theme->on_surface = (int32_t)mp_obj_get_int(a[1]);
    theme->on_primary = (int32_t)mp_obj_get_int(a[2]);
    theme->primary = (int32_t)mp_obj_get_int(a[3]);
    theme->outline = (int32_t)mp_obj_get_int(a[4]);
    theme->outline_variant = (int32_t)mp_obj_get_int(a[5]);
    theme->focus = (int32_t)mp_obj_get_int(a[6]);
    theme->button_width = (int32_t)mp_obj_get_int(a[7]);
    theme->button_height = (int32_t)mp_obj_get_int(a[8]);
    theme->focus_outset = (int32_t)mp_obj_get_int(a[9]);
    theme->control_container = (int32_t)mp_obj_get_int(a[10]);
    theme->field_label = (int32_t)mp_obj_get_int(a[11]);
}

/* Takes ownership of a tuple of glyph rows and returns an m_new array. */
static ff_glyph *load_glyphs(mp_obj_t obj, size_t *count_out) {
    size_t n;
    mp_obj_t *items;
    mp_obj_get_array(obj, &n, &items);
    ff_glyph *out = n ? m_new(ff_glyph, n) : NULL;
    for (size_t i = 0; i < n; i++) {
        size_t gn;
        mp_obj_t *g;
        mp_obj_get_array(items[i], &gn, &g);
        if (gn != 6) mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: glyph must have 6 fields"));
        int32_t w = (int32_t)mp_obj_get_int(g[0]);
        int32_t h = (int32_t)mp_obj_get_int(g[1]);
        if (w < 0 || h < 0) mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: negative glyph size"));
        mp_buffer_info_t mask;
        mp_get_buffer_raise(g[5], &mask, MP_BUFFER_READ);
        if (w > 0 && h > 0 && (size_t)w > mask.len / (size_t)h)
            mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: glyph mask too small"));
        out[i].width = w;
        out[i].height = h;
        out[i].xoff = (int32_t)mp_obj_get_int(g[2]);
        out[i].yoff = (int32_t)mp_obj_get_int(g[3]);
        out[i].advance = (int32_t)mp_obj_get_int(g[4]);
        out[i].mask = (const uint8_t *)mask.buf;
    }
    *count_out = n;
    return out;
}

/* Takes ownership of a tuple of image rows and returns an m_new array. */
static ff_image *load_images(mp_obj_t obj, size_t *count_out) {
    size_t n;
    mp_obj_t *items;
    mp_obj_get_array(obj, &n, &items);
    ff_image *out = n ? m_new(ff_image, n) : NULL;
    for (size_t i = 0; i < n; i++) {
        size_t imn;
        mp_obj_t *im;
        mp_obj_get_array(items[i], &imn, &im);
        if (imn != 4) mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: image must have 4 fields"));
        int32_t w = (int32_t)mp_obj_get_int(im[0]);
        int32_t h = (int32_t)mp_obj_get_int(im[1]);
        if (w < 0 || h < 0) mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: negative image size"));
        mp_buffer_info_t rgb, alpha;
        mp_get_buffer_raise(im[2], &rgb, MP_BUFFER_READ);
        mp_get_buffer_raise(im[3], &alpha, MP_BUFFER_READ);
        if (w > 0 && h > 0) {
            size_t px = (size_t)w * (size_t)h;
            if (px / (size_t)w != (size_t)h || rgb.len / 2 < px || alpha.len < px)
                mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: image data too small"));
        }
        out[i].width = w;
        out[i].height = h;
        out[i].rgb = (const uint8_t *)rgb.buf;
        out[i].alpha = (const uint8_t *)alpha.buf;
    }
    *count_out = n;
    return out;
}

static void expect_len(size_t len, size_t expected) {
    if (len != expected) mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: wrong node tuple length"));
}

static void load_node(mp_obj_t obj, ff_node *n) {
    size_t len;
    mp_obj_t *a;
    mp_obj_get_array(obj, &len, &a);
    if (len < 7) mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: node too short"));
    memset(n, 0, sizeof(*n));
    n->kind = (int32_t)mp_obj_get_int(a[0]);
    n->x = (int32_t)mp_obj_get_int(a[1]);
    n->y = (int32_t)mp_obj_get_int(a[2]);
    n->has_width = a[3] != mp_const_none;
    n->width = opt_i32(a[3], 0);
    n->has_height = a[4] != mp_const_none;
    n->height = opt_i32(a[4], 0);
    n->first_child = (int32_t)mp_obj_get_int(a[5]);
    n->next_sibling = (int32_t)mp_obj_get_int(a[6]);
    n->background = -1;
    n->color = -1;
    n->glyph_index = -1;
    n->image_index = -1;
    n->outline_color = -1;
    n->label_color = -1;
    n->label_glyph_start = -1;
    n->right_glyph_index = -1;
    n->trailing_label_start = -1;
    n->trailing_label_count = 0;
    n->trailing_label_font_height = 0;
    n->trailing_label_font_bias = 0;
    n->trailing_label_color = -1;
    switch (n->kind) {
        case FF_NODE_BOX:
            expect_len(len, 13);
            n->background = opt_i32(a[7], -1);
            n->direction = (int32_t)mp_obj_get_int(a[8]);
            n->gap = (int32_t)mp_obj_get_int(a[9]);
            n->padding = (int32_t)mp_obj_get_int(a[10]);
            n->align = (int32_t)mp_obj_get_int(a[11]);
            n->justify = (int32_t)mp_obj_get_int(a[12]);
            break;
        case FF_NODE_TEXT:
            expect_len(len, 13);
            n->color = opt_i32(a[7], -1);
            n->text_align = (int32_t)mp_obj_get_int(a[8]);
            n->glyph_start = (int32_t)mp_obj_get_int(a[9]);
            n->glyph_count = (int32_t)mp_obj_get_int(a[10]);
            n->font_height = (int32_t)mp_obj_get_int(a[11]);
            n->font_bias = (int32_t)mp_obj_get_int(a[12]);
            break;
        case FF_NODE_ICON:
            expect_len(len, 9);
            n->color = opt_i32(a[7], -1);
            n->glyph_index = (int32_t)mp_obj_get_int(a[8]);
            break;
        case FF_NODE_IMAGE:
            expect_len(len, 8);
            n->image_index = (int32_t)mp_obj_get_int(a[7]);
            break;
        case FF_NODE_BUTTON:
        case FF_NODE_CHECKBOX:
        case FF_NODE_SWITCH:
            if (n->kind == FF_NODE_BUTTON) {
                if (len != 17 && len != 22)
                    mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: wrong node tuple length"));
            } else {
                expect_len(len, 17);
            }
            n->style = (int32_t)mp_obj_get_int(a[7]);
            n->icon = (int32_t)mp_obj_get_int(a[8]);
            n->state = (int32_t)mp_obj_get_int(a[9]);
            n->glyph_start = (int32_t)mp_obj_get_int(a[10]);
            n->glyph_count = (int32_t)mp_obj_get_int(a[11]);
            n->glyph_index = (int32_t)mp_obj_get_int(a[12]);
            n->font_height = (int32_t)mp_obj_get_int(a[13]);
            n->font_bias = (int32_t)mp_obj_get_int(a[14]);
            n->default_label = (int32_t)mp_obj_get_int(a[15]);
            n->right_glyph_index = (int32_t)mp_obj_get_int(a[16]);
            if (len == 22) {
                n->trailing_label_start = (int32_t)mp_obj_get_int(a[17]);
                n->trailing_label_count = (int32_t)mp_obj_get_int(a[18]);
                n->trailing_label_font_height = (int32_t)mp_obj_get_int(a[19]);
                n->trailing_label_font_bias = (int32_t)mp_obj_get_int(a[20]);
                n->trailing_label_color = opt_i32(a[21], -1);
            }
            break;
        case FF_NODE_SPACER:
            expect_len(len, 8);
            n->flex = (int32_t)mp_obj_get_int(a[7]);
            break;
        case FF_NODE_TEXTFIELD:
        case FF_NODE_INPUTSELECT:
            expect_len(len, 23);
            n->background = opt_i32(a[7], -1);
            n->color = opt_i32(a[8], -1);
            n->state = (int32_t)mp_obj_get_int(a[9]);
            n->glyph_start = (int32_t)mp_obj_get_int(a[10]);
            n->glyph_count = (int32_t)mp_obj_get_int(a[11]);
            n->glyph_index = (int32_t)mp_obj_get_int(a[12]);
            n->font_height = (int32_t)mp_obj_get_int(a[13]);
            n->font_bias = (int32_t)mp_obj_get_int(a[14]);
            n->radius = (int32_t)mp_obj_get_int(a[15]);
            n->outline_color = opt_i32(a[16], -1);
            n->outline_width = (int32_t)mp_obj_get_int(a[17]);
            n->label_glyph_start = (int32_t)mp_obj_get_int(a[18]);
            n->label_glyph_count = (int32_t)mp_obj_get_int(a[19]);
            n->label_font_height = (int32_t)mp_obj_get_int(a[20]);
            n->label_font_bias = (int32_t)mp_obj_get_int(a[21]);
            n->label_color = opt_i32(a[22], -1);
            break;
        case FF_NODE_OTHER:
            expect_len(len, 7);
            break;
        default:
            mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: unknown node kind"));
    }
}

/* Validate indices after all rows are loaded.  Children always live later in
 * the pre-order array; rejecting backwards links also makes layout recursion
 * terminate even for a hand-crafted descriptor. */
static void validate_nodes(const ff_node *nodes, size_t n, size_t glyph_count, size_t image_count) {
    for (size_t i = 0; i < n; i++) {
        const ff_node *node = &nodes[i];
        if (node->first_child < -1 || node->first_child >= (int32_t)n ||
            (node->first_child >= 0 && (size_t)node->first_child <= i))
            mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: child index"));
        if (node->next_sibling < -1 || node->next_sibling >= (int32_t)n ||
            (node->next_sibling >= 0 && (size_t)node->next_sibling <= i))
            mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: sibling index"));
        if (node->kind == FF_NODE_TEXT || node->kind == FF_NODE_BUTTON ||
            node->kind == FF_NODE_CHECKBOX || node->kind == FF_NODE_SWITCH ||
            node->kind == FF_NODE_TEXTFIELD || node->kind == FF_NODE_INPUTSELECT) {
            if (node->glyph_start < 0 || node->glyph_count < 0 ||
                (size_t)node->glyph_start > glyph_count ||
                (size_t)node->glyph_count > glyph_count - (size_t)node->glyph_start)
                mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: glyph run"));
        }
        if (node->kind == FF_NODE_TEXTFIELD &&
            (node->label_glyph_count < 0 || (node->label_glyph_count > 0 &&
             (node->label_glyph_start < 0 || (size_t)node->label_glyph_start > glyph_count ||
              (size_t)node->label_glyph_count > glyph_count - (size_t)node->label_glyph_start))))
            mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: label glyph run"));
        if (node->glyph_index < -1 || (node->glyph_index >= 0 && (size_t)node->glyph_index >= glyph_count))
            mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: glyph index"));
        if (node->right_glyph_index < -1 || (node->right_glyph_index >= 0 && (size_t)node->right_glyph_index >= glyph_count))
            mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: right glyph index"));
        if (node->kind == FF_NODE_BUTTON && node->icon == FF_BUTTON_ICON_BOTH_LABEL &&
            (node->trailing_label_start < 0 || node->trailing_label_count < 0 ||
             (size_t)node->trailing_label_start > glyph_count ||
             (size_t)node->trailing_label_count > glyph_count - (size_t)node->trailing_label_start))
            mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: trailing label glyph run"));
        if (node->image_index < -1 || (node->image_index >= 0 && (size_t)node->image_index >= image_count))
            mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: image index"));
    }
}

typedef struct {
    ff_scene scene;
    ff_node *nodes;
    ff_glyph *glyphs;
    ff_image *images;
    size_t node_count;
    size_t glyph_count;
    size_t image_count;
} marshalled_scene;

/* All arrays use MicroPython heap allocation, so an exception mid-way is
 * reclaimed by GC.  Buffers are borrowed from the descriptor tuples, which
 * stay alive on the C stack for the duration of the call. */
static void marshal_scene(mp_obj_t obj, marshalled_scene *m) {
    memset(m, 0, sizeof(*m));
    size_t sn;
    mp_obj_t *s;
    mp_obj_get_array(obj, &sn, &s);
    if (sn != 4) mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: expected (nodes, glyphs, images, theme)"));
    size_t n;
    mp_obj_t *node_items;
    mp_obj_get_array(s[0], &n, &node_items);
    if (n == 0 || n > 0x7fffffff) mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: no nodes"));
    m->glyphs = load_glyphs(s[1], &m->glyph_count);
    m->images = load_images(s[2], &m->image_count);
    if (m->glyph_count > 0x7fffffff || m->image_count > 0x7fffffff)
        mp_raise_ValueError(MP_ERROR_TEXT("invalid Firefly scene: too many assets"));
    m->nodes = m_new(ff_node, n);
    m->node_count = n;
    for (size_t i = 0; i < n; i++) load_node(node_items[i], &m->nodes[i]);
    validate_nodes(m->nodes, n, m->glyph_count, m->image_count);
    m->scene.node_count = (int32_t)n;
    m->scene.glyph_count = (int32_t)m->glyph_count;
    m->scene.image_count = (int32_t)m->image_count;
    m->scene.nodes = m->nodes;
    m->scene.glyphs = m->glyphs;
    m->scene.images = m->images;
    load_theme(s[3], &m->scene.theme);
}

static void release_scene(marshalled_scene *m) {
    if (m->nodes) m_del(ff_node, m->nodes, m->node_count);
    if (m->glyphs) m_del(ff_glyph, m->glyphs, m->glyph_count);
    if (m->images) m_del(ff_image, m->images, m->image_count);
    m->nodes = NULL;
    m->glyphs = NULL;
    m->images = NULL;
}

/* render(scene, width, height, pixels, surface_width, surface_height)
 * Performs the whole-tree RGB565 render natively; pixels is a writable
 * big-endian RGB565 buffer.  The surface is cleared to the theme background. */
static mp_obj_t fn_render(size_t n_args, const mp_obj_t *args) {
    int32_t width = (int32_t)mp_obj_get_int(args[1]);
    int32_t height = (int32_t)mp_obj_get_int(args[2]);
    int32_t sw = (int32_t)mp_obj_get_int(args[4]);
    int32_t sh = (int32_t)mp_obj_get_int(args[5]);
    mp_buffer_info_t bi;
    uint8_t *buf = surface_begin(args[3], &bi, sw, sh);
    marshalled_scene m;
    marshal_scene(args[0], &m);
    render_calls++;
    int rc = ff_render(&m.scene, width, height, buf, sw, sh);
    release_scene(&m);
    if (rc != 0) mp_raise_ValueError(MP_ERROR_TEXT("Firefly native render failed"));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(render_obj, 6, 6, fn_render);

/* render_clip(scene, width, height, pixels, surface_width, surface_height, clip)
 * Renders the full scene layout but only modifies the pixels inside the clip
 * rectangle (x, y, width, height). */
static mp_obj_t fn_render_clip(size_t n_args, const mp_obj_t *args) {
    int32_t width = (int32_t)mp_obj_get_int(args[1]);
    int32_t height = (int32_t)mp_obj_get_int(args[2]);
    int32_t sw = (int32_t)mp_obj_get_int(args[4]);
    int32_t sh = (int32_t)mp_obj_get_int(args[5]);
    size_t cn;
    mp_obj_t *clip_items;
    mp_obj_get_array(args[6], &cn, &clip_items);
    if (cn != 4) mp_raise_ValueError(MP_ERROR_TEXT("clip must be (x, y, width, height)"));
    ff_box clip = {
        (int32_t)mp_obj_get_int(clip_items[0]), (int32_t)mp_obj_get_int(clip_items[1]),
        (int32_t)mp_obj_get_int(clip_items[2]), (int32_t)mp_obj_get_int(clip_items[3]),
    };
    mp_buffer_info_t bi;
    uint8_t *buf = surface_begin(args[3], &bi, sw, sh);
    marshalled_scene m;
    marshal_scene(args[0], &m);
    render_calls++;
    int rc = ff_render_clip(&m.scene, width, height, buf, sw, sh, &clip);
    release_scene(&m);
    if (rc != 0) mp_raise_ValueError(MP_ERROR_TEXT("Firefly native clipped render failed"));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(render_clip_obj, 7, 7, fn_render_clip);

/* render_nodes_clip(scene, width, height, pixels, surface_width,
 *                   surface_height, clip, node_clips)
 * node_clips is a tuple aligned with scene nodes of (x, y, width, height)
 * rectangles, or None.  The C painter intersects each node's rectangle with
 * the inherited clip for that node's own content and all descendants. */
static mp_obj_t fn_render_nodes_clip(size_t n_args, const mp_obj_t *args) {
    (void)n_args;
    int32_t width = (int32_t)mp_obj_get_int(args[1]);
    int32_t height = (int32_t)mp_obj_get_int(args[2]);
    int32_t sw = (int32_t)mp_obj_get_int(args[4]);
    int32_t sh = (int32_t)mp_obj_get_int(args[5]);
    size_t cn;
    mp_obj_t *clip_items;
    mp_obj_get_array(args[6], &cn, &clip_items);
    if (cn != 4) mp_raise_ValueError(MP_ERROR_TEXT("clip must be (x, y, width, height)"));
    ff_box clip = {
        (int32_t)mp_obj_get_int(clip_items[0]), (int32_t)mp_obj_get_int(clip_items[1]),
        (int32_t)mp_obj_get_int(clip_items[2]), (int32_t)mp_obj_get_int(clip_items[3]),
    };
    mp_buffer_info_t bi;
    uint8_t *buf = surface_begin(args[3], &bi, sw, sh);
    marshalled_scene m;
    marshal_scene(args[0], &m);
    ff_box *node_clips = NULL;
    if (args[7] != mp_const_none) {
        size_t count;
        mp_obj_t *items;
        mp_obj_get_array(args[7], &count, &items);
        if (count != m.node_count)
            mp_raise_ValueError(MP_ERROR_TEXT("node_clips length must match scene nodes"));
        node_clips = m_new(ff_box, count);
        for (size_t i = 0; i < count; i++) {
            size_t rn;
            mp_obj_t *rect;
            mp_obj_get_array(items[i], &rn, &rect);
            if (rn != 4) mp_raise_ValueError(MP_ERROR_TEXT("each node clip must be (x, y, width, height)"));
            node_clips[i].x = (int32_t)mp_obj_get_int(rect[0]);
            node_clips[i].y = (int32_t)mp_obj_get_int(rect[1]);
            node_clips[i].width = (int32_t)mp_obj_get_int(rect[2]);
            node_clips[i].height = (int32_t)mp_obj_get_int(rect[3]);
        }
    }
    render_calls++;
    int rc = ff_render_nodes_clip(&m.scene, width, height, buf, sw, sh, &clip, node_clips);
    if (node_clips != NULL) m_del(ff_box, node_clips, m.node_count);
    release_scene(&m);
    if (rc != 0) mp_raise_ValueError(MP_ERROR_TEXT("Firefly native per-node clipped render failed"));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(render_nodes_clip_obj, 8, 8, fn_render_nodes_clip);

/* render_nodes_clip_rgb666(scene, width, height, pixels, surface_width,
 *                          surface_height, clip, node_clips)
 * RGB666 twin of render_nodes_clip.  The scene colour tokens are 0xRRGGBB
 * and pixels is a three-byte-per-pixel left-aligned 6-bit RGB surface. */
static mp_obj_t fn_render_nodes_clip_rgb666(size_t n_args, const mp_obj_t *args) {
    (void)n_args;
    int32_t width = (int32_t)mp_obj_get_int(args[1]);
    int32_t height = (int32_t)mp_obj_get_int(args[2]);
    int32_t sw = (int32_t)mp_obj_get_int(args[4]);
    int32_t sh = (int32_t)mp_obj_get_int(args[5]);
    size_t cn;
    mp_obj_t *clip_items;
    mp_obj_get_array(args[6], &cn, &clip_items);
    if (cn != 4) mp_raise_ValueError(MP_ERROR_TEXT("clip must be (x, y, width, height)"));
    ff_box clip = {
        (int32_t)mp_obj_get_int(clip_items[0]), (int32_t)mp_obj_get_int(clip_items[1]),
        (int32_t)mp_obj_get_int(clip_items[2]), (int32_t)mp_obj_get_int(clip_items[3]),
    };
    mp_buffer_info_t bi;
    uint8_t *buf = surface_begin_rgb666(args[3], &bi, sw, sh);
    marshalled_scene m;
    marshal_scene(args[0], &m);
    ff_box *node_clips = NULL;
    if (args[7] != mp_const_none) {
        size_t count;
        mp_obj_t *items;
        mp_obj_get_array(args[7], &count, &items);
        if (count != m.node_count)
            mp_raise_ValueError(MP_ERROR_TEXT("node_clips length must match scene nodes"));
        node_clips = m_new(ff_box, count);
        for (size_t i = 0; i < count; i++) {
            size_t rn;
            mp_obj_t *rect;
            mp_obj_get_array(items[i], &rn, &rect);
            if (rn != 4) mp_raise_ValueError(MP_ERROR_TEXT("each node clip must be (x, y, width, height)"));
            node_clips[i].x = (int32_t)mp_obj_get_int(rect[0]);
            node_clips[i].y = (int32_t)mp_obj_get_int(rect[1]);
            node_clips[i].width = (int32_t)mp_obj_get_int(rect[2]);
            node_clips[i].height = (int32_t)mp_obj_get_int(rect[3]);
        }
    }
    render_calls++;
    int rc = ff666_render_nodes_clip(&m.scene, width, height, buf, sw, sh, &clip, node_clips);
    if (node_clips != NULL) m_del(ff_box, node_clips, m.node_count);
    release_scene(&m);
    if (rc != 0) mp_raise_ValueError(MP_ERROR_TEXT("Firefly native RGB666 per-node clipped render failed"));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(render_nodes_clip_rgb666_obj, 8, 8, fn_render_nodes_clip_rgb666);

/* layout(scene, width, height) -> tuple of (x, y, width, height), pre-order. */
static mp_obj_t fn_layout(size_t n_args, const mp_obj_t *args) {
    int32_t width = (int32_t)mp_obj_get_int(args[1]);
    int32_t height = (int32_t)mp_obj_get_int(args[2]);
    marshalled_scene m;
    marshal_scene(args[0], &m);
    ff_box *boxes = m_new(ff_box, m.node_count);
    layout_calls++;
    int rc = ff_layout(&m.scene, width, height, boxes);
    if (rc != 0) {
        release_scene(&m);
        mp_raise_ValueError(MP_ERROR_TEXT("Firefly native layout failed"));
    }
    mp_obj_t *rects = m_new(mp_obj_t, m.node_count);
    for (size_t i = 0; i < m.node_count; i++) rects[i] = mp_const_none;
    for (size_t i = 0; i < m.node_count; i++) {
        mp_obj_t v[4] = {
            mp_obj_new_int(boxes[i].x), mp_obj_new_int(boxes[i].y),
            mp_obj_new_int(boxes[i].width), mp_obj_new_int(boxes[i].height),
        };
        rects[i] = mp_obj_new_tuple(4, v);
    }
    mp_obj_t out = mp_obj_new_tuple(m.node_count, rects);
    m_del(mp_obj_t, rects, m.node_count);
    m_del(ff_box, boxes, m.node_count);
    release_scene(&m);
    return out;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(layout_obj, 3, 3, fn_layout);

/* ---- Board SPI transport on the ESP32-S3 --------------------------------
 * The ST7789 and the microSD socket share SCK GPIO18 and MOSI GPIO6; only
 * their chip selects differ.  MicroPython's machine.SPI and SDCard (slot 2)
 * each own an ESP-IDF host, so they cannot both drive those pins.  Once
 * machine.SDCard has initialized SPI3, this small transport adds a second
 * ESP-IDF device on that same bus.  The SD driver remains responsible for
 * the bus and FAT; this object only sends display transactions. */
#ifdef FF_SHARED_SPI
typedef struct _shared_spi_obj_t {
    mp_obj_base_t base;
    spi_device_handle_t dev;
    uint32_t calls;
    uint32_t bytes;
} shared_spi_obj_t;

static mp_obj_t shared_spi_make_new(const mp_obj_type_t *type, size_t n_args,
                                    size_t n_kw, const mp_obj_t *all_args) {
    enum { ARG_baudrate };
    static const mp_arg_t allowed[] = {
        { MP_QSTR_baudrate, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = 10000000} },
    };
    mp_arg_val_t args[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all_kw_array(n_args, n_kw, all_args, MP_ARRAY_SIZE(allowed), allowed, args);
    int freq = args[ARG_baudrate].u_int;
    if (freq < 100000 || freq > 80000000) {
        mp_raise_ValueError(MP_ERROR_TEXT("invalid shared SPI baudrate"));
    }
    shared_spi_obj_t *self = mp_obj_malloc(shared_spi_obj_t, type);
    self->calls = 0;
    self->bytes = 0;
    spi_device_interface_config_t cfg = {0};
    cfg.clock_speed_hz = freq;
    cfg.mode = 0;
    cfg.spics_io_num = -1;   /* ST7789 CS is driven by core.st7789. */
    cfg.queue_size = 1;
    esp_err_t err = spi_bus_add_device(SPI3_HOST, &cfg, &self->dev);
    if (err != ESP_OK) {
        mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("SPI3 shared bus is not ready; mount SD first"));
    }
    return MP_OBJ_FROM_PTR(self);
}

static mp_obj_t shared_spi_write(mp_obj_t self_in, mp_obj_t data_in) {
    shared_spi_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->dev == NULL) mp_raise_ValueError(MP_ERROR_TEXT("shared SPI device is closed"));
    mp_buffer_info_t bi;
    mp_get_buffer_raise(data_in, &bi, MP_BUFFER_READ);
    const uint8_t *src = (const uint8_t *)bi.buf;
    size_t remaining = bi.len;
    const size_t max_chunk = 2048;  /* stay within the SD bus max_transfer_sz */
    while (remaining) {
        size_t n = remaining < max_chunk ? remaining : max_chunk;
        spi_transaction_t trans = {0};
        trans.length = n * 8;
        trans.tx_buffer = src;
        esp_err_t err = spi_device_polling_transmit(self->dev, &trans);
        if (err != ESP_OK) mp_raise_msg(&mp_type_OSError, MP_ERROR_TEXT("shared SPI write failed"));
        self->calls++;
        self->bytes += (uint32_t)n;
        src += n;
        remaining -= n;
    }
    return mp_obj_new_int((mp_int_t)bi.len);
}
static MP_DEFINE_CONST_FUN_OBJ_2(shared_spi_write_obj, shared_spi_write);

static mp_obj_t shared_spi_deinit(mp_obj_t self_in) {
    shared_spi_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->dev != NULL) {
        /* Do not free SPI3: the SD device and FAT mount share this bus. */
        (void)spi_bus_remove_device(self->dev);
        self->dev = NULL;
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(shared_spi_deinit_obj, shared_spi_deinit);

static mp_obj_t shared_spi_stats(mp_obj_t self_in) {
    shared_spi_obj_t *self = MP_OBJ_TO_PTR(self_in);
    mp_obj_t out[2] = { mp_obj_new_int(self->calls), mp_obj_new_int(self->bytes) };
    return mp_obj_new_tuple(2, out);
}
static MP_DEFINE_CONST_FUN_OBJ_1(shared_spi_stats_obj, shared_spi_stats);

static const mp_rom_map_elem_t shared_spi_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_write), MP_ROM_PTR(&shared_spi_write_obj) },
    { MP_ROM_QSTR(MP_QSTR_deinit), MP_ROM_PTR(&shared_spi_deinit_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&shared_spi_stats_obj) },
};
static MP_DEFINE_CONST_DICT(shared_spi_locals_dict, shared_spi_locals_table);
MP_DEFINE_CONST_OBJ_TYPE(
    shared_spi_type, MP_QSTR_SharedSPI, MP_TYPE_FLAG_NONE,
    make_new, shared_spi_make_new,
    locals_dict, &shared_spi_locals_dict
);
#endif


/* ---- Streaming TrueType fonts ------------------------------------------
 * TTFFont wraps a normal MicroPython binary stream (on the board the .ttf
 * sits on the SD card).  The outline core asks for offset ranges; a small
 * binding-owned LRU of 2 KiB stream blocks turns those many tiny reads into
 * a few SD transactions.  There is no whole-font RAM allocation. */
#define TTF_BLOCK_SIZE 2048u
#define TTF_BLOCK_SLOTS 4
typedef struct {
    uint32_t offset, length, tick;
    uint8_t *data;
} ttf_block_t;
typedef struct {
    mp_obj_base_t base;
    ff_ttf *font;
    mp_obj_t stream;
    uint32_t size, tick, physical_reads, physical_bytes;
    ttf_block_t blocks[TTF_BLOCK_SLOTS];
} ttf_obj_t;

static void ttf_free_blocks(ttf_obj_t *self) {
    for (int i = 0; i < TTF_BLOCK_SLOTS; i++) {
        if (self->blocks[i].data) free(self->blocks[i].data);
        self->blocks[i].data = NULL;
        self->blocks[i].length = 0;
    }
}
static int ttf_stream_read(void *ctx, uint32_t offset, uint8_t *dest, uint32_t length) {
    ttf_obj_t *self = (ttf_obj_t *)ctx;
    /* ff_ttf_open assigns self->font only after this callback has already read
     * the table directory.  Validate the stream by its checked size, not by
     * the not-yet-published font pointer. */
    if (self->size == 0 || offset > self->size || length > self->size - offset) return 1;
    while (length) {
        uint32_t base = offset & ~(TTF_BLOCK_SIZE - 1u);
        uint32_t in_block = offset - base;
        ttf_block_t *b = NULL;
        for (int i = 0; i < TTF_BLOCK_SLOTS; i++) {
            if (self->blocks[i].data && self->blocks[i].offset == base) { b = &self->blocks[i]; break; }
        }
        if (b == NULL) {
            b = &self->blocks[0];
            for (int i = 1; i < TTF_BLOCK_SLOTS; i++) if (self->blocks[i].tick < b->tick) b = &self->blocks[i];
            if (b->data == NULL) {
                b->data = (uint8_t *)malloc(TTF_BLOCK_SIZE);
                if (b->data == NULL) return 1;
            }
            uint32_t want = self->size - base;
            if (want > TTF_BLOCK_SIZE) want = TTF_BLOCK_SIZE;
            int err = 0;
            if (mp_stream_seek(self->stream, (mp_off_t)base, MP_SEEK_SET, &err) < 0 || err != 0) return 1;
            mp_uint_t got = mp_stream_rw(self->stream, b->data, want, &err, 0);
            self->physical_reads++;
            self->physical_bytes += (uint32_t)got;
            if (err != 0 || got != want) {
                /* Never let a failed reload masquerade as a valid cache block
                 * at offset zero on a later request. */
                b->length = 0; b->offset = UINT32_MAX; return 1;
            }
            b->offset = base; b->length = want;
        }
        uint32_t n = b->length - in_block;
        if (n > length) n = length;
        memcpy(dest, b->data + in_block, n);
        if (++self->tick == 0) self->tick = 1;
        b->tick = self->tick;
        dest += n; offset += n; length -= n;
    }
    return 0;
}

static void ttf_obj_close(ttf_obj_t *self) {
    if (self->font) ff_ttf_close(self->font);
    self->font = NULL;
    ttf_free_blocks(self);
    self->stream = mp_const_none;
}
static mp_obj_t ttf_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *all_args) {
    if (n_args != 2 || n_kw != 0) mp_raise_TypeError(MP_ERROR_TEXT("TTFFont(stream, size_bytes)"));
    mp_int_t raw_size = mp_obj_get_int(all_args[1]);
    if (raw_size <= 0 || raw_size > 0x7fffffff) mp_raise_ValueError(MP_ERROR_TEXT("invalid font size"));
    (void)mp_get_stream_raise(all_args[0], MP_STREAM_OP_READ | MP_STREAM_OP_IOCTL);
    ttf_obj_t *self = mp_obj_malloc_with_finaliser(ttf_obj_t, type);
    self->font = NULL;
    self->stream = all_args[0]; self->size = (uint32_t)raw_size; self->tick = 0;
    self->physical_reads = 0; self->physical_bytes = 0;
    memset(self->blocks, 0, sizeof(self->blocks));
    char error[96];
    if (ff_ttf_open(&self->font, ttf_stream_read, self, self->size, error, sizeof(error)) != 0) {
        self->font = NULL; ttf_free_blocks(self); self->stream = mp_const_none;
        mp_raise_msg_varg(&mp_type_ValueError, MP_ERROR_TEXT("TrueType open failed: %s"), error);
    }
    return MP_OBJ_FROM_PTR(self);
}
static mp_obj_t ttf_info(mp_obj_t self_in) {
    ttf_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->font == NULL) mp_raise_ValueError(MP_ERROR_TEXT("font is closed"));
    ff_ttf_info v; ff_ttf_info_get(self->font, &v);
    mp_obj_t out[6] = { mp_obj_new_int(v.units_per_em), mp_obj_new_int(v.ascender), mp_obj_new_int(v.descender), mp_obj_new_int(v.line_gap), mp_obj_new_int(v.num_glyphs), mp_obj_new_int(v.index_to_loc_format) };
    return mp_obj_new_tuple(6, out);
}
static MP_DEFINE_CONST_FUN_OBJ_1(ttf_info_obj, ttf_info);
static mp_obj_t ttf_glyph_tuple(const ff_ttf_glyph *g) {
    if (g->width < 0 || g->height < 0 || g->width > 1024 || g->height > 1024) mp_raise_ValueError(MP_ERROR_TEXT("invalid glyph geometry"));
    size_t n = (size_t)g->width * (size_t)g->height;
    const uint8_t empty = 0;
    mp_obj_t out[6] = { mp_obj_new_int(g->width), mp_obj_new_int(g->height), mp_obj_new_int(g->xoff), mp_obj_new_int(g->yoff), mp_obj_new_int(g->advance), mp_obj_new_bytes(n ? g->mask : &empty, n) };
    return mp_obj_new_tuple(6, out);
}
static mp_int_t ttf_px(mp_obj_t v) {
    mp_int_t px = mp_obj_get_int(v);
    if (px < 1 || px > FF_TTF_MAX_PX) mp_raise_ValueError(MP_ERROR_TEXT("pixel size outside 1..128"));
    return px;
}
static mp_obj_t ttf_glyph(mp_obj_t self_in, mp_obj_t cp_in, mp_obj_t px_in) {
    ttf_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->font == NULL) mp_raise_ValueError(MP_ERROR_TEXT("font is closed"));
    mp_int_t cp = mp_obj_get_int(cp_in);
    if (cp < 0 || cp > 0x10ffff) mp_raise_ValueError(MP_ERROR_TEXT("invalid Unicode codepoint"));
    ff_ttf_glyph g; int rc = ff_ttf_get_glyph(self->font, (uint32_t)cp, ttf_px(px_in), &g);
    if (rc == 0) return mp_const_none;
    if (rc < 0) mp_raise_ValueError(MP_ERROR_TEXT("TrueType glyph raster failed"));
    return ttf_glyph_tuple(&g);
}
static MP_DEFINE_CONST_FUN_OBJ_3(ttf_glyph_obj, ttf_glyph);
static mp_obj_t ttf_glyph_gid(mp_obj_t self_in, mp_obj_t gid_in, mp_obj_t px_in) {
    ttf_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->font == NULL) mp_raise_ValueError(MP_ERROR_TEXT("font is closed"));
    mp_int_t gid = mp_obj_get_int(gid_in);
    if (gid < 0 || gid >= 65536) mp_raise_ValueError(MP_ERROR_TEXT("invalid glyph index"));
    ff_ttf_glyph g; int rc = ff_ttf_glyph_gid(self->font, (uint32_t)gid, ttf_px(px_in), &g);
    if (rc < 0) mp_raise_ValueError(MP_ERROR_TEXT("TrueType glyph raster failed"));
    return ttf_glyph_tuple(&g);
}
static MP_DEFINE_CONST_FUN_OBJ_3(ttf_glyph_gid_obj, ttf_glyph_gid);
static mp_obj_t ttf_validate_all(mp_obj_t self_in) {
    ttf_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->font == NULL) mp_raise_ValueError(MP_ERROR_TEXT("font is closed"));
    uint32_t pts = 0, contours = 0, failed = 0xffffffffu;
    int ok = ff_ttf_validate_all(self->font, &pts, &contours, &failed);
    mp_obj_t out[4] = { mp_obj_new_bool(ok), mp_obj_new_int_from_uint(pts), mp_obj_new_int_from_uint(contours), mp_obj_new_int_from_uint(failed) };
    return mp_obj_new_tuple(4, out);
}
static MP_DEFINE_CONST_FUN_OBJ_1(ttf_validate_all_obj, ttf_validate_all);
static mp_obj_t ttf_stats(mp_obj_t self_in) {
    ttf_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->font == NULL) mp_raise_ValueError(MP_ERROR_TEXT("font is closed"));
    ff_ttf_stats s; memset(&s, 0, sizeof(s)); ff_ttf_get_stats(self->font, &s);
    mp_obj_t out[10] = { mp_obj_new_int_from_uint(s.glyph_calls), mp_obj_new_int_from_uint(s.glyph_missing), mp_obj_new_int_from_uint(s.cache_hits), mp_obj_new_int_from_uint(s.glyph_misses), mp_obj_new_int_from_uint(s.rasterized), mp_obj_new_int_from_uint(s.glyph_errors), mp_obj_new_int_from_uint(s.cache_entries), mp_obj_new_int_from_uint(s.cache_bytes), mp_obj_new_int_from_uint(s.read_calls), mp_obj_new_int_from_uint(s.read_bytes) };
    return mp_obj_new_tuple(10, out);
}
static MP_DEFINE_CONST_FUN_OBJ_1(ttf_stats_obj, ttf_stats);
static mp_obj_t ttf_io_stats(mp_obj_t self_in) {
    ttf_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->font == NULL) mp_raise_ValueError(MP_ERROR_TEXT("font is closed"));
    mp_obj_t out[2] = { mp_obj_new_int_from_uint(self->physical_reads), mp_obj_new_int_from_uint(self->physical_bytes) };
    return mp_obj_new_tuple(2, out);
}
static MP_DEFINE_CONST_FUN_OBJ_1(ttf_io_stats_obj, ttf_io_stats);
static mp_obj_t ttf_clear_cache(mp_obj_t self_in) {
    ttf_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->font) ff_ttf_clear_cache(self->font);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(ttf_clear_cache_obj, ttf_clear_cache);
static mp_obj_t ttf_close(mp_obj_t self_in) {
    ttf_obj_close(MP_OBJ_TO_PTR(self_in));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(ttf_close_obj, ttf_close);
static const mp_rom_map_elem_t ttf_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_info), MP_ROM_PTR(&ttf_info_obj) },
    { MP_ROM_QSTR(MP_QSTR_glyph), MP_ROM_PTR(&ttf_glyph_obj) },
    { MP_ROM_QSTR(MP_QSTR_glyph_gid), MP_ROM_PTR(&ttf_glyph_gid_obj) },
    { MP_ROM_QSTR(MP_QSTR_validate_all), MP_ROM_PTR(&ttf_validate_all_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&ttf_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_io_stats), MP_ROM_PTR(&ttf_io_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_clear_cache), MP_ROM_PTR(&ttf_clear_cache_obj) },
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&ttf_close_obj) },
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&ttf_close_obj) },
};
static MP_DEFINE_CONST_DICT(ttf_locals_dict, ttf_locals_table);
MP_DEFINE_CONST_OBJ_TYPE(
    ttf_type, MP_QSTR_TTFFont, MP_TYPE_FLAG_NONE,
    make_new, ttf_make_new,
    locals_dict, &ttf_locals_dict
);

static const mp_rom_map_elem_t module_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_firefly_native) },
    { MP_ROM_QSTR(MP_QSTR_version), MP_ROM_PTR(&version_obj) },
    { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_render), MP_ROM_PTR(&render_obj) },
    { MP_ROM_QSTR(MP_QSTR_render_clip), MP_ROM_PTR(&render_clip_obj) },
    { MP_ROM_QSTR(MP_QSTR_render_nodes_clip), MP_ROM_PTR(&render_nodes_clip_obj) },
    { MP_ROM_QSTR(MP_QSTR_render_nodes_clip_rgb666), MP_ROM_PTR(&render_nodes_clip_rgb666_obj) },
    { MP_ROM_QSTR(MP_QSTR_layout), MP_ROM_PTR(&layout_obj) },
    { MP_ROM_QSTR(MP_QSTR_TTFFont), MP_ROM_PTR(&ttf_type) },
    { MP_ROM_QSTR(MP_QSTR_clear), MP_ROM_PTR(&clear_obj) },
    { MP_ROM_QSTR(MP_QSTR_fill_rect), MP_ROM_PTR(&fill_rect_obj) },
    { MP_ROM_QSTR(MP_QSTR_draw_mask), MP_ROM_PTR(&draw_mask_obj) },
    { MP_ROM_QSTR(MP_QSTR_fill_pill), MP_ROM_PTR(&fill_pill_obj) },
    { MP_ROM_QSTR(MP_QSTR_pill_ring), MP_ROM_PTR(&pill_ring_obj) },
#ifdef FF_SHARED_SPI
    { MP_ROM_QSTR(MP_QSTR_SharedSPI), MP_ROM_PTR(&shared_spi_type) },
#endif
};
static MP_DEFINE_CONST_DICT(module_globals, module_globals_table);
const mp_obj_module_t firefly_native_module = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&module_globals,
};
MP_REGISTER_MODULE(MP_QSTR_firefly_native, firefly_native_module);
