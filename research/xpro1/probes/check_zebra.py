# ZEBRA in live view: synthetic frame, stripes only over clipped cells
import numpy as np
exec(open(PROBES + '/aidlib.py').read())
exec(open(PROBES + '/menu_open.py').read())
press('BACK', hold=4_000_000, after=80_000_000); run(40_000_000)
buf, w, h, pitch = geo()
print('geo', hex(buf), w, h, pitch, 'mode', u32(0x9CC040 + 0x3470), 'shadow', hex(u32(0xA43FC0)))
A = [(96, 96, 304, 200, 255, 128, 128), (400, 248, 504, 352, 150, 100, 200), (400, 48, 504, 152, 240, 128, 128)]
fill(buf, w, h, pitch, A)
ref = np.frombuffer(bytes(m.dram[buf: buf + pitch * h]), np.uint8).copy()
setbit(0xA8, 3)                     # ZEBRA ON (setting 0x199)
for k in range(6): run(1_000_000)
cur = np.frombuffer(bytes(m.dram[buf: buf + pitch * h]), np.uint8)
diff = (cur != ref).reshape(h, pitch)[:, :w * 2]
ys, xs = np.nonzero(diff)
print('zebra cells', u32(SYMS['aid_stats'] + 12), 'changed bytes', diff.sum(), 'x range', xs.min() // 2, xs.max() // 2, 'y range', ys.min(), ys.max())
inside = lambda x, y: any(r[0] <= x < r[2] and r[1] <= y < r[3] for r in A[:2])
print('changes outside clipped areas:', sum(1 for y, x in zip(ys, xs) if not inside(x // 2, y)))
topng(buf, w, h, pitch, WORK + '/f237_zebra.png')
print('hl state in LV', u32(SYMS['hl_state']))
