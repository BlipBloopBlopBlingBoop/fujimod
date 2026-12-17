# X-Pro1 3.82 firmware map (current state)

RAM addresses in the 3.82 image (also visible uncached at +0x40000000). ARM (A32,
ARMv7), little endian, frame pointers, no symbols. Details and history:
[RESEARCH_LOG.md](RESEARCH_LOG.md).

## Image and update file

| Item | Facts |
| --- | --- |
| RAM image | 0x16A0000 bytes. Loader 0x0 (reset 0x4000), section-0 0x40000, section-1 0xD0000, section-2 0x130000 (GUI vector art, GVFF records), section-3 0x510000 (font), section-4 0x774000, section-5 0xE0EC80, section-6 0x1420000 (GUI code, loaded on demand). |
| Update file | byte-inverted payload from 0x25C; version major/minor at 0x204/0x208; payload checksum at 0x20C; sections raw or "method 4" compressed (re-encoded by `tools/xp1build.py` inside one 16 KiB page so nothing else moves). The camera refuses an update with the installed version. |
| Section table block | NAND 0xE0000 loaded to 0x770000 before the kernel; 0x770400..0x774000 is zero and unused: the mod's resident code lives there. |
| Section-6 demand load | table at 0x7701A4: entries {id, start, size, 0, loaded, semaphore}; loader 0x863B28, progress 0x970F1C marks an entry loaded when progress passes start + size; a fault inside an entry waits on its semaphore, a fault in a gap is fatal. The mod widens entry 1 (word 0x7701C4) to cover its buffers at 0x14E35E0..0x1500000. |

## Input and timing

| Item | Facts |
| --- | --- |
| Key table | 0x85B834, 60 entries of 28 bytes (+0 key code, +4 flags, +8 group, +9 type, +0xC pin or ADC channel). |
| Key scan | cyclic handler 0x85A840 every 10 ms; events appended by 0x858EA0 to queue 0x9DE38C (count 0x9DE34C, release = code or 0x80); dispatcher 0x859D8C called at 0x85A8B0 (the mod hooks this call). Codes: OK 1, LEFT 4, RIGHT 5, S1 7, S2 8, DISP/BACK 0x1D, PLAY 0x1E, Q 0x2F. |
| Software timers | 0x40A8C1A4, 32 entries {active, remaining, reload, periodic, callback}, serviced every 2.5 ms by 0x81164C. AUTO POWER OFF: reload 48000 (2 min), callback 0xEE5228 posts message 0xA02. |
| SYS mode | word 0x9CC040 + 0x3470: 3 shooting, 4 playback; the next two words hold the previous modes. |

## Settings

| Item | Facts |
| --- | --- |
| Bank 0 | 0x9CAF04; bytes 0x10..0xCF load from and store to the settings image (0x40A8C844) as one raw block (0x793704 / 0x7935EC). Spare bits used by the mod: bank[0xA8] bits 1..7 and bank[0x6F] bits 6..7. |
| Accessors | getter 0x78FB50(id, bank, flag, mode); per-id setter 0x793814; setter 0x79AC60 reloads bank 0 first and stores it after; conversion tables {menu, NA, stored} at 0x78BA10 + 4 * id. Ids 0x198..0x19C are free everywhere. |
| Film simulation | setting 0x3D, low nibble of bank byte 0x66: 0 PROVIA, 1 ASTIA, 2 Velvia, 3/4/5 MONOCHROME +R/+Ye/+G, 6 MONOCHROME, 7 SEPIA, 11 PRO Neg. Std, 12 PRO Neg. Hi; free nibbles 8, 9, 10, 13, 14, 15. |

## Menus and GUI

