/* Grain effect (session 21): a luminance grain pass over the still YC buffer just
 * before the JPEG codec starts.
 *
 * HOOK: codec start helper 0x8A64B4 (sets bit 7 of the job word and writes it to the
 * codec start register 0xFFF3C000; called only by the job starter 0xF5D348). JPEG DMA
 * channel 0 (unit 0xFFF3F000) is already set up there and gives the geometry:
 *   +0x24 source address (uncached alias), +0x28 byte count, +0x2C rows per block - 1
 *   (7 for 8-row MCU reads), +0x30 64-byte segments per row - 1, +0x34 pitch - 64.
 * Main image L 3:2: source 0x49573E70, 9792 bytes x 3264 rows, pitch 9824 (16 bytes of
 * edge padding on each side). Only frames of at least 512 rows of at least 2048 bytes
 * (the main image of every size) are touched; thumbnails (160x120, 320x240) are not.
 *
 * PIXELS: 4:2:2 in groups of 4 bytes {Y left, Y right, C, C}. Evidence: the edge
 * padding routine 0xF5EACC replicates the first pixel as {b0, b0, b2, b3} and the last
 * as {b5, b5, b6, b7} of the last 8-byte block. Only bytes 0 and 1 of each group change.
 *
 * NOISE: a 512 x 128 tile of white noise smoothed with a 3 x 3 binomial kernel
 * (soft grains about 2 to 3 pixels across) is made once per shot; every 512-pixel
 * segment of every 128-row band reads it at its own random offset, so the tile never
 * repeats visibly. A small per-pixel term keeps the grain crisp. Strength follows the
 * luma (strongest in the mid-tones, 20 % at black and white). Mid-tone standard
 * deviation about 2.5 levels (WEAK) and 5 levels (STRONG), measured in the emulator.
 *
 * MEMORY: each row is burst-copied (LDM/STM of 8 words, grain_copy32 in menu_stub.S)
 * from the buffer's uncached alias into a cached row buffer, processed there and
 * copied back the same way, so no cache maintenance is needed before the codec's DMA
 * reads the buffer and the uncached traffic stays in 32-byte bursts. */
#include "fw.h"

u32 mod_cfg_get(u32 id);
#define SID_GRAIN 0x198

#define JDMA 0xFFF3F000u

#define TILE_W 512
#define TILE_H 128
__attribute__((section(".s6bss"), aligned(32))) static s8 grain_tile[TILE_W * TILE_H];
__attribute__((section(".s6bss"), aligned(4))) static u8 grain_amp[256];
#define GRAIN_ROW_MAX 10240
__attribute__((section(".s6bss"), aligned(32))) static u32 grain_row[GRAIN_ROW_MAX / 4];
void grain_copy32(void *dst, const void *src, u32 nbytes);   /* menu_stub.S */
static u32 grain_shots;

static inline u32 xs32(u32 *s)
{
    u32 x = *s;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    *s = x;
    return x;
}

static inline u32 clamp8(s32 v)
{
    return v < 0 ? 0 : v > 255 ? 255 : (u32)v;
}

static inline s32 clamp_s8(s32 v)
{
    return v < -127 ? -127 : v > 127 ? 127 : v;
}

/* amplitude per luma value (midtone peak 14 or 28, 20 % at 0 and 255) and the tile */
static void grain_tables(u32 level, u32 *seed)
{
    u32 a = level >= 2 ? 28 : 14, y, x, k;
    s8 *t = grain_tile;
    for (y = 0; y < 256; y++) {
        u32 q = 4 * y * (255 - y);                 /* 0 .. 65025 */
        u32 w = 51 + (q * 205) / 65025;            /* 0.2 .. 1.0 in 1/256 */
        grain_amp[y] = (u8)((a * w + 128) >> 8);
    }
    for (k = 0; k < TILE_W * TILE_H; k += 4) {     /* white noise, -64 .. 63 */
        u32 r = xs32(seed);
        t[k] = (s8)((s32)(r & 0x7F) - 64);
        t[k + 1] = (s8)((s32)((r >> 8) & 0x7F) - 64);
        t[k + 2] = (s8)((s32)((r >> 16) & 0x7F) - 64);
        t[k + 3] = (s8)((s32)((r >> 24) & 0x7F) - 64);
    }
    for (y = 0; y < TILE_H; y++) {                 /* [1 2 1] / 4 along rows, wrapping */
        s8 *r = t + y * TILE_W;
        s32 first = r[0], prev = r[TILE_W - 1], cur = r[0];
        for (x = 0; x < TILE_W; x++) {
            s32 next = x + 1 < TILE_W ? r[x + 1] : first;
            r[x] = (s8)((prev + 2 * cur + next + 2) >> 2);
            prev = cur;
            cur = next;
        }
    }
    for (x = 0; x < TILE_W; x++) {                 /* [1 2 1] / 4 along columns, x3 */
        s32 first = t[x], prev = t[(TILE_H - 1) * TILE_W + x], cur = t[x];
        for (y = 0; y < TILE_H; y++) {
            s32 next = y + 1 < TILE_H ? t[(y + 1) * TILE_W + x] : first;
            t[y * TILE_W + x] = (s8)clamp_s8(3 * ((prev + 2 * cur + next + 2) >> 2));
            prev = cur;
            cur = next;
        }
    }
}

