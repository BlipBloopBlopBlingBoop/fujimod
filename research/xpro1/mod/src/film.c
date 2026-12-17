/* New film simulations on top of the stock colour pipeline.
 *
 * The setting value (nibble of setting 0x3D) of a new simulation is converted by the
 * relocated table below to internal value 2 (colour, behaves exactly like PROVIA in the
 * pipeline) or 4 (black and white, behaves like MONOCHROME). Internal values 2 and 4 are
 * never produced by a stock simulation, so the mod only acts when one of them reaches the
 * calculators AND the current setting is one of the new simulations.
 *
 * Hooks (see hooks.json):
 *   0xF38A0C  bl 0xF38780 -> mod_colour_code   records the internal value per calc input
 *   0xF28CFC / 0xF292DC  bl 0xF338F8 -> mod_calc_matrix   (live view / still)
 *   0xF28CCC / 0xF2930C  bl 0xF32808 -> mod_calc_curve    (live view / still)
 *   0x78BB04  setting 0x3D conversion table pointer -> film_conv_table
 *   0x10C5EB4 bl 0x10C53A0 -> mod_rec_film_param   recalculates colour parameters when
 *             the setting changes between two simulations with the same internal value
 */
#include "fw.h"
#include "film_tables.h"

#define NA 0x7FFFFFFEu
#define END 0xFFFFu

/* Rows: {setting nibble, n/a, internal value}; the request value of a menu entry is its
 * row index. Rows 0..10 are the stock table (0x78F168); new rows follow the stock
 * "not available" row so every stock row keeps its index. */
const u32 film_conv_table[][3] = {
    {0, NA, 0},   {2, NA, 3},   {1, NA, 1},    {3, NA, 8},    {4, NA, 9},    {5, NA, 10},
    {6, NA, 7},   {11, NA, 11}, {12, NA, 12},  {7, NA, 5},    {NA, NA, NA},
    {8, NA, 2},   /* 11 CLASSIC CHROME */
    {9, NA, 4},   /* 12 ACROS */
    {10, NA, 2},  /* 13 ETERNA */
    {13, NA, 2},  /* 14 CLASSIC NEG. */
    {END, END, END},
};

/* Last internal film value set for each calc input structure. Written and read through
 * the uncached alias: the two cores do not share caches. */
struct slot {
    u32 calc;
    u32 internal;
};
static struct slot slots[4];

static volatile struct slot *slot_table(void) { return UNCACHED(slots); }

void mod_colour_code(u32 *field, u32 internal)
{
    volatile struct slot *s = slot_table();
    u32 calc = (u32)field - 0xC4;
    int i, pick = -1;
    for (i = 0; i < 4; i++) {
        if (s[i].calc == calc) {
            pick = i;
            break;
        }
        if (pick < 0 && s[i].calc == 0)
            pick = i;
    }
    if (pick < 0)
        pick = 0;
    s[pick].internal = internal;
    s[pick].calc = calc;
    fw_colour_code(field, internal);
}

static int film_for(void *calc)
{
    volatile struct slot *s = slot_table();
    u32 internal = ~0u, nib;
    int i;
    for (i = 0; i < 4; i++)
        if (s[i].calc == (u32)calc)
            internal = s[i].internal;
    if (internal != 2 && internal != 4)
        return -1;
    nib = FILM_NIBBLE();
    for (i = 0; i < N_FILMS; i++)
        if (film_nibble[i] == nib && film_internal[i] == internal)
            return i;
    return -1;
}

static s32 clamp(s32 v, s32 lo, s32 hi) { return v < lo ? lo : v > hi ? hi : v; }

void mod_calc_matrix(void *in, void *out)
{
    s16 *m = (s16 *)((u8 *)out + OUT_MATRIX);
    const s16 *a;
    s32 r[9];
    int f, i, j;

    fw_calc_matrix(in, out);
    f = film_for(in);
    if (f < 0)
        return;
    a = film_A[f];
    for (i = 0; i < 3; i++) {
        s32 sum = 0;
        for (j = 0; j < 3; j++) {
            s32 acc = a[i * 3] * m[j] + a[i * 3 + 1] * m[3 + j] + a[i * 3 + 2] * m[6 + j];
            r[i * 3 + j] = (acc + 2048) >> 12;
            sum += r[i * 3 + j];
        }
        r[i * 4] += 1024 - sum;                 /* neutral stays neutral */
    }
    for (i = 0; i < 9; i++)
        m[i] = (s16)clamp(r[i], -2047, 2047);
}

