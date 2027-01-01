/* Firefly streaming TrueType core.  See firefly_ttf.h.
 *
 * No font bytes are mirrored: table reads go through ff_ttf_read_fn.  Simple
 * and compound outlines are decoded to quadratic splines, flattened to a
 * pixel-tolerance, then filled with nonzero winding.  Coverage is the exact
 * horizontal overlap of each span with a pixel on 16 vertical sub-rows, so
 * neither axis is limited to 8 coarse point samples.
 * The 24-entry LRU owns only small final coverage masks (never outlines). */
#include "firefly_ttf.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* Each vertical sub-row contributes the fractional horizontal overlap of
 * its span with a pixel, in units of 1 / FF_HCOV.  The sum over FF_VS
 * sub-rows yields FF_VS * FF_HCOV levels (4096), still fitting uint16_t.
 * The previous 8x8 point sampler only had 65 levels on both axes, which
 * made Q curves in large glyphs visibly stair-stepped. */
#define FF_VS 16
#define FF_HCOV 256
#define FF_COV_MAX (FF_VS * FF_HCOV)
#define FF_RASTER_TOL 0.08
#define FF_MAX_DEPTH 12
#define FF_MAX_POINTS 16384
#define FF_MAX_CONTOURS 2048
#define FF_MAX_COMPONENTS 128

typedef struct { double x, y; } ff_vec;
typedef struct { double x; int dir; } ff_cross;
typedef struct {
    int used;
    uint32_t cp, gid, tick;
    int32_t px;
    ff_ttf_glyph glyph;
    uint8_t *mask;
    size_t cap;
} ff_cache_entry;

struct ff_ttf {
    ff_ttf_read_fn read;
    void *ctx;
    uint32_t size;
    char error[96];
    uint32_t cmap12, cmap12_len, cmap4, cmap4_len;
    uint32_t hmtx, hmtx_len, loca, loca_len, glyf, glyf_len;
    uint16_t upem, num_glyphs, num_hmetrics;
    int16_t ascender, descender, line_gap;
    int16_t index_loc;
    /* Decoded outlines, coordinates in font units. */
    ff_vec *pts;
    uint8_t *on;
    size_t npts, cap_pts;
    uint32_t *contours;
    size_t ncontours, cap_contours;
    uint8_t *flags;
    size_t flags_cap;
    /* Flattened pixel-coordinate contours (multiple loops). */
    ff_vec *poly;
    size_t poly_n, poly_cap;
    uint32_t *poly_ends;
    size_t poly_ncontours, poly_ends_cap;
    /* Per-contour expanded on/off points and raster scratch. */
    ff_vec *exp;
    uint8_t *exp_on;
    size_t exp_cap;
    ff_cross *cross;
    size_t cross_cap;
    uint16_t *cov;
    size_t cov_cap;
    ff_cache_entry cache[FF_TTF_CACHE_SLOTS];
    uint32_t tick;
    ff_ttf_stats stat;
};

static uint16_t be16(const uint8_t *p) { return (uint16_t)(((uint16_t)p[0] << 8) | p[1]); }
static uint32_t be32(const uint8_t *p) {
    return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | p[3];
}
static int fail(ff_ttf *f, const char *msg) {
    snprintf(f->error, sizeof(f->error), "%s", msg);
    return 0;
}
static int read_at(ff_ttf *f, uint32_t off, uint8_t *dst, uint32_t len) {
    if (off > f->size || len > f->size - off) return 0;
    f->stat.read_calls++;
    f->stat.read_bytes += len;
    return f->read(f->ctx, off, dst, len) == 0;
}
static int rd16(ff_ttf *f, uint32_t off, uint16_t *v) {
    uint8_t b[2]; if (!read_at(f, off, b, 2)) return 0; *v = be16(b); return 1;
}
static int rd32(ff_ttf *f, uint32_t off, uint32_t *v) {
    uint8_t b[4]; if (!read_at(f, off, b, 4)) return 0; *v = be32(b); return 1;
}
static int grow(void **ptr, size_t elem, size_t *cap, size_t need) {
    if (need <= *cap) return 1;
    if (need > (SIZE_MAX / 2) / elem) return 0;
    size_t n = *cap ? *cap : 32;
    while (n < need) {
        if (n > (SIZE_MAX / 2) / elem) { n = need; break; }
        n *= 2;
    }
    void *q = realloc(*ptr, n * elem);
    if (q == NULL) return 0;
    *ptr = q; *cap = n;
    return 1;
}

