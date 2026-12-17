"""Given literal addresses that hold UI action/entry function pointers, report the UI
machine, table kind, index and the (state, event) cells that use them."""
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1uistm as S
for lit in [int(x, 16) for x in sys.argv[1:]]:
    best = None
    for i in range(90):
        t, a, e, w = S.tables(i)
        for nm, base in (('A', a), ('E', e)):
            d = lit - base
            if 0 <= d < 0x400 and (best is None or d < best[2]): best = (i, nm, d)
    i, nm, d = best; idx = d // 4
    cells = [(st, ev, nxt) for st, ev, act, f, nxt in S.cells(i, 40) if (nm == 'A' and act == idx)]
    print(hex(lit), 'machine', i, nm, 'idx', idx, 'w', S.tables(i)[3], 'cells', cells[:6])
