/* Firefly native UI engine -- platform-independent layout and RGB565 painting.
 * No MicroPython headers here: the same code is built into the firmware module
 * and into a host shared library for byte-for-byte parity tests. */
#ifndef FIREFLY_ENGINE_H
#define FIREFLY_ENGINE_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

enum ff_node_kind {
    FF_NODE_BOX = 0,
    FF_NODE_TEXT = 1,
    FF_NODE_ICON = 2,
    FF_NODE_IMAGE = 3,
    FF_NODE_BUTTON = 4,
    FF_NODE_SPACER = 5,
    FF_NODE_OTHER = 6,
    FF_NODE_TEXTFIELD = 7,
    FF_NODE_INPUTSELECT = 8,
    FF_NODE_CHECKBOX = 9,
    FF_NODE_SWITCH = 10,
};

enum ff_direction { FF_DIR_FREE = 0, FF_DIR_HORIZONTAL = 1, FF_DIR_VERTICAL = 2 };
enum ff_align { FF_ALIGN_START = 0, FF_ALIGN_CENTER = 1, FF_ALIGN_END = 2 };
enum ff_justify { FF_JUSTIFY_START = 0, FF_JUSTIFY_CENTER = 1, FF_JUSTIFY_END = 2, FF_JUSTIFY_BETWEEN = 3 };
enum ff_button_style { FF_BUTTON_DEFAULT = 0, FF_BUTTON_PRIMARY = 1 };
enum ff_button_icon { FF_BUTTON_ICON_NONE = 0, FF_BUTTON_ICON_LEFT = 1, FF_BUTTON_ICON_RIGHT = 2, FF_BUTTON_ICON_BOTH = 3, FF_BUTTON_ICON_BOTH_LABEL = 4 };
enum ff_button_state { FF_BUTTON_REST = 0, FF_BUTTON_FOCUSED = 1, FF_BUTTON_DISABLED = 2 };

typedef struct {
    int32_t background;
    int32_t on_surface;
    int32_t on_primary;
    int32_t primary;
    int32_t outline;
    int32_t outline_variant;
    int32_t focus;
    int32_t button_width;
    int32_t button_height;
    int32_t focus_outset;
    int32_t control_container;  /* filled rest/focused default Button */
    int32_t field_label;        /* CheckBox outline and TextField label */
} ff_theme;

/* A resolved 8-bit coverage mask plus its baked placement metrics. */
typedef struct {
    int32_t width;
    int32_t height;
    int32_t xoff;
    int32_t yoff;
    int32_t advance;
    const uint8_t *mask;
} ff_glyph;

typedef struct {
    int32_t width;
    int32_t height;
    const uint8_t *rgb;    /* big-endian RGB565, width * height * 2 bytes */
    const uint8_t *alpha;  /* width * height bytes */
} ff_image;

/* Nodes are stored in document (pre-order).  first_child/next_sibling are
 * indexes into this array, or -1.  -1 also means an absent optional value. */
typedef struct {
    int32_t kind;
    int32_t x;
    int32_t y;
    int32_t width;
    int32_t height;
    int32_t has_width;
    int32_t has_height;
    int32_t first_child;
    int32_t next_sibling;
    int32_t background;
    int32_t direction;
    int32_t gap;
    int32_t padding;
    int32_t align;
    int32_t justify;
    int32_t color;
    int32_t text_align;
    int32_t glyph_start;
    int32_t glyph_count;
    int32_t glyph_index;
    int32_t font_height;
    int32_t font_bias;
    int32_t image_index;
    int32_t flex;
    int32_t style;
    int32_t icon;
    int32_t state;
    int32_t default_label;
    /* Rounded controls (TextField / InputSelect); appended to keep the
     * existing node ABI prefix unchanged.  outline_color < 0 means none. */
    int32_t radius;
    int32_t outline_color;
    int32_t outline_width;
    int32_t label_glyph_start;
    int32_t label_glyph_count;
    int32_t label_font_height;
    int32_t label_font_bias;
    int32_t label_color;
    int32_t right_glyph_index;  /* trailing icon for Button icon='both' */
    /* Button icon='both_label'; appended after the legacy ABI fields. */
    int32_t trailing_label_start;
    int32_t trailing_label_count;
    int32_t trailing_label_font_height;
    int32_t trailing_label_font_bias;
    int32_t trailing_label_color;
} ff_node;

