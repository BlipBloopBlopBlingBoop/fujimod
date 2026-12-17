/* Exposure aids (session 22): HIGHLIGHT WARNING (setting 0x19A) blinks the clipped areas
 * of the image shown in playback; ZEBRA (setting 0x199) draws diagonal stripes over the
 * clipped areas of the live view. Both run from mod_keytick (10 ms key scan tick, see
 * interval.c) and only touch the video layer buffer that is on screen.
 *
 * VIDEO LAYER: descriptor 0x13A1844, applied to the display by 0x10CEBFC (when +0x00 bit 2
 * is set) and filled by 0x10CE8xx / 0x10CE9C4: +0x34 u16 width, +0x36 u16 height (the
 * part shown), +0x3C u16 pitch in pixels, +0x50 address of the first shown pixel
 * (uncached alias). Pixels are YC 4:2:2 groups of 4 bytes {Y0, Y1, C, C}; the chroma
 * order {Cb, Cr} is assumed. The display units copy shadow registers every frame (LCD
 * 0xFFF27000 from 0xA43F8C, EVF 0xFFF23000 from 0xA436EC); the video layer address
 * register (+0x28) is shadow word 13 (+0x34). Emulator, playback on the LCD: 640 x 426,
 * pitch 640, buffer 0x25F4C00; live view: buffer 0x2420000.
 * MODE: SYS word 0x9CC040 + 0x3470 = 3 shooting, 4 playback (the next words hold the
 * previous modes).
 * MEMORY: the buffers below are in the section-6 gap (.s6bss). Section-6 is loaded on
 * demand at start-up and an access to a gap before loading has finished is fatal, so
 * nothing here runs until the last demand entry (0x7701EC) reports loaded.
 *
 * CLIPPED: a group whose darker pixel reaches AID_THR in R, G or B (BT.601, full range).
 *
 * HIGHLIGHT WARNING: cells of 4 x 2 pixels (2 groups x 2 rows), flagged when at least 3
 * of the 4 groups are clipped. The mask is built 16 rows per tick, then the flagged cells
 * blink: luma inverted (Y ^ 0xFF, exactly reversible) for HL_DARK ticks, normal for
 * HL_SHOW ticks. The dark cells are always the flagged cells with an index in [dlo, dhi):
 * going dark moves dhi up, going back moves dlo up, so an interrupted blink can always
 * be undone. A cell is flipped only when its content is as expected (clipped before
 * going dark, clipped again once flipped back), and 64 unflagged sample groups taken
 * before the scan must still match, so a buffer that now holds something else is left
 * alone. Another image, zoom, leaving playback or the setting OFF undoes the dark cells
 * (when still safe) and starts over.
 *
 * ZEBRA: cells of 8 x 8 pixels. The group at (1, 2) of a cell is tested (never on a
 * stripe); a clipped cell gets black stripes on the pixels with (x + y) & 7 < 2. One pass
 * over the whole frame (at most ZB_CELLS striped cells) as soon as another buffer is on
 * screen, else every ZB_REFRESH ticks; the next live view frame overwrites the stripes.
 * Emulator: the live view shows 0x2420000, later 0x25F4C00 (no sensor frames), so only
 * the drawing is tested; how it looks with real frames needs the camera. */
#include "fw.h"

u32 mod_cfg_get(u32 id);
void grain_copy32(void *dst, const void *src, u32 nbytes);   /* menu_stub.S */

#define SID_ZEBRA 0x199
#define SID_HLWARN 0x19A
#define SYS_MODE (0x009CC040u + 0x3470u)
#define S6_LOADED 0x007701FCu          /* demand entry 3 (0x15C0000) loaded flag */
#define VRECT 0x013A1844u
#define SH_EVF 0x00A436ECu
#define SH_LCD 0x00A43F8Cu
#define SH_BUF 0x34u

#define AID_THR 250
#define HL_SHOW 35
#define HL_DARK 25
#define HL_SCAN_ROWS 8                 /* cell rows (16 pixel rows) per tick */
#define HL_FLIP_CELLS 512              /* flagged cells flipped per tick */
#define CELLS_MAX 65536
#define ZB_CELLS 1024                 /* striped cells per pass */
#define ZB_REFRESH 3                  /* ticks between passes over an unchanged buffer */

__attribute__((section(".s6bss"), aligned(32))) static u32 hl_bits[CELLS_MAX / 32];
__attribute__((section(".s6bss"), aligned(32))) static u32 hl_rowbuf[2 * 512];
__attribute__((section(".s6bss"), aligned(4))) static u32 hl_sig[64];

