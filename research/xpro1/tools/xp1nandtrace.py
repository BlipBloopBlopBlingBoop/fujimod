import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1paths
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xp1boot
from unicorn import UC_HOOK_MEM_WRITE, UC_HOOK_MEM_READ, UC_HOOK_CODE
from unicorn.arm_const import *
m=xp1boot.Machine(str(xp1paths.RAM), str(xp1paths.MANIFEST))
st={'on':False}; log=[]
def start(u,a,s,d):
    if not st['on']: st['on']=True; log.append(('CALL',hex(u.reg_read(UC_ARM_REG_R0)),hex(u.reg_read(UC_ARM_REG_R1))))
def acc(u,typ,addr,size,val,d):
    if st['on'] and len(log)<int(sys.argv[2]):
        log.append(('W' if typ==UC_HOOK_MEM_WRITE or typ==17 else 'R',hex(addr),hex(val) if val else '',hex(u.reg_read(UC_ARM_REG_PC))))
for c in m.cores:
    c.uc.hook_add(UC_HOOK_CODE,start,begin=0x8631d0,end=0x8631d0)
    c.uc.hook_add(UC_HOOK_MEM_WRITE,lambda u,t,a,s,v,d: acc(u,UC_HOOK_MEM_WRITE,a,s,v,d),begin=0xFFF40000,end=0xFFF6FFFF)
    c.uc.hook_add(UC_HOOK_MEM_READ,lambda u,t,a,s,v,d: acc(u,UC_HOOK_MEM_READ,a,s,0,d),begin=0xFFF40000,end=0xFFF6FFFF)
m.run(int(sys.argv[1]),1000)
print(' '.join(':'.join(x for x in l if x) for l in log)[:3500])
