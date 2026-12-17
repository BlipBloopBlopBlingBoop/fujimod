import struct, json
u=m.cores[0].uc
def rd(a,n): return bytes(u.mem_read(a,n))
press('OK', hold=4_000_000, after=60_000_000)
for k in range(4): press('DOWN', hold=4_000_000, after=30_000_000)
press('OK', hold=4_000_000, after=80_000_000)
res=[]
for k in range(10):
    run(40_000_000)
    nib=rd(0x9CAF04+0x66,1)[0]&0xF
    code=struct.unpack('<I',rd(0x13A106C+0xC4,4))[0]
    w=struct.unpack('<80H',rd(0x13A1296,160))
    mat=[x-65536 if x>32767 else x for x in w[10:19]]
    hue=list(w[21:40]); misc=list(w[19:21])+list(w[40:45]); curve=list(w[45:73])
    shot(WORK + '/f16_%d.png'%k, m.periph.regs.get(0xFFF27048,0)|0x40000000)
    res.append({'k':k,'nibble':nib,'code':code,'matrix':mat,'hue':hue,'misc':misc,'curve':curve,'in151':rd(0x13A106C+0x151,1)[0],'in1d4':list(rd(0x13A106C+0x1D4,2))})
    press('DOWN', hold=4_000_000, after=40_000_000)
json.dump(res,open(WORK + '/filmsims_stock.json','w'))
for r in res: print(r['k'], 'nib', r['nibble'], 'code', r['code'], 'mat', r['matrix'], 'curve0..4', r['curve'][:5], 'hue', r['hue'][:4], r['in151'], r['in1d4'])
