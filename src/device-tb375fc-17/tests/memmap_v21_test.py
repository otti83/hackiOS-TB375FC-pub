#!/usr/bin/env python3
"""HakiOS v21 host test: the FD memory map (MemoryMapLib.c) against the live device tree's /memory and /reserved-memory.

  memmap_v21_test.py MemoryMapLib.c LIVE_FDT.dts OWNED_MEMORY_SIZE KERNEL_OFFSET

Checks (PASS/FAIL lines, exit 1 on any FAIL):
  MM1  descriptors of memory (Conv/Reserv/BsCode/BsData) do not overlap each other;
  MM2  every free (Conv) descriptor lies inside E2 /memory;
  MM3  no free descriptor overlaps any E2 /reserved-memory node with a fixed reg (no-map or not);
  MM4  the fixed regions the kernel and the loader use stay out of free memory: the ramoops ring, the loader marker, the LK
       ramdisk (payload), the framebuffer, GPUEB shared, BL31, TEE;
  MM5  DRAM coverage: free + reserved descriptors from 0x40000000 to the end of /memory, with the gaps listed (info);
  MM6  DarwinBoot's first-fit placement (2 MiB blocks + the kernel's offset) lands the window in the high-bank run and the
       window ends inside it; no lower run holds it.
The serial number in the device tree is never printed (only reg values of /memory and /reserved-memory are read).
"""
import re
import sys

mmc, dts, owned, koff = sys.argv[1], sys.argv[2], int(sys.argv[3], 0), int(sys.argv[4], 0)
fails = 0


def check(tag, ok, msg):
    global fails
    print(f'{"PASS" if ok else "FAIL"} {tag}: {msg}')
    fails += 0 if ok else 1


src = open(mmc).read()
desc = []
for m in re.finditer(r'\{"([^"]+)",\s*(0x[0-9A-Fa-f]+),\s*(0x[0-9A-Fa-f]+),\s*(\w+),\s*(\w+),\s*\w+,\s*(\w+),', src):
    name, base, size, hob, res, mtype = m.group(1), int(m.group(2), 16), int(m.group(3), 16), m.group(4), m.group(5), m.group(6)
    if hob == 'AddMem':
        desc.append((base, base + size, name, mtype))
desc.sort()
free = [d for d in desc if d[3] == 'Conv']

t = open(dts).read()
mem = re.search(r'\n\tmemory[@\w]* \{.*?reg = <([^>]*)>', t, re.S)
v = [int(x, 16) for x in mem.group(1).split()]
dram = ((v[0] << 32) | v[1], ((v[0] << 32) | v[1]) + ((v[2] << 32) | v[3]))
i = t.find('reserved-memory {')
seg, depth = t[i:], 0
for k, ch in enumerate(seg):
    depth += (ch == '{') - (ch == '}')
    if ch == '}' and depth == 0:
        seg = seg[:k]
        break
res = []
for m in re.finditer(r'\n\t\t([\w@,\-.]+) \{(.*?)\n\t\t\};', seg, re.S):
    r = re.search(r'\breg = <([^>]*)>', m.group(2))
    if r:
        w = [int(x, 16) for x in r.group(1).split()]
        for j in range(0, len(w), 4):
            b = (w[j] << 32) | w[j + 1]
            res.append((b, b + ((w[j + 2] << 32) | w[j + 3]), m.group(1).split('@')[0]))

ov = [(a[2], b[2]) for x, a in enumerate(desc) for b in desc[x + 1:] if b[0] < a[1]]
check('MM1', not ov, f'{len(desc)} memory descriptors, overlaps {ov}')
out = [d[2] for d in free if d[0] < dram[0] or d[1] > dram[1]]
check('MM2', not out, f'free descriptors outside /memory {dram[0]:#x}..{dram[1]:#x}: {out}')
hit = [(d[2], r[2]) for d in free for r in res if d[0] < r[1] and r[0] < d[1]]
check('MM3', not hit, f'{len(res)} fixed reserved-memory nodes; free descriptors overlapping them: {hit}')
fixed = {'ramoops/pmsg ring': (0x48090000, 0x48170000), 'loader marker': (0x4b000000, 0x4b001000),
         'LK ramdisk (payload)': (0x66f00000, 0x6af00000), 'framebuffer': (0xfc16f000, 0xfffff000),
         'GPUEB shared': (0x7fe70000, 0x7fff0000), 'BL31': (0x48800000, 0x48a00000), 'TEE': (0x70000000, 0x75000000)}
bad = [n for n, (a, b) in fixed.items() for d in free if d[0] < b and a < d[1]]
check('MM4', not bad, f'fixed regions inside free memory: {bad}')
gaps, cur = [], dram[0]
for d in desc:
    if d[0] > cur:
        gaps.append((cur, d[0]))
    cur = max(cur, d[1])
if cur < dram[1]:
    gaps.append((cur, dram[1]))
print(f'INFO MM5: DRAM {dram[0]:#x}..{dram[1]:#x}; undescribed gaps: {[(hex(a), hex(b)) for a, b in gaps]}; '
      f'free {sum(d[1]-d[0] for d in free)/2**30:.2f} GiB in {len(free)} descriptors')
# The v10 map's own gaps (left alone in v21: undescribed memory is never handed out, the safe direction):
#   0x48400000+0x1000 (the page before Crypto HW), 0x6fefe000..0x6fffe000 ("DDR Mid 3" is 1 MiB short of the Security Dice
#   page), 0x7fffb000..0x7ffff000 (mblock-42-me_CSFFWLOG_reserved, never described).
known = {(0x48400000, 0x48401000), (0x6fefe000, 0x6fffe000), (0x7fffb000, 0x7ffff000)}
check('MM5', set(gaps) <= known, f'only the v10 map\'s three known gaps are undescribed; new gaps: {sorted(set(gaps) - known)}')
# runs of adjacent free descriptors
runs = []
for d in free:
    if runs and runs[-1][1] == d[0]:
        runs[-1][1] = d[1]
    else:
        runs.append([d[0], d[1]])
place = None
for a, b in runs:
    cand = ((a + 0x1fffff) & ~0x1fffff) + koff
    if cand >= a and b >= cand and b - cand >= owned:
        place = (cand, cand + owned, a, b)
        break
check('MM6', place is not None and place[0] >= 0x100000000,
      f'window {owned:#x}: ' + (f'{place[0]:#x}..{place[1]:#x} in run {place[2]:#x}..{place[3]:#x}, '
                                 f'{(place[3]-place[1])/2**20:.0f} MiB of the run above it' if place else 'no run holds it'))
sys.exit(1 if fails else 0)
