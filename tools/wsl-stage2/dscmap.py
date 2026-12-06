import struct, sys, glob
d = '/root/dsc/System/Library/Caches/com.apple.dyld/'
for f in sorted(glob.glob(d + 'dyld_shared_cache_arm64*')):
    if ':' in f or f.endswith('dyldlinkedit') or f.endswith('symbols'):
        continue
    b = open(f, 'rb').read(0x2000)
    print(f.split('/')[-1], b[:16])
    mo, mc = struct.unpack_from('<II', b, 0x10)
    print(' mappings', mc)
    for i in range(mc):
        a, s, o, ms, ii, fl = struct.unpack_from('<QQQII' 'I', b, mo + i * 32)
        print('  addr %x size %x off %x' % (a, s, o))
    if f.endswith('arm64'):
        # sub cache array
        sao, sac = struct.unpack_from('<II', b, 0x188)
        print(' subcaches', sac, hex(sao))
        for i in range(sac):
            e = b[sao + i * 56: sao + (i + 1) * 56] if False else None
