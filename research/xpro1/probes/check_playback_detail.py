# Classic Chrome capture, playback detail view (4th DISP mode), and who reads image buffers there
import struct, collections
from unicorn import UC_HOOK_MEM_READ
from unicorn.arm_const import UC_ARM_REG_PC
exec(open(PROBES + '/menu_open.py').read())
press('BACK', hold=4_000_000, after=80_000_000); run(40_000_000)
exec(open(PROBES + '/select_film_cc.py').read())
SHOOT_OUT = WORK + '/shoot_cc.pkl'; SHOOT_BUDGET = 300
exec(open(TOOLS + '/xp1shoot_probe.py').read())
press('PLAY', hold=4_000_000, after=150_000_000); run(80_000_000)
def rect():
    r = 0x13A1844; wh = struct.unpack_from('<I', bytes(m.dram[r + 0x34:r + 0x38]))[0]
    return hex(struct.unpack_from('<I', bytes(m.dram[r + 0x50:r + 0x54]))[0]), wh & 0xFFFF, wh >> 16
hits = collections.Counter()
def rd(uc, access, addr, size, value, ud):
    hits[(uc.reg_read(UC_ARM_REG_PC), (addr & 0x0FFFFFFF) >> 16)] += 1
for k in range(4):
    hs = []
    if k == 2:
        for c in m.cores:
            for base in (0, 0x40000000):
                hs.append((c.uc, c.uc.hook_add(UC_HOOK_MEM_READ, rd, begin=base + 0x2400000, end=base + 0x27FFFFF)))
    _key(0x1D); run(8_000_000); _key(0x9D); run(60_000_000)
    for uc, h in hs: uc.hook_del(h)
    shot(WORK + '/f246_%d.png' % k)
    print('view', k, 'rect', rect())
print('reads', [(hex(pc), hex(seg << 16), n) for (pc, seg), n in hits.most_common(12)])