/* --------------------------- sfnt + cmap -------------------------------- */
static int parse_cmap(ff_ttf *f, uint32_t base, uint32_t length) {
    uint8_t h[8];
    if (length < 4 || !read_at(f, base, h, 4)) return fail(f, "cmap header out of range");
    uint16_t n = be16(h + 2);
    if ((uint32_t)4 + (uint32_t)n * 8 > length) return fail(f, "cmap records out of range");
    uint32_t best12 = 0, len12 = 0, best4 = 0, len4 = 0;
    int score12 = -1, score4 = -1;
    for (uint16_t i = 0; i < n; i++) {
        if (!read_at(f, base + 4 + (uint32_t)i * 8, h, 8)) return fail(f, "cmap record read failed");
        uint16_t platform = be16(h), enc = be16(h + 2);
        uint32_t rel = be32(h + 4);
        if (rel + 2 > length) continue;
        uint16_t fmt;
        if (!rd16(f, base + rel, &fmt)) return fail(f, "cmap format read failed");
        if (fmt == 12 && rel + 16 <= length) {
            uint8_t w[16];
            if (!read_at(f, base + rel, w, 16)) return fail(f, "cmap12 header read failed");
            uint32_t len = be32(w + 4), groups = be32(w + 12);
            if (len < 16 || len > length - rel || groups > (len - 16) / 12) continue;
            int score = (platform == 3 && enc == 10) ? 3 : ((platform == 0 && enc == 4) ? 2 : 1);
            if (score > score12) { score12 = score; best12 = base + rel; len12 = len; }
        } else if (fmt == 4 && rel + 16 <= length) {
            if (!read_at(f, base + rel, h, 8)) return fail(f, "cmap4 header read failed");
            uint16_t len = be16(h + 2), segx2 = be16(h + 6);
            if (segx2 == 0 || (segx2 & 1)) continue;
            uint32_t need = 16u + 8u * (uint32_t)(segx2 / 2);
            if (len < need || len > length - rel) continue;
            int score = (platform == 3 && enc == 1) ? 3 : ((platform == 0) ? 2 : 1);
            if (score > score4) { score4 = score; best4 = base + rel; len4 = len; }
        }
    }
    if (!best12 && !best4) return fail(f, "no supported cmap format 4/12");
    f->cmap12 = best12; f->cmap12_len = len12; f->cmap4 = best4; f->cmap4_len = len4;
    return 1;
}

static int lookup12(const ff_ttf *f, uint32_t cp) {
    uint32_t base = f->cmap12, ngroups = 0;
    /* Header fields were checked during open; bounded reads below stay in it. */
    uint8_t b[12]; uint32_t off = base + 12;
    if (!read_at((ff_ttf *)f, off, b, 4)) return 0;
    ngroups = be32(b);
    uint32_t lo = 0, hi = ngroups;
    while (lo < hi) {
        uint32_t mid = lo + (hi - lo) / 2;
        if (!read_at((ff_ttf *)f, base + 16 + mid * 12, b, 12)) return 0;
        uint32_t start = be32(b), end = be32(b + 4), gid = be32(b + 8);
        if (cp < start) hi = mid;
        else if (cp > end) lo = mid + 1;
        else { uint64_t got = (uint64_t)gid + (cp - start); return got < f->num_glyphs ? (int)got : 0; }
    }
    return 0;
}
static int lookup4(const ff_ttf *f, uint32_t cp) {
    if (cp > 0xffff) return 0;
    uint32_t base = f->cmap4;
    uint8_t b[16];
    if (!read_at((ff_ttf *)f, base, b, 16)) return 0;
    uint16_t len = be16(b + 2), segx2 = be16(b + 6);
    uint16_t seg = segx2 / 2;
    (void)len;
    uint32_t end_base = base + 14;
    uint32_t start_base = end_base + 2u * seg + 2u;
    uint32_t delta_base = start_base + 2u * seg;
    uint32_t range_base = delta_base + 2u * seg;
    uint32_t lo = 0, hi = seg;
    uint8_t e[2];
    while (lo < hi) {
        uint32_t mid = lo + (hi - lo) / 2;
        if (!read_at((ff_ttf *)f, end_base + mid * 2, e, 2)) return 0;
        if ((uint32_t)be16(e) < cp) lo = mid + 1; else hi = mid;
    }
    if (lo >= seg) return 0;
    uint16_t start, delta, range;
    if (!rd16((ff_ttf *)f, start_base + lo * 2, &start) || !rd16((ff_ttf *)f, delta_base + lo * 2, &delta) ||
        !rd16((ff_ttf *)f, range_base + lo * 2, &range)) return 0;
    if (cp < start) return 0;
    if (range == 0) { uint32_t gid = (cp + (int16_t)delta) & 0xffff; return gid < f->num_glyphs ? (int)gid : 0; }
    uint32_t addr = range_base + lo * 2 + range + 2u * (cp - start);
    if (addr + 2 > base + f->cmap4_len) return 0;
    uint16_t gid;
    if (!rd16((ff_ttf *)f, addr, &gid)) return 0;
    if (gid) gid = (uint16_t)(gid + delta);
    return gid < f->num_glyphs ? gid : 0;
}
int ff_ttf_lookup(const ff_ttf *font, uint32_t cp) {
    if (font == NULL) return 0;
    return font->cmap12 ? lookup12(font, cp) : lookup4(font, cp);
}

