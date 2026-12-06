#!/usr/bin/env python3
"""Stage 0b: move the GOP / console surface ("Display Reserved") to the LK-reported base 0xFC16F000.

Coordinator finding for OUR unit: our own loader draws at 0xfc16f000 and its output is visible
over LK's logo, so this LK scans frame 0 (liimagination's LK scanned frame 1 = base + 0x14AA000).
"""
import sys
from pathlib import Path

mm = Path(sys.argv[1])          # Platforms/Lenovo/tb375fcPkg/Library/MemoryMapLib/MemoryMapLib.c
marks = Path(sys.argv[2])       # Platforms/Lenovo/tb375fcPkg/Include/Tb375fcMarks.h (not compiled; kept consistent)

src = mm.read_text()
old_f0 = '  {"Display Frame 0",    0xFC16F000, 0x014AA000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_THROUGH_XN},\n'
old_dr = '  {"Display Reserved",   0xFD619000, 0x029E6000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_THROUGH_XN},\n'
assert src.count(old_f0) == 1 and src.count(old_dr) == 1, 'unexpected MemoryMapLib.c content'
new_f0 = ('  //\n'
          '  // HakiOS stage 0b (2026-11-28): OUR unit scans frame 0 at the LK-reported base\n'
          '  // 0xFC16F000 (our loader drew there and was visible over the LK logo), not\n'
          '  // frame 1 as on liimagination\'s unit. "Display Reserved" therefore starts at\n'
          '  // 0xFC16F000 and covers the whole LK window 0x3E90000 (one descriptor, no gap,\n'
          '  // console cursor state stays in the unscanned tail). The former\n'
          '  // "Display Frame 0" / "Display Reserved"@0xFD619000 pair was:\n'
          '  //   {"Display Frame 0",  0xFC16F000, 0x014AA000, ...}\n'
          '  //   {"Display Reserved", 0xFD619000, 0x029E6000, ...}\n'
          '  //\n')
new_dr = '  {"Display Reserved",   0xFC16F000, 0x03E90000, AddMem, MEM_RES, SYS_MEM_CAP, Reserv, WRITE_THROUGH_XN}, // TB375FC_FB_BASE (stage 0b)\n'
src = src.replace(old_f0, new_f0).replace(old_dr, new_dr)
mm.write_text(src)

h = marks.read_text()
old_m = '#define TB375FC_FB_BASE     0xFD619000ULL\n'
assert h.count(old_m) == 1
marks.write_text(h.replace(old_m, '#define TB375FC_FB_BASE     0xFC16F000ULL   /* stage 0b: was 0xFD619000 */\n'))
print('patched', mm, marks)
