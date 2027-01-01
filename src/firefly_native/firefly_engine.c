/* Firefly native UI engine: one C layout pass and one C paint pass.
 * This is a faithful port of the original Python reference renderer; quirks in
 * free/flex placement are intentionally retained because the baked screens are
 * pixel-exact published goldens.  The Python renderer stays as the fallback. */
#include "firefly_engine.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

/* Python's // floors.  C division truncates toward zero. */
static int32_t ff_floor_div(int32_t a, int32_t b) {
    int32_t q = a / b;
    int32_t r = a % b;
    if (r != 0 && ((r < 0) != (b < 0))) q -= 1;
    return q;
}

static int32_t run_width(const ff_scene *s, int32_t start, int32_t count) {
    int32_t total = 0;
    for (int32_t i = 0; i < count; i++) total += s->glyphs[start + i].advance;
    return total;
}

/* ------------------------------------------------------------------------- */
/* Layout                                                                    */
/* ------------------------------------------------------------------------- */

static void intrinsic(const ff_scene *s, const ff_node *n, int32_t *w, int32_t *h) {
    switch (n->kind) {
        case FF_NODE_TEXT:
            *w = run_width(s, n->glyph_start, n->glyph_count);
            *h = n->font_height;
            return;
        case FF_NODE_BUTTON:
            /* The reference uses `node.width or BUTTON_WIDTH`: zero falls back. */
            *w = (n->has_width && n->width != 0) ? n->width : s->theme.button_width;
            *h = (n->has_height && n->height != 0) ? n->height : s->theme.button_height;
            return;
        case FF_NODE_SPACER:
            *w = 0;
            *h = 0;
            return;
        default:
            *w = n->has_width ? n->width : 0;
            *h = n->has_height ? n->height : 0;
            return;
    }
}

/* Explicit width/height overrides intrinsic sizing for non-free box children. */
static void child_sizes(const ff_scene *s, const ff_node *n, int32_t *w, int32_t *h) {
    intrinsic(s, n, w, h);
    if (n->has_width) *w = n->width;
    if (n->has_height) *h = n->height;
}

static void layout_node(const ff_scene *s, int32_t index, int32_t x, int32_t y,
                        int32_t width, int32_t height, ff_box *out) {
    const ff_node *n = &s->nodes[index];
    out[index].x = x;
    out[index].y = y;
    out[index].width = width;
    out[index].height = height;
    if (n->kind != FF_NODE_BOX) return;

    if (n->direction == FF_DIR_FREE) {
        for (int32_t i = n->first_child; i >= 0; i = s->nodes[i].next_sibling) {
            const ff_node *child = &s->nodes[i];
            int32_t cw, ch;
            intrinsic(s, child, &cw, &ch);
            /* Free layout uses `child.width or cw`, so explicit zero falls back. */
            if (child->has_width && child->width != 0) cw = child->width;
            if (child->has_height && child->height != 0) ch = child->height;
            int32_t cx = x + child->x;
            int32_t cy = y + child->y;
            out[i].x = cx;
            out[i].y = cy;
            out[i].width = cw;
            out[i].height = ch;
            layout_node(s, i, cx, cy, cw, ch, out);
        }
        return;
    }

    int32_t pad = n->padding;
    int32_t inner_x = x + pad;
    int32_t inner_y = y + pad;
    int32_t inner_w = width - 2 * pad;
    int32_t inner_h = height - 2 * pad;
    if (inner_w < 0) inner_w = 0;
    if (inner_h < 0) inner_h = 0;
    int horizontal = n->direction == FF_DIR_HORIZONTAL;
    int32_t main_available = horizontal ? inner_w : inner_h;
    int32_t cross_available = horizontal ? inner_h : inner_w;
    int32_t count = 0;
    for (int32_t i = n->first_child; i >= 0; i = s->nodes[i].next_sibling) count++;
    int32_t gaps = n->gap * (count > 1 ? count - 1 : 0);
    int32_t fixed = 0;
    int32_t total_flex = 0;
    for (int32_t i = n->first_child; i >= 0; i = s->nodes[i].next_sibling) {
        const ff_node *child = &s->nodes[i];
        if (child->kind == FF_NODE_SPACER) {
            total_flex += (child->flex != 0 ? child->flex : 1);
        } else {
            int32_t cw, ch;
            child_sizes(s, child, &cw, &ch);
            fixed += horizontal ? cw : ch;
        }
    }
    int32_t remaining = main_available - fixed - gaps;
    if (remaining < 0) remaining = 0;
    int32_t pos = horizontal ? inner_x : inner_y;

    if (total_flex != 0) {
        int32_t cursor = pos;
        for (int32_t i = n->first_child; i >= 0; i = s->nodes[i].next_sibling) {
            const ff_node *child = &s->nodes[i];
            int32_t main_size, cross_size;
            if (child->kind == FF_NODE_SPACER) {
                int32_t flex = child->flex != 0 ? child->flex : 1;
                main_size = ff_floor_div(remaining * flex, total_flex);
                cross_size = 0;
            } else {
                int32_t cw, ch;
                child_sizes(s, child, &cw, &ch);
                main_size = horizontal ? cw : ch;
                cross_size = horizontal ? ch : cw;
            }
            int32_t cb_w, cb_h, cx, cy;
            if (horizontal) {
                cb_w = main_size;
                cb_h = cross_size != 0 ? cross_size : cross_available;
                cx = cursor;
                cy = inner_y;
            } else {
                cb_w = cross_size != 0 ? cross_size : cross_available;
                cb_h = main_size;
                cx = inner_x;
                cy = cursor;
            }
            out[i].x = cx;
            out[i].y = cy;
            out[i].width = cb_w;
            out[i].height = cb_h;
            layout_node(s, i, cx, cy, cb_w, cb_h, out);
            cursor += main_size + n->gap;
        }
        return;
    }

    int32_t extra_gap = 0;
    if (n->justify == FF_JUSTIFY_CENTER) pos += ff_floor_div(remaining, 2);
    else if (n->justify == FF_JUSTIFY_END) pos += remaining;
    else if (n->justify == FF_JUSTIFY_BETWEEN && count > 1) extra_gap = ff_floor_div(remaining, count - 1);
    for (int32_t i = n->first_child; i >= 0; i = s->nodes[i].next_sibling) {
        const ff_node *child = &s->nodes[i];
        int32_t cw, ch;
        child_sizes(s, child, &cw, &ch);
        int32_t main_size = horizontal ? cw : ch;
        int32_t cross_size = horizontal ? ch : cw;
        int32_t cross_pos = horizontal ? inner_y : inner_x;
        if (n->align == FF_ALIGN_CENTER) cross_pos += ff_floor_div(cross_available - cross_size, 2);
        else if (n->align == FF_ALIGN_END) cross_pos += cross_available - cross_size;
        int32_t cx, cy, cb_w, cb_h;
        if (horizontal) {
            cx = pos; cy = cross_pos; cb_w = cw; cb_h = cross_size != 0 ? cross_size : inner_h;
        } else {
            cx = cross_pos; cy = pos; cb_w = cross_size != 0 ? cross_size : inner_w; cb_h = ch;
        }
        out[i].x = cx;
        out[i].y = cy;
        out[i].width = cb_w;
        out[i].height = cb_h;
        layout_node(s, i, cx, cy, cb_w, cb_h, out);
        pos += main_size + n->gap + extra_gap;
    }
}

