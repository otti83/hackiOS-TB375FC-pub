import struct, sys, os, glob, json
D = sys.argv[1]
def rd(f, off, n):
    f.seek(off); return f.read(n)
def hdr(path):
    with open(path,'rb') as f:
        h = f.read(0x400)
    magic = h[:16].rstrip(b'\0')
    mo, mc = struct.unpack_from('<II', h, 0x10)
    maps=[]
    with open(path,'rb') as f:
        for i in range(mc):
            a,s,fo,mx,ip = struct.unpack_from('<QQQII', rd(f, mo+32*i, 32))
            maps.append((a,s,fo,mx,ip))
    return h, magic, maps
main = os.path.join(D,'dyld_shared_cache_arm64')
h, magic, maps = hdr(main)
print(magic, 'uuid', h[0x58:0x68].hex())
sro, srs = struct.unpack_from('<QQ', h, 0xe0); print('sharedRegionStart %x size %x'%(sro,srs))
subo, subc = struct.unpack_from('<II', h, 0x188)
io, ic = struct.unpack_from('<II', h, 0x1c0)
lso, lss = struct.unpack_from('<QQ', h, 0x48)
print('localSymbols', hex(lso), hex(lss), 'symbolFileUUID', h[0x190:0x1a0].hex())
print('subcaches', subc, 'images', ic)
out={'maps':[], 'images':[]}
for m in maps: out['maps'].append(('main',)+m)
with open(main,'rb') as f:
    # subcache entries v2: uuid[16], cacheVMOffset u64, suffix[32]
    for i in range(subc):
        e = rd(f, subo+56*i, 56)
        uuid=e[:16]; vmo=struct.unpack_from('<Q',e,16)[0]; suf=e[24:56].rstrip(b'\0').decode()
        p = main+suf
        try:
            _,_,m2 = hdr(p)
            for m in m2: out['maps'].append((suf,)+m)
            st='ok'
        except Exception as ex:
            st='ERR %s'%ex
        print('sub', suf, hex(vmo), st)
    for i in range(ic):
        a, mt, ino, po, pad = struct.unpack_from('<QQQII', rd(f, io+32*i, 32))
        path = rd(f, po, 256).split(b'\0')[0].decode()
        out['images'].append((a, path))
json.dump(out, open(sys.argv[2],'w'))
for m in out['maps']: print(m[0], '%x %x fo=%x prot=%d/%d'%m[1:])
