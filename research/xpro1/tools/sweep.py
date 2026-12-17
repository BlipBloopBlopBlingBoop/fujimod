import capstone, json, sys
img=open('analysis/xpro1_382_ram.bin','rb').read()
md=capstone.Cs(capstone.CS_ARCH_ARM,capstone.CS_MODE_ARM)
md.skipdata=True
regions=[(0x0,0x40000),(0x40000,0x4d7a0),(0xd0000,0xdd760),(0x130000,0x345a54),(0x510000,0x591134),(0x774000,0x9c89c0),(0xe0ec80,0x11ea780),(0x1420000,0x16a0000)]
with open('analysis/disasm.txt','w') as f:
    for lo,hi in regions:
        for i in md.disasm_lite(img[lo:hi],lo):
            f.write(f"{i[0]:08x} {i[2]} {i[3]}\n")
