import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import sys,struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1boot
from PIL import Image
m=xp1boot.Machine(str(xp1paths.RAM), str(xp1paths.MANIFEST))
m.run(int(sys.argv[1]),1000)
base=int(sys.argv[2],16)&0x0FFFFFFF; w,h,stride=int(sys.argv[3]),int(sys.argv[4]),int(sys.argv[5],16)
raw=bytes(m.dram[base:base+stride*h])
nz=sum(1 for b in raw[::97] if b)
img=Image.frombuffer('RGBA',(w,h),raw,'raw','BGRA',stride,1)
img.save(sys.argv[6]); print('saved',sys.argv[6],'nonzero-sample',nz,'of',len(raw[::97]))