int ff_layout(const ff_scene *scene, int32_t width, int32_t height, ff_box *boxes) {
    if (scene == NULL || boxes == NULL || scene->nodes == NULL) return -1;
    if (scene->node_count <= 0 || scene->glyph_count < 0 || scene->image_count < 0) return -1;
    const ff_node *root = &scene->nodes[0];
    int32_t rw = root->has_width ? root->width : width;
    int32_t rh = root->has_height ? root->height : height;
    layout_node(scene, 0, root->x, root->y, rw, rh, boxes);
    return 0;
}

/* ------------------------------------------------------------------------- */
/* RGB565 primitives                                                         */
/* ------------------------------------------------------------------------- */

#ifdef FF_RGB666
/* ST7789 18-bit/pixel stream: three bytes per pixel, six bits per channel
 * left-aligned in bits 7:2. Colour arguments are 0xRRGGBB, matching the
 * 24-bit theme tokens compiled by the Python side in RGB666 mode. */
#define FF_PIXEL_BYTES 3
static inline void wr_pixel(uint8_t *p, uint32_t color) {
    p[0] = (uint8_t)((color >> 16) & 0xfc);
    p[1] = (uint8_t)((color >> 8) & 0xfc);
    p[2] = (uint8_t)(color & 0xfc);
}

static inline void blend_pixel(uint8_t *p, uint32_t fg, int alpha) {
    if (alpha <= 0) return;
    if (alpha >= 255) { wr_pixel(p, fg); return; }
    int fr = (int)((fg >> 18) & 63);
    int fg6 = (int)((fg >> 10) & 63);
    int fb = (int)((fg >> 2) & 63);
    int br = p[0] >> 2, bg6 = p[1] >> 2, bb = p[2] >> 2;
    int inv = 255 - alpha;
    int r = (fr * alpha + br * inv + 127) / 255;
    int g = (fg6 * alpha + bg6 * inv + 127) / 255;
    int b = (fb * alpha + bb * inv + 127) / 255;
    p[0] = (uint8_t)(r << 2);
    p[1] = (uint8_t)(g << 2);
    p[2] = (uint8_t)(b << 2);
}

/* Baked images remain RGB565 big-endian; expand them to 8-bit sRGB for blending. */
static inline uint32_t image_color(uint32_t rgb565) {
    uint32_t r = ((rgb565 >> 11) & 31), g = ((rgb565 >> 5) & 63), b = (rgb565 & 31);
    r = (r * 255 + 15) / 31;
    g = (g * 255 + 31) / 63;
    b = (b * 255 + 15) / 31;
    return (r << 16) | (g << 8) | b;
}
#else
#define FF_PIXEL_BYTES 2
static inline void wr_pixel(uint8_t *p, uint32_t color) {
    p[0] = (uint8_t)(color >> 8);
    p[1] = (uint8_t)color;
}

/* Matches Surface._blend_pixel's per-channel source-over blend. */
static inline void blend_pixel(uint8_t *p, uint32_t fg, int alpha) {
    if (alpha <= 0) return;
    if (alpha >= 255) { wr_pixel(p, fg); return; }
    uint32_t bg = ((uint32_t)p[0] << 8) | p[1];
    int fr = (fg >> 11) & 31, fg6 = (fg >> 5) & 63, fb = fg & 31;
    int br = (bg >> 11) & 31, bg6 = (bg >> 5) & 63, bb = bg & 31;
    int inv = 255 - alpha;
    int r = (fr * alpha + br * inv + 127) / 255;
    int g = (fg6 * alpha + bg6 * inv + 127) / 255;
    int b = (fb * alpha + bb * inv + 127) / 255;
    wr_pixel(p, (uint32_t)((r << 11) | (g << 5) | b));
}

static inline uint32_t image_color(uint32_t rgb565) { return rgb565; }
#endif


void ff_clear_rgb565(uint8_t *pixels, int32_t w, int32_t h, uint32_t color) {
    for (int32_t i = 0; i < w * h; i++) wr_pixel(pixels + (size_t)i * FF_PIXEL_BYTES, color);
}

void ff_fill_rect_rgb565(uint8_t *buf, int32_t sw, int32_t sh, int32_t x, int32_t y,
                         int32_t w, int32_t h, uint32_t color) {
    if (x < 0) { w += x; x = 0; }
    if (y < 0) { h += y; y = 0; }
    if (x + w > sw) w = sw - x;
    if (y + h > sh) h = sh - y;
    if (w <= 0 || h <= 0) return;
    for (int32_t row = 0; row < h; row++) {
        uint8_t *dst = buf + ((size_t)(y + row) * (size_t)sw + (size_t)x) * FF_PIXEL_BYTES;
        for (int32_t col = 0; col < w; col++) wr_pixel(dst + (size_t)col * FF_PIXEL_BYTES, color);
    }
}

void ff_draw_mask_rgb565(uint8_t *buf, int32_t sw, int32_t sh, int32_t x, int32_t y,
                         int32_t mw, int32_t mh, const uint8_t *mask, size_t offset,
                         uint32_t color, int opacity) {
    if (opacity <= 0 || mw <= 0 || mh <= 0) return;
    if (opacity > 255) opacity = 255;
    mask += offset;
    for (int32_t row = 0; row < mh; row++) {
        int32_t yy = y + row;
        if (yy < 0 || yy >= sh) continue;
        uint8_t *row_dst = buf + (size_t)yy * (size_t)sw * FF_PIXEL_BYTES;
        const uint8_t *src = mask + (size_t)row * (size_t)mw;
        for (int32_t col = 0; col < mw; col++) {
            int p = src[col];
            if (p != 0) {
                int32_t xx = x + col;
                if (xx >= 0 && xx < sw) {
                    if (opacity != 255) p = (p * opacity + 127) / 255;
                    blend_pixel(row_dst + (size_t)xx * FF_PIXEL_BYTES, color, p);
                }
            }
        }
    }
}

/* Same distance-field coverage as Surface._round_coverage (float64). */
static inline double coverage(int32_t px, int32_t py, double cx, double cy,
                              double half_w, double half_h, double radius) {
    double dx = fabs((double)px + 0.5 - cx) - (half_w - radius);
    double dy = fabs((double)py + 0.5 - cy) - (half_h - radius);
    double dist;
    if (dx > 0.0 && dy > 0.0) dist = sqrt(dx * dx + dy * dy) - radius;
    else dist = (dx > dy ? dx : dy) - radius;
    double cov = 0.5 - dist;
    if (cov <= 0.0) return 0.0;
    if (cov >= 1.0) return 1.0;
    return cov;
}

