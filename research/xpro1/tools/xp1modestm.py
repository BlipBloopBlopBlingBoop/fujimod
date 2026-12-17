"""Mode state machines, engine 0x10DE4E4: T=[0x10F2EC8+4i], A=[0x10F313C+4i],
E=[0x10F1714+4i], w=u16[0x10F179C+2i] (states), event u16[0x13A3414+2i],
state u16[0x13A33D0+2i] (34 machines). Index = event * w + state (assumed as 0x972E88)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import struct, sys
IMG = open(xp1paths.RAM, 'rb').read()
u32 = lambda a: struct.unpack_from('<I', IMG, a)[0]
u16 = lambda a: struct.unpack_from('<H', IMG, a)[0]
NM = 34

def tables(i):
    return u32(0x10F2EC8 + 4 * i), u32(0x10F313C + 4 * i), u32(0x10F1714 + 4 * i), u16(0x10F179C + 2 * i)

def cells(i, nev=60):
    t, a, e, w = tables(i)
    if not (0x700000 < t < len(IMG) and w):
        return
    for ev in range(nev):
        for st in range(w):
            k = t + 2 * (ev * w + st)
            act, nxt = IMG[k], struct.unpack_from('b', IMG, k + 1)[0]
            yield st, ev, act, (u32(a + 4 * act) if act else 0), nxt

if __name__ == '__main__':
    i, act_id = int(sys.argv[1]), int(sys.argv[2])
    print('w', tables(i)[3], [(st, ev, hex(fn), nxt) for st, ev, act, fn, nxt in cells(i) if act == act_id][:12])
