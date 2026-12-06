import gzip, struct, sys, zlib, hashlib
for p in sys.argv[1:]:
    d = open(p, 'rb').read()
    k = struct.unpack_from('<I', d, 8)[0]
    kf = d[4096:4096 + k]
    o = zlib.decompressobj(16 + zlib.MAX_WBITS); blob = o.decompress(kf) + o.flush()
    print(f'{p.split("/")[-1]}: sha256 {hashlib.sha256(d).hexdigest()[:16]}, kernel field {k} B gz -> inflated {len(blob)} B')
