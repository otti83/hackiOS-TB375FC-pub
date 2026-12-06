import struct, sys, subprocess, re
from array import array
T = '/root/dsc2/dyld_shared_cache_arm64.17'
D = '/root/dsc2/dyld_shared_cache_arm64.33.dylddata'
tb = open(T, 'rb').read()
db = open(D, 'rb').read()
tbase = 0x1b3874000
mo, mc = struct.unpack_from('<II', db, 0x10)
maps = [struct.unpack_from('<QQQII I', db, mo + i * 32) for i in range(mc)]
def dfo(va):
    for a, s, o, *_ in maps:
        if a <= va < a + s:
            return o + va - a
cf_va, cf_sz = 0x1e90e0240, 0xb460
cf = {}
for k in range(cf_sz // 32):
    va = cf_va + k * 32
    fo = dfo(va)
    isa, fl, p, ln = struct.unpack_from('<QQQQ', db, fo)
    sa = p & 0xfffffffff
    so = sa - tbase
    if 0 <= so < len(tb):
        s = tb[so:so + ln].decode('latin1')
        cf[va] = s
byname = {}
for va, s in cf.items():
    byname.setdefault(s, []).append(va)
text_lo, text_hi = 0x1b616cc38, 0x1b616cc38 + 0x1a73a8
w = array('I')
w.frombytes(tb[text_lo - tbase: text_hi - tbase])
def refs(target):
    out = []
    for i, v in enumerate(w):
        if (v & 0x9f000000) != 0x90000000:
            continue
        imm = (((v >> 5) & 0x7ffff) << 2) | ((v >> 29) & 3)
        if imm & (1 << 20):
            imm -= 1 << 21
        pc = text_lo + i * 4
        tgt = (pc & ~0xfff) + (imm << 12)
        if tgt != (target & ~0xfff):
            continue
        rd = v & 31
        for j in range(1, 6):
            if i + j >= len(w):
                break
            a = w[i + j]
            if (a & 0xffc00000) == 0x91000000 and ((a >> 5) & 31) == rd and ((a >> 10) & 0xfff) == (target & 0xfff):
                out.append(pc)
    return out
if sys.argv[1] == 'refs':
    for name in sys.argv[2:]:
        for va in byname.get(name, []):
            print(name, hex(va), [hex(x) for x in refs(va)])
elif sys.argv[1] == 'dis':
    start = int(sys.argv[2], 16); n = int(sys.argv[3])
    raw = tb[start - tbase: start - tbase + n * 4]
    txt = '\n'.join('0x%02x 0x%02x 0x%02x 0x%02x' % tuple(raw[i:i + 4]) for i in range(0, len(raw), 4))
    out = subprocess.run(['llvm-mc', '--disassemble', '-triple=arm64', '-mattr=+v8.5a'], input=txt, capture_output=True, text=True)
    lines = [l.strip() for l in out.stdout.splitlines() if l.strip() and not l.strip().startswith('.')]
    adrp = {}
    for i, l in enumerate(lines):
        a = start + 4 * i
        m = re.match(r'adrp\s+(x\d+), #(-?\d+)', l)
        note = ''
        if m:
            adrp[m.group(1)] = ((a & ~0xfff) + int(m.group(2)))
        m = re.match(r'add\s+(x\d+), (x\d+), #(\d+)', l)
        if m and m.group(2) in adrp:
            t = adrp[m.group(2)] + int(m.group(3))
            if t in cf:
                note = '   ; @"%s"' % cf[t]
        print(hex(a), l, note)
elif sys.argv[1] == 'list':
    for va, s in sorted(cf.items()):
        if len(sys.argv) < 3 or sys.argv[2] in s:
            print(hex(va), s)
