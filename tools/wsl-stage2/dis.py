import subprocess, struct, sys
f = '/root/dsc/System/Library/Caches/com.apple.dyld/dyld_shared_cache_arm64.03'
pc = int(sys.argv[1], 16); before = int(sys.argv[2]); after = int(sys.argv[3])
fbase = 0x186dac000
start = pc - before
data = open(f, 'rb').read() if False else None
with open(f, 'rb') as fh:
    fh.seek(start - fbase)
    raw = fh.read(before + after)
txt = '\n'.join('0x%02x 0x%02x 0x%02x 0x%02x' % tuple(raw[i:i + 4]) for i in range(0, len(raw), 4))
out = subprocess.run(['llvm-mc', '--disassemble', '-triple=arm64', '-mattr=+v8.5a'], input=txt, capture_output=True, text=True)
lines = [l.strip() for l in out.stdout.splitlines() if l.strip() and not l.strip().startswith('.')]
for i, l in enumerate(lines):
    a = start + 4 * i
    print(('=> ' if a == pc else '   ') + hex(a), l)
print(out.stderr[:300])
