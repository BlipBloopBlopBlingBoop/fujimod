# Reproducing the X-Pro1 research

All commands run from the root of a FujiMod checkout. Nothing here talks to a
camera.

## Requirements

- Python 3.11 or newer with `unicorn` (2.x), `capstone`, `numpy`, `scipy`,
  `pillow` and `pyfatfs`.
- LLVM 18: `clang`, `ld.lld`, `llvm-nm`, `llvm-objcopy` (versioned names such as
  `llvm-nm-18` are found too). Another LLVM version builds a working mod but not
  a byte-identical file.
- Your own X-Pro1 3.82 update, `FPUPDATE.DAT`: 38,274,200 bytes, SHA-256
  `709e26f6dd77e922660010628fb20937b269be871b188b8810eb2cb4d5d33236` (FujiMod
  catalog id `xpro1-382`). It is not distributed here.
- Optional: a checkout of
  [EnglandLobster/fujifilm-firmware-tools](https://github.com/EnglandLobster/fujifilm-firmware-tools)
  for an independent decode of every compressed section during verification.

## 1. Prepare the work folder

```sh
python3 research/xpro1/tools/prepare.py /path/to/FPUPDATE.DAT
```

This checks the update file, copies it to `research/xpro1/work/`, decodes the RAM
image (its hash must match `data/manifest.json`), makes an empty 4 GiB SD card
image, then boots the emulator (about 3 billion instructions, a few minutes) and
runs three probes: `setup_english.py` (first-start language and date format),
`export_messages.py` (the camera's English menu texts) and
`capture_stock_film.py` (stock film matrices and tone curves, read from the
camera's own calculators). Everything lands in `work/`, which git ignores.

## 2. Build and verify the mod

```sh
python3 research/xpro1/tools/build_mod.py --back-to-stock [--cross-check-tools PATH]
```

The generators write `work/build/gen/` (film tables, new menu messages, icons
built from the camera's own vector artwork), `xp1mod.py` compiles and links the
mod and turns `mod/hooks.json` into `work/build/patches.json`, and `xp1build.py`
builds `work/build/FPUPDATE_mod.DAT` (version 3.83) and verifies it:

- a second build from the same patch list is byte-identical;
- every section decodes back to the stock image plus exactly the declared patches;
- payload checksum and header (version and checksum fields only) are right;
- with `--cross-check-tools`, a third-party decoder agrees on every compressed section.

Expected SHA-256 with LLVM 18.1.3 on Linux x86-64:

| File | SHA-256 |
| --- | --- |
| 3.83 mod | `428320b21ad540d669a89748b7d19bf5a2ca756738db87cd8bc1f5a2af38ac52` |
| 3.84 back to stock | `bcb280fe3238a67f4ce69cab4eea72039e5da2866045dc5c1dbd03ae92a1d874` |

The 3.84 file is the stock firmware with only the version byte raised, because
the camera refuses an update with the version it already has. The mod changes
NAND blocks 0x7, 0x8, 0xB, 0xC, 0x11, 0x15, 0x17, 0x19, 0x1B, 0x1C, 0x22 to 0x26,
0x2A, 0x6B and 0x74 and never blocks 0x57 to 0x59 (factory adjustment data and
settings).

## 3. Run the emulator

The server boots once and then runs probe scripts against that state, each in a
forked child (a cheap snapshot):

```sh
python3 research/xpro1/tools/xp1serve.py 3000000000 --dir /tmp/xp1req \
    --sd research/xpro1/work/card4g.img --dat research/xpro1/work/build/FPUPDATE_mod.DAT
# wait for /tmp/xp1req/READY, then once:
cp research/xpro1/probes/setup_english.py /tmp/setup.commit.py
python3 research/xpro1/tools/xp1ask.py --dir /tmp/xp1req /tmp/setup.commit.py
python3 research/xpro1/tools/xp1ask.py --dir /tmp/xp1req research/xpro1/probes/check_page6.py
```

Probes see `m` (the machine), `press`, `run`, `shot` (OSD screenshot), and the
folders `PROBES`, `WORK` and `TOOLS`. A file named `*.commit.py` advances the
server's shared state; other requests run in a throwaway child. `--dat` with the
stock file boots stock firmware. Without `--dat` the stock RAM image is used.

Timing: `run(n)` executes n instructions per core; 1,000 instructions are one
emulator round and about 400 rounds are one 10 ms key-scan tick.

## 4. Checks

Each line of [VALIDATION.md](VALIDATION.md) names the probe that reproduces it.
Captures need `permit.py` (executed by `tools/xp1shoot_probe.py`), a stand-in for
a UI permit the emulator does not raise by itself. Photos come back from the SD
overlay with `tools/xp1photo.py work/shoot_*.pkl work/photo`.

## Tests

```sh
python3 research/xpro1/audit-public.py
python3 -m unittest discover -s research/xpro1 -p 'test_*.py'
```

Both run without any Fujifilm file.
