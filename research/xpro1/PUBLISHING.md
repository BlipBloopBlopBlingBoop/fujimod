# Publishing this folder

The contribution branch is `contrib/xpro1-research` on the BlipBloopBlopBlingBoop
fork of `justjake/fujimod`. It adds only `research/xpro1/` and opens as a draft pull
request against `justjake/fujimod:main` (text: [PR-DRAFT.md](PR-DRAFT.md)).

## Before pushing a change

```sh
python3 research/xpro1/audit-public.py
python3 -m unittest discover -s research/xpro1 -p 'test_*.py'
git status --ignored research/xpro1      # work/ must show as ignored, never staged
```

The audit fails on anything generated from Fujifilm firmware (`icons_gvff.c`,
`msg_new.h`, `film_tables.h`, exported messages or film data, disassembly), binary
files, hex or byte arrays over 128 bytes in JSON, private paths, e-mail addresses
other than GitHub noreply ones, and recognized credentials. It is not a substitute
for reading the diff.

## What may be published

Our own code and notes: the emulator, the builders, the mod source, probes and
documentation, plus short facts needed to work with the firmware (addresses,
register layouts, the few stock bytes each patch checks before it is applied).

## What may not

The update file, RAM images, disassembly listings, memory captures, the camera's
texts, fonts, icons or film data, photographs, and any update file built from
them, including the 3.83 mod and the 3.84 back-to-stock files. Readers build those
themselves from their own `FPUPDATE.DAT`.

Fujifilm's download terms restrict reverse engineering, and Fujifilm published a
notice against modified firmware and modification tools on Dec 14, 2026. Laws on
interoperability research differ by country. This is not legal advice.