int ff_ttf_open(ff_ttf **out, ff_ttf_read_fn read, void *ctx, uint32_t file_size, char *error, size_t error_len) {
    if (out) *out = NULL;
    if (error && error_len) error[0] = 0;
    if (!out || !read || file_size < 12) { if (error && error_len) snprintf(error, error_len, "invalid arguments"); return -1; }
    ff_ttf *f = (ff_ttf *)calloc(1, sizeof(*f));
    if (!f) { if (error && error_len) snprintf(error, error_len, "out of memory"); return -1; }
    f->read = read; f->ctx = ctx; f->size = file_size;
    uint8_t h[54];
    if (!read_at(f, 0, h, 12) || (be32(h) != 0x00010000u && be32(h) != 0x74727565u)) goto bad; /* reject CFF/OTTO */
    uint16_t nt = be16(h + 4);
    if (nt == 0 || nt > 128) goto bad;
    uint32_t head = 0, hhea = 0, maxp = 0, cmap = 0, cmap_len = 0, hmtx = 0, hmtx_len = 0, loca = 0, loca_len = 0, glyf = 0, glyf_len = 0;
    uint32_t head_len = 0, hhea_len = 0, maxp_len = 0;
    for (uint16_t i = 0; i < nt; i++) {
        uint8_t e[16];
        if (!read_at(f, 12 + i * 16u, e, 16)) goto bad;
        uint32_t tag = be32(e), off = be32(e + 8), len = be32(e + 12);
        if (off > file_size || len > file_size - off) goto bad;
        if (tag == 0x68656164u) { head = off; head_len = len; }
        else if (tag == 0x68686561u) { hhea = off; hhea_len = len; }
        else if (tag == 0x6d617870u) { maxp = off; maxp_len = len; }
        else if (tag == 0x636d6170u) { cmap = off; cmap_len = len; }
        else if (tag == 0x686d7478u) { hmtx = off; hmtx_len = len; }
        else if (tag == 0x6c6f6361u) { loca = off; loca_len = len; }
        else if (tag == 0x676c7966u) { glyf = off; glyf_len = len; }
    }
    if (!head || head_len < 54 || !hhea || hhea_len < 36 || !maxp || maxp_len < 6 || !cmap || !hmtx || !loca || !glyf) goto bad;
    if (!read_at(f, head, h, 54)) goto bad;
    if (be32(h + 12) != 0x5f0f3cf5u || be32(h) != 0x00010000u) goto bad;
    f->upem = be16(h + 18);
    f->index_loc = (int16_t)be16(h + 50);
    if (f->upem < 16 || f->upem > 4096 || (f->index_loc != 0 && f->index_loc != 1)) goto bad;
    if (!read_at(f, hhea, h, 36)) goto bad;
    f->ascender = (int16_t)be16(h + 4); f->descender = (int16_t)be16(h + 6); f->line_gap = (int16_t)be16(h + 8);
    f->num_hmetrics = be16(h + 34);
    if (!read_at(f, maxp, h, 6)) goto bad;
    f->num_glyphs = be16(h + 4);
    if (f->num_glyphs == 0 || f->num_hmetrics == 0 || f->num_hmetrics > f->num_glyphs) goto bad;
    uint32_t need_hmtx = (uint32_t)f->num_hmetrics * 4u + (uint32_t)(f->num_glyphs - f->num_hmetrics) * 2u;
    uint32_t need_loca = ((uint32_t)f->num_glyphs + 1u) * (f->index_loc ? 4u : 2u);
    if (hmtx_len < need_hmtx || loca_len < need_loca) goto bad;
    f->hmtx = hmtx; f->hmtx_len = hmtx_len; f->loca = loca; f->loca_len = loca_len; f->glyf = glyf; f->glyf_len = glyf_len;
    if (!parse_cmap(f, cmap, cmap_len)) goto bad;
    *out = f;
    return 0;
bad:
    if (error && error_len) snprintf(error, error_len, "%s", f->error[0] ? f->error : "not a valid TrueType outline font");
    ff_ttf_close(f);
    return -1;
}

void ff_ttf_close(ff_ttf *f) {
    if (!f) return;
    for (int i = 0; i < FF_TTF_CACHE_SLOTS; i++) free(f->cache[i].mask);
    free(f->pts); free(f->on); free(f->contours); free(f->flags);
    free(f->poly); free(f->poly_ends); free(f->exp); free(f->exp_on);
    free(f->cross); free(f->cov); free(f);
}
int ff_ttf_info_get(const ff_ttf *f, ff_ttf_info *o) {
    if (!f || !o) return -1;
    o->units_per_em = f->upem; o->ascender = f->ascender; o->descender = f->descender;
    o->line_gap = f->line_gap; o->num_glyphs = f->num_glyphs; o->index_to_loc_format = f->index_loc;
    return 0;
}

/* ------------------------ Outline decoding ------------------------------- */
static int ensure_points(ff_ttf *f, size_t need) {
    size_t oldcap = f->cap_pts;
    if (need <= oldcap) return 1;
    if (!grow((void **)&f->pts, sizeof(ff_vec), &f->cap_pts, need)) return 0;
    if (f->cap_pts != oldcap) {
        uint8_t *q = (uint8_t *)realloc(f->on, f->cap_pts);
        if (!q) return 0;
        f->on = q;
    }
    return 1;
}
static int add_contour(ff_ttf *f, uint32_t last) {
    if (f->ncontours >= FF_MAX_CONTOURS || !grow((void **)&f->contours, sizeof(uint32_t), &f->cap_contours, f->ncontours + 1)) return 0;
    f->contours[f->ncontours++] = last; return 1;
}
static int glyph_slice(ff_ttf *f, uint32_t gid, uint32_t *off_out, uint32_t *len_out) {
    if (gid >= f->num_glyphs) return 0;
    uint32_t a = 0, b = 0;
    if (f->index_loc) {
        if (!rd32(f, f->loca + gid * 4, &a) || !rd32(f, f->loca + gid * 4 + 4, &b)) return 0;
    } else {
        uint16_t s, e;
        if (!rd16(f, f->loca + gid * 2, &s) || !rd16(f, f->loca + gid * 2 + 2, &e)) return 0;
        a = (uint32_t)s * 2u; b = (uint32_t)e * 2u;
    }
    if (a > b || b > f->glyf_len) return 0;
    *off_out = f->glyf + a; *len_out = b - a; return 1;
}

