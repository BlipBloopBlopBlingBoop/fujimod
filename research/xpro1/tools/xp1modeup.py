"""For mode machine k: dispatcher sites (event store at 0x13A3414+2k then 0x10DE4E4(k)),
the message codes they compare, and which machine tables (A/E) reference their callers."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import struct, sys, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1modestm as S
L = open(xp1paths.WORK / 'disasm.txt').read().splitlines()
IMG = S.IMG
def fn_start(a):
    while (struct.unpack_from('<I', IMG, a)[0] & 0xFFFF0000) != 0xE92D0000: a -= 4
    return a
def where(lit):
    best = None
    for i in range(S.NM):
        t, a, e, w = S.tables(i)
        for nm, base in (('A', a), ('E', e)):
            d = lit - base
            if 0 <= d < 0x400 and (best is None or d < best[2]): best = (i, nm, d // 4)
    return best
k = int(sys.argv[1]); off = ('#%d]' % (2 * k)) if 2 * k < 10 else ('#%s]' % hex(2 * k))
sites = set()
for i, l in enumerate(L):
    if l.endswith('bl #0x10de4e4'):
        ctx = [x[9:] for x in L[i - 6:i]]
        if ('mov r0, #%d' % k) in ctx[-3:] and any(c.startswith('strh') and (c.endswith(off) or (k == 0 and c.endswith('[r3]'))) for c in ctx):
            sites.add(fn_start(int(l[:8], 16)))
for f in sorted(sites):
    callers = [int(l[:8], 16) for l in L if l.endswith('bl #0x%x' % f)]
    refs = []
    for c in callers[:6]:
        cf = fn_start(c)
        x = subprocess.run(['python3', '-I', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'xref.py'), '%x' % cf], capture_output=True, text=True).stdout
        lits = [int(v, 16) for v in __import__('re').findall(r"'lit', '(0x[0-9a-f]+)'", x)]
        refs.append((hex(cf), [(hex(t), where(t)) for t in lits][:3]))
    print('dispatcher', hex(f), 'callers', refs)