struct geo { u32 buf, w, h, pitch; };  /* pitch in bytes */
struct cur { u32 i, cx, cy; };
static struct geo hl_g;
static struct cur hl_dlo, hl_dhi;
static u32 hl_state, hl_abort, hl_row, hl_timer, hl_n, hl_sigv[2];
static u32 zb_buf, zb_age;
u32 aid_stats[4];                      /* scans, flagged cells of the last scan, flips, zebra cells */

static u32 clipped(u32 g)
{
    s32 y = (s32)(g & 0xFF), y1 = (s32)((g >> 8) & 0xFF);
    if (y1 < y)
        y = y1;
    if (y >= AID_THR)
        return 1;
    s32 cb = (s32)((g >> 16) & 0xFF) - 128, cr = (s32)(g >> 24) - 128;
    if (y + ((454 * cb) >> 8) >= AID_THR || y + ((359 * cr) >> 8) >= AID_THR)
        return 1;
    return y - ((88 * cb + 183 * cr) >> 8) >= AID_THR;
}

static u32 geo_now(struct geo *g)
{
    u32 a = REG32(VRECT + 0x50) & 0x0FFFFFFFu;
    u32 wh = REG32(VRECT + 0x34), w = wh & 0xFFFF, h = wh >> 16;
    u32 p = REG32(VRECT + 0x3C) & 0xFFFF;
    if (!a || (a & 3) || a >= 0x08000000u || w < 64 || w > 1024 || (w & 7) || h < 32 ||
        h > 1024 || p < w || p > 2048 || (w >> 2) * (h >> 1) > CELLS_MAX)
        return 0;
    if (REG32(SH_LCD + SH_BUF) != a && REG32(SH_EVF + SH_BUF) != a)
        return 0;
    g->buf = a | 0x40000000u;
    g->w = w;
    g->h = h;
    g->pitch = p * 2;
    return 1;
}

static u32 sig_addr(u32 k)
{
    u32 gx = ((2 * (k & 7) + 1) * (hl_g.w >> 1)) >> 4;
    u32 y = ((2 * (k >> 3) + 1) * hl_g.h) >> 4;
    return hl_g.buf + y * hl_g.pitch + gx * 4;
}

static u32 sig_check(void)
{
    for (u32 k = 0; k < 64; k++)
        if ((hl_sigv[k >> 5] >> (k & 31) & 1) && REG32(sig_addr(k)) != hl_sig[k])
            return 0;
    return 1;
}

static void cell_flip(u32 cx, u32 cy, u32 back)
{
    u32 a0 = hl_g.buf + cy * 2 * hl_g.pitch + cx * 8, a1 = a0 + hl_g.pitch;
    u32 m = back ? 0xFFFFu : 0;
    u32 v0 = REG32(a0), v1 = REG32(a0 + 4), v2 = REG32(a1), v3 = REG32(a1 + 4);
    if (clipped(v0 ^ m) + clipped(v1 ^ m) + clipped(v2 ^ m) + clipped(v3 ^ m) < 3)
        return;
    REG32(a0) = v0 ^ 0xFFFFu;
    REG32(a0 + 4) = v1 ^ 0xFFFFu;
    REG32(a1) = v2 ^ 0xFFFFu;
    REG32(a1 + 4) = v3 ^ 0xFFFFu;
    aid_stats[2]++;
}

/* Flip the flagged cells from c up to end (at most HL_FLIP_CELLS); 1 when done. */
static u32 flip_run(struct cur *c, u32 end, u32 back)
{
    u32 ncx = hl_g.w >> 2, done = 0;
    while (c->i < end && done < HL_FLIP_CELLS) {
        u32 bits = hl_bits[c->i >> 5] >> (c->i & 31);
        if (!bits) {
            u32 step = 32 - (c->i & 31);
            c->i += step;
            c->cx += step;
            while (c->cx >= ncx) {
                c->cx -= ncx;
                c->cy++;
            }
            continue;
        }
        if (bits & 1) {
            cell_flip(c->cx, c->cy, back);
            done++;
        }
        c->i++;
        if (++c->cx == ncx) {
            c->cx = 0;
            c->cy++;
        }
    }
    if (c->i >= end) {
        c->i = end;
        return 1;
    }
    return 0;
}

static void scan_rows(void)
{
    u32 ncx = hl_g.w >> 2, ncy = hl_g.h >> 1, nb = (hl_g.w * 2 + 31) & ~31u;
    for (u32 n = 0; n < HL_SCAN_ROWS && hl_row < ncy; n++, hl_row++) {
        u32 src = hl_g.buf + hl_row * 2 * hl_g.pitch, idx = hl_row * ncx;
        grain_copy32(hl_rowbuf, (const void *)src, nb);
        grain_copy32(hl_rowbuf + 512, (const void *)(src + hl_g.pitch), nb);
        for (u32 cx = 0; cx < ncx; cx++, idx++) {
            const u32 *a = hl_rowbuf + 2 * cx;
            if (clipped(a[0]) + clipped(a[1]) + clipped(a[512]) + clipped(a[513]) >= 3) {
                hl_bits[idx >> 5] |= 1u << (idx & 31);
                hl_n++;
            }
        }
    }
}

