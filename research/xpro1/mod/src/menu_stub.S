/* 0x147C748 (cmp r4, #9 / movw / movt / ldr r4, [names, r4]) -> b mod_film_name_stub.
 * r4 = list position in, name message id (0 = none) out; continues at 0x147C75C.
 * r0..r3 and lr are dead at this point (reloaded before their next use). */
    .syntax unified
    .arm
    .section .text.menu_stub, "ax", %progbits
    .global mod_film_name_stub
    .type mod_film_name_stub, %function
mod_film_name_stub:
    mov r0, r4
    bl mod_film_name
    mov r4, r0
    ldr pc, =0x0147C75C
    .ltorg

/* 0x146F3B8 / 0x146FD3C (cmp r3, #12 ... ldrb r0, [table, r3]) in the leaf functions
 * 0x146EF68 / 0x146FA10 (menu value index): r0 = mod_film_pos(), then the stock exit.
 * lr belongs to the leaf function and must survive. */
    .global mod_film_pos_s1
    .type mod_film_pos_s1, %function
mod_film_pos_s1:
    push {r3, lr}
    bl mod_film_pos
    pop {r3, lr}
    ldr pc, =0x0146FA04

    .global mod_film_pos_s2
    .type mod_film_pos_s2, %function
mod_film_pos_s2:
    push {r3, lr}
    bl mod_film_pos
    pop {r3, lr}
    ldr pc, =0x0146FE54
    .ltorg

/* Shooting info display film icon (session 19): 0x145F65C "ldr r0, [r3, r4, lsl #2]"
 * (table 0x1467668 indexed by the internal film value in r4) -> bl here. r0 = icon id. */
    .global mod_info_icon_stub
mod_info_icon_stub:
    push {r3, lr}
    mov r0, r4
    bl mod_info_film_icon
    pop {r3, pc}

/* IMAGE SIZE menu position (session 20): case 4 of the leaf 0x146EF68 (0x146F24C, stock
 * position = byte tables 0x1474AFC / 0x1474B00 / 0x1474C50 [size][aspect - 1], derived
 * aspect 0 = XPan falls to the default 0) -> b here; r0 = mod_size_pos(), stock exit. */
    .global mod_size_pos_s1
    .type mod_size_pos_s1, %function
mod_size_pos_s1:
    push {r3, lr}
    bl mod_size_pos
    pop {r3, lr}
    ldr pc, =0x0146FA04
    .ltorg

    @ xpan: live view window index (replaces "mov r5, #0" at 0x11D3898 in the
    @ LV manager 0x11D36A0). Stock sends both the 4:3 code (0x40003) and any
    @ unknown code to table entry 0. The 4:3 code is only used by XPan, so it
    @ keeps entry 0 (now masked to 65:24); other codes take entry 2, which is
    @ byte-identical to the stock entry 0. r2 = aspect code; r3 and flags are
    @ dead at 0x11D38B4.
    .global mod_lv_idx_s
    .type mod_lv_idx_s, %function
mod_lv_idx_s:
    movw r3, #3
    movt r3, #4
    cmp r2, r3
    moveq r5, #0
    movne r5, #2
    ldr pc, =0x011D38B4
    .ltorg

    @ xpan: exit of the bright frame calculator 0xFA2DBC (replaces
    @ "sub sp, fp, #0x20" at 0xFA4198, reached only after the output rectangles
    @ are written). r9 = mode, [fp, #-0xF0] = first rectangle, [fp, #4] = second.
    .global mod_frame_tail_s
    .type mod_frame_tail_s, %function
mod_frame_tail_s:
    push {r0, r1}
    ldr r0, [fp, #-0xF0]
    ldr r1, [fp, #4]
    mov r2, r9
    bl mod_frame_fix
    pop {r0, r1}
    sub sp, fp, #0x20
    pop {r4, r5, r6, r7, r8, r9, r10, fp, pc}

    @ page 6 (session 21): setting getter switch 0x78FB50 (replaces
    @ "push {r4, fp, lr}"); ids 0x198..0x19C are answered by mod_cfg_get.
    .global mod_get_s
    .type mod_get_s, %function
mod_get_s:
    sub ip, r0, #0x198
    cmp ip, #4
    bhi 1f
    push {r4, lr}
    bl mod_cfg_get
    pop {r4, pc}
1:  push {r4, fp, lr}
    ldr pc, =0x0078FB54
    .ltorg

    @ page 6: per-id setter 0x793814 (replaces "push {r4, r5, r6, r7, fp, lr}");
    @ ids 0x198..0x19C go to mod_cfg_set(id, value, bank).
    .global mod_set_s
    .type mod_set_s, %function
mod_set_s:
    sub ip, r0, #0x198
    cmp ip, #4
    bhi 1f
    push {r4, lr}
    bl mod_cfg_set
    pop {r4, pc}
1:  push {r4, r5, r6, r7, fp, lr}
    ldr pc, =0x00793818
    .ltorg

    @ page 6: GUI row value position 0x146EF68 (replaces "str fp, [sp, #-4]!");
    @ mod_menu_pos returns 0xFFFFFFFF for rows that are not ours.
    .global mod_pos_s
    .type mod_pos_s, %function
mod_pos_s:
    push {r0, r1, r2, r3, ip, lr}
    bl mod_menu_pos
    cmn r0, #1
    beq 1f
    add sp, sp, #4
    pop {r1, r2, r3, ip, pc}
1:  pop {r0, r1, r2, r3, ip, lr}
    str fp, [sp, #-4]!
    ldr pc, =0x0146EF6C
    .ltorg

    @ grain (session 21): JPEG codec start helper 0x8A64B4 (replaces
    @ "str fp, [sp, #-4]!"); mod_grain_dma reads the channel 0 DMA setup.
    .global mod_jpeg_start_s
    .type mod_jpeg_start_s, %function
mod_jpeg_start_s:
    push {r0, r1, r2, r3, ip, lr}
    bl mod_grain_dma
    pop {r0, r1, r2, r3, ip, lr}
    str fp, [sp, #-4]!
    ldr pc, =0x008A64B8
    .ltorg

    @ grain: copy r2 bytes (multiple of 32) from r1 to r0 in 8-word bursts
    .global grain_copy32
    .type grain_copy32, %function
grain_copy32:
    push {r4, r5, r6, r7, r8, r9, r10}
1:  ldm r1!, {r3, r4, r5, r6, r7, r8, r9, r10}
    stm r0!, {r3, r4, r5, r6, r7, r8, r9, r10}
    subs r2, r2, #32
    bgt 1b
    pop {r4, r5, r6, r7, r8, r9, r10}
    bx lr
