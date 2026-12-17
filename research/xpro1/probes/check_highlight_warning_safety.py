# HIGHLIGHT WARNING safety: new image while dark, setting OFF while dark, leaving playback while dark
import numpy as np
exec(open(PROBES + '/aidlib.py').read())
exec(open(PROBES + '/menu_open.py').read())
press('BACK', hold=4_000_000, after=80_000_000); run(40_000_000)
setbit(0xA8, 4)
press('PLAY', hold=4_000_000, after=150_000_000); run(60_000_000)
buf, w, h, pitch = geo()
st = SYMS['hl_state']
def frame(): return np.frombuffer(bytes(m.dram[buf: buf + pitch * h]), np.uint8).copy()
def wait_state(s, limit=80):
    for k in range(limit):
        run(1_000_000)
        if u32(st) == s: return k
    return -1
A = [(100, 100, 300, 200, 255, 128, 128), (400, 250, 500, 350, 150, 100, 200)]
B = [(40, 300, 240, 400, 255, 128, 128), (500, 40, 600, 140, 4, 128, 128)]   # new image: white elsewhere, near-black where A was not
fill(buf, w, h, pitch, A); refA = frame()
print('dark after', wait_state(4))
fill(buf, w, h, pitch, B); refB = frame()
run(400_000)                                  # one tick
d = np.count_nonzero(frame() != refB); print('1: new image while dark, bytes changed by the mod right after:', d, 'state', u32(st))
print('rescan dark after', wait_state(4))
run(400_000)
fill(buf, w, h, pitch, A); refA = frame()    # back to A for the next tests
print('dark after', wait_state(4, 120))
setbit(0xA8, 4, False)
for k in range(12): run(1_000_000)
print('2: setting OFF while dark: bytes different from the original:', np.count_nonzero(frame() != refA), 'state', u32(st))
setbit(0xA8, 4)
print('dark after', wait_state(4, 120))
press('PLAY', hold=4_000_000, after=40_000_000)
print('3: left playback while dark: mode', u32(0x9CC040 + 0x3470), 'bytes different from the original:', np.count_nonzero(frame() != refA), 'state', u32(st), 'rect buf', hex(geo()[0]))
