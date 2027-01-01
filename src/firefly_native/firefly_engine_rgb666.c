/* RGB666 (18-bit ST7789) build of the Firefly engine.  The single source
 * engine is compiled a second time with every public symbol renamed and
 * FF_RGB666 selecting 3-byte pixels and 24-bit theme colour tokens. */
#define FF_RGB666 1
#define ff_clear_rgb565 ff666_clear_rgb666
#define ff_fill_rect_rgb565 ff666_fill_rect_rgb666
#define ff_draw_mask_rgb565 ff666_draw_mask_rgb666
#define ff_fill_pill_rgb565 ff666_fill_pill_rgb666
#define ff_pill_ring_rgb565 ff666_pill_ring_rgb666
#define ff_fill_round_rect_rgb565 ff666_fill_round_rect_rgb666
#define ff_round_rect_ring_rgb565 ff666_round_rect_ring_rgb666
#define ff_layout ff666_layout
#define ff_paint ff666_paint
#define ff_render ff666_render
#define ff_paint_clip ff666_paint_clip
#define ff_render_clip ff666_render_clip
#define ff_paint_nodes_clip ff666_paint_nodes_clip
#define ff_render_nodes_clip ff666_render_nodes_clip
#include "firefly_engine.c"