void ff_fill_pill_rgb565(uint8_t *buf, int32_t sw, int32_t sh, int32_t x, int32_t y,
                         int32_t w, int32_t h, uint32_t color, int opacity) {
    if (opacity <= 0 || w <= 0 || h <= 0) return;
    if (opacity > 255) opacity = 255;
    double cx = x + w / 2.0, cy = y + h / 2.0;
    double half_w = w / 2.0, half_h = h / 2.0;
    double radius = half_h < half_w ? half_h : half_w;
    int32_t x0 = x < 0 ? 0 : x, y0 = y < 0 ? 0 : y;
    int32_t x1 = x + w > sw ? sw : x + w, y1 = y + h > sh ? sh : y + h;
    for (int32_t py = y0; py < y1; py++) {
        for (int32_t px = x0; px < x1; px++) {
            double cov = coverage(px, py, cx, cy, half_w, half_h, radius);
            if (cov <= 0.0) continue;
            int alpha = cov >= 1.0 ? opacity : (int)(opacity * cov + 0.5);
            blend_pixel(buf + ((size_t)py * (size_t)sw + (size_t)px) * FF_PIXEL_BYTES, color, alpha);
        }
    }
}

void ff_pill_ring_rgb565(uint8_t *buf, int32_t sw, int32_t sh, int32_t x, int32_t y,
                         int32_t w, int32_t h, double thickness, uint32_t color, int opacity) {
    if (opacity <= 0 || w <= 0 || h <= 0) return;
    if (opacity > 255) opacity = 255;
    double cx = x + w / 2.0, cy = y + h / 2.0;
    double half_w = w / 2.0, half_h = h / 2.0;
    double outer_radius = half_h < half_w ? half_h : half_w;
    double iw = half_w - thickness, ih = half_h - thickness;
    double inner_radius = outer_radius - thickness;
    if (inner_radius < 0.0) inner_radius = 0.0;
    int32_t x0 = x < 0 ? 0 : x, y0 = y < 0 ? 0 : y;
    int32_t x1 = x + w > sw ? sw : x + w, y1 = y + h > sh ? sh : y + h;
    for (int32_t py = y0; py < y1; py++) {
        for (int32_t px = x0; px < x1; px++) {
            double cov = coverage(px, py, cx, cy, half_w, half_h, outer_radius)
                       - coverage(px, py, cx, cy, iw, ih, inner_radius);
            if (cov <= 0.0) continue;
            int alpha = (int)(opacity * cov + 0.5);
            blend_pixel(buf + ((size_t)py * (size_t)sw + (size_t)px) * FF_PIXEL_BYTES, color, alpha);
        }
    }
}

/* Rounded-rectangle variants share the same pixel-centre coverage as pills,
 * but accept an explicit corner radius.  A ring is outer minus inset inner. */
void ff_fill_round_rect_rgb565(uint8_t *buf, int32_t sw, int32_t sh, int32_t x, int32_t y,
                               int32_t w, int32_t h, double radius, uint32_t color, int opacity) {
    if (opacity <= 0 || w <= 0 || h <= 0 || radius < 0.0) return;
    if (opacity > 255) opacity = 255;
    double cx = x + w / 2.0, cy = y + h / 2.0;
    double half_w = w / 2.0, half_h = h / 2.0;
    if (radius > half_w) radius = half_w;
    if (radius > half_h) radius = half_h;
    int32_t x0 = x < 0 ? 0 : x, y0 = y < 0 ? 0 : y;
    int32_t x1 = x + w > sw ? sw : x + w, y1 = y + h > sh ? sh : y + h;
    for (int32_t py = y0; py < y1; py++) {
        for (int32_t px = x0; px < x1; px++) {
            double cov = coverage(px, py, cx, cy, half_w, half_h, radius);
            if (cov <= 0.0) continue;
            int alpha = cov >= 1.0 ? opacity : (int)(opacity * cov + 0.5);
            blend_pixel(buf + ((size_t)py * (size_t)sw + (size_t)px) * FF_PIXEL_BYTES, color, alpha);
        }
    }
}

void ff_round_rect_ring_rgb565(uint8_t *buf, int32_t sw, int32_t sh, int32_t x, int32_t y,
                               int32_t w, int32_t h, double radius, double thickness,
                               uint32_t color, int opacity) {
    if (opacity <= 0 || w <= 0 || h <= 0 || radius < 0.0 || thickness <= 0.0) return;
    if (opacity > 255) opacity = 255;
    double cx = x + w / 2.0, cy = y + h / 2.0;
    double half_w = w / 2.0, half_h = h / 2.0;
    while (radius > half_w || radius > half_h) {
        if (radius > half_w) radius = half_w;
        if (radius > half_h) radius = half_h;
    }
    if (radius < 0.0) radius = 0.0;
    double iw = half_w - thickness, ih = half_h - thickness;
    double inner_radius = radius - thickness;
    if (inner_radius < 0.0) inner_radius = 0.0;
    int32_t x0 = x < 0 ? 0 : x, y0 = y < 0 ? 0 : y;
    int32_t x1 = x + w > sw ? sw : x + w, y1 = y + h > sh ? sh : y + h;
    for (int32_t py = y0; py < y1; py++) {
        for (int32_t px = x0; px < x1; px++) {
            double cov = coverage(px, py, cx, cy, half_w, half_h, radius);
            if (iw > 0.0 && ih > 0.0) cov -= coverage(px, py, cx, cy, iw, ih, inner_radius);
            if (cov <= 0.0) continue;
            int alpha = (int)(opacity * cov + 0.5);
            blend_pixel(buf + ((size_t)py * (size_t)sw + (size_t)px) * FF_PIXEL_BYTES, color, alpha);
        }
    }
}


/* Clipped canvas rasterizers.  The public primitives above intentionally keep
 * their original surface-only implementation for ABI compatibility.  These
 * equivalents use the same coverage/blending order with an additional clip
 * rectangle; every canvas paint goes through them. */
typedef struct { uint8_t *pixels; int32_t width, height;
                 int32_t clip_x0, clip_y0, clip_x1, clip_y1; } ff_canvas;

static void fill_rect_clipped(ff_canvas *c, int32_t x, int32_t y, int32_t w, int32_t h,
                              uint32_t color) {
    int32_t x0 = x < c->clip_x0 ? c->clip_x0 : x;
    int32_t y0 = y < c->clip_y0 ? c->clip_y0 : y;
    int32_t x1 = x + w > c->clip_x1 ? c->clip_x1 : x + w;
    int32_t y1 = y + h > c->clip_y1 ? c->clip_y1 : y + h;
    if (x0 >= x1 || y0 >= y1) return;
    for (int32_t py = y0; py < y1; py++) {
        uint8_t *dst = c->pixels + ((size_t)py * (size_t)c->width + (size_t)x0) * FF_PIXEL_BYTES;
        for (int32_t px = x0; px < x1; px++) wr_pixel(dst + (size_t)(px - x0) * FF_PIXEL_BYTES, color);
    }
}

