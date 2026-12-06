#!/usr/bin/env python3
"""HakiOS v9: the K-entry breadcrumb at XNU's very first instruction (reviewer review point 1).

  kentry-crumb.py PAYLOAD_KERNEL.macho

The payload kernel (already patched by patch-xnu-entry-probe.py) starts at __start with `b __start+0x78`, the entry
probe's stage 1 (it reads boot_args and paints the blue band, then branches to _start_first_cpu, where K1 arms TOPRGU).
The 0x74 bytes in between are zero padding. This script puts a breadcrumb there, BEFORE any framebuffer or TOPRGU
access:

  __start+0x00  b     __start+0x04
  __start+0x04  adr   x16, __start+0x14       ; the string
  __start+0x08  adr   x17, __start+0x10       ; return address
  __start+0x0c  b     _hakios_early_mark      ; appends x16's string to the PMSG ring (physical, MMU off; keeps x0-x8)
  __start+0x10  b     __start+0x78            ; the entry probe, as before
  __start+0x14  "\\n[HAKIOS-XNU] K-entry: first kernel instruction (MMU off)\\n\\0"

x0 (boot_args PA) is preserved. Everything is PC-relative, so it runs at the physical entry address.
"""
import struct
import subprocess
import sys

NM = '/usr/lib/llvm-18/bin/llvm-nm'
path = sys.argv[1]
data = bytearray(open(path, 'rb').read())

syms = {}
for line in subprocess.run([NM, path], capture_output=True, text=True, check=True).stdout.splitlines():
    parts = line.split()
    if len(parts) == 3:
        syms[parts[2]] = int(parts[0], 16)
start, mark = syms['__start'], syms['_hakios_early_mark']

# Mach-O 64: map VAs to file offsets through LC_SEGMENT_64
magic, _, _, _, ncmds, _, _, _ = struct.unpack_from('<IiiIIIII', data, 0)
assert magic == 0xFEEDFACF
segs, off = [], 32
for _ in range(ncmds):
    cmd, size = struct.unpack_from('<II', data, off)
    if cmd == 0x19:
        vmaddr, vmsize, fileoff, filesize = struct.unpack_from('<QQQQ', data, off + 24)
        segs.append((vmaddr, vmsize, fileoff, filesize))
    off += size


def fo(va):
    for vmaddr, vmsize, fileoff, filesize in segs:
        if vmaddr <= va < vmaddr + filesize:
            return fileoff + va - vmaddr
    raise SystemExit(f'{va:#x} not in a file-backed segment')


def b(pc, target):
    d = (target - pc) >> 2
    assert -(1 << 25) <= d < (1 << 25)
    return 0x14000000 | (d & 0x3FFFFFF)


def adr(rd, pc, target):
    d = target - pc
    assert -(1 << 20) <= d < (1 << 20)
    return 0x10000000 | ((d & 3) << 29) | (((d >> 2) & 0x7FFFF) << 5) | rd


s = fo(start)
first = struct.unpack_from('<I', data, s)[0]
assert first == b(start, start + 0x78), f'unexpected __start word {first:#010x} (entry probe not applied?)'
assert data[s + 4:s + 0x78] == bytes(0x74), 'the padding after __start is not empty'
text = b'\n[HAKIOS-XNU] K-entry: first kernel instruction (MMU off)\n\0'
assert 0x14 + len(text) <= 0x78
words = [b(start, start + 4), adr(16, start + 4, start + 0x14), adr(17, start + 8, start + 0x10),
         b(start + 0xc, mark), b(start + 0x10, start + 0x78)]
for i, w in enumerate(words):
    struct.pack_into('<I', data, s + 4 * i, w)
data[s + 0x14:s + 0x14 + len(text)] = text
open(path, 'wb').write(data)
print(f'K-entry crumb at __start {start:#x} (file {s:#x}); hakios_early_mark {mark:#x}; probe stage 1 {start + 0x78:#x}')