/* Append the decoded outline of gid to pts/on/contours.  No state is reset
 * here, so a compound's already-transformed components remain in place. */
static int load_glyph(ff_ttf *f, uint32_t gid, int depth) {
    if (depth > FF_MAX_DEPTH) return fail(f, "compound glyph nesting too deep");
    uint32_t off, len;
    if (!glyph_slice(f, gid, &off, &len)) return fail(f, "glyph range outside glyf");
    if (len == 0) return 1; /* empty glyph: no contours */
    if (len < 10 || len > 4u * 1024u * 1024u) return fail(f, "invalid glyph length");
    uint8_t *raw = (uint8_t *)malloc(len);
    if (!raw) return fail(f, "out of memory reading glyph");
    if (!read_at(f, off, raw, len)) { free(raw); return fail(f, "glyph read failed"); }
    int16_t nc = (int16_t)be16(raw);
    if (nc >= 0) {
        if (nc == 0) { free(raw); return 1; }
        if (nc > 256 || (uint32_t)10 + (uint32_t)nc * 2 > len) { free(raw); return fail(f, "invalid simple glyph contours"); }
        uint16_t ep[256];
        for (int i = 0; i < nc; i++) {
            ep[i] = be16(raw + 10 + i * 2);
            if (i && ep[i] <= ep[i - 1]) { free(raw); return fail(f, "contour end points not increasing"); }
        }
        size_t n = (size_t)ep[nc - 1] + 1;
        if (n > FF_MAX_POINTS) { free(raw); return fail(f, "too many glyph points"); }
        uint32_t p = 10 + (uint32_t)nc * 2;
        if (p + 2 > len) { free(raw); return fail(f, "missing instruction length"); }
        uint16_t il = be16(raw + p); p += 2;
        if (il > len - p) { free(raw); return fail(f, "instructions outside glyph"); }
        p += il;
        if (!grow((void **)&f->flags, 1, &f->flags_cap, n)) { free(raw); return fail(f, "out of memory for point flags"); }
        size_t i = 0;
        while (i < n) {
            if (p >= len) { free(raw); return fail(f, "truncated point flags"); }
            uint8_t fl = raw[p++];
            size_t reps = 1;
            if (fl & 8) { if (p >= len) { free(raw); return fail(f, "truncated flag repeat"); } reps += raw[p++]; }
            if (reps > n - i) { free(raw); return fail(f, "flag repeat exceeds points"); }
            while (reps--) f->flags[i++] = fl;
        }
        size_t start = f->npts;
        if (!ensure_points(f, start + n)) { free(raw); return fail(f, "out of memory for outlines"); }
        int64_t acc = 0;
        for (i = 0; i < n; i++) {
            uint8_t fl = f->flags[i];
            if (fl & 2) { if (p >= len) { free(raw); return fail(f, "truncated short x"); } int d = raw[p++]; acc += (fl & 16) ? d : -d; }
            else if (!(fl & 16)) { if (p + 2 > len) { free(raw); return fail(f, "truncated x coordinate"); } acc += (int16_t)be16(raw + p); p += 2; }
            f->pts[start + i].x = (double)acc;
        }
        acc = 0;
        for (i = 0; i < n; i++) {
            uint8_t fl = f->flags[i];
            if (fl & 4) { if (p >= len) { free(raw); return fail(f, "truncated short y"); } int d = raw[p++]; acc += (fl & 32) ? d : -d; }
            else if (!(fl & 32)) { if (p + 2 > len) { free(raw); return fail(f, "truncated y coordinate"); } acc += (int16_t)be16(raw + p); p += 2; }
            f->pts[start + i].y = (double)acc;
            f->on[start + i] = (uint8_t)(f->flags[i] & 1);
        }
        for (int c = 0; c < nc; c++) if (!add_contour(f, (uint32_t)(start + ep[c]))) { free(raw); return fail(f, "contour table full"); }
        f->npts = start + n; /* add_point was not used; commit after successful decode */
        free(raw); return 1;
    }

    /* Compound glyph: each component is decoded, transformed and appended. */
    size_t compound_start = f->npts;
    uint32_t p = 10;
    int count = 0;
    uint16_t flags = 0x20;
    while (flags & 0x20) {
        if (++count > FF_MAX_COMPONENTS || p + 4 > len) { free(raw); return fail(f, "invalid compound glyph header"); }
        flags = be16(raw + p); uint16_t cgid = be16(raw + p + 2); p += 4;
        if (cgid >= f->num_glyphs) { free(raw); return fail(f, "compound component out of range"); }
        int32_t arg1, arg2;
        if (flags & 1) {
            if (p + 4 > len) { free(raw); return fail(f, "truncated compound arguments"); }
            if (flags & 2) { arg1 = (int16_t)be16(raw + p); arg2 = (int16_t)be16(raw + p + 2); }
            else { arg1 = be16(raw + p); arg2 = be16(raw + p + 2); }
            p += 4;
        } else {
            if (p + 2 > len) { free(raw); return fail(f, "truncated compound arguments"); }
            if (flags & 2) { arg1 = (int8_t)raw[p]; arg2 = (int8_t)raw[p + 1]; }
            else { arg1 = raw[p]; arg2 = raw[p + 1]; }
            p += 2;
        }
        double a = 1.0, b = 0.0, c = 0.0, d = 1.0;
        if (flags & 8) { if (p + 2 > len) { free(raw); return fail(f, "truncated component scale"); } a = d = (int16_t)be16(raw + p) / 16384.0; p += 2; }
        else if (flags & 0x40) { if (p + 4 > len) { free(raw); return fail(f, "truncated component xy scale"); } a = (int16_t)be16(raw + p) / 16384.0; d = (int16_t)be16(raw + p + 2) / 16384.0; p += 4; }
        else if (flags & 0x80) { if (p + 8 > len) { free(raw); return fail(f, "truncated component matrix"); } a = (int16_t)be16(raw + p) / 16384.0; b = (int16_t)be16(raw + p + 2) / 16384.0; c = (int16_t)be16(raw + p + 4) / 16384.0; d = (int16_t)be16(raw + p + 6) / 16384.0; p += 8; }
        size_t child_start = f->npts;
        if (!load_glyph(f, cgid, depth + 1)) { free(raw); return 0; }
        size_t cpoints = f->npts - child_start;
        double dx = 0.0, dy = 0.0;
        if (flags & 2) {
            dx = (double)arg1; dy = (double)arg2;
            if (flags & 0x0800) { double ox = a * dx + b * dy, oy = c * dx + d * dy; dx = ox; dy = oy; }
            if (flags & 4) { dx = floor(dx + 0.5); dy = floor(dy + 0.5); }
        }
        for (size_t i = child_start; i < f->npts; i++) {
            double x = f->pts[i].x, y = f->pts[i].y;
            f->pts[i].x = a * x + b * y; f->pts[i].y = c * x + d * y;
        }
        if (!(flags & 2)) {
            /* Point matching uses an earlier parent point and a child point.
             * Compound point indices are relative to the respective origin. */
            if (arg1 < 0 || arg2 < 0 || (size_t)arg1 >= child_start - compound_start || (size_t)arg2 >= cpoints) { free(raw); return fail(f, "compound point match out of range"); }
            dx = f->pts[compound_start + (size_t)arg1].x - f->pts[child_start + (size_t)arg2].x;
            dy = f->pts[compound_start + (size_t)arg1].y - f->pts[child_start + (size_t)arg2].y;
        }
        for (size_t i = child_start; i < f->npts; i++) { f->pts[i].x += dx; f->pts[i].y += dy; }
    }
    free(raw);
    return 1;
}

