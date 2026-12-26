/* Streaming TrueType outline reader and anti-aliased glyph rasterizer.
 * Platform-independent C11: storage is reached only through offset reads, so
 * the complete font never needs to fit in RAM.  The host tests and the
 * MicroPython binding share this exact implementation. */
#ifndef FIREFLY_TTF_H
#define FIREFLY_TTF_H
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
typedef struct ff_ttf ff_ttf;
/* Return 0 on success after filling dest[0..length). */
typedef int (*ff_ttf_read_fn)(void *ctx, uint32_t offset, uint8_t *dest, uint32_t length);
typedef struct {
    int32_t width, height, xoff, yoff, advance;
    const uint8_t *mask; /* width*height 8-bit coverage; owned by font cache */
} ff_ttf_glyph;
typedef struct {
    int32_t units_per_em, ascender, descender, line_gap;
    int32_t num_glyphs, index_to_loc_format;
} ff_ttf_info;
typedef struct {
    uint32_t glyph_calls, glyph_missing, cache_hits, glyph_misses;
    uint32_t rasterized, glyph_errors, cache_entries, cache_bytes;
    uint32_t read_calls, read_bytes;
} ff_ttf_stats;
#define FF_TTF_MAX_PX 128
#define FF_TTF_CACHE_SLOTS 24
int ff_ttf_open(ff_ttf **out, ff_ttf_read_fn read, void *ctx, uint32_t file_size,
                char *error, size_t error_len);
void ff_ttf_close(ff_ttf *font);
int ff_ttf_info_get(const ff_ttf *font, ff_ttf_info *out);
/* 1 = glyph returned, 0 = codepoint not mapped (out zeroed), -1 = error. */
int ff_ttf_get_glyph(ff_ttf *font, uint32_t codepoint, int32_t px, ff_ttf_glyph *out);
/* Same, explicit glyph index (used by exhaustive parser tests). */
int ff_ttf_glyph_gid(ff_ttf *font, uint32_t gid, int32_t px, ff_ttf_glyph *out);
int ff_ttf_lookup(const ff_ttf *font, uint32_t codepoint);
void ff_ttf_get_stats(const ff_ttf *font, ff_ttf_stats *out);
void ff_ttf_clear_cache(ff_ttf *font);
/* Decode outlines without rasterizing; reports total points/contours. */
int ff_ttf_validate_gid(ff_ttf *font, uint32_t gid, uint32_t *points, uint32_t *contours);
/* Decode every glyph; returns 0 only if all succeed. failed_gid is 0xffffffff on success. */
int ff_ttf_validate_all(ff_ttf *font, uint32_t *total_points, uint32_t *total_contours,
                        uint32_t *failed_gid);
#ifdef __cplusplus
}
#endif
#endif