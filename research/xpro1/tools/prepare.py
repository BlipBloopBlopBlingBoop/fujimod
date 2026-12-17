#!/usr/bin/env python3
"""Prepare the work folder from the reader's own X-Pro1 3.82 update file.

Everything this writes is derived from Fujifilm's firmware and stays in research/xpro1/work/
(ignored by git, never published):
  xpro1_382_ram.bin     RAM image: every firmware section decoded and placed at its address
  card4g.img            empty 4 GiB FAT32 SD card image for the emulator
  messages_en.json      the camera's English menu texts (probes/export_messages.py)
  filmsims_stock.json   stock film simulation matrices and tone curves, read from the
                        camera's own calculators in the emulator (probes/capture_stock_film.py)

usage: prepare.py PATH/TO/FPUPDATE.DAT [--insns N]
The update file is copied to work/FPUPDATE.DAT after its size and SHA-256 are checked.
Emulator part: about 5 minutes on one core."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths  # noqa: E402


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_probe(env, name):
    path = os.path.join(str(xp1paths.PROBES), name)
    exec(compile(open(path).read(), path, "exec"), env)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dat", help="the reader's own X-Pro1 3.82 FPUPDATE.DAT")
    ap.add_argument("--insns", type=int, default=3_000_000_000,
                    help="instructions to run before the menus are used (default 3e9)")
    a = ap.parse_args()
    work = xp1paths.WORK
    work.mkdir(parents=True, exist_ok=True)

    if os.path.getsize(a.dat) != xp1paths.DAT_SIZE or sha256(a.dat) != xp1paths.DAT_SHA256:
        sys.exit("not the X-Pro1 3.82 update file this research was done on "
                 "(expected %d bytes, sha256 %s)" % (xp1paths.DAT_SIZE, xp1paths.DAT_SHA256))
    if os.path.abspath(a.dat) != os.path.abspath(xp1paths.DAT):
        shutil.copyfile(a.dat, xp1paths.DAT)
    os.chmod(xp1paths.DAT, 0o444)
    print("update file OK:", xp1paths.DAT)

    import xp1serve
    manifest = json.load(open(xp1paths.MANIFEST))
    if not xp1paths.RAM.exists():
        xp1serve.ram_image_from_dat(str(xp1paths.DAT), str(xp1paths.RAM))
    ok = sha256(xp1paths.RAM) == manifest["ram_sha256"]
    print("RAM image", xp1paths.RAM, "matches the recorded hash:", ok)
    if not ok:
        sys.exit("RAM image differs from the one this research used")

    card = work / "card4g.img"
    if not card.exists():
        subprocess.run([sys.executable, str(xp1paths.TOOLS / "xp1mkcard.py"), str(card)], check=True)

    if xp1paths.MESSAGES.exists() and xp1paths.FILMSIMS.exists():
        print("emulator exports already present")
        return
    import xp1boot
    import xp1input
    import xp1vg
    t = time.time()
    m = xp1boot.Machine(str(xp1paths.RAM), str(xp1paths.MANIFEST), sd_image=str(card),
                        nand_dat=str(xp1paths.DAT), timer_prescale=True)
    m.dat_path = str(xp1paths.DAT)
    m.idle_skip = True
    m.run(a.insns, 1000)
    print("booted in %.0f s" % (time.time() - t))
    env = {"m": m, "xp1vg": xp1vg, "xp1boot": xp1boot, "PROBES": str(xp1paths.PROBES),
           "WORK": str(work), "TOOLS": str(xp1paths.TOOLS)}
    env.update(xp1input.helpers(m))
    run_probe(env, "setup_english.py")        # first-start language and date format
    run_probe(env, "export_messages.py")      # -> work/messages_en.json
    run_probe(env, "capture_stock_film.py")   # -> work/filmsims_stock.json
    print("exports written in %.0f s" % (time.time() - t))


if __name__ == "__main__":
    main()
