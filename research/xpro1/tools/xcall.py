#!/usr/bin/env python3
"""Find ARM BL/BLX(imm) and B instructions that target an address.
usage: xcall.py ADDR [ADDR...]"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import sys
import numpy as np

IMG = open(xp1paths.RAM, "rb").read()
W = np.frombuffer(IMG[: len(IMG) // 4 * 4], dtype="<u4")
IDX = np.arange(len(W), dtype=np.int64)
OFF = ((W & 0x00FFFFFF).astype(np.int64) ^ 0x800000) - 0x800000   # signed imm24
TGT = IDX * 4 + 8 + OFF * 4
COND = W >> 28
KIND = (W >> 24) & 0xF


def callers(addr):
    hits = np.nonzero((TGT == addr) & (COND != 0xF) & ((KIND == 0xB) | (KIND == 0xA)))[0]
    return [(int(i) * 4, "bl" if KIND[i] == 0xB else "b") for i in hits]


if __name__ == "__main__":
    for a in sys.argv[1:]:
        t = int(a, 16)
        print(hex(t), [(hex(x), k) for x, k in callers(t)])
