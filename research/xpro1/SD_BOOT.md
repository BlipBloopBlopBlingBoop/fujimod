# Starting the X-Pro1 from an SD card

Starting firmware from a card without flashing would be the safe way to try the
mod on a camera. On the X-Pro1 it has not worked yet. This page records what is
known so the next person can continue.

## Button combination (evidence, not confirmed)

1. Fujifilm's X-Pro1 service manual (section 3-9): insert the SD BOOT card and
   switch on while pressing the Fn button and the command lever, no USB cable.
   Its SD BOOT card uses the file names FujiMod uses: `ffsys.bin`, `ffboot.bin`,
   `ffuser.bin`.
2. Firmware 3.82 key table: `KEY_FMODE` (Fn) is GPIO P0.10 and `KEY_CMDL_PUSH`
   (command dial press) is GPIO P0.11, both active low. The X-E1 2.71 has the same
   two keys on the same two pins.
3. Every EXR II body with a known combination in FujiMod's catalog uses that pin
   pair. The X-S1, which shares the boot ROM, is listed as shutter + Fn1, and its
   firmware has no key on P0.10 or P0.11, so the pins the ROM samples are not
   proven from firmware alone.

The 3.82 firmware contains no SD boot code at all (no `ffsys`, `ffboot` or
`ffuser` names), so the decision is made by the boot ROM (16 KiB at 0x80000000),
which is not available.

## Cards (built with FujiMod's `fujimod-sd-card`, commit 7738152)

| Card | Command | Contents |
| --- | --- | --- |
| Green LED test | `green-led xpro1-382 FPUPDATE.DAT DIR` | `ffsys.bin` (512 bytes, sha256 7661dadc...9c88: the update's ROM header with the hold-power bit set), `ffboot.bin` (372 bytes, sha256 bec0c226...0b96: drives GPIO port 15 pin 2 low and pin 0 high, then idles) |
| Stock 3.82 from SD | `sd-boot-v1-startup xpro1-382 FPUPDATE.DAT DIR` | `ffsys.bin`, `ffboot.bin` (860 bytes: loads `ffuser.bin` to 0x40000000, checks length at +0x17C and CRC32 at +0x180, jumps to 0), `ffuser.bin` (the RAM image with six edits: 0x44D4 lamp default, 0x46D0 / 0x46DC / 0x46F8 / 0x486C loads skipped, 0x770008 preloaded flag), the stock `FPUPDATE.DAT` |
| Mod 3.83 from SD | stock card + this folder | `ffuser.bin` = `work/build/ram.bin` + the same six edits; `ffboot.bin` = the stock card's with the new CRC32 (standard zlib CRC32) at +0x180; `ffsys.bin` and the stock `FPUPDATE.DAT` unchanged |

The emulator's boot recipe (`data/manifest.json`) is the same as the card's edits
minus the lamp word, so every emulator run already boots "preloaded" like a
card. `tools/sd_boot_check.py` boots the mod image over a stock internal flash and
confirms nothing is reloaded from flash at run time.

## Camera test, Dec 11, 2026

- Firmware 3.82 (DISP/BACK at power-on, no card).
- Green LED card on a card formatted in the camera; Fn held and command dial pressed
  while switching on: no lamp, screens dark, the camera "stays off".
- Stock startup card, same buttons: no lamp, no screen.

A normal start with these files on the card would show the screen, so the buttons
probably changed how the camera started, but the card start did not complete.

## What to try next

1. A card of 32 GB or less, formatted FAT32 (cards over 32 GB are formatted exFAT,
   which a 2011 boot ROM probably cannot read).
2. The same buttons with no card: dark as well, or a normal start?
3. After a dark start: does the power switch work, or is a battery pull needed? A
   held power rail would mean the ROM accepted `ffsys.bin`.
4. Release the buttons right after switching on instead of holding them.
5. The X-S1 pattern: shutter half-press + Fn while switching on.
6. If the lamp test runs but the lamp stays dark, the lamp pins may differ on this
   body; the stock startup card is the better signal because success shows on screen.

There is no tested way to recover an X-Pro1 with damaged internal firmware:
FujiMod refuses to build a recovery card for it.
