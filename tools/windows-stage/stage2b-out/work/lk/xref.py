import struct, sys
d = open('/home/<user>/hakios/device-backup/full/lk_a.bin','rb').read()[0x200:0x200+0x102a60]
open('/tmp/lk.bin','wb').write(d)
targets = {}
for s in sys.argv[1:]:
    j = d.find(s.encode())
    targets[j] = s
n = len(d)//4
w = struct.unpack_from('<%dI' % n, d)
for i in range(n):
    x = w[i]
    if (x & 0x9f000000) == 0x90000000:
        rd = x & 31
        imm = ((x >> 29) & 3) | (((x >> 5) & 0x7ffff) << 2)
        if imm & (1 << 20): imm -= 1 << 21
        page = ((i*4) & ~0xfff) + (imm << 12)
        for k in range(1, 6):
            if i+k >= n: break
            y = w[i+k]
            if (y & 0xffc00000) == 0x91000000 and ((y >> 5) & 31) == rd:
                t = page + ((y >> 10) & 0xfff)
                if t in targets:
                    print(hex(i*4), '->', targets[t])
                break
