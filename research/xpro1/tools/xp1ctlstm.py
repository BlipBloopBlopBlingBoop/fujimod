"""Third engine 0x10B0070 (4 machines): T=[0x10B339C+4i], A=[0x10B33AC+4i],
E=[0x10B33BC+4i], w=u16[0x10B290C+2i], event u16[0x128AF94+2i], state u16[0x128AF8C+2i].
Index = event*w + state (same pattern as 0x972E88)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import struct, sys
IMG = open(xp1paths.RAM, 'rb').read()
u32 = lambda a: struct.unpack_from('<I', IMG, a)[0]
u16 = lambda a: struct.unpack_from('<H', IMG, a)[0]
def tables(i):
    return u32(0x10B339C + 4 * i), u32(0x10B33AC + 4 * i), u32(0x10B33BC + 4 * i), u16(0x10B290C + 2 * i)
def cells(i, nev):
    t, a, e, w = tables(i)
    for ev in range(nev):
        for st in range(w):
            k = t + 2 * (ev * w + st)
            act, nxt = IMG[k], struct.unpack_from('b', IMG, k + 1)[0]
            yield st, ev, act, (u32(a + 4 * act) if act else 0), nxt
if __name__ == '__main__':
    print([(i, hex(tables(i)[0]), tables(i)[3]) for i in range(4)])
    tg = {int(x, 16) for x in sys.argv[1:]}
    print([(i, st, ev, act, hex(fn), nxt) for i in range(4) for st, ev, act, fn, nxt in cells(i, 64) if fn in tg][:10])
