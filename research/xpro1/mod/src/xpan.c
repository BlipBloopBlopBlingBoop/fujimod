/* XPan 65:24 image size (session 20, see STATUS.md "Session 20").
 *
 * The firmware is shared with bodies that have a fourth aspect ratio (4:3 on the X10).
 * Its slot is "derived aspect 0": the size tables of the capture pipeline, the image
 * size menu table 0x77BC08 (rows 9..11) and the remaining-frames tables all have it, but
 * the X-Pro1 leaves it empty. XPan uses that slot:
 *   - pipeline width/height tables 0x9B8BBC / 0x9B89AC [size*4 + 0] = 65:24 sizes,
 *   - size estimate tables 0x1007AA8 / 0x1007F24 (aspect-0 entries),
 *   - image library (section 6) extended by three size codes (24..26),
 *   - IMAGE SIZE menu rows 9..11 (L, M, S 65:24).
 * Storage: the aspect setting 0x3B (bank[0x53] bits 5..6) is 3 for XPan, which is also a
 * factory default meaning 3:2 (default initialiser 0x860988). XPan therefore also needs
 * bank[0x6F] bit 7, a bit no stock code uses (the setting accessor and the bank copy code
 * only touch bits 0..5). Without the bit, field 3 stays 3:2 exactly as in the stock
 * firmware; with the mod removed, an XPan camera falls back to 3:2. */
#include "fw.h"
#include "msg.h"

#define XPAN_FLAG_BYTE 0x6F
#define XPAN_FLAG_BIT 0x80
#define SYS_STATE 0x009CB2FCu          /* +4 mode, +0xF8 size code, +0x108 derived aspect */
#define END_OPT 0x7FFFFFFEu
#define NA 0x7FFFFFFEu

typedef u32 (*fw_get_fn)(u32 id, u32 bank);
typedef u32 (*fw_set_fn)(u32 id, u32 value, u32 bank);
#define fw_setting_get ((fw_get_fn)0x00793048u)
#define fw_setting_set ((fw_set_fn)0x0079AC60u)

int mod_xpan_on(void)
{
    return (REG8(SETTINGS_BANK0 + XPAN_FLAG_BYTE) & XPAN_FLAG_BIT) != 0;
}

/* Replaces 0x793208 (derived aspect: 1 = 3:2, 2 = 16:9, 3 = 1:1, 0 = XPan). */
u32 mod_aspect_derived(void)
{
    u32 mode = REG32(SYS_STATE + 4);
    if (mode == 0x29)
        return 2;
    if (mode == 0x1D)
        return 1;
    switch (fw_setting_get(0x3B, 0)) {
    case 0:
        return 1;
    case 1:
        return 2;
    case 2:
        return 3;
    default:
        return mod_xpan_on() ? 0 : 1;
    }
}

/* Replaces 0x79AEA0 (store the aspect setting from the derived value chosen in the
 * IMAGE SIZE menu, [SYS_STATE + 0x108]). Stock: 1 -> 0, 3 -> 2, anything else -> 1.
 * Bank 0 is only a working copy: the setter 0x79AC60 reloads bank0[0x10..0xCF] from the
 * settings image 0x40A8C844 (0x793704) before it changes a field and stores it back
 * afterwards (0x7935EC). The flag is set after the setter and stored the same way
 * (0x793640 = store bank0[0x10..0xCF]), so it lives in the settings image too. */
#define fw_settings_store ((void (*)(void))0x00793640u)

void mod_aspect_store(void)
{
    u32 d = REG32(SYS_STATE + 0x108);
    u32 field = d == 0 ? 3 : d == 1 ? 0 : d == 3 ? 2 : 1;
    volatile u8 *flag = (volatile u8 *)(SETTINGS_BANK0 + XPAN_FLAG_BYTE);
    fw_setting_set(0x3B, field, 0);
    if (d == 0)
        *flag |= XPAN_FLAG_BIT;
    else
        *flag &= (u8)~XPAN_FLAG_BIT;
    fw_settings_store();
}

/* Setting conversion tables {stored, NA, internal}, stock rows 0..8 + XPan rows 9..11
 * (the order of the IMAGE SIZE menu table 0x77BC08). */
const u32 xpan_conv_size[][3] = {
    {0, NA, 0}, {0, NA, 0}, {0, NA, 0}, {1, NA, 1}, {1, NA, 1}, {1, NA, 1},
    {2, NA, 2}, {2, NA, 2}, {2, NA, 2}, {0, NA, 0}, {1, NA, 1}, {2, NA, 2},
    {NA, NA, NA},
};
const u32 xpan_conv_aspect[][3] = {
    {0, NA, 1}, {1, NA, 2}, {2, NA, 3}, {0, NA, 1}, {1, NA, 2}, {2, NA, 3},
    {0, NA, 1}, {1, NA, 2}, {2, NA, 3}, {3, NA, 0}, {3, NA, 0}, {3, NA, 0},
    {0xFFFF, 0xFFFF, 0xFFFF},
};

/* SYS item 0x778D10 (IMAGE SIZE) options: rows of the tables above, in table order so
 * that menu position = table row (the GUI lists below are indexed by it). The three XPan
 * sizes come after S 1:1. */
const u32 xpan_size_options[][2] = {
    {0, 0}, {1, 0}, {2, 0}, {3, 0}, {4, 0}, {5, 0}, {6, 0}, {7, 0},
    {8, 0}, {9, 0}, {10, 0}, {11, 0}, {END_OPT, 0},
};

/* GUI lists of the IMAGE SIZE menu items (0x142998C and catalog entry 4), indexed by the
 * table row: list A = value shown in the menu row / Q menu, list B = submenu rows. */
