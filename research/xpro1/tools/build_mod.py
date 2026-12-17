#!/usr/bin/env python3
"""Build and verify the X-Pro1 3.83 mod update (and the 3.84 back-to-stock update).

Run tools/prepare.py first. Steps (all outputs in research/xpro1/work/build/):
  1. generators: mod/looks.py, mod/messages.py and mod/icons.py write gen/film_tables.h,
     gen/msg_new.h and gen/icons_gvff.c from the reader's firmware data
  2. tools/xp1mod.py compiles mod/src with clang 18, links with ld.lld and turns
     mod/hooks.json into patches.json (with the stock bytes each patch expects)
  3. tools/xp1build.py builds FPUPDATE_mod.DAT (version 3.83) and verifies it: fresh
     rebuild equality, every section decoded again, payload checksum, untouched header
  4. the SHA-256 is compared with the 3.83 file this research produced

usage: build_mod.py [--back-to-stock] [--cross-check-tools PATH]"""
import argparse
import hashlib
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths  # noqa: E402

PY = sys.executable


def step(args, **kw):
    print("+", " ".join(str(a) for a in args))
    subprocess.run([str(a) for a in args], check=True, **kw)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--back-to-stock", action="store_true",
                    help="also build the unmodified firmware as version 3.84")
    ap.add_argument("--cross-check-tools", default=None,
                    help="checkout of EnglandLobster/fujifilm-firmware-tools for an independent "
                         "decode of the compressed sections")
    a = ap.parse_args()
    for need in (xp1paths.DAT, xp1paths.RAM, xp1paths.MESSAGES, xp1paths.FILMSIMS):
        if not need.exists():
            sys.exit("missing %s: run tools/prepare.py PATH/TO/FPUPDATE.DAT first" % need)
    gen, build, mod = xp1paths.GEN, xp1paths.BUILD, xp1paths.MOD
    gen.mkdir(parents=True, exist_ok=True)
    (build / "preview").mkdir(parents=True, exist_ok=True)

    step([PY, mod / "looks.py", "header", gen / "film_tables.h"])
    step([PY, mod / "messages.py", gen / "msg_new.h"])
    step([PY, mod / "icons.py", gen / "icons_gvff.c", build / "preview" / "icons.png"])
    step([PY, xp1paths.TOOLS / "xp1mod.py"])

    extra = ["--cross-check-tools", a.cross_check_tools] if a.cross_check_tools else []
    out = build / "FPUPDATE_mod.DAT"
    for cmd in ("build", "verify"):
        step([PY, xp1paths.TOOLS / "xp1build.py", cmd, xp1paths.DAT, build / "patches.json", out,
              "--minor", "0x83"] + extra)
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    print("3.83 mod:", out, "sha256", digest)
    print("same file as this research produced:", digest == xp1paths.MOD_383_SHA256)

    if a.back_to_stock:
        none = build / "patches_none.json"
        json.dump({"name": [], "patches": []}, open(none, "w"))
        back = build / "FPUPDATE_stock384.DAT"
        for cmd in ("build", "verify"):
            step([PY, xp1paths.TOOLS / "xp1build.py", cmd, xp1paths.DAT, none, back,
                  "--minor", "0x84"] + extra)
        print("3.84 back to stock:", back, "sha256", hashlib.sha256(back.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
