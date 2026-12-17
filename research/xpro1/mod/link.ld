/* X-Pro1 mod memory map (see scripts/xp1mod.py and STATUS.md).
 * RES: RAM 0x770400..0x774000, loaded by the boot loader with the section table block
 *      (NAND 0xE0000, one 128 KiB block to RAM 0x770000) before the kernel starts; the
 *      kernel decompresses section-4 from 0x774000. Nothing else uses this range.
 * S2:  RAM 0x345A60..0x350000, the zero tail of section-2's 17-block NAND allocation; the
 *      flashloader loads it with section-2 (GUI resources). GUI-only constant data
 *      (vector icons) lives here.
 * S6:  section-6 gap after part 0x41 (0x14E35E0..0x1500000), zero in the update file and
 *      only written at run time (NOLOAD). Demand entry 1 is widened to 0x40000 (hooks.json,
 *      word 0x7701C4) so that an
 *      access before section-6 has loaded waits instead of faulting. */
MEMORY {
  RES (rwx) : ORIGIN = 0x00770400, LENGTH = 0x3C00
  S2 (r)    : ORIGIN = 0x00345A60, LENGTH = 0xA5A0
  S6 (rw)   : ORIGIN = 0x014E35E0, LENGTH = 0x1CA20
}
SECTIONS {
  .text : { KEEP(*(.text.entry)) *(.text .text.*) } > RES
  .rodata : { *(.rodata .rodata.*) } > RES
  .data : { *(.data .data.*) } > RES
  .s2data : { . = ALIGN(4); *(.s2data .s2data.*) . = ALIGN(4); __s2_end = .; } > S2
  .bss (NOLOAD) : { . = ALIGN(4); *(.bss .bss.* COMMON) . = ALIGN(4); __res_end = .; } > RES
  .s6bss (NOLOAD) : { . = ALIGN(16); *(.s6bss .s6bss.*) . = ALIGN(4); __s6_end = .; } > S6
  /DISCARD/ : { *(.ARM.exidx*) *(.ARM.attributes) *(.comment) }
}
