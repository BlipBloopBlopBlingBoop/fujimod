/* FILM SIMULATION menu with the new simulations.
 *
 * SYS side: the menu item descriptor 0x77A544 {1, setting 0x3D, 7, 0, 0x779754, options}
 * holds a pointer to 8-byte options {row of the setting 0x3D table, 0} ended by
 * 0x7FFFFFFE; the GUI takes the number of entries from it (0x77A558 is patched).
 * GUI side: the menu items 0x14299EC and 0x142BD88 (title 0x320) point to the list of
 * value icons (+0x10, stock 0x142AA4C) and list icons (+0x14, stock 0x1427320); the name
 * shown above the list is the list icon id + 2. Both lists are replaced (same order). */
#include "msg.h"
#include "film_tables.h"

#define END_OPT 0x7FFFFFFEu

/* order of later Fujifilm bodies */
const u32 film_menu_options[][2] = {
    {0, 0},  {1, 0},  {2, 0},  {11, 0}, {8, 0}, {7, 0}, {14, 0}, {13, 0},
    {12, 0}, {6, 0},  {4, 0},  {3, 0},  {5, 0}, {9, 0}, {END_OPT, 0},
};

const u32 film_menu_icons[] = {
    0x322, 0x325, 0x328, MSG_CC_ICON, 0x32B, 0x32E, MSG_CNEG_ICON, MSG_ETERNA_ICON,
    MSG_ACROS_ICON, 0x331, 0x338, 0x335, 0x33B, 0x33E,
};

const u32 film_menu_values[] = {
    0x323, 0x326, 0x329, MSG_CC_VALUE, 0x32C, 0x32F, MSG_CNEG_VALUE, MSG_ETERNA_VALUE,
    MSG_ACROS_VALUE, 0x332, 0x339, 0x336, 0x33C, 0x33F,
};

/* Name drawn above the list: stock 0x147C748 { if (pos > 9) skip; id = names[pos] } with
 * names at 0x1483C20 (10 entries, stock order), shared by the camera modes of the switch
 * at 0x147C644. The hook keeps that for every menu except the SYS item 0x77A544 (the
 * extended FILM SIMULATION list), recognised through the current SYS menu item
 * [0x9CC040 + 0x5214]. */
const u32 film_menu_names[] = {
    0x324, 0x327, 0x32A, MSG_CC_NAME, 0x32D, 0x330, MSG_CNEG_NAME, MSG_ETERNA_NAME,
    MSG_ACROS_NAME, 0x334, 0x33A, 0x337, 0x33D, 0x340,
};

#define SYS_CUR_ITEM (*(volatile u32 *)(0x009CC040u + 0x5214))
#define FILM_ITEM_MAIN 0x0077A544u
#define STOCK_FILM_NAMES ((const u32 *)0x01483C20u)

u32 mod_film_name(u32 pos)
{
    if (SYS_CUR_ITEM == FILM_ITEM_MAIN)
        return pos < sizeof(film_menu_names) / 4 ? film_menu_names[pos] : 0;
    return pos <= 9 ? STOCK_FILM_NAMES[pos] : 0;
}

/* Position of the current simulation in the extended list, from the setting nibble.
 * Replaces the stock "internal value -> position" byte tables (0x1474E7C / 0x1474E3C),
 * which cannot tell the new simulations apart (they share internal values 2 and 4). */
u32 mod_film_pos(void)
{
    u32 nib = FILM_NIBBLE(), i;
    extern const u32 film_conv_table[][3];
    for (i = 0; film_menu_options[i][0] != END_OPT; i++)
        if (film_conv_table[film_menu_options[i][0]][0] == nib)
            return i;
    return 0;
}


/* Q menu FILM SIMULATION cell: list of vector images indexed by the value index. Stock
 * list 0x1429C9C (STD 74C, V 74D, S 744, NH 749, NS 74A, B 748, BY 747, BR 746, BG 745,
 * SEPIA 74B), referenced from the cell tables at 0x142C55C (key 0x8000B) and 0x142F350
 * (key 0x80013). The new icons (mod/icons.py, data in the section-2 tail) take over
 * four scene-mode icon slots the X-Pro1 never shows (0x7DF cat, 0x7E0 dog, 0x7E3 sport,
 * 0x7EB stars; 80x48, no references anywhere in the firmware). */
#define IMG(n) (0xFF000000u | (n))
const u32 film_q_icons[] = {
    IMG(0x74C), IMG(0x74D), IMG(0x744), IMG(0x7DF), IMG(0x749), IMG(0x74A), IMG(0x7EB),
    IMG(0x7E3), IMG(0x7E0), IMG(0x748), IMG(0x747), IMG(0x746), IMG(0x745), IMG(0x74B),
};

/* Shooting info display (60 x 48 canisters, session 19): the stock table 0x1467668 has
 * no icon for the internal values the new simulations use (2, 4). */
#define INFO_FILM_ICONS ((const u32 *)0x1467668)
static const u32 film_info_icons[N_FILMS] = {IMG(0x7D8), IMG(0x7E8), IMG(0x7F5), IMG(0x7FC)};

u32 mod_info_film_icon(u32 internal)
{
    u32 nib = FILM_NIBBLE();
    int i;
    for (i = 0; i < N_FILMS; i++)
        if (film_nibble[i] == nib && film_internal[i] == internal)
            return film_info_icons[i];
    return INFO_FILM_ICONS[internal];
}