static void hl_tick(const struct geo *g)
{
    u32 same = g && g->buf == hl_g.buf && g->w == hl_g.w && g->h == hl_g.h &&
               g->pitch == hl_g.pitch;
    if (hl_state >= 2 && !sig_check()) {
        hl_state = 0;                  /* the buffer holds something else: nothing to undo */
        hl_abort = 0;
    } else if (hl_state && !same && !hl_abort) {
        hl_abort = 1;                  /* undo the dark cells, then start over */
        hl_state = hl_state == 1 ? 0 : 5;
    }
    switch (hl_state) {
    case 0:
        hl_abort = 0;
        if (!g)
            return;
        hl_g = *g;
        for (u32 k = 0, n = ((hl_g.w >> 2) * (hl_g.h >> 1) + 31) >> 5; k < n; k++)
            hl_bits[k] = 0;
        for (u32 k = 0; k < 64; k++)
            hl_sig[k] = REG32(sig_addr(k));
        hl_sigv[0] = hl_sigv[1] = 0;
        hl_row = hl_n = 0;
        hl_state = 1;
        return;
    case 1:
        scan_rows();
        if (hl_row < (hl_g.h >> 1))
            return;
        for (u32 k = 0; k < 64; k++) {
            u32 gx = ((2 * (k & 7) + 1) * (hl_g.w >> 1)) >> 4;
            u32 y = ((2 * (k >> 3) + 1) * hl_g.h) >> 4;
            u32 idx = (y >> 1) * (hl_g.w >> 2) + (gx >> 1);
            if (!(hl_bits[idx >> 5] >> (idx & 31) & 1))
                hl_sigv[k >> 5] |= 1u << (k & 31);
        }
        aid_stats[0]++;
        aid_stats[1] = hl_n;
        if (!sig_check()) {
            hl_state = 0;              /* changed while scanning */
            return;
        }
        hl_dlo.i = hl_dlo.cx = hl_dlo.cy = 0;
        hl_dhi = hl_dlo;
        hl_timer = 0;
        hl_state = hl_n ? 2 : 6;
        return;
    case 2:
        if (++hl_timer >= HL_SHOW)
            hl_state = 3;
        return;
    case 3:
        if (flip_run(&hl_dhi, (hl_g.w >> 2) * (hl_g.h >> 1), 0)) {
            hl_timer = 0;
            hl_state = 4;
        }
        return;
    case 4:
        if (++hl_timer >= HL_DARK)
            hl_state = 5;
        return;
    case 5:
        if (!flip_run(&hl_dlo, hl_dhi.i, 1))
            return;
        hl_dlo.i = hl_dlo.cx = hl_dlo.cy = 0;
        hl_dhi = hl_dlo;
        hl_timer = 0;
        hl_state = hl_abort ? 0 : 2;
        hl_abort = 0;
        return;
    default:                           /* 6: nothing clipped, wait for a change */
        return;
    }
}

static void zebra_tick(const struct geo *g)
{
    if (g->buf == zb_buf && ++zb_age < ZB_REFRESH)
        return;
    zb_buf = g->buf;
    zb_age = 0;
    u32 ncx = g->w >> 3, ncy = g->h >> 3, drawn = 0;
    for (u32 cy = 0; cy < ncy && drawn < ZB_CELLS; cy++) {
        u32 row = g->buf + cy * 8 * g->pitch;
        for (u32 cx = 0; cx < ncx && drawn < ZB_CELLS; cx++) {
            u32 base = row + cx * 16;
            if (!clipped(REG32(base + 2 * g->pitch + 4)))
                continue;
            for (u32 r = 0; r < 8; r++)
                REG32(base + r * g->pitch + (((8 - r + (r & 1)) & 7) >> 1) * 4) = 0x80800000u;
            drawn++;
        }
    }
    aid_stats[3] += drawn;
}

void mod_aids_tick(void)
{
    struct geo g;
    if (!REG32(S6_LOADED))
        return;
    u32 mode = REG32(SYS_MODE), ok = geo_now(&g);
    if (ok && mode == 3 && mod_cfg_get(SID_ZEBRA))
        zebra_tick(&g);
    else
        zb_buf = 0;
    hl_tick(ok && mode == 4 && mod_cfg_get(SID_HLWARN) ? &g : 0);
}
