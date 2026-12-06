#!/usr/bin/env python3
"""v41 patch B (2 of 4): the v36 IPI-SPI configuration lock really masks interrupts. notes/cpu/v41-build.md. Applied after v41a.

v36's spiIpiConfigure saved DAIF and masked IRQ/FIQ with `"mrs %0, daif; msr daifset, #3"`; ';' starts a comment for this assembler,
so only the MRS was emitted: the spin lock was taken with interrupts as they were (open on the boot CPU path), and the final
`msr daif, %0` restored the same value. An interrupt on the lock holder whose handler waited for the lock would spin forever (no
such handler exists today, so v36..v40 ran fine). Fix: "\\n\\t" separators (MRS DAIF, MSR DAIFSet #3, then the lock; restore after).
Usage: make-armcpu-v41b.py SRC DST
"""
import sys
src, dst = sys.argv[1:3]
t = open(src).read()


def rep(a, b, n=1):
    global t
    assert t.count(a) == n, (t.count(a), a[:100])
    t = t.replace(a, b)


rep('''  __asm__ volatile ("mrs %0, daif; msr daifset, #3" : "=r" (daif) :: "memory");
  while (__atomic_exchange_n (&gSpiIpiCfgLock, 1U, __ATOMIC_ACQUIRE) != 0) { __asm__ volatile ("yield" ::: "memory"); }''',
    '''  __asm__ volatile ("mrs %0, daif\\n\\tmsr daifset, #3" : "=r" (daif) :: "memory");   // v41 B: both instructions ("\\n\\t", not ';')
  while (__atomic_exchange_n (&gSpiIpiCfgLock, 1U, __ATOMIC_ACQUIRE) != 0) { __asm__ volatile ("yield" ::: "memory"); }''')
open(dst, 'w').write(t)
print('armcpu v41b written')
