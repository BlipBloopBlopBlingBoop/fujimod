# Still capture probe (session 19). Globals: SHOOT_OUT (pickle path), SHOOT_BUDGET (s).
# Records the colour parameters computed at the live view / still call sites, saves
# the SD card overlay, the klog milestones and the round when the capture ended.
import sys, struct, time, pickle
exec(open(PROBES + '/permit.py').read())
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import *
_u0 = m.cores[0].uc
_rec, _pend = [], {}
_SITES = {0xF28CFC: 'lv_matrix', 0xF292DC: 'still_matrix', 0xF28CCC: 'lv_curve', 0xF2930C: 'still_curve'}
def _site(u, a, s, d):
    _pend[a] = (u.reg_read(UC_ARM_REG_R0), u.reg_read(UC_ARM_REG_R1))
def _ret(u, a, s, d):
    sa = a - 4
    i, o = _pend.get(sa, (0, 0))
    if 'matrix' in _SITES[sa]:
        v = struct.unpack('<9h', bytes(u.mem_read(o + 0x14, 18)))
    else:
        v = struct.unpack('<28H', bytes(u.mem_read(o + 0x5A, 56)))
    _rec.append((m.round, _SITES[sa], i, o, v))
for _c in m.cores:
    for _a in _SITES:
        _c.uc.hook_add(UC_HOOK_CODE, _site, begin=_a, end=_a)
        _c.uc.hook_add(UC_HOOK_CODE, _ret, begin=_a + 4, end=_a + 4)
def _key(code):
    cnt = int.from_bytes(bytes(_u0.mem_read(0x9DE34C, 4)), 'little')
    _u0.mem_write(0x9DE38C + 4 * cnt, code.to_bytes(4, 'little'))
    _u0.mem_write(0x9DE34C, (cnt + 1).to_bytes(4, 'little'))
_t = time.time()
_budget = globals().get('SHOOT_BUDGET', 1500)
_key(7); run(60_000_000)
_k1 = len(m.klog)
_key(8)
_end = None
while time.time() - _t < _budget:
    run(10_000_000)
    if any('A_REC_SINGLE (44, 08->00)' in x[2] for x in m.klog[_k1:]):
        _end = m.round
        run(30_000_000)
        break
_card = m.sd.card
_out = {'end_round': _end, 'round': m.round, 'overlay': dict(_card.overlay), 'rec': _rec,
        'klog': [x[2] for x in m.klog[_k1:]], 'jpeg': list(getattr(m.jpeg, 'encodes', [])),
        'secs': time.time() - _t, 'halted': [c.halted for c in m.cores]}
pickle.dump(_out, open(globals().get('SHOOT_OUT', WORK + '/shoot_out.pkl'), 'wb'))
print('shoot done: end_round', _end, 'secs %.0f' % _out['secs'], 'overlay', len(_out['overlay']),
      'rec', len(_rec), 'halted', _out['halted'])
