XROW = globals().get('XROW', 10)       # 9 L, 10 M, 11 S 65:24
exec(open(PROBES + '/select_xpan.py').read())
SHOOT_OUT = WORK + '/shoot_xpan_%d.pkl' % XROW; SHOOT_BUDGET = 420
exec(open(TOOLS + '/xp1shoot_probe.py').read())
