# IMAGE SIZE -> row XROW (9 = L 65:24, 10 = M, 11 = S), screenshot of the menu, back to shooting
XROW = globals().get('XROW', 9)
exec(open(PROBES + '/menu_open.py').read())
press('DOWN', hold=4_000_000, after=30_000_000)
press('OK', hold=4_000_000, after=80_000_000)
for _k in range(XROW):
    press('DOWN', hold=4_000_000, after=40_000_000)
press('OK', hold=4_000_000, after=60_000_000)
run(60_000_000)
shot(WORK + '/sel_xpan_menu.png')
press('BACK', hold=4_000_000, after=80_000_000)
run(40_000_000)