/* --------------------- Flattening + anti-aliased fill -------------------- */
static int append_poly(ff_ttf *f, double x, double y) {
    if (!grow((void **)&f->poly, sizeof(ff_vec), &f->poly_cap, f->poly_n + 1)) return 0;
    f->poly[f->poly_n].x = x; f->poly[f->poly_n].y = y; f->poly_n++; return 1;
}
static int flatten_quad(ff_ttf *f, double x0, double y0, double x1, double y1,
                        double x2, double y2, int depth) {
    double dx = x0 - 2.0 * x1 + x2, dy = y0 - 2.0 * y1 + y2;
    if (depth >= FF_MAX_DEPTH || (fabs(dx) + fabs(dy)) * 0.25 <= FF_RASTER_TOL) {
        /* Flat enough: replace the quadratic arc by its chord.  Appending
         * the endpoint is essential; a midpoint here would leave a gap. */
        return append_poly(f, x2, y2);
    }
    double ax = (x0 + x1) * 0.5, ay = (y0 + y1) * 0.5;
    double bx = (x1 + x2) * 0.5, by = (y1 + y2) * 0.5;
    double mx = (ax + bx) * 0.5, my = (ay + by) * 0.5;
    if (!flatten_quad(f, x0, y0, ax, ay, mx, my, depth + 1)) return 0;
    return flatten_quad(f, mx, my, bx, by, x2, y2, depth + 1);
}
static void pixel_point(const ff_ttf *f, double xu, double yu, int32_t px, ff_vec *v) {
    double scale = (double)px / (double)f->upem;
    v->x = xu * scale; v->y = -yu * scale;
}
static int flatten_contour(ff_ttf *f, size_t start, size_t end, int32_t px) {
    size_t m = end - start + 1;
    if (m == 0 || m > FF_MAX_POINTS) return 0;
    size_t need = 2 * m;
    if (!grow((void **)&f->exp, sizeof(ff_vec), &f->exp_cap, need)) return 0;
    uint8_t *q = (uint8_t *)realloc(f->exp_on, f->exp_cap);
    if (!q) return 0;
    f->exp_on = q;
    size_t n = 0;
    for (size_t i = 0; i < m; i++) {
        size_t j = (i + 1) % m;
        f->exp[n] = f->pts[start + i]; f->exp_on[n++] = f->on[start + i];
        if (!f->on[start + i] && !f->on[start + j]) {
            if (i + 1 == j) {
                /* One-point all-off contour: its implicit midpoint equals it. */
                f->exp[n] = f->pts[start + i]; f->exp_on[n++] = 1;
            } else {
                f->exp[n].x = (f->pts[start + i].x + f->pts[start + j].x) * 0.5;
                f->exp[n].y = (f->pts[start + i].y + f->pts[start + j].y) * 0.5;
                f->exp_on[n++] = 1;
            }
        }
    }
    size_t si = 0;
    while (si < n && !f->exp_on[si]) si++;
    if (si == n) return 0;
    ff_vec p0, p1, p2;
    pixel_point(f, f->exp[si].x, f->exp[si].y, px, &p0);
    if (!append_poly(f, p0.x, p0.y)) return 0;
    size_t i = si;
    size_t guard = 0;
    while (++guard <= n) {
        size_t next = (i + 1) % n;
        if (f->exp_on[next]) {
            pixel_point(f, f->exp[next].x, f->exp[next].y, px, &p1);
            if (!append_poly(f, p1.x, p1.y)) return 0;
            /* The next quadratic starts at this on-curve point, not at the
             * first point of the contour.  Keeping p0 fixed here added a
             * long spurious chord from the start of the contour to the next
             * off-curve control; Fluent's rounded icon holes exposed it. */
            p0 = p1;
            i = next;
        } else {
            size_t after = (next + 1) % n;
            if (!f->exp_on[after]) return 0;
            pixel_point(f, f->exp[next].x, f->exp[next].y, px, &p1);
            pixel_point(f, f->exp[after].x, f->exp[after].y, px, &p2);
            if (!flatten_quad(f, p0.x, p0.y, p1.x, p1.y, p2.x, p2.y, 0)) return 0;
            p0 = p2; i = after;
        }
        if (i == si) return 1;
    }
    return 0;
}

