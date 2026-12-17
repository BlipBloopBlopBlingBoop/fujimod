#!/usr/bin/env python3
"""Rec framework (reccont) state machines, engine 0x1074E98(m, arg, x):
T=[0x106A93C+4m] (2-byte cells: u8 action, s8 next), A=[0x106AC5C+4m],
E=[0x1069734+4m], w=u16[0x1069890+2m] states, event u16[0x127AA44+2m],
state u16[0x127A504 + 2*(7*u16[0x127AA52] + m)] (7 machines per context).
Cell at T + 2*(event*w + state). next > 0 calls E[next], next <= 0 sets state -next.
The message decoder 0x106AC78 maps rec messages (and process-list notices 0x9B00, id
at [0x125D598+0x1C]) to event numbers for machine 6.
usage: xp1recstm.py M [nev]"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import struct
import sys

IMG = open(xp1paths.RAM, 'rb').read()
u32 = lambda a: struct.unpack_from('<I', IMG, a)[0]
u16 = lambda a: struct.unpack_from('<H', IMG, a)[0]


def tables(m):
    return u32(0x106A93C + 4 * m), u32(0x106AC5C + 4 * m), u32(0x1069734 + 4 * m), u16(0x1069890 + 2 * m)


def cell(m, state, event):
    t, a, e, w = tables(m)
    k = t + 2 * (event * w + state)
    act, nxt = IMG[k], struct.unpack_from('<b', IMG, k + 1)[0]
    return act, (u32(a + 4 * act) if act else 0), nxt, (u32(e + 4 * nxt) if nxt > 0 else 0)


if __name__ == '__main__':
    m = int(sys.argv[1], 0)
    nev = int(sys.argv[2]) if len(sys.argv) > 2 else 40
    t, a, e, w = tables(m)
    print('rec machine %d T=%#x A=%#x E=%#x w=%d' % (m, t, a, e, w))
    for ev in range(nev):
        row = []
        for s in range(w):
            act, fn, nxt, efn = cell(m, s, ev)
            if act or nxt:
                row.append('s%d:a%d(%x)->%d' % (s, act, fn, nxt) + ('(%x)' % efn if efn else ''))
        if row:
            print(' ev%d: %s' % (ev, ' '.join(row)))