const u32 xpan_size_values[12] = {
    0x375, 0x377, 0x379, 0x37B, 0x37D, 0x37F, 0x381, 0x383, 0x385,
    MSG_XPAN_L_VALUE, MSG_XPAN_M_VALUE, MSG_XPAN_S_VALUE,
};
const u32 xpan_size_rows[13] = {
    0x374, 0x376, 0x378, 0x37A, 0x37C, 0x37E, 0x380, 0x382, 0x384,
    MSG_XPAN_L_ROW, MSG_XPAN_M_ROW, MSG_XPAN_S_ROW, 0,
};

/* ---------------------------------------------------------------- image library
 * Section-6 image size library (0x151A9F4..0x151AFBC): size code table and per-code
 * arrays relocated here with room for codes 24..26 (hooks.json "addr32"). */
#define XPAN_CODES 27
struct size_code { s16 w, h; u8 code, pad; };
const struct size_code xpan_codetab[28] = {
    {160, 120, 1, 0},   {1920, 1280, 2, 0}, {240, 240, 3, 0},   {480, 480, 4, 0},
    {320, 240, 5, 0},   {640, 480, 6, 0},   {384, 216, 7, 0},   {768, 432, 8, 0},
    {384, 256, 9, 0},   {768, 512, 10, 0},  {5120, 1440, 11, 0}, {5120, 2160, 12, 0},
    {7680, 1440, 13, 0}, {7680, 2160, 14, 0}, {1664, 1664, 15, 0}, {2304, 2304, 16, 0},
    {3264, 3264, 17, 0}, {2496, 1408, 18, 0}, {3456, 1944, 19, 0}, {4896, 2760, 20, 0},
    {2496, 1664, 21, 0}, {3456, 2304, 22, 0}, {4896, 3264, 23, 0},
    {4896, 1808, 24, 0}, {3456, 1280, 25, 0}, {2496, 920, 26, 0},
    {-1, -1, 0, 0},     {-1, -1, 0, 0},
};
/* per (code, sub) flag bytes, stock initial value 1 (0x151B078 / 0x151B9C0) */
#define ONES9 1, 1, 1, 1, 1, 1, 1, 1, 1
u8 xpan_lib_flags1[XPAN_CODES * 3] = {ONES9, ONES9, ONES9, ONES9, ONES9, ONES9, ONES9, ONES9, ONES9};
u8 xpan_lib_flags2[XPAN_CODES * 3] = {ONES9, ONES9, ONES9, ONES9, ONES9, ONES9, ONES9, ONES9, ONES9};
/* run-time arrays (cleared by the library's own initialiser 0x151ACB0) */
__attribute__((section(".s6bss"), aligned(4))) u8 xpan_lib_arr_a[XPAN_CODES * 60];
__attribute__((section(".s6bss"), aligned(4))) u8 xpan_lib_arr_b[XPAN_CODES * 36];
__attribute__((section(".s6bss"), aligned(4))) u8 xpan_lib_arr_c[XPAN_CODES * 6 + 2];
__attribute__((section(".s6bss"), aligned(4))) u8 xpan_lib_arr_d[XPAN_CODES * 60];

/* GUI position of the IMAGE SIZE value (menu row and Q menu), from the GUI copies of the
 * size code (+0x5B0) and the derived aspect (+0x5BC). Stock: size*3 + aspect - 1 for
 * sizes 0..2 and aspects 1..3, else 0. XPan rows follow S 1:1 (positions 9..11). */
#define GUI_STATE 0x0128B054u
u32 mod_size_pos(void)
{
    u32 size = REG32(GUI_STATE + 0x5B0), asp = REG32(GUI_STATE + 0x5BC);
    if (size > 2 || asp > 3)
        return 0;
    if (asp == 0)
        return 9 + size;
    return size * 3 + asp - 1;
}

/* Q menu IMAGE SIZE cell: stock image list 0x14275F0 (L 3:2 0x77B, L 16:9 0x77A, L 1:1
 * 0x779, M 0x780/0x77F/0x77E, S 0x785/0x784/0x783; index 9 is already the next list),
 * referenced from the cell table at 0x142F330. XPan icons (mod/icons.py) take the image
 * slots of the shared code's unused 4:3 / plain-S size icons 0x782, 0x781, 0x786. */
#define IMG(n) (0xFF000000u | (n))
const u32 xpan_q_size_icons[12] = {
    IMG(0x77B), IMG(0x77A), IMG(0x779), IMG(0x780), IMG(0x77F), IMG(0x77E),
    IMG(0x785), IMG(0x784), IMG(0x783), IMG(0x782), IMG(0x781), IMG(0x786),
};

/* xpan: optical viewfinder bright frame. The frame calculator 0xFA2DBC writes
   rectangles {left, top, cx, cy, right, bottom} (OVF units, y up) and already
   crops them for 16:9 (height x 2760/3264) and 1:1. XPan takes the 3:2 frame
   and keeps 1808/3264 of its height, centred on the frame's own centre, so the
   parallax-shifted frame keeps its shift. Called at the calculator's single exit
   (mod_frame_tail_s); mode 1 writes only the first rectangle. */
static void xpan_frame_v(s32 *r)
{
    s32 t = r[1], b = r[5];
    s32 h = t - b;
    if (h <= 0)
        return;
    s32 hn = (h * 1808 + 1632) / 3264;
    s32 d = h - hn;
    r[1] = t - d / 2;
    r[5] = b + (d - d / 2);
}

void mod_frame_fix(s32 *a, s32 *b, u32 mode)
{
    if (mod_aspect_derived() != 0)
        return;
    if (a)
        xpan_frame_v(a);
    if (b && mode != 1)
        xpan_frame_v(b);
}
