# HIGHLIGHT WARNING in playback: synthetic image, watch the blink state machine
exec(open(PROBES + '/aidlib.py').read())
exec(open(PROBES + '/menu_open.py').read())
press('BACK', hold=4_000_000, after=80_000_000); run(40_000_000)
setbit(0xA8, 4)                     # HIGHLIGHT WARNING ON (setting 0x19A)
press('PLAY', hold=4_000_000, after=150_000_000); run(60_000_000)
buf, w, h, pitch = geo()
print('geo', hex(buf), w, h, pitch, 'mode', u32(0x9CC040 + 0x3470), 'loaded', u32(0x7701FC))
rects = [(100, 100, 300, 200, 255, 128, 128),      # white: clipped
         (400, 250, 500, 350, 150, 100, 200),      # strong red: R clipped
         (400, 50, 500, 150, 240, 128, 128)]       # light grey 240: not clipped
fill(buf, w, h, pitch, rects)
st = SYMS['hl_state']; ast = SYMS['aid_stats']
seen = []
for k in range(70):
    run(1_000_000)
    s = (u32(st), u32(ast), u32(ast + 4), u32(ast + 8), m.dram[buf + 150 * pitch + 200 * 2], m.dram[buf + 300 * pitch + 450 * 2], m.dram[buf + 100 * pitch + 450 * 2])
    if not seen or s[0] != seen[-1][1][0]:
        seen.append((k, s))
    if s[0] == 4 and not any(x[0] == 'dark' for x in seen):
        topng(buf, w, h, pitch, WORK + '/f235_dark.png'); seen.append(('dark', s))
    if s[0] == 2 and any(x[0] == 'dark' for x in seen) and not any(x[0] == 'normal' for x in seen):
        topng(buf, w, h, pitch, WORK + '/f235_normal.png'); seen.append(('normal', s))
for x in seen: print(x)
