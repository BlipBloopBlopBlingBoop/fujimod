#!/usr/bin/env python3
"""Make an empty SD card image for the emulator: 4 GiB sparse file, MBR with one FAT32
(LBA) partition at sector 8192, formatted with pyfatfs (pip install pyfatfs).

usage: xp1mkcard.py [OUT] (default work/card4g.img)"""
import os
import struct
import sys

from pyfatfs.PyFat import PyFat

SECT = 512
TOTAL = 4 * 1024 * 1024 * 1024 // SECT
PSTART = 8192


def main():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import xp1paths
    card = sys.argv[1] if len(sys.argv) > 1 else str(xp1paths.WORK / "card4g.img")
    os.makedirs(os.path.dirname(card), exist_ok=True)
    psize = (TOTAL - PSTART) * SECT
    part = card + ".part"
    with open(part, "wb") as f:
        f.truncate(psize)
    pf = PyFat()
    pf.mkfs(part, PyFat.FAT_TYPE_FAT32, size=psize, label="XPRO1EMU")
    pf.close()
    with open(card, "wb") as f:
        f.truncate(TOTAL * SECT)
        mbr = bytearray(512)
        mbr[446:462] = struct.pack("<B3sB3sII", 0x00, b"\xfe\xff\xff", 0x0C, b"\xfe\xff\xff",
                                   PSTART, TOTAL - PSTART)
        mbr[510:512] = b"\x55\xaa"
        f.write(mbr)
        with open(part, "rb") as p:
            off, chunk = 0, 1 << 20
            while True:
                b = p.read(chunk)
                if not b:
                    break
                if any(b):
                    f.seek(PSTART * SECT + off)
                    f.write(b)
                off += len(b)
    os.remove(part)
    print("wrote", card)


if __name__ == "__main__":
    main()