static void draw_mask_clipped(ff_canvas *c, int32_t x, int32_t y, int32_t mw, int32_t mh,
                              const uint8_t *mask, size_t offset, uint32_t color, int opacity) {
    if (opacity <= 0 || mw <= 0 || mh <= 0 || mask == NULL) return;
    if (opacity > 255) opacity = 255;
    mask += offset;
    for (int32_t row = 0; row < mh; row++) {
        int32_t yy = y + row;
        if (yy < c->clip_y0 || yy >= c->clip_y1) continue;
        uint8_t *row_dst = c->pixels + (size_t)yy * (size_t)c->width * FF_PIXEL_BYTES;
        const uint8_t *src = mask + (size_t)row * (size_t)mw;
        for (int32_t col = 0; col < mw; col++) {
            int p = src[col];
            if (p != 0) {
                int32_t xx = x + col;
                if (xx >= c->clip_x0 && xx < c->clip_x1) {
                    if (opacity != 255) p = (p * opacity + 127) / 255;
                    blend_pixel(row_dst + (size_t)xx * FF_PIXEL_BYTES, color, p);
                }
            }
        }
    }
}

static void fill_pill_clipped(ff_canvas *c, int32_t x, int32_t y, int32_t w, int32_t h,
                              uint32_t color, int opacity) {
    if (opacity <= 0 || w <= 0 || h <= 0) return;
    if (opacity > 255) opacity = 255;
    double cx = x + w / 2.0, cy = y + h / 2.0;
    double half_w = w / 2.0, half_h = h / 2.0;
    double radius = half_h < half_w ? half_h : half_w;
    int32_t x0 = x < c->clip_x0 ? c->clip_x0 : x;
    int32_t y0 = y < c->clip_y0 ? c->clip_y0 : y;
    int32_t x1 = x + w > c->clip_x1 ? c->clip_x1 : x + w;
    int32_t y1 = y + h > c->clip_y1 ? c->clip_y1 : y + h;
    for (int32_t py = y0; py < y1; py++) {
        for (int32_t px = x0; px < x1; px++) {
            double cov = coverage(px, py, cx, cy, half_w, half_h, radius);
            if (cov <= 0.0) continue;
            int alpha = cov >= 1.0 ? opacity : (int)(opacity * cov + 0.5);
            blend_pixel(c->pixels + ((size_t)py * (size_t)c->width + (size_t)px) * FF_PIXEL_BYTES, color, alpha);
        }
    }
}

static void pill_ring_clipped(ff_canvas *c, int32_t x, int32_t y, int32_t w, int32_t h,
                              double thickness, uint32_t color, int opacity) {
    if (opacity <= 0 || w <= 0 || h <= 0) return;
    if (opacity > 255) opacity = 255;
    double cx = x + w / 2.0, cy = y + h / 2.0;
    double half_w = w / 2.0, half_h = h / 2.0;
    double outer_radius = half_h < half_w ? half_h : half_w;
    double iw = half_w - thickness, ih = half_h - thickness;
    double inner_radius = outer_radius - thickness;
    if (inner_radius < 0.0) inner_radius = 0.0;
    int32_t x0 = x < c->clip_x0 ? c->clip_x0 : x;
    int32_t y0 = y < c->clip_y0 ? c->clip_y0 : y;
    int32_t x1 = x + w > c->clip_x1 ? c->clip_x1 : x + w;
    int32_t y1 = y + h > c->clip_y1 ? c->clip_y1 : y + h;
    for (int32_t py = y0; py < y1; py++) {
        for (int32_t px = x0; px < x1; px++) {
            double cov = coverage(px, py, cx, cy, half_w, half_h, outer_radius)
                       - coverage(px, py, cx, cy, iw, ih, inner_radius);
            if (cov <= 0.0) continue;
            int alpha = (int)(opacity * cov + 0.5);
            blend_pixel(c->pixels + ((size_t)py * (size_t)c->width + (size_t)px) * FF_PIXEL_BYTES, color, alpha);
        }
    }
}

static void fill_round_rect_clipped(ff_canvas *c, int32_t x, int32_t y, int32_t w, int32_t h,
                                    double radius, uint32_t color, int opacity) {
    if (opacity <= 0 || w <= 0 || h <= 0 || radius < 0.0) return;
    if (opacity > 255) opacity = 255;
    double cx = x + w / 2.0, cy = y + h / 2.0;
    double half_w = w / 2.0, half_h = h / 2.0;
    if (radius > half_w) radius = half_w;
    if (radius > half_h) radius = half_h;
    int32_t x0 = x < c->clip_x0 ? c->clip_x0 : x;
    int32_t y0 = y < c->clip_y0 ? c->clip_y0 : y;
    int32_t x1 = x + w > c->clip_x1 ? c->clip_x1 : x + w;
    int32_t y1 = y + h > c->clip_y1 ? c->clip_y1 : y + h;
    for (int32_t py = y0; py < y1; py++) {
        for (int32_t px = x0; px < x1; px++) {
            double cov = coverage(px, py, cx, cy, half_w, half_h, radius);
            if (cov <= 0.0) continue;
            int alpha = cov >= 1.0 ? opacity : (int)(opacity * cov + 0.5);
            blend_pixel(c->pixels + ((size_t)py * (size_t)c->width + (size_t)px) * FF_PIXEL_BYTES, color, alpha);
        }
    }
}

static void round_rect_ring_clipped(ff_canvas *c, int32_t x, int32_t y, int32_t w, int32_t h,
                                    double radius, double thickness, uint32_t color, int opacity) {
    if (opacity <= 0 || w <= 0 || h <= 0 || radius < 0.0 || thickness <= 0.0) return;
    if (opacity > 255) opacity = 255;
    double cx = x + w / 2.0, cy = y + h / 2.0;
    double half_w = w / 2.0, half_h = h / 2.0;
    while (radius > half_w || radius > half_h) {
        if (radius > half_w) radius = half_w;
        if (radius > half_h) radius = half_h;
    }
    if (radius < 0.0) radius = 0.0;
    double iw = half_w - thickness, ih = half_h - thickness;
    double inner_radius = radius - thickness;
    if (inner_radius < 0.0) inner_radius = 0.0;
    int32_t x0 = x < c->clip_x0 ? c->clip_x0 : x;
    int32_t y0 = y < c->clip_y0 ? c->clip_y0 : y;
    int32_t x1 = x + w > c->clip_x1 ? c->clip_x1 : x + w;
    int32_t y1 = y + h > c->clip_y1 ? c->clip_y1 : y + h;
    for (int32_t py = y0; py < y1; py++) {
        for (int32_t px = x0; px < x1; px++) {
            double cov = coverage(px, py, cx, cy, half_w, half_h, radius);
            if (iw > 0.0 && ih > 0.0) cov -= coverage(px, py, cx, cy, iw, ih, inner_radius);
            if (cov <= 0.0) continue;
            int alpha = (int)(opacity * cov + 0.5);
            blend_pixel(c->pixels + ((size_t)py * (size_t)c->width + (size_t)px) * FF_PIXEL_BYTES, color, alpha);
        }
    }
}

/* Intersect a caller clip with the surface.  Returns -1 for an invalid clip,
 * 0 for an empty intersection, and 1 with a non-empty half-open rectangle. */
