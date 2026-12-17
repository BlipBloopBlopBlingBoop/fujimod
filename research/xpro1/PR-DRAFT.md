# Research: X-Pro1 3.82 emulator, update builder and 3.83 mod (emulation only)

Adds `research/xpro1/`, a research handoff for the first-generation X-Pro1
(firmware 3.82, EXR Processor Pro). Nothing outside that folder changes.

## What it contains

- A Python/Unicorn dual Cortex-R5 emulator that boots stock 3.82 to the shooting
  screen, runs the menus and Q menu, takes a picture to a JPEG on an emulated SD
  card and plays it back. It is a research tool and does not follow FujiMod's
  program-independent emulation rules (it uses firmware addresses and one UI
  permit stand-in), so it lives here rather than in `crates/emulator`.
- `xp1build.py`: builds and verifies update files (re-encodes method-4 pages in
  place, checks a fresh rebuild, every section's decode, checksum and header) using
  FujiMod's `xpro1-382` recipe from `catalog/recovery/recipes.generated.json`.
- The 3.83 mod source: CLASSIC CHROME, ACROS, ETERNA and CLASSIC Neg. film
  simulations, XPan 65:24 (L/M/S, live view band, OVF bright frames), a sixth
  shooting menu page with grain, zebra, highlight warning and an interval timer,
  and Ver3.83 in EXIF.
- Notes: firmware map, research log, SD boot findings, validation table.

## Status

Verified in emulation only. One SD boot attempt on a real X-Pro1 (FujiMod green
LED card and stock startup card, Fn + command dial) stayed dark, and the camera
was then sold. SD_BOOT.md lists what to try next. RAW histogram is not
implemented; the playback DETAIL view shows a blank film badge for the new
simulations.

## No Fujifilm material

No update file, RAM image, disassembly, texts, fonts, icons, film data, photos or
built update files. Readers supply their own 3.82 `FPUPDATE.DAT` (checked by
SHA-256); `tools/prepare.py` and `tools/build_mod.py` regenerate everything else
locally, and the build reproduces the original 3.83 file byte for byte.

## Checks

```sh
python3 research/xpro1/audit-public.py
python3 -m unittest discover -s research/xpro1 -p 'test_*.py'
```
