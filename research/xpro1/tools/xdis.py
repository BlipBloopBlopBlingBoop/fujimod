import sys, capstone
img=open('analysis/xpro1_382_ram.bin','rb').read()
md=capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB if len(sys.argv)>3 and sys.argv[3]=='t' else capstone.CS_MODE_ARM)
a=int(sys.argv[1],16); n=int(sys.argv[2])
for i in md.disasm(img[a:a+n*4],a): print(f"{i.address:08x} {i.bytes.hex():10s} {i.mnemonic} {i.op_str}")