static int normalize_clip(const ff_box *clip, int32_t sw, int32_t sh,
                          int32_t *x0, int32_t *y0, int32_t *x1, int32_t *y1) {
    if (clip == NULL || sw <= 0 || sh <= 0 || clip->width <= 0 || clip->height <= 0) return -1;
    int64_t ax = clip->x, ay = clip->y;
    int64_t bx = ax + (int64_t)clip->width, by = ay + (int64_t)clip->height;
    if (ax < 0) ax = 0;
    if (ay < 0) ay = 0;
    if (bx > sw) bx = sw;
    if (by > sh) by = sh;
    if (ax >= bx || ay >= by) return 0;
    *x0 = (int32_t)ax; *y0 = (int32_t)ay; *x1 = (int32_t)bx; *y1 = (int32_t)by;
    return 1;
}


/* ------------------------------------------------------------------------- */
/* Node painting                                                             */
/* ------------------------------------------------------------------------- */

static void fill_pill_at(ff_canvas *c, int32_t x, int32_t y, int32_t w, int32_t h,
                         uint32_t color, int opacity) {
    fill_pill_clipped(c, x, y, w, h, color, opacity);
}

static void ring_pill_at(ff_canvas *c, int32_t x, int32_t y, int32_t w, int32_t h,
                         double thickness, uint32_t color, int opacity) {
    pill_ring_clipped(c, x, y, w, h, thickness, color, opacity);
}

static void fill_round_rect_at(ff_canvas *c, int32_t x, int32_t y, int32_t w, int32_t h,
                               double radius, uint32_t color, int opacity) {
    fill_round_rect_clipped(c, x, y, w, h, radius, color, opacity);
}

static void ring_round_rect_at(ff_canvas *c, int32_t x, int32_t y, int32_t w, int32_t h,
                               double radius, double thickness, uint32_t color, int opacity) {
    round_rect_ring_clipped(c, x, y, w, h, radius, thickness, color, opacity);
}

static void draw_glyph_at(ff_canvas *c, const ff_glyph *g, int32_t x, int32_t y,
                          uint32_t color, int opacity) {
    if (g->width <= 0 || g->height <= 0 || g->mask == NULL) return;
    draw_mask_clipped(c, x + g->xoff, y + g->yoff, g->width, g->height,
                      g->mask, 0, color, opacity);
}

static void draw_text_run(ff_canvas *c, const ff_scene *s, int32_t start, int32_t count,
                          int32_t bias, int32_t x, int32_t y, uint32_t color, int opacity,
                          int32_t align, int has_box_width, int32_t box_width) {
    int32_t total = run_width(s, start, count);
    int32_t origin = x;
    if (has_box_width) {
        if (align == FF_ALIGN_CENTER) origin = x + ff_floor_div(box_width - total + 1, 2);
        else if (align == FF_ALIGN_END) origin = x + box_width - total;
    }
    for (int32_t i = 0; i < count; i++) {
        const ff_glyph *g = &s->glyphs[start + i];
        draw_glyph_at(c, g, origin, y + bias, color, opacity);
        origin += g->advance;
    }
}

static void draw_image_at(ff_canvas *c, const ff_image *img, int32_t x, int32_t y,
                          int32_t width, int32_t height) {
    if (width == img->width && height == img->height) {
        for (int32_t row = 0; row < img->height; row++) {
            int32_t dy = y + row;
            if (dy < c->clip_y0 || dy >= c->clip_y1) continue;
            for (int32_t col = 0; col < img->width; col++) {
                int32_t dx = x + col;
                if (dx < c->clip_x0 || dx >= c->clip_x1) continue;
                size_t i = (size_t)row * (size_t)img->width + (size_t)col;
                int a = img->alpha[i];
                if (a) {
                    uint32_t color = ((uint32_t)img->rgb[i * 2] << 8) | img->rgb[i * 2 + 1];
                    blend_pixel(c->pixels + ((size_t)dy * (size_t)c->width + (size_t)dx) * FF_PIXEL_BYTES, image_color(color), a);
                }
            }
        }
        return;
    }
    if (width <= 0 || height <= 0) return;
    /* Nearest-neighbour for scaled placements; clip each destination pixel. */
    for (int32_t row = 0; row < height; row++) {
        int32_t dy = y + row;
        if (dy < c->clip_y0 || dy >= c->clip_y1) continue;
        int32_t src_row = (row * img->height) / height;
        if (src_row >= img->height) src_row = img->height - 1;
        for (int32_t col = 0; col < width; col++) {
            int32_t dx = x + col;
            if (dx < c->clip_x0 || dx >= c->clip_x1) continue;
            int32_t src_col = (col * img->width) / width;
            if (src_col >= img->width) src_col = img->width - 1;
            size_t i = (size_t)src_row * (size_t)img->width + (size_t)src_col;
            int a = img->alpha[i];
            if (a) {
                uint32_t color = ((uint32_t)img->rgb[i * 2] << 8) | img->rgb[i * 2 + 1];
                blend_pixel(c->pixels + ((size_t)dy * (size_t)c->width + (size_t)dx) * FF_PIXEL_BYTES, image_color(color), a);
            }
        }
    }
}

