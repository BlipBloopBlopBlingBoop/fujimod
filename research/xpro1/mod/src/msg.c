/* Extended GUI message table: ids MSG_FIRST_NEW..MSG_MAX.
 *
 * Stock: [0x1487A58] -> table of 8-byte entries in the language resource (RAM 0x4F0000,
 * one NAND block per language), ids 1..0x69C static, 0x69D..0x69F dynamic slots (text in
 * RAM 0x345968.., accessors special-case them); 0x69E is the upper bound in every text
 * path. Layout fields (5 x u16 per id) come from section-2 0x130000 + id * 10.
 *
 * Only the accessors index the table ([0x1487A58] users: 0x148C2B0 lines, 0x148C2FC
 * width, 0x148C348 entry pointer for 0x148C378/0x148C400/0x148C450; the renderers only
 * test it for NULL), so new ids need no table copy: the accessors 0x148C0A0..0x148C450
 * and the text-kind helper 0x145ADB4 are hooked and answer new ids from the constant
 * tables in msg_new.h; every other id goes to the stock code unchanged (fw_msg_*
 * continuations in tramp.S run the displaced first instruction and jump back).
 * Upper-bound checks (movw #0x69E / #0x69D) in the text renderers are raised to MSG_MAX
 * (hooks.json). All of it runs from GUI code (section-6, core 0) and is resident. */
#include "msg.h"

static int is_new(u32 id) { return id - MSG_FIRST_NEW < NEW_MSG_COUNT; }
static const struct msg_entry *entry(u32 id) { return &new_msg_entries[id - MSG_FIRST_NEW]; }
static const struct msg_layout *layout(u32 id) { return &new_msg_layouts[id - MSG_FIRST_NEW]; }

/* Stock continuations (tramp.S). */
typedef s32 (*acc_fn)(u32);
extern char fw_msg_a0[], fw_msg_a1[], fw_msg_a2[], fw_msg_a3[], fw_msg_a4[], fw_msg_a5[],
    fw_msg_a6[], fw_msg_a8[], fw_msg_a9[], fw_msg_a10[];

s32 mod_msg_a0(u32 id) { return is_new(id) ? (s16)layout(id)->f[0] : ((acc_fn)fw_msg_a0)(id); }
s32 mod_msg_a1(u32 id) { return is_new(id) ? (s16)layout(id)->f[1] : ((acc_fn)fw_msg_a1)(id); }
s32 mod_msg_a2(u32 id) { return is_new(id) ? layout(id)->f[2] : ((acc_fn)fw_msg_a2)(id); }
s32 mod_msg_a3(u32 id) { return is_new(id) ? layout(id)->f[3] : ((acc_fn)fw_msg_a3)(id); }
s32 mod_msg_a4(u32 id) { return is_new(id) ? layout(id)->f[4] : ((acc_fn)fw_msg_a4)(id); }
s32 mod_msg_a5(u32 id) { return is_new(id) ? entry(id)->lines : ((acc_fn)fw_msg_a5)(id); }
s32 mod_msg_a6(u32 id) { return is_new(id) ? (s16)entry(id)->width : ((acc_fn)fw_msg_a6)(id); }

/* 0x148C378(id, line, u16 *hscale, u16 *vscale) */
void mod_msg_a8(u32 id, u32 line, u16 *h, u16 *v)
{
    if (is_new(id)) {
        const struct msg_line *l = &entry(id)->line[line];
        *h = l->hscale;
        *v = l->vscale;
        return;
    }
    ((void (*)(u32, u32, u16 *, u16 *))fw_msg_a8)(id, line, h, v);
}

/* 0x148C400(id, line, mode) -> alignment (only for mode 1) */
s32 mod_msg_a9(u32 id, u32 line, u32 mode)
{
    if (is_new(id))
        return mode == 1 ? (s16)entry(id)->line[line].align : 0;
    return ((s32 (*)(u32, u32, u32))fw_msg_a9)(id, line, mode);
}

/* 0x148C450(id, line) -> UTF-16 text */
const u16 *mod_msg_a10(u32 id, u32 line)
{
    if (is_new(id))
        return entry(id)->line[line].text;
    return ((const u16 *(*)(u32, u32))fw_msg_a10)(id, line);
}

/* 0x145ADB4(id, mode): stock treats every id above 0x69C as a vector-image resource. */
typedef u32 (*fn_r)(u32);
#define fw_text_width10 ((fn_r)0x014329F8u)
#define fw_text_metric ((fn_r)0x0145AD70u)
#define fw_image_metric ((fn_r)0x0145AD94u)
u32 mod_text_kind(u32 id, u32 mode)
{
    if (id > 0x69C && !is_new(id))
        return id + 0x1000000u > 0x880 ? 0 : fw_image_metric(id);
    if (mode == 1)
        return (u8)fw_text_width10(id);
    return fw_text_metric((u16)id);
}