static void sort_crossings(ff_cross *a, size_t n) {
    /* Glyph scanlines usually have only a handful of intersections; stable
     * insertion sort is cheaper than pulling a general sort into firmware. */
    for (size_t i = 1; i < n; i++) {
        ff_cross v = a[i];
        size_t j = i;
        while (j > 0 && a[j - 1].x > v.x) { a[j] = a[j - 1]; j--; }
        a[j] = v;
    }
}

static int rasterize(ff_ttf *f, int32_t px, ff_cache_entry *e) {
    f->poly_n = 0; f->poly_ncontours = 0;
    if (!grow((void **)&f->poly_ends, sizeof(uint32_t), &f->poly_ends_cap, f->ncontours ? f->ncontours : 1)) return fail(f, "out of memory for polygon ends");
    size_t first = 0;
    for (size_t c = 0; c < f->ncontours; c++) {
        size_t end = f->contours[c];
        if (end >= f->npts || end < first) return fail(f, "invalid decoded contour");
        if (!flatten_contour(f, first, end, px)) return fail(f, "outline flatten failed");
        f->poly_ends[f->poly_ncontours++] = (uint32_t)f->poly_n;
        first = end + 1;
    }
    e->glyph.width = 0; e->glyph.height = 0; e->glyph.xoff = 0; e->glyph.yoff = 0; e->glyph.mask = NULL;
    if (f->poly_n == 0) return 1;
    double minx = f->poly[0].x, maxx = minx, miny = f->poly[0].y, maxy = miny;
    for (size_t i = 1; i < f->poly_n; i++) {
        double x = f->poly[i].x, y = f->poly[i].y;
        if (!isfinite(x) || !isfinite(y)) return fail(f, "non-finite outline coordinate");
        if (x < minx) minx = x;
        if (x > maxx) maxx = x;
        if (y < miny) miny = y;
        if (y > maxy) maxy = y;
    }
    if (!isfinite(minx) || !isfinite(maxy) || maxx - minx > 1024.0 || maxy - miny > 1024.0) return fail(f, "glyph outline too large");
    int64_t x0 = (int64_t)floor(minx), y0 = (int64_t)floor(miny);
    int64_t x1 = (int64_t)ceil(maxx), y1 = (int64_t)ceil(maxy);
    if (x1 <= x0 || y1 <= y0) return 1;
    int64_t ww = x1 - x0, hh = y1 - y0;
    if (ww > 1024 || hh > 1024) return fail(f, "glyph bitmap too large");
    size_t w = (size_t)ww, h = (size_t)hh;
    if (!grow((void **)&f->cov, sizeof(uint16_t), &f->cov_cap, w * h)) return fail(f, "out of memory for coverage");
    memset(f->cov, 0, w * h * sizeof(uint16_t));
    if (!grow((void **)&f->cross, sizeof(ff_cross), &f->cross_cap, f->poly_n)) return fail(f, "out of memory for crossings");
    /* All contours share one winding field.  Evaluating them separately
     * fills counters (e.g. the hole of an A), however their winding runs. */
    for (size_t subrow = 0; subrow < h * FF_VS; subrow++) {
        size_t row = subrow / FF_VS;
        double sy = (double)y0 + ((double)subrow + 0.5) / FF_VS;
        size_t nx = 0, start = 0;
        for (size_t c = 0; c < f->poly_ncontours; c++) {
            size_t end = f->poly_ends[c];
            size_t n = end - start;
            if (n >= 2) {
                for (size_t k = 0; k < n; k++) {
                    ff_vec p = f->poly[start + k], q = f->poly[start + ((k + 1) % n)];
                    if ((p.y <= sy && q.y > sy) || (q.y <= sy && p.y > sy)) {
                        double x = p.x + (sy - p.y) * (q.x - p.x) / (q.y - p.y);
                        f->cross[nx].x = x; f->cross[nx].dir = q.y > p.y ? 1 : -1; nx++;
                    }
                }
            }
            start = end;
        }
        sort_crossings(f->cross, nx);
        int wind = 0, have_open = 0;
        double open_x = 0.0;
        uint16_t *rowcov = f->cov + row * w;
        for (size_t k = 0; k < nx; k++) {
            int old = wind; wind += f->cross[k].dir;
            if (old == 0 && wind != 0) { open_x = f->cross[k].x - (double)x0; have_open = 1; }
            else if (old != 0 && wind == 0 && have_open) {
                double close_x = f->cross[k].x - (double)x0;
                if (open_x < 0.0) open_x = 0.0;
                if (close_x > (double)w) close_x = (double)w;
                if (close_x > open_x) {
                    long a = (long)floor(open_x), b = (long)ceil(close_x);
                    if (b > (long)w) b = (long)w;
                    for (long px = a; px < b; px++) {
                        double lo = open_x > (double)px ? open_x : (double)px;
                        double hi = close_x < (double)(px + 1) ? close_x : (double)(px + 1);
                        if (hi > lo) rowcov[px] += (uint16_t)((hi - lo) * FF_HCOV + 0.5);
                    }
                }
                have_open = 0;
            }
        }
    }
    size_t cells = w * h;
    if (e->cap < cells) {
        uint8_t *m = (uint8_t *)realloc(e->mask, cells);
        if (!m) return fail(f, "out of memory for glyph mask");
        e->mask = m; e->cap = cells;
    } else memset(e->mask, 0, cells);
    uint8_t *out = e->mask;
    for (size_t i = 0; i < cells; i++) {
        unsigned cnt = f->cov[i];
        if (cnt > FF_COV_MAX) cnt = FF_COV_MAX;
        out[i] = (uint8_t)((cnt * 255u + FF_COV_MAX / 2u) / FF_COV_MAX);
    }
    /* Trim zero-coverage borders so metrics match a tight raster bbox. */
    size_t top = 0, left = 0, right = w, bottom = h;
    while (top < bottom) {
        size_t k = 0; while (k < w && out[top * w + k] == 0) k++;
        if (k < w) break;
        top++;
    }
    while (bottom > top) {
        size_t k = 0; while (k < w && out[(bottom - 1) * w + k] == 0) k++;
        if (k < w) break;
        bottom--;
    }
    while (left < right) {
        size_t y = top; while (y < bottom && out[y * w + left] == 0) y++;
        if (y < bottom) break;
        left++;
    }
    while (right > left) {
        size_t y = top; while (y < bottom && out[y * w + right - 1] == 0) y++;
        if (y < bottom) break;
        right--;
    }
    if (left >= right || top >= bottom) return 1;
    size_t tight_w = right - left, tight_h = bottom - top;
    if (tight_w != w || tight_h != h) {
        /* ff_ttf_glyph promises width*height contiguous coverage.  The scan
         * buffer is wider/taller before trimming; returning a pointer into
         * it would make every row inherit the old stride.  Glyphs with a
         * left margin exposed this as diagonally shifted, garbled
         * candidates (for example U+5C3C at 16 px).  Compact in place. */
        for (size_t row = 0; row < tight_h; row++)
            memmove(out + row * tight_w, out + (top + row) * w + left, tight_w);
    }
    e->glyph.width = (int32_t)tight_w;
    e->glyph.height = (int32_t)tight_h;
    e->glyph.xoff = (int32_t)x0 + (int32_t)left;
    e->glyph.yoff = (int32_t)y0 + (int32_t)top;
    e->glyph.mask = out;
    return 1;
}

