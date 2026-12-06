#!/usr/bin/env python3
"""v35i: applied to the v35h board copy of ArmCpu (make-armcpu-v35h.py output). notes/cpu/v35i-build.md.

v35h run 1 panicked "ArmCpu: unexpected architectural IRQ 1": an SGI 1 from the kernel's self-SGI probe reached ArmCpu after the
probe had given up waiting for it (the SGIs written to ICC_SGI1R_EL1 arrived late). Upstream ArmCpu panics on any architectural
INTID other than SGI 0 and PPI 27. For this board:
1. SGI 1..15 that reach ArmCpu are counted per INTID (armcpu_sgi_other[16]) and ended with EOI like the others, instead of a panic.
   Nothing here sends them (XNU's IPIs are SGI 0 or the IPI SPIs); a late or foreign SGI must not take the board down. Other
   PPIs (16..31 except 27) still panic as before.
2. Per logical core, the counter value (CNTVCT) at its first SGI 0 (armcpu_sgi0_first_t[8]), so the kernel can measure how late an
   SGI arrives after it was sent.
Usage: make-armcpu-v35i.py SRC(v35h ArmCpu.cpp) DST
"""
import sys
src, dst = sys.argv[1:3]
t = open(src).read()


def rep(a, b, n=1):
    global t
    assert t.count(a) == n, (t.count(a), a[:100])
    t = t.replace(a, b)


rep('volatile uint64_t armcpu_spi_ipi_router[8];\n}\n',
    'volatile uint64_t armcpu_spi_ipi_router[8];\n'
    'volatile uint64_t armcpu_sgi_other[16];        // v35i: SGI 1..15 taken (counted and ended, no panic)\n'
    'volatile uint32_t armcpu_sgi_other_last = 0;\n'
    'volatile uint64_t armcpu_sgi0_first_t[8];      // v35i: CNTVCT at each logical core\'s first SGI 0\n'
    '}\n')
rep('''    } else if ((id & 0xffffff) == 0) {
      armcpu_ipi_interrupts = armcpu_ipi_interrupts + 1;
''', '''    } else if ((id & 0xffffff) == 0) {
      armcpu_ipi_interrupts = armcpu_ipi_interrupts + 1;
      if (armcpu_sgi0_first_t[logicalId & 7] == 0) { armcpu_sgi0_first_t[logicalId & 7] = counter (); }   // v35i
''')
rep('''      } else {
        panic ("ArmCpu: unexpected architectural IRQ %llu", id);
      }''', '''      } else if (intid < 16) {
        // HakiOS v35i (MT6897): an SGI other than 0 is counted and ended below (EOI) instead of a panic.
        armcpu_sgi_other[intid] = armcpu_sgi_other[intid] + 1;
        armcpu_sgi_other_last = intid;
      } else {
        panic ("ArmCpu: unexpected architectural IRQ %llu", id);
      }''')
open(dst, 'w').write(t)
print('ArmCpu v35i written')
