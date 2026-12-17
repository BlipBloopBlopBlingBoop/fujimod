#!/usr/bin/env python3
"""Find ARM code that refers to an address: literal-pool words and movw/movt pairs
(cached or 0x40000000 uncached alias).  usage: xref.py ADDR [ADDR...]"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import struct
import sys
import numpy as np

IMG = open(xp1paths.RAM, "rb").read()
W = np.frombuffer(IMG[: len(IMG) // 4 * 4], dtype="<u4")
MOVW = (W & 0x0FF00000) == 0x03000000
MOVT = (W & 0x0FF00000) == 0x03400000
IMM = ((W >> 4) & 0xF000) | (W & 0xFFF)
RD = (W >> 12) & 0xF


def literal_refs(addr):
    return [int(i) * 4 for i in np.nonzero(W == addr)[0]]


def movw_movt_refs(addr, window=8):
    lo, hi = addr & 0xFFFF, addr >> 16
    out = []
    for i in np.nonzero(MOVW & (IMM == lo))[0]:
        rd = RD[i]
        for j in range(max(0, i - window), min(len(W), i + window + 1)):
            if MOVT[j] and IMM[j] == hi and RD[j] == rd:
                out.append(int(min(i, j)) * 4)
                break
    return out


def refs(addr):
    res = []
    for a in (addr, addr | 0x40000000):
        res += [("lit", r) for r in literal_refs(a)]
        res += [("movw", r) for r in movw_movt_refs(a)]
    return res


if __name__ == "__main__":
    for s in sys.argv[1:]:
        a = int(s, 16)
        print(hex(a), [(k, hex(r)) for k, r in refs(a)][:30])