static void paint_button(ff_canvas *c, const ff_scene *s, const ff_node *n, const ff_box *b) {
    const ff_theme *t = &s->theme;
    int32_t x = b->x, y = b->y, w = b->width, h = b->height;
    if (n->state == FF_BUTTON_FOCUSED) {
        /* Figma focus indicator: 2 px pill ring at -3 px, then a 1 px gap. */
        int32_t outset = t->focus_outset;
        ring_pill_at(c, x - outset, y - outset, w + 2 * outset, h + 2 * outset, 2.0, (uint32_t)t->focus, 255);
    }
    uint32_t text_color;
    int opacity;
    /* Figma Button: default uses the neutral-90 container without an outline;
     * primary stays purple/white.  Disabled variants have a 10% on-surface
     * fill and 38% label/icon, both WITHOUT an outline.  The current Figma
     * Default/None/Disabled component is the one exception to the 28px pill:
     * its content frame is y=2, height=24.  Keep that observed variant exact. */
    if (n->state == FF_BUTTON_DISABLED) {
        if (n->style == FF_BUTTON_DEFAULT && n->icon == FF_BUTTON_ICON_NONE)
            fill_pill_at(c, x, y + 2, w, 24, (uint32_t)t->on_surface, 26);
        else
            fill_pill_at(c, x, y, w, h, (uint32_t)t->on_surface, 26);
        text_color = (uint32_t)t->on_surface;
        opacity = 97;
    } else if (n->style == FF_BUTTON_PRIMARY) {
        fill_pill_at(c, x, y, w, h, (uint32_t)t->primary, 255);
        text_color = (uint32_t)t->on_primary;
        opacity = 255;
    } else {
        fill_pill_at(c, x, y, w, h, (uint32_t)t->control_container, 255);
        text_color = (uint32_t)t->on_surface;
        opacity = 255;
    }
    /* Figma's nested Regular16 Text frame is FILLed along the horizontal
     * axis, so its own alignment determines where the label sits:
     *   None  x+8 .. x+w-8   CENTER
     *   Left  x+32 .. x+w-8  LEFT (after the leading icon and 4 px gap)
     *   Right x+8 .. x+w-32  RIGHT (before the trailing icon and 4 px gap)
     *   Both  x+32 .. x+w-32 CENTER (between the two icons)
     * Left and Right are flushed to their frame edges, not centred in the
     * remaining space.  Use the frame alignment for all four variants. */
    int32_t text_x = x + 8;
    int32_t text_width = w - 16;
    int32_t text_align = FF_ALIGN_CENTER;
    if (n->icon == FF_BUTTON_ICON_LEFT) {
        /* draw_glyph_at adds xoff/yoff; pass the icon box origin. */
        if (n->glyph_index >= 0) draw_glyph_at(c, &s->glyphs[n->glyph_index], x + 8, y + 4, text_color, opacity);
        text_x = x + 32;
        text_width = w - 40;
        text_align = FF_ALIGN_START;
    } else if (n->icon == FF_BUTTON_ICON_RIGHT) {
        if (n->glyph_index >= 0) draw_glyph_at(c, &s->glyphs[n->glyph_index], x + w - 28, y + 4, text_color, opacity);
        text_width = w - 40;
        text_align = FF_ALIGN_END;
    } else if (n->icon == FF_BUTTON_ICON_BOTH) {
        /* The Both variant uses two independent glyphs: settings at the
         * leading edge and arrow_right at the trailing edge in Figma. */
        if (n->glyph_index >= 0) draw_glyph_at(c, &s->glyphs[n->glyph_index], x + 8, y + 4, text_color, opacity);
        if (n->right_glyph_index >= 0) draw_glyph_at(c, &s->glyphs[n->right_glyph_index], x + w - 28, y + 4, text_color, opacity);
        text_x = x + 32;
        text_width = w - 64;
    } else if (n->icon == FF_BUTTON_ICON_BOTH_LABEL) {
        /* BothLabel: two icons and two FILL labels. Each label owns half of
         * the width left after 8 px side padding, two 20 px icons and three
         * 4 px gaps. The Regular16 label is left aligned; the Regular14
         * trailing label is right aligned in its own frame and colour. */
        if (n->glyph_index >= 0) draw_glyph_at(c, &s->glyphs[n->glyph_index], x + 8, y + 4, text_color, opacity);
        if (n->right_glyph_index >= 0) draw_glyph_at(c, &s->glyphs[n->right_glyph_index], x + w - 28, y + 4, text_color, opacity);
        int32_t half = (w - 68) / 2;
        text_x = x + 32;
        text_width = half;
        text_align = FF_ALIGN_START;
        draw_text_run(c, s, n->glyph_start, n->glyph_count, n->font_bias, text_x, y + 3,
                      text_color, opacity, text_align, 1, text_width);
        if (n->trailing_label_count > 0) {
            uint32_t trailing_color = (uint32_t)(n->trailing_label_color >= 0
                ? n->trailing_label_color : t->field_label);
            draw_text_run(c, s, n->trailing_label_start, n->trailing_label_count,
                          n->trailing_label_font_bias, x + 36 + half, y + 3,
                          trailing_color, opacity, FF_ALIGN_END, 1, half);
        }
        return;
    }
    draw_text_run(c, s, n->glyph_start, n->glyph_count, n->font_bias, text_x, y + 3,
                  text_color, opacity, text_align, 1, text_width);
}

/* Rounded TextField: neutral-96 well, 20 px leading icon, Regular14 label
 * and Regular16 value.  Focus draws the 2 px rounded outline outside the
 * well with a 1 px gap.  Disabled layers use the 26/97 opacity blend. */
static void paint_textfield(ff_canvas *c, const ff_scene *s, const ff_node *n, const ff_box *b) {
    const ff_theme *t = &s->theme;
    int32_t x = b->x, y = b->y, w = b->width, h = b->height;
    int opacity = 255;
    if (n->state == FF_BUTTON_FOCUSED) {
        ring_round_rect_at(c, x - 3, y - 3, w + 6, h + 6, (double)n->radius + 3.0, 2.0, (uint32_t)t->focus, 255);
    }
    if (n->state == FF_BUTTON_DISABLED) {
        fill_round_rect_at(c, x, y, w, h, (double)n->radius, (uint32_t)n->background, 26);
        opacity = 97;
    } else {
        fill_round_rect_at(c, x, y, w, h, (double)n->radius, (uint32_t)n->background, 255);
    }
    uint32_t value_color = (uint32_t)(n->color >= 0 ? n->color : t->on_surface);
    int32_t content_x = x + (n->glyph_index >= 0 ? 32 : 8);
    if (n->glyph_index >= 0) draw_glyph_at(c, &s->glyphs[n->glyph_index], x + 8, y + 6, value_color, opacity);
    if (n->label_color >= 0 && n->label_glyph_count > 0) {
        draw_text_run(c, s, n->label_glyph_start, n->label_glyph_count, n->label_font_bias,
                      content_x, y + 6, (uint32_t)n->label_color, opacity, FF_ALIGN_START, 0, 0);
        content_x += run_width(s, n->label_glyph_start, n->label_glyph_count) + 4;
    }
    draw_text_run(c, s, n->glyph_start, n->glyph_count, n->font_bias, content_x, y + 4,
                  value_color, opacity, FF_ALIGN_START, 0, 0);
}

/* CheckBox (Figma 2026-12-27): a 180 x 28 rounded row (r8) whose focused
 * indicator follows r9 expanded by the 2 px outside stroke and gap.  The
 * 20 px box frame sits at (8,4); its 18 x 18 inner box keeps r2.  Selected
 * fills that box and draws the baked check_small mask; disabled uses the
 * 26/97 opacity layers. */
static void paint_checkbox(ff_canvas *c, const ff_scene *s, const ff_node *n, const ff_box *b) {
    const ff_theme *t = &s->theme;
    int32_t x = b->x, y = b->y, w = b->width, h = b->height;
    int disabled = n->state == FF_BUTTON_DISABLED;
    int opacity = disabled ? 97 : 255;
    if (n->state == FF_BUTTON_FOCUSED) {
        int32_t outset = t->focus_outset;
        ring_round_rect_at(c, x - outset, y - outset, w + 2 * outset, h + 2 * outset,
                           8.0 + (double)outset, 2.0, (uint32_t)t->focus, 255);
    }
    if (disabled) fill_round_rect_at(c, x, y, w, h, 8.0, (uint32_t)t->on_surface, 26);
    else fill_round_rect_at(c, x, y, w, h, 8.0, (uint32_t)t->control_container, 255);
    if (n->style == FF_BUTTON_PRIMARY) {
        fill_round_rect_at(c, x + 9, y + 5, 18, 18, 2.0,
                           (uint32_t)(disabled ? t->on_surface : t->primary), opacity);
        if (n->glyph_index >= 0)
            draw_glyph_at(c, &s->glyphs[n->glyph_index], x + 12, y + 9,
                          (uint32_t)t->on_primary, opacity);
    } else {
        ring_round_rect_at(c, x + 9, y + 5, 18, 18, 2.0, 2.0,
                           (uint32_t)t->field_label, opacity);
    }
    draw_text_run(c, s, n->glyph_start, n->glyph_count, n->font_bias,
                  x + 32, y + 3, (uint32_t)t->on_surface, opacity,
                  FF_ALIGN_START, 0, 0);
}