static int advance_for(ff_ttf *f, uint32_t gid, int32_t px, int32_t *advance_out) {
    uint16_t units = 0;
    if (gid < f->num_hmetrics) {
        if (!rd16(f, f->hmtx + gid * 4, &units)) return 0;
    } else if (!rd16(f, f->hmtx + ((uint32_t)f->num_hmetrics - 1u) * 4, &units)) return 0;
    int64_t num = (int64_t)units * px;
    *advance_out = (int32_t)((num + f->upem / 2) / f->upem);
    return 1;
}

int ff_ttf_glyph_gid(ff_ttf *f, uint32_t gid, int32_t px, ff_ttf_glyph *out) {
    if (!f || !out) return -1;
    memset(out, 0, sizeof(*out));
    if (gid >= f->num_glyphs) { fail(f, "glyph index out of range"); return -1; }
    if (px < 1 || px > FF_TTF_MAX_PX) { fail(f, "pixel size outside 1..128"); return -1; }
    f->stat.glyph_calls++;
    size_t victim = 0;
    uint32_t oldest = 0xffffffffu;
    for (size_t i = 0; i < FF_TTF_CACHE_SLOTS; i++) {
        ff_cache_entry *e = &f->cache[i];
        if (e->used && e->gid == gid && e->px == px) {
            f->tick++; if (f->tick == 0) f->tick = 1;
            e->tick = f->tick; f->stat.cache_hits++;
            *out = e->glyph; return 1;
        }
        if (!e->used) { if (oldest != 0xfffffffeu) { victim = i; oldest = 0xfffffffeu; } }
        else if (oldest != 0xfffffffeu && e->tick < oldest) { victim = i; oldest = e->tick; }
    }
    /* Only a miss may touch hmtx. The cached glyph already carries the scaled
     * advance, so a hot repeat is completely independent of storage. */
    if (!advance_for(f, gid, px, &out->advance)) { f->stat.glyph_errors++; fail(f, "advance read failed"); return -1; }
    ff_cache_entry *e = &f->cache[victim];
    /* Invalidate before rasterizing: a malformed outline must not leave an
     * earlier glyph's mask masquerading as this cache entry. */
    e->used = 0;
    e->cp = 0;
    f->stat.glyph_misses++;
    f->npts = 0; f->ncontours = 0;
    if (!load_glyph(f, gid, 0)) { f->stat.glyph_errors++; return -1; }
    if (!rasterize(f, px, e)) { f->stat.glyph_errors++; return -1; }
    e->glyph.advance = out->advance;
    f->tick++; if (f->tick == 0) f->tick = 1;
    e->used = 1; e->gid = gid; e->cp = 0; e->px = px; e->tick = f->tick;
    f->stat.rasterized++;
    *out = e->glyph;
    return 1;
}

