import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1boot
from unicorn import UC_HOOK_CODE
m=xp1boot.Machine(str(xp1paths.RAM), str(xp1paths.MANIFEST))
ev=[]
for a,tag in ((0x859a74,'RESET'),(0x886bf4,'STANDBY'),(0x784364,'MODE8')):
    for c in m.cores: c.uc.hook_add(UC_HOOK_CODE,lambda u,ad,s,d,tag=tag: ev.append((tag,len(m.milestones))),begin=a,end=a)
m.run(int(sys.argv[1]),1000)
print(ev[:6]); print(len(m.milestones),' '.join('%08x'%c for _,c in m.milestones)[-1500:])
