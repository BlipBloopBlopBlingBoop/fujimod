import struct, json
u=m.cores[0].uc
def rd(a,n): return bytes(u.mem_read(a,n))
tab=struct.unpack('<I',rd(0x1487A58,4))[0]
out={}
for i in range(1,0x69D):
    w,l,b3,p=struct.unpack('<HBBI',rd(tab+8*i,8))
    ls=[]
    if 0x400000<=p<0x600000:
        for k in range(max(l,0)):
            q,hs,vs,al=struct.unpack('<IHHI',rd(p+12*k,12))
            t=rd(q,400).decode('utf-16-le','replace').split('\x00')[0] if 0x400000<=q<0x600000 else None
            ls.append({'text':t,'hscale':hs,'vscale':vs,'align':al})
    out[i]={'w':w,'lines':l,'b3':b3,'line':ls,'text':[x['text'] for x in ls]}
json.dump(out,open(WORK + '/messages_en.json','w'),ensure_ascii=False,indent=0)
for i in (0x322,0x323,0x324): print(hex(i), out[i])
