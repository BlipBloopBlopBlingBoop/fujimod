/* X-Pro1 firmware 3.82: addresses and types used by the mod.
 * Every address here was mapped in the emulator (see STATUS.md, film simulation sections). */
#ifndef FW_H
#define FW_H

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef signed char s8;
typedef signed short s16;
typedef signed int s32;

#define REG32(a) (*(volatile u32 *)(a))
#define UNCACHED(p) ((void *)((u32)(p) | 0x40000000u))

/* Settings bank 0 (0x12A bytes, copy in bank 1 at +0x12A). Byte 0x66 low nibble =
 * film simulation (setting 0x3D), high nibble = setting 0xF3. */
#define SETTINGS_BANK0 0x009CAF04u
#define FILM_NIBBLE() (*(volatile u8 *)(SETTINGS_BANK0 + 0x66) & 0xF)

/* 0xF38780(u32 *code_field, u32 internal): stores the IPU colour code for an internal
 * film value (table 0xF396B0) at calc input +0xC4. Called only from 0xF38A0C. */
typedef void (*fw_colour_code_fn)(u32 *field, u32 internal);
#define fw_colour_code ((fw_colour_code_fn)0x00F38780u)

/* Calculators: (calc input, output struct). Output halfwords: +0x14..+0x24 3x3 matrix
 * (1/1024), +0x2A..+0x4E per-hue table (neutral 0x200), +0x5A..+0x90 28-point tone
 * curve (0..0x3FFF). */
typedef void (*fw_calc_fn)(void *in, void *out);
#define fw_calc_matrix ((fw_calc_fn)0x00F338F8u)
#define fw_calc_curve ((fw_calc_fn)0x00F32808u)

/* Rec module: 0x10C53A0(new params) copies the internal film value (+0x4C) into the
 * current parameter block 0x13A0974 and, only when it changed and colour processing is
 * enabled ([0x13A0A34] & 0x40), marks the colour parameters dirty ([0x13A0A2A] |= 0x80),
 * which makes the calculators run again. Called from 0x10C5EB4 in the parameter pass. */
typedef void (*fw_param_fn)(void *params);
#define fw_rec_film_param ((fw_param_fn)0x010C53A0u)
#define REC_FLAGS 0x013A0A28u
#define REG8(a) (*(volatile u8 *)(a))

#define OUT_MATRIX 0x14
#define OUT_CURVE 0x5A
#define CURVE_POINTS 28

#endif
