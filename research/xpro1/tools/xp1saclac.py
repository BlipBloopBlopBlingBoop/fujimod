"""saclac (task 35) state machine engine 0x10DE4E4: T=[0x10F2EC8+4m] (cells of 2 bytes:
action index, signed next), A=[0x10F313C+4m] (actions), E=[0x10F1714+4m] (entry fns),
w=u16[0x10F179C+2m], event u16[0x13A3414+2m], state u16[0x13A33D0+2m].
Cell at T + 2*(event*w + state). next > 0 calls E[next], next <= 0 stores state -next."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import struct, sys
IMG = open(xp1paths.RAM, 'rb').read()
u32 = lambda a: struct.unpack_from('<I', IMG, a)[0]
u16 = lambda a: struct.unpack_from('<H', IMG, a)[0]
def tables(m):
    return u32(0x10F2EC8 + 4 * m), u32(0x10F313C + 4 * m), u32(0x10F1714 + 4 * m), u16(0x10F179C + 2 * m)
def cell(m, state, event):
    t, a, e, w = tables(m)
    k = t + 2 * (event * w + state)
    act, nxt = IMG[k], struct.unpack_from('<b', IMG, k + 1)[0]
    return act, (u32(a + 4 * act) if act else 0), nxt, (u32(e + 4 * nxt) if nxt > 0 else 0)
if __name__ == '__main__':
    m = int(sys.argv[1], 0); states = [int(x) for x in sys.argv[2].split(',')] if len(sys.argv) > 2 else None
    nev = int(sys.argv[3]) if len(sys.argv) > 3 else 64
    t, a, e, w = tables(m)
    print('saclac machine %d T=%#x A=%#x E=%#x w=%d' % (m, t, a, e, w))
    for s in (states if states is not None else range(w)):
        cells = []
        for ev in range(nev):
            act, fa, nxt, fe = cell(m, s, ev)
            if act or nxt != 1:
                cells.append('e%d:%x/%d' % (ev, fa, nxt))
        print(' s%d:' % s, ' '.join(cells))
