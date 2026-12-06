import sys, re
from array import array
f = '/root/dsc2/dyld_shared_cache_arm64.17'
fbase = 0x1b3874000
needle = sys.argv[1].encode()
data = open(f, 'rb').read()
pos = [m.start() for m in re.finditer(b'\x00' + re.escape(needle) + b'\x00', data)]
pos = [p + 1 for p in pos]
print('string hits', [hex(fbase + p) for p in pos])
w = array('I')
w.frombytes(data[:len(data) // 4 * 4])
idx = [i for i, v in enumerate(w) if (v & 0x9f000000) == 0x90000000]
pages = {}
for p in pos:
    t = fbase + p
    pages.setdefault(t & ~0xfff, []).append(t & 0xfff)
for i in idx:
    v = w[i]
    imm = (((v >> 5) & 0x7ffff) << 2) | ((v >> 29) & 3)
    if imm & (1 << 20):
        imm -= 1 << 21
    pc = fbase + i * 4
    tgt = (pc & ~0xfff) + (imm << 12)
    if tgt not in pages:
        continue
    rd = v & 31
    for j in range(1, 4):
        if i + j >= len(w):
            break
        a = w[i + j]
        if (a & 0xffc00000) == 0x91000000 and ((a >> 5) & 31) == rd and ((a >> 10) & 0xfff) in pages[tgt]:
            print('xref at', hex(pc), 'add at', hex(pc + 4 * j))
