/* Stock continuations for hooked functions: run the instruction that the hook branch
 * replaced, then continue in the original code. Called like the original function. */
    .syntax unified
    .arm
    .section .text.tramp, "ax", %progbits

    .macro STOCK_FP name, cont
    .global \name
    .type \name, %function
\name:
    str fp, [sp, #-4]!
    ldr pc, =\cont
    .endm

    STOCK_FP fw_msg_a0, 0x0148C0A4
    STOCK_FP fw_msg_a1, 0x0148C110
    STOCK_FP fw_msg_a2, 0x0148C17C
    STOCK_FP fw_msg_a3, 0x0148C1E4
    STOCK_FP fw_msg_a4, 0x0148C24C
    STOCK_FP fw_msg_a5, 0x0148C2B4
    STOCK_FP fw_msg_a6, 0x0148C300

    .global fw_msg_a8
    .type fw_msg_a8, %function
fw_msg_a8:
    push {r4, r5, r6, fp, lr}
    ldr pc, =0x0148C37C

    .global fw_msg_a9
    .type fw_msg_a9, %function
fw_msg_a9:
    push {r4, fp, lr}
    ldr pc, =0x0148C404

    .global fw_msg_a10
    .type fw_msg_a10, %function
fw_msg_a10:
    push {r4, fp, lr}
    ldr pc, =0x0148C454

    .ltorg