typedef struct {
    int32_t node_count;
    int32_t glyph_count;
    int32_t image_count;
    const ff_node *nodes;
    const ff_glyph *glyphs;
    const ff_image *images;
    ff_theme theme;
} ff_scene;

typedef struct { int32_t x, y, width, height; } ff_box;

/* Low-level RGB565 primitives (also re-exported by the MicroPython module for
 * compatibility with 0.1.x). */
void ff_clear_rgb565(uint8_t *pixels, int32_t w, int32_t h, uint32_t color);
void ff_fill_rect_rgb565(uint8_t *buf, int32_t sw, int32_t sh, int32_t x, int32_t y,
                         int32_t w, int32_t h, uint32_t color);
void ff_draw_mask_rgb565(uint8_t *buf, int32_t sw, int32_t sh, int32_t x, int32_t y,
                         int32_t mw, int32_t mh, const uint8_t *mask, size_t offset,
                         uint32_t color, int opacity);
void ff_fill_pill_rgb565(uint8_t *buf, int32_t sw, int32_t sh, int32_t x, int32_t y,
                         int32_t w, int32_t h, uint32_t color, int opacity);
void ff_pill_ring_rgb565(uint8_t *buf, int32_t sw, int32_t sh, int32_t x, int32_t y,
                         int32_t w, int32_t h, double thickness, uint32_t color, int opacity);
/* Anti-aliased rounded rectangles for TextField / InputSelect.  radius is a
 * corner radius; rings are stroked inside the given outer bounds. */
void ff_fill_round_rect_rgb565(uint8_t *buf, int32_t sw, int32_t sh, int32_t x, int32_t y,
                               int32_t w, int32_t h, double radius, uint32_t color, int opacity);
void ff_round_rect_ring_rgb565(uint8_t *buf, int32_t sw, int32_t sh, int32_t x, int32_t y,
                               int32_t w, int32_t h, double radius, double thickness,
                               uint32_t color, int opacity);

/* Public engine ABI.  All return 0 on success, -1 on invalid arguments/OOM. */
int ff_layout(const ff_scene *scene, int32_t width, int32_t height, ff_box *boxes);
int ff_paint(const ff_scene *scene, const ff_box *boxes, uint8_t *pixels,
             int32_t surface_width, int32_t surface_height);
int ff_render(const ff_scene *scene, int32_t width, int32_t height,
              uint8_t *pixels, int32_t surface_width, int32_t surface_height);
/* Clipped variants: layout is computed for the full scene, but rasterization
 * is restricted to the clip.  The render_* variants intersect it with both
 * the logical width/height and the physical surface, so row padding outside
 * that frame is never written.  paint_* has no logical frame argument and
 * intersects with the physical surface dimensions.  An empty intersection is
 * a successful no-op; a NULL/non-positive clip is invalid. */
int ff_paint_clip(const ff_scene *scene, const ff_box *boxes, uint8_t *pixels,
                  int32_t surface_width, int32_t surface_height, const ff_box *clip);
int ff_render_clip(const ff_scene *scene, int32_t width, int32_t height,
                   uint8_t *pixels, int32_t surface_width, int32_t surface_height,
                   const ff_box *clip);
/* Per-node clipping: node_clips has scene->node_count rectangles.  Each node's
 * rectangle is intersected with the inherited clip for its own content and
 * all descendants; non-positive rectangles hide that subtree.  NULL keeps the
 * ordinary scene-wide clip.  All other validation/return rules match above. */
int ff_paint_nodes_clip(const ff_scene *scene, const ff_box *boxes, uint8_t *pixels,
                        int32_t surface_width, int32_t surface_height,
                        const ff_box *clip, const ff_box *node_clips);
int ff_render_nodes_clip(const ff_scene *scene, int32_t width, int32_t height,
                         uint8_t *pixels, int32_t surface_width, int32_t surface_height,
                         const ff_box *clip, const ff_box *node_clips);

/* RGB666 variants: identical scene/layout ABI, but pixels are three-byte
 * left-aligned 6-bit RGB and theme/node colours are 0xRRGGBB. */
int ff666_render_nodes_clip(const ff_scene *scene, int32_t width, int32_t height,
                            uint8_t *pixels, int32_t surface_width, int32_t surface_height,
                            const ff_box *clip, const ff_box *node_clips);
int ff666_render_clip(const ff_scene *scene, int32_t width, int32_t height,
                      uint8_t *pixels, int32_t surface_width, int32_t surface_height,
                      const ff_box *clip);

#ifdef __cplusplus
}
#endif
#endif
