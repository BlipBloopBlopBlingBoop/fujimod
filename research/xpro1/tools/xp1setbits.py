#!/usr/bin/env python3
"""Map which bytes/bits of the camera settings bank (0x9CAF04 + 0x12A * bank, used by
the setting accessor 0x78FB50, a switch over ids 1..0x1F7) are read or written by the
accessor's cases. Prints fully unused bytes and partially used bytes with free bits."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import collections
import re

import capstone

IMG = open(xp1paths.RAM, 'rb').read()
SIZE = 0x12A


def scan(lo=0x78FB50, hi=0x793048):
    md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_ARM)
    md.skipdata = True
    ins = list(md.disasm(IMG[lo:hi], lo))
    used = collections.defaultdict(set)
    pat = re.compile(r'(ldrb|strb|ldrh|strh|ldr|str)\w* (r\d+|ip|lr|sb|sl|fp), '
                     r'\[(r\d+|ip|sb|sl|fp), #(0x[0-9a-f]+|\d+)\]$')
    for idx, i in enumerate(ins):
        m = pat.match(i.mnemonic + ' ' + i.op_str)
        if not m:
            continue
        off = int(m.group(4), 0)
        if off >= SIZE:
            continue
        width = {'ldrb': 1, 'strb': 1, 'ldrh': 2, 'strh': 2, 'ldr': 4, 'str': 4}[m.group(1)]
        bits = None
        for j in ins[idx + 1:idx + 4]:
            s = j.mnemonic + ' ' + j.op_str
            mm = re.match(r'(ubfx|sbfx|bfi)\w* \S+, \S+, #(0x[0-9a-f]+|\d+), #(0x[0-9a-f]+|\d+)', s)
            if mm:
                b0, n = int(mm.group(2), 0), int(mm.group(3), 0)
                bits = set(range(b0, b0 + n))
                break
            mm = re.match(r'(and|tst|orr|bic)\w* \S+, (\S+, )?#(0x[0-9a-f]+|\d+)$', s)
            if mm:
                v = int(mm.group(3), 0)
                bits = {b for b in range(32) if v >> b & 1}
                break
        if bits is None:
            bits = set(range(8 * width))
        for b in bits:
            if b < 8 * width:
                used[off + b // 8].add(b % 8)
    return used


if __name__ == '__main__':
    used = scan()
    free = [o for o in range(SIZE) if o not in used]
    partial = [(hex(o), sorted(set(range(8)) - used[o])) for o in range(SIZE)
               if o in used and len(used[o]) < 8]
    print('unused bytes (%d):' % len(free), ' '.join('%#x' % o for o in free))
    print('partially used (%d):' % len(partial), partial)
