#!/usr/bin/env python3
"""Inspect the result of an emulated still capture (probe scripts/xp1shoot_probe.py).

usage: xp1photo.py SHOOT_PICKLE [OUT_PREFIX]

Rebuilds the SD card image from sd/card4g.img plus the camera's written sectors, lists
the files on it, saves every JPG as OUT_PREFIX_NAME.JPG, decodes it and prints the EXIF
camera tags and the Fujifilm maker-note tags that matter for the mod (FilmMode 0x1401,
Saturation/B&W 0x1003, Quality, Dynamic range ...), plus the colour parameters the
firmware computed for live view and for the still (last values at each call site)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import io
import os
import pickle
import shutil
import struct
import subprocess
import sys

CARD = str(xp1paths.WORK / "card4g.img")
PART_LBA = 8192
MN_NAMES = {0x1000: "Quality", 0x1001: "Sharpness", 0x1002: "WhiteBalance",
            0x1003: "Saturation", 0x1004: "Contrast", 0x1010: "FlashMode",
            0x1021: "FocusMode", 0x1031: "PictureMode", 0x1400: "DynamicRange",
            0x1401: "FilmMode", 0x1402: "DynamicRangeSetting", 0x1403: "DevelopmentDR",
            0x1047: "GrainEffect", 0x104D: "CropMode"}


def rebuild(overlay, path):
    subprocess.run(["cp", "--sparse=always", CARD, path], check=True)
    with open(path, "r+b") as f:
        for lba, data in sorted(overlay.items()):
            f.seek(lba * 512)
            f.write(data)


def makernote(mn):
    out = {}
    if mn[:8] != b"FUJIFILM":
        return out
    off = struct.unpack_from("<I", mn, 8)[0]
    n = struct.unpack_from("<H", mn, off)[0]
    for i in range(n):
        tag, typ, cnt, val = struct.unpack_from("<HHII", mn, off + 2 + 12 * i)
        size = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8}.get(typ, 1) * cnt
        raw = mn[val:val + size] if size > 4 else mn[off + 10 + 12 * i:off + 10 + 12 * i + size]
        if typ == 3:
            v = struct.unpack_from("<%dH" % cnt, raw)
        elif typ == 4:
            v = struct.unpack_from("<%dI" % cnt, raw)
        elif typ == 2:
            v = raw.rstrip(b"\0").decode("latin-1")
        else:
            v = raw.hex()
        out[tag] = v
    return out


def main():
    res = pickle.load(open(sys.argv[1], "rb"))
    prefix = sys.argv[2] if len(sys.argv) > 2 else str(xp1paths.WORK / "photo")
    print("capture end round", res["end_round"], "secs %.0f" % res["secs"],
          "sectors written", len(res["overlay"]), "halted", res["halted"])
    print("jpeg encodes", res["jpeg"])
    img = prefix + "_card.img"
    rebuild(res["overlay"], img)
    from pyfatfs.PyFatFS import PyFatFS
    from PIL import Image, ExifTags
    fs = PyFatFS(img, offset=PART_LBA * 512, read_only=True)
    for path, dirs, files in fs.walk():
        for x in files:
            full = path.rstrip("/") + "/" + x.name
            print("file", full, fs.getsize(full))
            if not full.upper().endswith(".JPG"):
                continue
            data = fs.readbytes(full)
            dst = "%s_%s" % (prefix, x.name)
            open(dst, "wb").write(data)
            im = Image.open(io.BytesIO(data))
            im.load()
            ex = im.getexif()
            e = ex.get_ifd(0x8769)
            print("  decoded", im.size, im.mode, "-> saved", dst)
            print("  ", ex.get(0x10F), ex.get(0x110), ex.get(0x131), "exposure",
                  e.get(0x829A), "ISO", e.get(0x8827))
            mn = makernote(e.get(0x927C, b""))
            print("   maker note:", ", ".join("%s=%s" % (MN_NAMES[k], mn[k])
                                             for k in MN_NAMES if k in mn))
    os.remove(img)
    last = {}
    for rnd, site, i, o, v in res["rec"]:
        last[site] = (rnd, i, o, v)
    for site in ("lv_matrix", "still_matrix", "lv_curve", "still_curve"):
        if site in last:
            rnd, i, o, v = last[site]
            print("%-12s r%d in %#x out %#x %s" % (site, rnd, i, o, v if "matrix" in site
                                                   else v[::3]))
    marks = [k for k in res["klog"] if "NOTICE" in k or "REPLY" in k or "A_REC" in k
             or "PROC_LIST" in k]
    print("milestones:", " | ".join(marks))


if __name__ == "__main__":
    main()