void mod_calc_curve(void *in, void *out)
{
    u16 *c = (u16 *)((u8 *)out + OUT_CURVE);
    const u16 *t;
    u32 prev = 0;
    int f, i;

    fw_calc_curve(in, out);
    f = film_for(in);
    if (f < 0)
        return;
    t = film_T[f];
    for (i = 0; i < CURVE_POINTS; i++) {
        u32 x = c[i] > 0x3FFF ? 0x3FFF : c[i];
        u32 seg = x >> 9, fr = x & 511;
        u32 y = (t[seg] * (512 - fr) + t[seg + 1] * fr + 256) >> 9;
        if (i && y <= prev)
            y = prev + 1;
        if (y > 0x3FFF)
            y = 0x3FFF;
        c[i] = (u16)y;
        prev = y;
    }
}

/* Setting nibble + 1 seen by the last parameter pass (0 = none yet). */
static u32 last_nibble;

void mod_rec_film_param(void *params)
{
    volatile u32 *last = UNCACHED(&last_nibble);
    u32 nib = FILM_NIBBLE() + 1, prev;

    fw_rec_film_param(params);
    prev = *last;
    if (prev == nib)
        return;
    *last = nib;
    /* Same rule as the stock change detection in 0x10C53A0. */
    if (prev && (REG8(REC_FLAGS + 0xC) & 0x40))
        REG8(REC_FLAGS + 2) |= 0x80;
}

/* 0xF11554 (sub r0, r0, #3; cmp r0, #4; pophi): menu restrictions for black and white
 * simulations (setting nibbles 3..7: +R, +Ye, +G, MONO, SEPIA). ACROS (nibble 9) gets the
 * same rules as MONOCHROME: returns nibble - 3 for the stock range, 3 (MONO) for ACROS. */
u32 mod_film_bw_index(u32 nib)
{
    if (nib == 9)
        return 6 - 3;
    return nib - 3;
}

/* EXIF maker note for the new simulations (session 19). The EXIF builder takes the
 * internal film code from its context (+0x1570) and maps it with 0x109268C (FilmMode,
 * tag 0x1401: table 0x1097F70; 0xFFFF = tag left out) and 0x10923A8 (Saturation, tag
 * 0x1003: 0x300 = B&W ...). The new simulations reuse internal codes 2 (colour) and 4
 * (monochrome), so they would be recorded as PROVIA / B&W. Record them the way later
 * Fujifilm cameras do: Classic Chrome 0x600, Eterna 0x700, Classic Negative 0x800 in
 * FilmMode, Acros as Saturation 0x500 with no FilmMode. The current setting nibble
 * must still match the internal code, so frames of a film bracket keep their own
 * (stock) simulation. Hooks: 0x1092BA8 bl 0x109268C, 0x1092998 bl 0x10923A8. */
#define fw_exif_filmmode   ((u32 (*)(void *))0x109268C)
#define fw_exif_saturation ((u32 (*)(void *))0x10923A8)
#define EXIF_FILM_CODE(ctx) (*(volatile u32 *)((u8 *)(ctx) + 0x1570))

static const u16 film_exif_mode[N_FILMS] = {0x600, 0xFFFF, 0x700, 0x800};
static const u16 film_exif_sat[N_FILMS] = {0, 0x500, 0, 0};

static int film_for_exif(void *ctx)
{
    u32 code = EXIF_FILM_CODE(ctx), nib = FILM_NIBBLE();
    int i;
    for (i = 0; i < N_FILMS; i++)
        if (film_nibble[i] == nib && film_internal[i] == code)
            return i;
    return -1;
}

u32 mod_exif_filmmode(void *ctx)
{
    u32 v = fw_exif_filmmode(ctx);
    int f = film_for_exif(ctx);
    if (f >= 0 && v != 0xFFFF)
        v = film_exif_mode[f];
    return v;
}

u32 mod_exif_saturation(void *ctx)
{
    u32 v = fw_exif_saturation(ctx);
    int f = film_for_exif(ctx);
    if (f >= 0 && film_exif_sat[f])
        v = film_exif_sat[f];
    return v;
}
