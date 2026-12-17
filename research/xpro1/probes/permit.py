# UI stand-in: when UI m74 defers PermitProcess for the last frame (waits for notice 0x143,
# which the emulation does not produce yet), take the "permit now" branch instead.
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_PC
_permit_log=[]
def _permit_now(u,a,s,d):
    _permit_log.append(m.round)
    u.reg_write(UC_ARM_REG_PC, 0xFD42F8)
for _c in m.cores: _c.uc.hook_add(UC_HOOK_CODE,_permit_now,begin=0xFD42E0,end=0xFD42E0)