int ff_ttf_get_glyph(ff_ttf *f, uint32_t codepoint, int32_t px, ff_ttf_glyph *out) {
    if (!f || !out) return -1;
    memset(out, 0, sizeof(*out));
    if (px < 1 || px > FF_TTF_MAX_PX) { fail(f, "pixel size outside 1..128"); return -1; }
    /* Cache by Unicode codepoint here: a hot draw must not binary-search
     * cmap or read hmtx again. The outline cache itself remains keyed by
     * glyph index, so alternate codepoints mapping to one glyph share it. */
    for (size_t i = 0; i < FF_TTF_CACHE_SLOTS; i++) {
        ff_cache_entry *e = &f->cache[i];
        if (e->used && e->cp == (uint32_t)codepoint && e->px == px) {
            f->stat.glyph_calls++; f->stat.cache_hits++;
            f->tick++; if (f->tick == 0) f->tick = 1;
            e->tick = f->tick;
            *out = e->glyph;
            return 1;
        }
    }
    int g = ff_ttf_lookup(f, codepoint);
    if (g == 0) { f->stat.glyph_calls++; f->stat.glyph_missing++; return 0; }
    int rc = ff_ttf_glyph_gid(f, (uint32_t)g, px, out);
    if (rc == 1) {
        for (size_t i = 0; i < FF_TTF_CACHE_SLOTS; i++) {
            ff_cache_entry *e = &f->cache[i];
            if (e->used && e->gid == (uint32_t)g && e->px == px) { e->cp = (uint32_t)codepoint; break; }
        }
    }
    return rc;
}

void ff_ttf_get_stats(const ff_ttf *f, ff_ttf_stats *out) {
    if (!out) return;
    if (!f) { memset(out, 0, sizeof(*out)); return; }
    *out = f->stat;
    out->cache_entries = 0; out->cache_bytes = 0;
    for (int i = 0; i < FF_TTF_CACHE_SLOTS; i++) if (f->cache[i].used) {
        out->cache_entries++; out->cache_bytes += (uint32_t)f->cache[i].cap;
    }
}
void ff_ttf_clear_cache(ff_ttf *f) {
    if (!f) return;
    for (int i = 0; i < FF_TTF_CACHE_SLOTS; i++) f->cache[i].used = 0;
    f->stat.cache_entries = 0; f->stat.cache_bytes = 0;
}
int ff_ttf_validate_gid(ff_ttf *f, uint32_t gid, uint32_t *points, uint32_t *contours) {
    if (points) *points = 0;
    if (contours) *contours = 0;
    if (!f || gid >= f->num_glyphs) return 0;
    f->npts = 0; f->ncontours = 0;
    if (!load_glyph(f, gid, 0)) return 0;
    if (points) *points = (uint32_t)f->npts;
    if (contours) *contours = (uint32_t)f->ncontours;
    return 1;
}
int ff_ttf_validate_all(ff_ttf *f, uint32_t *total_points, uint32_t *total_contours, uint32_t *failed_gid) {
    if (total_points) *total_points = 0;
    if (total_contours) *total_contours = 0;
    if (failed_gid) *failed_gid = 0xffffffffu;
    if (!f) return 0;
    uint64_t tp = 0, tc = 0;
    for (uint32_t gid = 0; gid < f->num_glyphs; gid++) {
        uint32_t p = 0, c = 0;
        if (!ff_ttf_validate_gid(f, gid, &p, &c)) { if (failed_gid) *failed_gid = gid; return 0; }
        tp += p; tc += c;
    }
    if (total_points) *total_points = (uint32_t)tp;
    if (total_contours) *total_contours = (uint32_t)tc;
    return 1;
}
