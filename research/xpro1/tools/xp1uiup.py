"""Walk UI machine kick chains upward: dispatcher fn (event store at 0x1228810+2k then
0xFB8A00(k)), its callers, and which UI machine tables reference those callers."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import struct, sys, subprocess, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1uistm as S
L = open(xp1paths.WORK / 'disasm.txt').read().splitlines()
IMG = S.IMG
def fn_start(a):
    while (struct.unpack_from('<I', IMG, a)[0] & 0xFFFF0000) != 0xE92D0000: a -= 4
    return a
def owner(lit):
    best = None
    for i in range(90):
        t, a, e, w = S.tables(i)
        for nm, base in (('A', a), ('E', e)):
            d = lit - base
            if 0 <= d < 0x400 and (best is None or d < best[2]): best = (i, nm, d // 4)
    return best
def up(k):
    disp = set()
    for i, l in enumerate(L):
        if l.endswith('bl #0xfb8a00') and ('mov r0, #%s' % (hex(k) if k > 9 else k)) in [x[9:] for x in L[i - 3:i]]:
            disp.add(fn_start(int(l[:8], 16)))
    res = []
    for d in disp:
        callers = {fn_start(int(l[:8], 16)) for l in L if l.endswith('bl #0x%x' % d)}
        for c in callers:
            c2 = {fn_start(int(l[:8], 16)) for l in L if l.endswith('bl #0x%x' % c)} | {c}
            for f in c2:
                x = subprocess.run(['python3', '-I', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'xref.py'), '%x' % f], capture_output=True, text=True).stdout
                for lit in re.findall(r"'lit', '(0x[0-9a-f]+)'", x):
                    o = owner(int(lit, 16))
                    if o: res.append((hex(d), hex(f), o))
    return res
k = int(sys.argv[1])
for r in up(k)[:8]: print('m%d' % k, r)
