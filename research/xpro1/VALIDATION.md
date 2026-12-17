# Validation

Everything below ran in the emulator on the 3.83 build unless it says otherwise.
"Probe" names a script in `probes/`. Nothing was ever installed on a camera.

## Emulator baseline (stock 3.82)

- Boots to the shooting screen, runs the menus and Q menu, takes a picture end to
  end (S1/S2, RAW jobs, YC, resize, JPEG 160x120 / 320x240 / 4896x3264, EXIF and
  maker note) and plays it back. Stand-in: `permit.py` raises one UI permit the
  emulator does not produce on its own.
- The emulator's JPEG codec writes a flat grey image (there is no sensor), so
  image content checks use synthetic frames written into the display buffers.

## Mod features

| Check | Probe | Result |
| --- | --- | --- |
| XPan M capture | `check_xpan_capture.py` (XROW 10) | DSCF0001.JPG 3456x1280, EXIF Software "Digital Camera X-Pro1 Ver3.83" |
| XPan S capture | same, XROW 11 | DSCF0002.JPG 2496x920, Ver3.83 |
| XPan L capture | `select_xpan.py` + `tools/xp1shoot_probe.py` | 4896x1808 JPEG, EXIF PixelX/Y 4896/1808 |
| New film simulations in stills | `select_film_*.py` + capture | each look computed at the still call sites; maker note FilmMode 0x600 (CC), 0x700 (ETERNA), 0x800 (CLASSIC Neg.), ACROS as Saturation 0x500 |
| Page 6 menu | `check_page6.py` | rows GRAIN EFFECT, ZEBRA, HIGHLIGHT WARNING, INTERVAL TIMER; wrap from page 1 lands on INTERVAL; option 1 sets the interval bits in the settings bank and the saved settings image only |
| Highlight warning | `check_highlight_warning.py` | synthetic 640x426 frame: 3750 of 3750 expected cells flagged (white block, R-clipped block); a 240 grey block untouched; blink dark 250 ms, normal 350 ms |
| Highlight warning safety | `check_highlight_warning_safety.py` | new image while dark: 0 bytes changed by the mod; setting OFF while dark: restored byte for byte; leaving playback while dark: restored byte for byte |
| Zebra | `check_zebra.py` | 507 of 507 clipped 8x8 cells striped in one pass, 0 bytes changed outside them; follows the live view buffer when it changes |
| AUTO POWER OFF during an interval sequence | `check_auto_power_off.py` | the APO software timer stays at its reload value while a sequence runs, counts down again once stopped |
| Grain | (session notes, RESEARCH_LOG.md) | mid-grey frame, STRONG: luma sd 4.9 to 5.0 levels, mean -0.1 to -0.25, chroma untouched |
| Interval timer | (session notes) | 2 s: presses every 200 ticks, three frames in a row, a user half-press stops it |
| Playback DETAIL view | `check_playback_detail.py` | stock simulations show their badge; the four new ones show a blank badge (known gap, see FIRMWARE_MAP.md) |
| Mod over stock flash, SD boot style | `tools/sd_boot_check.py` | mod RAM image with a stock internal flash: boots to the first-start screen, every mod hook still in place afterwards |

## Builds

- `tools/build_mod.py` reproduces the 3.83 file byte for byte (SHA-256 `428320b2...`)
  from a fresh `prepare.py` run, and the verifier passes (200 patches; the 192-byte XPan record patch is split in two to keep JSON byte strings under 128 bytes).
- The 3.84 back-to-stock file differs from the stock update only at header byte 0x208.

## On a real camera (Dec 11, 2026)

- Camera on firmware 3.82.
- FujiMod green LED card, card formatted in the camera, Fn held and command dial
  pressed while switching on: no lamp, screens dark.
- Stock 3.82 startup card (same buttons): no lamp, no screen.
- The firmware itself has no SD boot code (no `ffsys`/`ffboot`/`ffuser` names), so
  this is decided by the boot ROM, which is not available. Untested before the
  camera was sold: card size and format (exFAT on cards over 32 GB), behaviour
  with the same buttons and no card, button release timing, and the X-S1 pattern
  (shutter half-press + Fn). See SD_BOOT.md.

## Not verified anywhere

- Zebra and highlight warning on real images (display range, chroma order).
- RAW histogram (not implemented; the menu row is hidden).
- Anything involving the real sensor, lens or flash.
