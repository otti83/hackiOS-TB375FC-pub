import struct, sys
for p in sys.argv[1:]:
    d = open(p, 'rb').read(4096)
    import os
    ks, rs, osv, hs = struct.unpack_from('<4I', d, 8)
    hv, = struct.unpack_from('<I', d, 40)
    sig, = struct.unpack_from('<I', d, 44 + 1536)
    size = os.path.getsize(p)
    f = open(p, 'rb'); f.seek(4096 + -(-ks // 4096) * 4096); s = f.read(sig)
    print(p, 'size', size, hex(size), 'hv', hv, 'hs', hs, 'kernel', ks, 'ramdisk', rs, 'os_version', hex(osv), 'sig_size', sig,
          'sig_all_zero', s == b'\0' * len(s), 'cmdline', repr(d[44:44+1536].rstrip(b'\0')[:60]))