static inline u32 grain_px(u32 yv, s32 n)
{
    return clamp8((s32)yv + ((n * (s32)grain_amp[yv] + 128) >> 8));
}

static void grain_pass(u32 base, u32 rowbytes, u32 pitch, u32 rows, u32 level)
{
    u32 seed = 0x9E3779B9u * (++grain_shots) ^ base ^ rows;
    u32 npix = rowbytes / 2, nseg = (npix + TILE_W - 1) / TILE_W, y, s, g;
    u32 seg_h[16], seg_v[16];
    if (!seed)
        seed = 1;
    if (nseg > 16)
        return;
    grain_tables(level, &seed);
    for (y = 0; y < rows; y++) {
        u32 *row = (u32 *)(base + y * pitch);
        if ((y & (TILE_H - 1)) == 0)
            for (s = 0; s < nseg; s++) {
                u32 r = xs32(&seed);
                seg_h[s] = r & (TILE_W - 1);
                seg_v[s] = (r >> 16) & (TILE_H - 1);
            }
        grain_copy32(grain_row, row, rowbytes);
        for (s = 0; s < nseg; s++) {
            const s8 *trow = grain_tile + ((y + seg_v[s]) & (TILE_H - 1)) * TILE_W;
            u32 h = seg_h[s], g0 = s * (TILE_W / 2), g1 = (s + 1) * (TILE_W / 2), fine = 0;
            if (g1 > npix / 2)
                g1 = npix / 2;
            for (g = g0; g < g1; g++) {
                u32 i0 = (2 * g + h) & (TILE_W - 1), w = grain_row[g];
                if (((g - g0) & 1) == 0)
                    fine = xs32(&seed);
                else
                    fine >>= 16;
                s32 n0 = trow[i0] + ((s32)(s8)(fine & 0xFF) >> 2);
                s32 n1 = trow[(i0 + 1) & (TILE_W - 1)] + ((s32)(s8)((fine >> 8) & 0xFF) >> 2);
                grain_row[g] = (w & 0xFFFF0000u) | grain_px(w & 0xFF, n0) |
                               (grain_px((w >> 8) & 0xFF, n1) << 8);
            }
        }
        grain_copy32(row, grain_row, rowbytes);
    }
}

/* called from mod_jpeg_start_s before every codec start */
void mod_grain_dma(void)
{
    u32 level = mod_cfg_get(SID_GRAIN);
    if (level == 0)
        return;
    if (!REG32(0x007701FCu))       /* section-6 still loading: its gap (our buffers) is off limits */
        return;
    if (REG32(JDMA + 0x2C) != 7)
        return;
    u32 src = REG32(JDMA + 0x24), cnt = REG32(JDMA + 0x28);
    u32 rowbytes = (REG32(JDMA + 0x30) + 1) * 64, pitch = REG32(JDMA + 0x34) + 64;
    if (rowbytes < 2048 || rowbytes > GRAIN_ROW_MAX || pitch < rowbytes ||
        pitch > rowbytes + 4096)
        return;
    u32 rows = cnt / rowbytes;
    if (rows < 512 || rows * rowbytes != cnt)
        return;
    grain_pass(src | 0x40000000u, rowbytes, pitch, rows, level);
}
