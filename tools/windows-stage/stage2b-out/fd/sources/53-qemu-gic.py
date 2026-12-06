#!/usr/bin/env python3
"""QEMU only (never the device): GIC addresses of QEMU virt (gic-version=3), as stage 1d did for its QEMU FD.
  53-qemu-gic.py <work dir>"""
import sys
from pathlib import Path

W = Path(sys.argv[1])
M = W / 'Mu-Silicium'
mm = M / 'Platforms/Lenovo/tb375fcPkg/Library/MemoryMapLib/MemoryMapLib.c'
t = mm.read_text()
for old, new in (('{"GIC Distributor",    0x0C400000, 0x00040000,', '{"GIC Distributor",    0x08000000, 0x00010000,'),
                 ('{"GIC Redistributor",  0x0C440000, 0x00200000,', '{"GIC Redistributor",  0x080A0000, 0x00F60000,')):
    assert t.count(old) == 1, old
    t = t.replace(old, new)
mm.write_text(t)
inc = M / 'Silicon/MediaTek/MT6897Pkg/MT6897Pkg.dsc.inc'
t = inc.read_text()
for old, new in (('PcdGicDistributorBase|0x0C400000', 'PcdGicDistributorBase|0x08000000'),
                 ('PcdGicRedistributorsBase|0x0C440000', 'PcdGicRedistributorsBase|0x080A0000')):
    assert t.count(old) == 1, old
    t = t.replace(old, new)
inc.write_text(t)
print('QEMU-only GIC addresses applied')