| Item | Facts |
| --- | --- |
| SYS menu | current item [0x9CC040 + 0x5214], cursor +0x5218, count +0x566C; shooting root item 0x779754 (child list in GUI order); apply switch 0xF22E00. |
| GUI shooting catalog | 0x142BCC8, 0x18-byte entries {idx, title, badge image, flags, list A, list B}; unused entries 2, 3, 6, 9, 0xA, 0xB, 0x12, 0x13, 0x24..0x2C, 0x2E; option counts 0x142B834 + 3 * idx; layouts 0x1429D44 (pages and rows); row value 0x146EF68. |
| Messages | table pointer [0x1487A58], 8-byte entries; renderer bound 0x69E (raised by the mod for ids from 0x6A0). |
| Images | 0x20E190 + 12 * id {w, h, kind, z, pointer}; GVFF vector records in section-2. |

## Display

| Item | Facts |
| --- | --- |
| Display units | LCD 0xFFF27000, EVF 0xFFF23000: video layer +0x20 position, +0x24 size, +0x28 buffer; OSD layer +0x40/+0x44/+0x48 (OSD buffers 0x19FB100 / 0x1CFB100). Shadow copies pushed every frame by 0x88B398: channel n at 0xA436EC + n * 0x8A0, register +0x28 is shadow word 13. |
| Video descriptor | 0x13A1844, applied by 0x10CEBFC when +0x00 bit 2 is set: +0x34 width, +0x36 height, +0x3C pitch in pixels, +0x50 first shown pixel. Pixels are YC 4:2:2 groups {Y, Y, C, C}. Playback 640x426 at 0x25F4C00; live view 0x2420000 and 0x25F4C00. |
| Live view window | table 0x11D3D58, index chosen at 0x11D3898 (hooked for XPan). |
| Optical viewfinder frame | 0x1461BD0 -> 0xF78BF0 -> 0xFA2DBC; rectangles {left, top, cx, cy, right, bottom}, y up; aspect from [[0x121CB50 + 0x1E44] + 0x108]; M-mount focal length 0x1451038. |

## Capture and playback

| Item | Facts |
| --- | --- |
| Colour calculators | matrix 0xF338F8, curve 0xF32808 (3x3 matrix in 1/1024 at output +0x14, 28-point curve 0..0x3FFF at +0x5A); still call sites 0xF292DC / 0xF2930C, live view 0xF28CFC / 0xF28CCC. |
| JPEG encode | request 0xF579FC; start 0x8A64B4 (hooked for grain); DMA 0xFFF3F000 ch0 source / ch1 output; codec 0xFFF3C000 (start 0x81 encode, 0x89 decode). Main image buffer pitch 9824 for 4896 pixels. |
| Image sizes | image library 0x151A9F4..0x151AFBC (size codes, arrays moved by the mod for XPan codes 24..26). |
| EXIF | film code at ctx + 0x1570, table 0x1097F70; Software version string 0x8579E8 (fixed "Ver3.82" branch, last digit at 0x857A98). |
| Playback info | maker note parser 0x15057xx stores FilmMode (tag 0x1401) at info + 0x544; converter 0x1602EA4 maps FilmMode to a display index at [r5 + 0xC8] (0x000 0, 0x100 1, 0x110 2, 0x120 3, 0x130 4, 0x200 5, 0x500 6, 0x501 7, else -1), handed to GUI block [0x1209030] + 0x164. Forcing a known code shows its badge; where the badge is drawn per index was not found. |
| Playback commands | PB_HISTOGRAM 0x16, PB_HIGHLIGHT 0x1A (names at 0xEE48B8); app actions A_PLAY_HIGHLIGHT 135, A_PLAY_HISTGRAM 136 (names at 0x77ACB4). |

## Mod memory

| Region | Use |
| --- | --- |
| 0x770400..0x774000 | resident code and data (about 2.2 KB free in the 3.83 build). |
| 0x345A60..0x350000 | zero tail of section-2: GUI vector icons. |
| 0x14E35E0..0x1500000 | section-6 gap: run-time buffers only (grain tile, highlight mask, XPan arrays), used only after section-6 has loaded. |
