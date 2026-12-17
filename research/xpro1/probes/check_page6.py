# page 6 with the HISTOGRAM row hidden: rows shown, INTERVAL TIMER row sets the interval bits only
import struct
u0 = m.cores[0].uc
R = lambda a: struct.unpack('<I', bytes(u0.mem_read(a, 4)))[0]
B = lambda a: bytes(u0.mem_read(a, 1))[0]
def bits(tag):
    print(tag, 'bank a8 %#04x 6f %#04x | image a8 %#04x 6f %#04x | cursor %d curitem %#x' % (
        B(0x9CAF04 + 0xA8), B(0x9CAF04 + 0x6F), B(0x40A8C844 + 0xA8), B(0x40A8C844 + 0x6F),
        R(0x9CC040 + 0x5218), R(0x9CC040 + 0x5214)))
exec(open(PROBES + '/menu_open.py').read())
bits('menu')
press('UP', hold=4_000_000, after=60_000_000); run(40_000_000)
shot(WORK + '/f267_last.png'); bits('wrap to last row')
press('OK', hold=4_000_000, after=80_000_000); run(40_000_000)
press('DOWN', hold=4_000_000, after=60_000_000); run(30_000_000)
press('OK', hold=4_000_000, after=80_000_000); run(60_000_000)
bits('after choosing option 1')
for k in range(3): press('UP', hold=4_000_000, after=40_000_000)
run(30_000_000); shot(WORK + '/f267_first.png'); bits('3 x UP')
press('UP', hold=4_000_000, after=40_000_000); run(30_000_000); bits('4th UP (page 5?)')
