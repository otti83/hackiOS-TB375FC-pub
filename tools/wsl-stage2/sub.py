import struct
b=open('/root/dsc/System/Library/Caches/com.apple.dyld/dyld_shared_cache_arm64','rb').read()
sao,sac=struct.unpack_from('<II',b,0x188)
ents=[]
for i in range(sac):
    e=b[sao+i*56:sao+(i+1)*56]
    off=struct.unpack_from('<Q',e,16)[0]
    suf=e[24:56].split(b'\0')[0].decode()
    ents.append((off,suf))
t=0x1b616b000-0x180000000
best=None
for off,suf in ents:
    if off<=t: best=(off,suf)
print(best, [ (hex(o),s) for o,s in ents if abs(o-t)<0x4000000])
t=0x1e90e0240-0x180000000
best=None
for off,suf in ents:
    if off<=t: best=(hex(off),suf)
print('DATA_CONST', best)
