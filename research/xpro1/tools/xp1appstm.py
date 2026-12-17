"""Decode the shooting app's state machines (engine 0x10A8158): T=[0x10AC2B4+4i],
A=[0x10AC7D8+4i], E=[0x10AC810+4i], w=u16[0x10AC4F0+2i] (states), event u16[0x1280F2C+2i],
state u16[0x1280F48+2i]. Index = event * w + state; entry (act id, next signed)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import struct, sys
IMG = open(xp1paths.RAM, 'rb').read()
u32 = lambda a: struct.unpack_from('<I', IMG, a)[0]
u16 = lambda a: struct.unpack_from('<H', IMG, a)[0]
NM = 14

def tables(i):
    return u32(0x10AC2B4 + 4 * i), u32(0x10AC7D8 + 4 * i), u32(0x10AC810 + 4 * i), u16(0x10AC4F0 + 2 * i)

def find(targets, nev=40):
    out = []
    for i in range(NM):
        t, a, e, w = tables(i)
        if not (0x700000 < t < len(IMG) and w):
            continue
        for ev in range(nev):
            for st in range(w):
                k = t + 2 * (ev * w + st)
                act, nxt = IMG[k], struct.unpack_from('b', IMG, k + 1)[0]
                fn = u32(a + 4 * act) if act else 0
                ent = u32(e + 4 * nxt) if nxt > 0 else 0
                if fn in targets or ent in targets:
                    out.append((i, st, ev, hex(fn), nxt, hex(ent)))
    return out

if __name__ == '__main__':
    print([(i, hex(tables(i)[0]), tables(i)[3]) for i in range(NM)])
    print(find({int(x, 16) for x in sys.argv[1:]})[:20])
