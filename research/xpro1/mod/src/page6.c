/* Shooting menu page 6: the mod's own settings (session 21).
 *
 * STORAGE: spare bits of settings bank 0, saved with the settings image 0x40A8C844
 * (session 20 analysis: untouched by the setting accessor and the bank copy code):
 *   bank[0xA8] bits 1..2 grain (0 off, 1 weak, 2 strong), bit 3 zebra, bit 4
 *   highlight warning, bit 5 RAW histogram, bits 6..7 + bank[0x6F] bit 6 interval
 *   timer (0 off, 1..7 = 2 s .. 15 min). bank[0x6F] bit 7 is the XPan flag (xpan.c).
 * SETTING IDS 0x198..0x19C (default case in the getter 0x78FB50, the per-id setter
 * 0x793814 and the SYS menu apply switch 0xF22E00, no conversion table; ids 0x26..0x2A
 * look free in the getter but have their own apply cases) are answered here: getter
 * switch 0x78FB50 -> mod_get_s, per-id setter 0x793814 -> mod_set_s. The
 * stock setter 0x79AC60 reloads bank 0 from the image before the per-id setter and
 * stores it back when that returns 1, so the bits are saved like any setting.
 * SYS MENU: the shooting menu root item 0x779754 gets a relocated child list with five
 * more rows {row id 0x90.., item}; item = {1, setting id, 7, 0, root, options}. The
 * SYS menu applies the option under the cursor live through the setter.
 * GUI MENU: layout 0x1429D44 (variants 0 and 1) gets a sixth page; its rows use the
 * unused shooting catalog entries 2, 3, 6, 9, 0xA (0x142BCC8 + 0x18 * idx: title,
 * icon, flags, list A = value in the row, list B = submenu rows; no other screen in the
 * shooting catalog namespace uses them), option counts 0x142B834 + 3 * idx, row value
 * from mod_menu_pos (hook 0x146EF68). Tab icons: table relocated with 32 words per
 * variant (stride instruction 0x1472B60) and page 6 = camera "6" (images 0x7EC..0x7EE). */
#include "fw.h"
#include "msg.h"

#define END_OPT 0x7FFFFFFEu
#define NA 0x7FFFFFFEu
#define CFG_A8 (SETTINGS_BANK0 + 0xA8)
#define CFG_6F (SETTINGS_BANK0 + 0x6F)

enum { SID_GRAIN = 0x198, SID_ZEBRA, SID_HLWARN, SID_HIST, SID_INTERVAL, SID_END };

static const u8 sid_max[SID_END - SID_GRAIN] = {2, 1, 1, 1, 7};

u32 mod_cfg_get(u32 id)
{
    u32 a8 = REG8(CFG_A8), b6f = REG8(CFG_6F), v;
    switch (id) {
    case SID_GRAIN:    v = (a8 >> 1) & 3; return v > 2 ? 0 : v;
    case SID_ZEBRA:    return (a8 >> 3) & 1;
    case SID_HLWARN:   return (a8 >> 4) & 1;
    case SID_HIST:     return (a8 >> 5) & 1;
    case SID_INTERVAL: return ((a8 >> 6) & 3) | (((b6f >> 6) & 1) << 2);
    }
    return 0;
}

/* Per-id setter (0x793814 semantics): r2 = bank. Only bank 0 holds mod settings;
 * returns 1 when bank 0 changed so that 0x79AC60 stores it into the settings image. */
u32 mod_cfg_set(u32 id, u32 value, u32 bank)
{
    if (bank != 0 || id < SID_GRAIN || id >= SID_END)
        return 0;
    if (value > sid_max[id - SID_GRAIN])
        value = 0;
    u32 a8 = REG8(CFG_A8), b6f = REG8(CFG_6F);
    switch (id) {
    case SID_GRAIN:    a8 = (a8 & ~0x06u) | (value << 1); break;
    case SID_ZEBRA:    a8 = (a8 & ~0x08u) | (value << 3); break;
    case SID_HLWARN:   a8 = (a8 & ~0x10u) | (value << 4); break;
    case SID_HIST:     a8 = (a8 & ~0x20u) | (value << 5); break;
    case SID_INTERVAL:
        a8 = (a8 & ~0xC0u) | ((value & 3) << 6);
        b6f = (b6f & ~0x40u) | (((value >> 2) & 1) << 6);
        break;
    }
    REG8(CFG_A8) = (u8)a8;
    REG8(CFG_6F) = (u8)b6f;
    return 1;
}

/* GUI row value (hook at 0x146EF68, shooting catalog index -> option position);
 * returns 0xFFFFFFFF for rows that are not ours. */
static const u8 page6_idx[5] = {2, 3, 6, 9, 0xA};

u32 mod_menu_pos(u32 idx)
{
    u32 k;
    for (k = 0; k < 5; k++)
        if (page6_idx[k] == idx)
            return mod_cfg_get(SID_GRAIN + k);
    return 0xFFFFFFFFu;
}

/* ---------------------------------------------------------------- SYS menu data */
static const u32 opt2[][2] = {{0, 0}, {1, 0}, {END_OPT, 0}};
static const u32 opt3[][2] = {{0, 0}, {1, 0}, {2, 0}, {END_OPT, 0}};
static const u32 opt8[][2] = {{0, 0}, {1, 0}, {2, 0}, {3, 0}, {4, 0}, {5, 0}, {6, 0},
                              {7, 0}, {END_OPT, 0}};

