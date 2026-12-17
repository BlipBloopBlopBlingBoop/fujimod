#!/usr/bin/env python3
"""Run the boot emulator and stop the first time a watched function is called
with a bad pointer; print the recent block trail and the frame-pointer chain.

usage: xp1trace.py RAM MANIFEST FUNC_ADDR [--reg r0] [--insns N]
"""
import argparse
import collections
import struct
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import xp1boot  # noqa: E402
from unicorn import UC_HOOK_CODE, UC_HOOK_BLOCK  # noqa: E402
from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,  # noqa: E402
                               UC_ARM_REG_R3, UC_ARM_REG_LR, UC_ARM_REG_FP,
                               UC_ARM_REG_PC, UC_ARM_REG_SP)


def valid(a):
    return a < xp1boot.DRAM or xp1boot.UNCACHED <= a < xp1boot.UNCACHED + xp1boot.DRAM


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("manifest")
    ap.add_argument("func", type=lambda s: int(s, 16))
    ap.add_argument("--insns", type=int, default=40_000_000)
    args = ap.parse_args()
    m = xp1boot.Machine(args.image, args.manifest, release_core1=True)
    hit = []
    for core in m.cores:
        trail = collections.deque(maxlen=48)
        core.trail = trail

        def on_block(u, addr, size, data, trail=trail):
            trail.append(addr)

        def on_func(u, addr, size, data, core=core):
            r0 = u.reg_read(UC_ARM_REG_R0)
            if not valid(r0) and not hit:
                hit.append(core.index)
                regs = [u.reg_read(r) for r in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                                                 UC_ARM_REG_R3, UC_ARM_REG_LR, UC_ARM_REG_SP)]
                print(f"core{core.index}: call {addr:#x} r0={regs[0]:#x} r1={regs[1]:#x} "
                      f"r2={regs[2]:#x} r3={regs[3]:#x} lr={regs[4]:#x} sp={regs[5]:#x}")
                fp = u.reg_read(UC_ARM_REG_FP)
                chain = []
                for _ in range(12):
                    if not valid(fp) or fp == 0:
                        break
                    ret, prev = struct.unpack("<II", u.mem_read(fp - 4, 8))[0], \
                        struct.unpack("<I", u.mem_read(fp - 4, 4))[0]
                    saved_lr = struct.unpack("<I", u.mem_read(fp, 4))[0]
                    saved_fp = struct.unpack("<I", u.mem_read(fp - 4, 4))[0]
                    chain.append(saved_lr)
                    fp = saved_fp
                print("  frame chain (return addresses):", [hex(a) for a in chain])
                print("  recent blocks:", [hex(a) for a in trail])
                for c in m.cores:
                    c.uc.emu_stop()
                    c.halted = "trace stop"

        core.uc.hook_add(UC_HOOK_BLOCK, on_block)
        core.uc.hook_add(UC_HOOK_CODE, on_func, begin=args.func, end=args.func)
    m.run(args.insns, 20_000)
    if not hit:
        print("no bad call seen")


if __name__ == "__main__":
    main()
