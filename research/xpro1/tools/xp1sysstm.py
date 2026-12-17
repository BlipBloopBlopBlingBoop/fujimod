"""System UI engine 0xE0ED88: T=[0xED0038+4m], A=[0xED9FDC+4m], E=[0xEC8CA8+4m],
w=u16[0xEC4020+2m] (states), event u16[0x11F2A80+2m], state u16[0x11F2BB4+2m].
Cell at T + 4*(event*w + state) = (u16 action id, s16 next); the action's return value
is the engine's result; next > 0 calls E[next], next <= 0 stores state -next."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import struct, sys
IMG = open(xp1paths.RAM, 'rb').read()
u32 = lambda a: struct.unpack_from('<I', IMG, a)[0]
u16 = lambda a: struct.unpack_from('<H', IMG, a)[0]
def tables(m):
    return u32(0xED0038 + 4 * m), u32(0xED9FDC + 4 * m), u32(0xEC8CA8 + 4 * m), u16(0xEC4020 + 2 * m)
def cell(m, state, event):
    t, a, e, w = tables(m)
    k = t + 4 * (event * w + state)
    act, nxt = u16(k), struct.unpack_from('<h', IMG, k + 2)[0]
    return act, (u32(a + 4 * act) if act else 0), nxt, (u32(e + 4 * nxt) if nxt > 0 else 0)
if __name__ == '__main__':
    m = int(sys.argv[1], 0); nev = int(sys.argv[2]) if len(sys.argv) > 2 else 8
    t, a, e, w = tables(m)
    print('machine %#x T=%#x A=%#x E=%#x w=%d' % (m, t, a, e, w))
    for ev in range(nev):
        print(' ev%d:' % ev, ' '.join('s%d:%d/%x/%d/%x' % ((s,) + cell(m, s, ev)) for s in range(w)))
