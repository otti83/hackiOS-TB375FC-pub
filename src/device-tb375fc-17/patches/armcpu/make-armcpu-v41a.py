#!/usr/bin/env python3
"""v41 patch A (1 of 4): ArmCpu counter() really reads CNTVCT. notes/cpu/v41-build.md. Applied to the v36 board copy.

UniXNU ArmCpu's counter() is `__asm__ volatile ("isb; mrs %0, cntvct_el0" : "=r" (value))`. For the kernel's Mach-O arm64 assembler ';'
starts a comment, so only the ISB is emitted and `value` is a stale register (the shipped v40 kernel has no MRS CNTVCT in ArmCpu).
counter() is used by waitClear (GICR wake / RWP polls): `if (polls > 100000 && counter () - started > frequency) return false;`. Both
conditions must hold, so with a garbage counter the 1 s limit is undefined: the wait can give up right after 100,000 polls (difference
looks huge) or never (difference stays small). (Correction: v40-build.md said the 100,000-poll bound alone still applied; it does not.)
Fix: the builtins (ISB + MRS CNTVCT_EL0), whose MRS the disassembly shows. Also v35i's first-SGI0 time uses counter().
Usage: make-armcpu-v41a.py SRC DST
"""
import sys
src, dst = sys.argv[1:3]
t = open(src).read()


def rep(a, b, n=1):
    global t
    assert t.count(a) == n, (t.count(a), a[:100])
    t = t.replace(a, b)


rep('''static uint64_t counter (void)
{
  uint64_t value;
  __asm__ volatile ("isb; mrs %0, cntvct_el0" : "=r" (value));
  return value;
}''', '''static uint64_t counter (void)
{
  // HakiOS v41 (patch A): "isb; mrs" emitted only the ISB (';' is a comment for this assembler); the builtins emit ISB + MRS.
  __builtin_arm_isb (0xf);
  return __builtin_arm_rsr64 ("CNTVCT_EL0");
}''')
open(dst, 'w').write(t)
print('armcpu v41a written')
