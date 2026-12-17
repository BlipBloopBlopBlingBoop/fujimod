# AUTO POWER OFF held off while an interval sequence runs (sequence state set directly)
import struct
exec(open(PROBES + '/aidlib.py').read())
exec(open(PROBES + '/menu_open.py').read())
press('BACK', hold=4_000_000, after=80_000_000); run(20_000_000)
def apo():
    for k in range(32):
        e = 0xA8C1A4 + 0x14 * k
        a, rem, rel, per, cb = struct.unpack_from('<5I', bytes(m.dram[e:e + 20]))
        if cb == 0xEE5228: return k, a, rem, rel
print('before', apo())
run(80_000_000); print('2 s idle', apo())
m.dram[0x9CAF04 + 0xA8] |= 0x80; m.dram[0x9CAF04 + 0x6F] |= 0x40   # INTERVAL = 7 (15 MIN): bits 6-7 of 0xA8 + bit 6 of 0x6F
m.dram[0xA8C844 + 0xA8] |= 0x80; m.dram[0xA8C844 + 0x6F] |= 0x40
m.dram[SYMS['iv_running']:SYMS['iv_running'] + 4] = struct.pack('<I', 1)
m.dram[SYMS['iv_timer']:SYMS['iv_timer'] + 4] = struct.pack('<I', 90000)
for k in range(4):
    run(40_000_000); print('running', k, apo(), 'iv_running', u32(SYMS['iv_running']), 'timer', u32(SYMS['iv_timer']))
m.dram[SYMS['iv_running']:SYMS['iv_running'] + 4] = struct.pack('<I', 0)
run(80_000_000); print('stopped 2 s', apo())