/* Switch (Figma 2026-12-27): optional leading gear and label on a rounded r8
 * row.  The 42 x 24 pill track is pinned 8 px from the trailing edge (130,2
 * at the 180 px component width; the same right constraint when stretched
 * like MenuView).  Focus uses the shared r9 outside-stroke indicator.  Off is
 * outlined with a 12 px dot; on is filled primary with a 16 px white thumb.
 * A disabled on-thumb keeps its near-light background colour. */
static void paint_switch(ff_canvas *c, const ff_scene *s, const ff_node *n, const ff_box *b) {
    const ff_theme *t = &s->theme;
    int32_t x = b->x, y = b->y, w = b->width, h = b->height;
    int disabled = n->state == FF_BUTTON_DISABLED;
    int opacity = disabled ? 97 : 255;
    if (n->state == FF_BUTTON_FOCUSED) {
        int32_t outset = t->focus_outset;
        ring_round_rect_at(c, x - outset, y - outset, w + 2 * outset, h + 2 * outset,
                           8.0 + (double)outset, 2.0, (uint32_t)t->focus, 255);
    }
    if (disabled) fill_round_rect_at(c, x, y, w, h, 8.0, (uint32_t)t->on_surface, 26);
    else fill_round_rect_at(c, x, y, w, h, 8.0, (uint32_t)t->control_container, 255);
    if (n->icon == FF_BUTTON_ICON_LEFT && n->glyph_index >= 0)
        draw_glyph_at(c, &s->glyphs[n->glyph_index], x + 8, y + 4,
                      (uint32_t)t->on_surface, opacity);
    int32_t tx = x + (n->icon == FF_BUTTON_ICON_LEFT ? 32 : 8);
    draw_text_run(c, s, n->glyph_start, n->glyph_count, n->font_bias,
                  tx, y + 3, (uint32_t)t->on_surface, opacity,
                  FF_ALIGN_START, 0, 0);
    int32_t track_x = x + w - 50, track_y = y + 2;
    if (n->style == FF_BUTTON_PRIMARY) {
        if (disabled) fill_pill_at(c, track_x, track_y, 42, 24, (uint32_t)t->on_surface, 26);
        else fill_pill_at(c, track_x, track_y, 42, 24, (uint32_t)t->primary, 255);
        fill_round_rect_at(c, track_x + 22, track_y + 4, 16, 16, 8.0,
                           (uint32_t)(disabled ? t->background : t->on_primary), 255);
    } else {
        ring_pill_at(c, track_x, track_y, 42, 24, 2.0,
                     (uint32_t)(disabled ? t->on_surface : t->outline_variant),
                     disabled ? 26 : 255);
        fill_round_rect_at(c, track_x + 6, track_y + 6, 12, 12, 6.0,
                           (uint32_t)(disabled ? t->on_surface : t->outline_variant), opacity);
    }
}

/* InputSelect: rounded chip, 1 px inset stroke and centred Regular16 text. */
static void paint_inputselect(ff_canvas *c, const ff_scene *s, const ff_node *n, const ff_box *b) {
    const ff_theme *t = &s->theme;
    int32_t x = b->x, y = b->y, w = b->width, h = b->height;
    uint32_t fill = (uint32_t)(n->background >= 0 ? n->background : t->control_container);
    uint32_t ink = (uint32_t)(n->color >= 0 ? n->color : t->on_surface);
    double radius = (double)n->radius;
    fill_round_rect_at(c, x, y, w, h, radius, fill, 255);
    if (n->outline_color >= 0 && n->outline_width > 0)
        ring_round_rect_at(c, x, y, w, h, radius, (double)n->outline_width, (uint32_t)n->outline_color, 255);
    draw_text_run(c, s, n->glyph_start, n->glyph_count, n->font_bias, x, y + 5,
                  ink, 255, FF_ALIGN_CENTER, 1, w);
}

/* Paint only this node's own content; child traversal lives in paint_node so
 * that a node can narrow the clip for its whole subtree. */
static void paint_self(ff_canvas *c, const ff_scene *s, const ff_box *boxes, int32_t index) {
    const ff_node *n = &s->nodes[index];
    const ff_box *b = &boxes[index];
    const ff_theme *t = &s->theme;
    switch (n->kind) {
        case FF_NODE_BOX:
            if (n->background >= 0) {
                fill_rect_clipped(c, b->x, b->y, b->width, b->height, (uint32_t)n->background);
            }
            return;
        case FF_NODE_TEXT: {
            uint32_t color = (uint32_t)(n->color >= 0 ? n->color : t->on_surface);
            int has_box_width = n->text_align != FF_ALIGN_START;
            draw_text_run(c, s, n->glyph_start, n->glyph_count, n->font_bias, b->x, b->y,
                          color, 255, n->text_align, has_box_width, b->width);
            return;
        }
        case FF_NODE_ICON: {
            uint32_t color = (uint32_t)(n->color >= 0 ? n->color : t->on_surface);
            if (n->glyph_index >= 0) draw_glyph_at(c, &s->glyphs[n->glyph_index], b->x, b->y, color, 255);
            return;
        }
        case FF_NODE_IMAGE:
            if (n->image_index >= 0) draw_image_at(c, &s->images[n->image_index], b->x, b->y, b->width, b->height);
            return;
        case FF_NODE_BUTTON:
            paint_button(c, s, n, b);
            return;
        case FF_NODE_CHECKBOX:
            paint_checkbox(c, s, n, b);
            return;
        case FF_NODE_SWITCH:
            paint_switch(c, s, n, b);
            return;
        case FF_NODE_TEXTFIELD:
            paint_textfield(c, s, n, b);
            return;
        case FF_NODE_INPUTSELECT:
            paint_inputselect(c, s, n, b);
            return;
        default:
            return;
    }
}

/* node_clips, when non-NULL, has one entry per scene node.  A node's rectangle
 * is intersected with the current clip before its own content and its whole
 * subtree are painted, then the previous clip is restored for siblings.  A
 * non-positive node clip simply suppresses that subtree (it is not an error).
 * NULL keeps the original scene-wide clip used by ff_paint and ff_paint_clip. */
static void paint_node(ff_canvas *c, const ff_scene *s, const ff_box *boxes,
                       int32_t index, const ff_box *node_clips) {
    int32_t saved_x0 = c->clip_x0, saved_y0 = c->clip_y0;
    int32_t saved_x1 = c->clip_x1, saved_y1 = c->clip_y1;
    if (node_clips != NULL) {
        const ff_box *local = &node_clips[index];
        int64_t x0 = local->x, y0 = local->y;
        int64_t x1 = x0 + (int64_t)local->width, y1 = y0 + (int64_t)local->height;
        if (x0 < saved_x0) x0 = saved_x0;
        if (y0 < saved_y0) y0 = saved_y0;
        if (x1 > saved_x1) x1 = saved_x1;
        if (y1 > saved_y1) y1 = saved_y1;
        if (x0 >= x1 || y0 >= y1) return;
        c->clip_x0 = (int32_t)x0; c->clip_y0 = (int32_t)y0;
        c->clip_x1 = (int32_t)x1; c->clip_y1 = (int32_t)y1;
    }
    paint_self(c, s, boxes, index);
    for (int32_t i = s->nodes[index].first_child; i >= 0; i = s->nodes[i].next_sibling) {
        paint_node(c, s, boxes, i, node_clips);
    }
    if (node_clips != NULL) {
        c->clip_x0 = saved_x0; c->clip_y0 = saved_y0;
        c->clip_x1 = saved_x1; c->clip_y1 = saved_y1;
    }
}