/* conversion tables {menu value, NA, stored value}, identity */
const u32 page6_conv2[][3] = {{0, NA, 0}, {1, NA, 1}, {0xFFFF, 0xFFFF, 0xFFFF}};
const u32 page6_conv3[][3] = {{0, NA, 0}, {1, NA, 1}, {2, NA, 2}, {0xFFFF, 0xFFFF, 0xFFFF}};
const u32 page6_conv8[][3] = {{0, NA, 0}, {1, NA, 1}, {2, NA, 2}, {3, NA, 3}, {4, NA, 4},
                              {5, NA, 5}, {6, NA, 6}, {7, NA, 7}, {0xFFFF, 0xFFFF, 0xFFFF}};

#define ROOT 0x00779754u
const u32 page6_items[5][6] = {
    {1, SID_GRAIN, 7, 0, ROOT, (u32)opt3},
    {1, SID_ZEBRA, 7, 0, ROOT, (u32)opt2},
    {1, SID_HLWARN, 7, 0, ROOT, (u32)opt2},
    {1, SID_HIST, 7, 0, ROOT, (u32)opt2},
    {1, SID_INTERVAL, 7, 0, ROOT, (u32)opt8},
};

/* stock children 0x775B0C (36 rows, GUI order) + ours; 0x779754 + 0x14 points here */
#define CH(r, i) {r, i}
const u32 page6_children[][2] = {
    CH(0x00, 0x77A964), CH(0x1A, 0x778D10), CH(0x1B, 0x7789BC), CH(0x07, 0x778814),
    CH(0x71, 0x779654), CH(0x02, 0x77A544), CH(0x03, 0x779294), CH(0x17, 0x77A6C4),
    CH(0x0D, 0x779D94), CH(0x01, 0x777574), CH(0x08, 0x77AF18), CH(0x09, 0x7799A4),
    CH(0x0A, 0x775EDC), CH(0x0C, 0x779CDC), CH(0x30, 0x77A5F4), CH(0x16, 0x7762CC),
    CH(0x15, 0x7784D4), CH(0x0F, 0x777B94), CH(0x43, 0x779164), CH(0x04, 0x7776DC),
    CH(0x05, 0x779A4C), CH(0x27, 0x779C94), CH(0x06, 0x77B9B0), CH(0x14, 0x77924C),
    CH(0x13, 0x776ADC), CH(0x24, 0x7776F4), CH(0x29, 0x779F3C), CH(0x2A, 0x7782BC),
    CH(0x23, 0x775AF4), CH(0x85, 0x778314), CH(0x21, 0x77B998), CH(0x81, 0x77998C),
    CH(0x74, 0x7780CC), CH(0x82, 0x7788F4), CH(0x83, 0x77625C), CH(0x84, 0x779A34),
    CH(0x90, (u32)page6_items[0]), CH(0x91, (u32)page6_items[1]),
    CH(0x92, (u32)page6_items[2]),
    /* CH(0x93, (u32)page6_items[3]): HISTOGRAM, hidden for the first flash (no raw data
     * source tested yet); the GUI layout skips catalog entry 9 to match. */
    CH(0x94, (u32)page6_items[4]),
    CH(END_OPT, 0),
};

/* ---------------------------------------------------------------- GUI menu data */
/* stock ON/OFF messages: 0x117 / 0x119 value (row), 0x118 / 0x11A submenu row */
const u32 page6_grain_a[] = {0x119, MSG_WEAK_VALUE, MSG_STRONG_VALUE};
const u32 page6_grain_b[] = {0x11A, MSG_WEAK_ROW, MSG_STRONG_ROW, 0};
const u32 page6_onoff_a[] = {0x119, 0x117};
const u32 page6_onoff_b[] = {0x11A, 0x118, 0};
const u32 page6_hist_a[] = {MSG_STD_VALUE, MSG_RAW_VALUE};
const u32 page6_hist_b[] = {MSG_STD_ROW, MSG_RAW_ROW, 0};
const u32 page6_iv_a[] = {0x119, MSG_IV1_VALUE, MSG_IV2_VALUE, MSG_IV3_VALUE,
                          MSG_IV4_VALUE, MSG_IV5_VALUE, MSG_IV6_VALUE, MSG_IV7_VALUE};
const u32 page6_iv_b[] = {0x11A, MSG_IV1_ROW, MSG_IV2_ROW, MSG_IV3_ROW, MSG_IV4_ROW,
                          MSG_IV5_ROW, MSG_IV6_ROW, MSG_IV7_ROW, 0};

/* tab icons, 32 words per variant (stock 0x142EBDC has 15: 5 pages x {selected,
 * normal, dimmed}); page 6 of each variant is that variant's page 5 tab with a "6"
 * (images 0x7EC..0x7F3, mod/icons.py build_tab6) */
#define I(x) (0xFF000000u | (x))
const u32 page6_tabs[3][32] = {
    {I(0x226), I(0x1F0), I(0x1F5), I(0x227), I(0x1F1), I(0x1F6), I(0x228), I(0x1F2),
     I(0x1F7), I(0x229), I(0x1F3), I(0x1F8), I(0x22A), I(0x1F4), I(0x1F9),
     I(0x7EC), I(0x7ED), I(0x7EE)},
    {I(0x221), I(0x1D9), I(0x1DE), I(0x222), I(0x1DA), I(0x1DF), I(0x223), I(0x1DB),
     I(0x1E0), I(0x224), I(0x1DC), I(0x1E1), I(0x225), I(0x1DD), I(0x1E2),
     I(0x7EF), I(0x7F0), I(0x7F1)},
    {I(0x22B), I(0x204), I(0x1DE), I(0x22C), I(0x205), I(0x1DF), I(0x22D), I(0x206),
     I(0x1E0), I(0x22E), I(0x207), I(0x1E1), I(0x22F), I(0x208), I(0x1E2),
     I(0x7F2), I(0x7F3), I(0x7F1)},
};
