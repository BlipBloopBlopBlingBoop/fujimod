"""Decode the start-up state machines (engine 0x972E88).
Per machine i: transitions T=[0x973E84+4i] (2 bytes: action id, next state; next<=0 means
'stay/store -next'), actions A=[0x973E0C+4i] (fn table), entry fns E=[0x973DD4+4i],
event width W=u16[0x974030+2i], live state u16[0xA7CD80+2i], last event u16[0xA7CD8C+2i]."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import struct

IMG = open(xp1paths.RAM, "rb").read()
u32 = lambda a: struct.unpack_from("<I", IMG, a)[0]
u16 = lambda a: struct.unpack_from("<H", IMG, a)[0]


def row(i, state, nev=10):
    t, a, e, w = u32(0x973E84 + 4 * i), u32(0x973E0C + 4 * i), u32(0x973DD4 + 4 * i), u16(0x974030 + 2 * i)
    out = []
    # Engine 0x972E88 indexes T[event * w + state] (w = number of states).
    for ev in range(nev):
        k = t + 2 * (ev * w + state)
        act, nxt = IMG[k], struct.unpack_from("b", IMG, k + 1)[0]
        fn = u32(a + 4 * act) if act else 0
        ent = u32(e + 4 * nxt) if nxt > 0 else 0
        out.append((ev, act, hex(fn), nxt, hex(ent)))
    return out


if __name__ == "__main__":
    import sys
    states = [int(x) for x in sys.argv[1].split(",")]
    for i, st in enumerate(states):
        print(f"SM{i} state {st}:", [r for r in row(i, st) if r[1] or r[3]])