int ff_paint(const ff_scene *scene, const ff_box *boxes, uint8_t *pixels,
             int32_t surface_width, int32_t surface_height) {
    if (scene == NULL || boxes == NULL || pixels == NULL) return -1;
    if (surface_width <= 0 || surface_height <= 0) return -1;
    if (scene->node_count <= 0 || scene->nodes == NULL) return -1;
    ff_canvas canvas = { pixels, surface_width, surface_height, 0, 0, surface_width, surface_height };
    paint_node(&canvas, scene, boxes, 0, NULL);
    return 0;
}

int ff_render(const ff_scene *scene, int32_t width, int32_t height,
              uint8_t *pixels, int32_t surface_width, int32_t surface_height) {
    if (scene == NULL || pixels == NULL || scene->node_count <= 0) return -1;
    if (surface_width <= 0 || surface_height <= 0) return -1;
    ff_box *boxes = (ff_box *)malloc((size_t)scene->node_count * sizeof(ff_box));
    if (boxes == NULL) return -1;
    ff_clear_rgb565(pixels, surface_width, surface_height, (uint32_t)scene->theme.background);
    int rc = ff_layout(scene, width, height, boxes);
    if (rc == 0) rc = ff_paint(scene, boxes, pixels, surface_width, surface_height);
    free(boxes);
    return rc;
}

/* Clipped rendering entry points.  The full scene is still laid out (so the
 * result in the clip is a crop of a whole-frame render), but only pixels in
 * the intersect(clip, surface) rectangle are read or written. */
int ff_paint_clip(const ff_scene *scene, const ff_box *boxes, uint8_t *pixels,
                  int32_t surface_width, int32_t surface_height, const ff_box *clip) {
    if (scene == NULL || boxes == NULL || pixels == NULL) return -1;
    if (surface_width <= 0 || surface_height <= 0) return -1;
    if (scene->node_count <= 0 || scene->nodes == NULL) return -1;
    int32_t x0, y0, x1, y1;
    int n = normalize_clip(clip, surface_width, surface_height, &x0, &y0, &x1, &y1);
    if (n < 0) return -1;
    if (n == 0) return 0;
    ff_canvas canvas = { pixels, surface_width, surface_height, x0, y0, x1, y1 };
    paint_node(&canvas, scene, boxes, 0, NULL);
    return 0;
}

/* Clipped scene with additional per-node clip rectangles.  node_clips must
 * contain scene->node_count entries (same order as scene->nodes); it may be
 * NULL for the original single-clip behaviour.  The root entry only takes
 * effect for the subtree it covers and is always intersected with clip. */
int ff_paint_nodes_clip(const ff_scene *scene, const ff_box *boxes, uint8_t *pixels,
                        int32_t surface_width, int32_t surface_height,
                        const ff_box *clip, const ff_box *node_clips) {
    if (scene == NULL || boxes == NULL || pixels == NULL) return -1;
    if (surface_width <= 0 || surface_height <= 0) return -1;
    if (scene->node_count <= 0 || scene->nodes == NULL) return -1;
    int32_t x0, y0, x1, y1;
    int n = normalize_clip(clip, surface_width, surface_height, &x0, &y0, &x1, &y1);
    if (n < 0) return -1;
    if (n == 0) return 0;
    ff_canvas canvas = { pixels, surface_width, surface_height, x0, y0, x1, y1 };
    paint_node(&canvas, scene, boxes, 0, node_clips);
    return 0;
}

int ff_render_nodes_clip(const ff_scene *scene, int32_t width, int32_t height,
                         uint8_t *pixels, int32_t surface_width, int32_t surface_height,
                         const ff_box *clip, const ff_box *node_clips) {
    if (scene == NULL || pixels == NULL || scene->node_count <= 0 || scene->nodes == NULL) return -1;
    if (surface_width <= 0 || surface_height <= 0) return -1;
    int32_t x0, y0, x1, y1;
    /* width/height are the logical frame; surface_width may include row
     * padding.  Never damage pixels outside the frame (the old full-frame
     * entry points retain their original whole-surface semantics). */
    int32_t frame_width = width < surface_width ? width : surface_width;
    int32_t frame_height = height < surface_height ? height : surface_height;
    int n = normalize_clip(clip, frame_width, frame_height, &x0, &y0, &x1, &y1);
    if (n < 0) return -1;
    if (n == 0) return 0;
    ff_box *boxes = (ff_box *)malloc((size_t)scene->node_count * sizeof(ff_box));
    if (boxes == NULL) return -1;
    int rc = ff_layout(scene, width, height, boxes);
    if (rc == 0) ff_fill_rect_rgb565(pixels, surface_width, surface_height, x0, y0, x1 - x0, y1 - y0, (uint32_t)scene->theme.background);
    if (rc == 0) {
        /* Pass the already frame-bounded rectangle: the paint entry point
         * only knows physical surface extents and must not re-expand it into
         * row padding. */
        ff_box bounded = { x0, y0, x1 - x0, y1 - y0 };
        rc = ff_paint_nodes_clip(scene, boxes, pixels, surface_width, surface_height, &bounded, node_clips);
    }
    free(boxes);
    return rc;
}

int ff_render_clip(const ff_scene *scene, int32_t width, int32_t height,
                   uint8_t *pixels, int32_t surface_width, int32_t surface_height,
                   const ff_box *clip) {
    if (scene == NULL || pixels == NULL || scene->node_count <= 0 || scene->nodes == NULL) return -1;
    if (surface_width <= 0 || surface_height <= 0) return -1;
    int32_t x0, y0, x1, y1;
    int32_t frame_width = width < surface_width ? width : surface_width;
    int32_t frame_height = height < surface_height ? height : surface_height;
    int n = normalize_clip(clip, frame_width, frame_height, &x0, &y0, &x1, &y1);
    if (n < 0) return -1;
    if (n == 0) return 0;
    ff_box *boxes = (ff_box *)malloc((size_t)scene->node_count * sizeof(ff_box));
    if (boxes == NULL) return -1;
    int rc = ff_layout(scene, width, height, boxes);
    if (rc == 0) ff_fill_rect_rgb565(pixels, surface_width, surface_height, x0, y0, x1 - x0, y1 - y0, (uint32_t)scene->theme.background);
    if (rc == 0) {
        ff_box bounded = { x0, y0, x1 - x0, y1 - y0 };
        rc = ff_paint_clip(scene, boxes, pixels, surface_width, surface_height, &bounded);
    }
    free(boxes);
    return rc;
}
