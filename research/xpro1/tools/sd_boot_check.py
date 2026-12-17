# The mod booted the way an SD startup card boots it, on a camera whose internal flash holds
# stock 3.82: RAM image = the mod's RAM image (the emulator recipe applies the loader edits
# an SD startup card has), NAND = the stock update file.
# usage: sd_boot_check.py [MOD_RAM_IMAGE] (default work/build/ram.bin from build_mod.py)
import os, sys, struct, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1boot
import xp1paths
img = sys.argv[1] if len(sys.argv) > 1 else str(xp1paths.BUILD / 'ram.bin')
m = xp1boot.Machine(img, str(xp1paths.MANIFEST), internal_drive=False, lens='none',
                    sd_image=str(xp1paths.WORK / 'card4g.img'), nand_dat=str(xp1paths.DAT), timer_prescale=True)
m.dat_path = str(xp1paths.DAT)
m.idle_skip = True
t = time.time()
m.run(3_000_000_000, 1000)
print('booted in %.0f s' % (time.time() - t), 'halted', [c.halted for c in m.cores])
stock = open(xp1paths.RAM, 'rb').read()
mod = open(img, 'rb').read()
sites = {'section-4 key tick 0x85A8B0': 0x85A8B0, 'section-5 film 0xF38A0C': 0xF38A0C,
         'section-5 lv matrix 0xF28CFC': 0xF28CFC, 'section-5 aids rect user 0x10CEBFC': 0x10CEBFC,
         'section-6 menu pages 0x1429D48': 0x1429D48, 'resident 0x770420': 0x770420,
         'demand entry 0x7701C4': 0x7701C4, 'version 0x857A98': 0x857A98}
for name, a in sites.items():
    cur = bytes(m.dram[a:a + 4])
    st = 'MOD' if cur == mod[a:a + 4] else ('STOCK' if cur == stock[a:a + 4] else 'OTHER')
    print('%-36s %s  now %s stock %s mod %s' % (name, st, cur.hex(), stock[a:a + 4].hex(), mod[a:a + 4].hex()))
# whole-section comparison against the mod image
for name, lo, hi in (('section-4', 0x774000, 0xE0EC80), ('section-5', 0xE0EC80, 0x1420000), ('section-6', 0x1420000, 0x16A0000)):
    cur = bytes(m.dram[lo:hi])
    dm = sum(1 for i in range(lo, hi, 4096) if cur[i - lo:i - lo + 4096] != mod[i:i + 4096])
    print(name, '4K pages differing from the mod image:', dm)
print('klog tail', [x[2] for x in m.klog[-6:]])
