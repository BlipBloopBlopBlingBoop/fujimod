#!/usr/bin/env python3
"""reccont message state machines, engine 0x1069658(m, arg):
T=[0x103E6BC+4m] (2-byte cells: u8 action, s8 next), A=[0x103E668+4m],
E=[0x103CB90+4m], w=u16[0x103CEA8+2m] states, event u16[0x125D248+2m],
state u16[0x125D21C+2m]. Cell at T + 2*(event*w + state).
usage: xp1reccf.py M [nev] | xp1reccf.py find ACTION_ADDR"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import struct
import sys

IMG = open(xp1paths.RAM, 'rb').read()
u32 = lambda a: struct.unpack_from('<I', IMG, a)[0]
u16 = lambda a: struct.unpack_from('<H', IMG, a)[0]
NM = 21   # machine count (tables 0x103E668.. hold 21 pointers before 0x103E6BC)


def tables(m):
    return u32(0x103E6BC + 4 * m), u32(0x103E668 + 4 * m), u32(0x103CB90 + 4 * m), u16(0x103CEA8 + 2 * m)


def cell(m, state, event):
    t, a, e, w = tables(m)
    k = t + 2 * (event * w + state)
    act, nxt = IMG[k], struct.unpack_from('<b', IMG, k + 1)[0]
    return act, (u32(a + 4 * act) if act else 0), nxt, (u32(e + 4 * nxt) if nxt > 0 else 0)


if __name__ == '__main__':
    if sys.argv[1] == 'find':
        target = int(sys.argv[2], 16)
        for m in range(NM):
            t, a, e, w = tables(m)
            if not t or not w:
                continue
            for ev in range(120):
                for s in range(w):
                    try:
                        act, fn, nxt, efn = cell(m, s, ev)
                    except Exception:
                        break
                    if fn == target or efn == target:
                        print('m%d s%d ev%d a%d next %d' % (m, s, ev, act, nxt))
        sys.exit()
    m = int(sys.argv[1], 0)
    nev = int(sys.argv[2]) if len(sys.argv) > 2 else 40
    t, a, e, w = tables(m)
    print('reccf machine %d T=%#x A=%#x E=%#x w=%d' % (m, t, a, e, w))
    for ev in range(nev):
        row = []
        for s in range(w):
            act, fn, nxt, efn = cell(m, s, ev)
            if act or nxt:
                row.append('s%d:a%d(%x)->%d' % (s, act, fn, nxt) + ('(%x)' % efn if efn else ''))
        if row:
            print(' ev%d: %s' % (ev, ' '.join(row)))
