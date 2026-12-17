"""UI engine 0xFB8A00 (90 machines): T=[0x10002DC+4i], A=[0x1000480+4i], E=[0xFFEDC0+4i],
w=u16[0x1001C3C+2i] (states), event u16[0x1228810+2i], state u16[0x12288C4+2i].
Index = event*w + state. Machine 24: action 4 = 0xFE4D58 (mode request 4),
action 6 = 0xFE4D34 (mode request 5)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import struct, sys
IMG = open(xp1paths.RAM, 'rb').read()
u32 = lambda a: struct.unpack_from('<I', IMG, a)[0]
u16 = lambda a: struct.unpack_from('<H', IMG, a)[0]
def tables(i):
    return u32(0x10002DC + 4 * i), u32(0x1000480 + 4 * i), u32(0xFFEDC0 + 4 * i), u16(0x1001C3C + 2 * i)
def cells(i, nev):
    t, a, e, w = tables(i)
    for ev in range(nev):
        for st in range(w):
            k = t + 2 * (ev * w + st)
            act, nxt = IMG[k], struct.unpack_from('b', IMG, k + 1)[0]
            yield st, ev, act, (u32(a + 4 * act) if act else 0), nxt
if __name__ == '__main__':
    i = int(sys.argv[1]); acts = {int(x) for x in sys.argv[2:]}
    print('w', tables(i)[3], [(st, ev, act, hex(fn), nxt) for st, ev, act, fn, nxt in cells(i, 40) if act in acts][:12])
