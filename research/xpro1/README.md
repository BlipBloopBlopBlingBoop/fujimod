# X-Pro1 3.82 research and mod (emulator only)

This folder is a research handoff for the first-generation **Fujifilm X-Pro1**
(firmware 3.82, EXR Processor Pro). It contains a dual Cortex-R5 emulator that
boots the stock firmware, a checked builder for update files, the source of a
3.83 mod with new features, and the notes behind all of it.

**Status: verified in emulation only.** The mod has never run on a camera. One
attempt to start firmware from an SD card on a real X-Pro1 (Dec 11, 2026) did
not get past the boot ROM, and the camera was then sold, so the work stopped
there. See [VALIDATION.md](VALIDATION.md) and [SD_BOOT.md](SD_BOOT.md).

> Installing modified firmware can stop a camera from starting, and there is no
> tested way to recover an X-Pro1 from a failed update. Fujifilm warns against
> modified firmware and may refuse warranty repairs
> ([notice of Dec 14, 2026](https://fujifilm-x.com/global/news/important-notice-regarding-software-modification-tools/)).
> Nothing here was tested on hardware. Read [SD_BOOT.md](SD_BOOT.md) first.

## What the 3.83 mod adds (nothing removed)

| Feature | In emulation |
| --- | --- |
| Film simulations CLASSIC CHROME, ACROS, ETERNA, CLASSIC Neg. | In the FILM SIMULATION menu, the Q menu and the info display; applied to live view and stills; tagged in the maker note with the codes later bodies use. Looks are approximations built on the camera's own colour engine, not Fujifilm's recipes. |
| XPan 65:24 | IMAGE SIZE L, M and S 65:24 (4896x1808, 3456x1280, 2496x920), captured to JPEG; live view band on LCD and EVF; 65:24 bright frame and parallax frame in the optical viewfinder. |
| Shooting menu page 6 | GRAIN EFFECT, ZEBRA, HIGHLIGHT WARNING, INTERVAL TIMER, saved in spare bits of the camera's own settings block. |
| Grain effect | WEAK and STRONG luminance grain on the main JPEG. |
| Highlight warning | Clipped areas (any of R, G, B at 250 or more) blink in playback; the displayed image is restored byte for byte afterwards. |
| Zebra | Black diagonal stripes over clipped areas of the live view (drawing verified on synthetic frames only). |
| Interval timer | 2 s to 15 min; AUTO POWER OFF is held off while a sequence runs; any key stops it. |
| Version | EXIF Software and RAF header read Ver3.83. |

Not done: RAW histogram (hidden; needs raw sensor data), film badge in the
playback DETAIL view for the new simulations (blank), interval counter on screen.

## What is in this folder

- `tools/`: the emulator (`xp1boot.py`, `xp1vg.py`, `xp1input.py`, `xp1serve.py`,
  `xp1ask.py`), the update file builder and verifier (`xp1build.py`, `fflz.py`),
  the mod compiler driver (`xp1mod.py`), `prepare.py` and `build_mod.py`, and the
  analysis helpers used during the research (disassembly, cross references, state
  machine decoders, card tools).
- `mod/`: C and assembly source of the mod, `hooks.json` (every patch site with the
  stock bytes it expects), `link.ld`, and the generators `looks.py`,
  `messages.py`, `icons.py`.
- `probes/`: emulator scripts that reproduce each check in VALIDATION.md.
- `data/manifest.json`: the emulator's boot recipe (five loader edits, hashes).
- Notes: [FIRMWARE_MAP.md](FIRMWARE_MAP.md), [RESEARCH_LOG.md](RESEARCH_LOG.md),
  [SD_BOOT.md](SD_BOOT.md), [REPRODUCING.md](REPRODUCING.md),
  [VALIDATION.md](VALIDATION.md).

## What is deliberately not included

No Fujifilm firmware, update file, RAM image, disassembly listing, exported text,
font, icon, film data or memory capture, and no update file built from them.
Readers supply their own `FPUPDATE.DAT` (X-Pro1 3.82, checked by SHA-256), and
everything derived from it is generated into `work/`, which git ignores:
the RAM image, the camera's menu texts, the stock film matrices and curves, the
icons built from the camera's own vector artwork, and the built update files.
`audit-public.py` checks the folder before publication.

## Quick start

```sh
python3 research/xpro1/tools/prepare.py /path/to/FPUPDATE.DAT   # about 5 minutes
python3 research/xpro1/tools/build_mod.py --back-to-stock
```

The second step should print the SHA-256 of the 3.83 file this research produced
(`428320b2...`). Details, requirements and emulator use: [REPRODUCING.md](REPRODUCING.md).

## Related work

- The X10 electronic shutter research by the same author (branch
  `x10-electronic-shutter` on the BlipBloopBlopBlingBoop fork).
- FujiMod's `fujimod-sd-card` builds the SD boot cards described in SD_BOOT.md.

## License

GPL-2.0, like the rest of FujiMod (see [LICENSE](LICENSE)).
