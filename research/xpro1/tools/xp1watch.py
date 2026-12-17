#!/usr/bin/env python3
"""Run the boot emulator and log writes into a DRAM window (either alias).
usage: xp1watch.py RAM MANIFEST LO HI [--insns N] [--max K] [--nonzero]"""
import argparse, sys, struct
sys.path.insert(0, __file__.rsplit("/", 1)[0])
import xp1boot
from unicorn import UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_LR
ap = argparse.ArgumentParser(); ap.add_argument("image"); ap.add_argument("manifest")
ap.add_argument("lo", type=lambda s: int(s, 16)); ap.add_argument("hi", type=lambda s: int(s, 16))
ap.add_argument("--insns", type=int, default=40_000_000); ap.add_argument("--max", type=int, default=40)
ap.add_argument("--nonzero", action="store_true")
a = ap.parse_args()
m = xp1boot.Machine(a.image, a.manifest)
seen = []
for c in m.cores:
    def on_w(u, access, addr, size, value, d, c=c):
        if len(seen) < a.max and (value or not a.nonzero):
            seen.append((c.index, addr, size, value, u.reg_read(UC_ARM_REG_PC), u.reg_read(UC_ARM_REG_LR)))
    for base in (a.lo, a.lo + xp1boot.UNCACHED):
        c.uc.hook_add(UC_HOOK_MEM_WRITE, on_w, begin=base, end=base + (a.hi - a.lo) - 1)
m.run(a.insns, 1000)
print("final", hex(struct.unpack_from("<I", m.dram, a.lo & 0x0FFFFFFF)[0]))
for core, addr, size, value, pc, lr in seen:
    print(f"core{core} pc={pc:#x} lr={lr:#x} write {addr:#x} = {value:#x} ({size})")
