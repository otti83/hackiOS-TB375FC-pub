#!/usr/bin/env python3
"""v41 patch C (3 of 4): the SGI path really writes ICC_SGI1R_EL1; the SGI self-probe asm. notes/cpu/v41-build.md. Applied after v41b.

signalCPU and armcpu_ipi_selftest wrote `"dsb ishst; msr icc_sgi1r_el1, %0; isb"`: ';' starts a comment for this assembler, so only the
DSB was emitted and NO SGI was ever sent (the shipped v40 kernel has no MSR ICC_SGI1R_EL1 in either). That is why v35/v35g saw "no
IPIs" with SGIs; the SPI IPIs (armcpu-spi-ipi=1, v35h) went around it. This patch makes the SGI path real. It changes IPI delivery only
when armcpu-spi-ipi is off (signalCPU returns before the SGI write when gSpiIpi): the default m8 keeps SPI IPIs; the new menu entry m8g
(armcpu-spi-ipi off) compares the SGI path.
armcpu_sgi_selfprobe (diagnostic, hakios-irqsample=1 via pe_init only): its DAIF mask (`mrs daif; msr daifset, #2; isb`), its timing
reads and its SGI0R write had the same problem, and `"msr icc_sgi1r_el1, %0; isb; mrs %1, cntvct_el0" : "=r" (tb) : "r" (sgi)` had the
operands swapped: %0 is the output tb, %1 the input sgi, so the probe wrote tb's stale register into ICC_SGI1R_EL1 (random targets).
Fixed: "\\n\\t" separators and `msr icc_sgi1r_el1, %1 ... mrs %0, cntvct_el0`.
Usage: make-armcpu-v41c.py SRC DST
"""
import sys
src, dst = sys.argv[1:3]
t = open(src).read()


def rep(a, b, n=1):
    global t
    assert t.count(a) == n, (t.count(a), a[:100])
    t = t.replace(a, b)


# signalCPU and armcpu_ipi_selftest
rep('''  __asm__ volatile ("dsb ishst; msr icc_sgi1r_el1, %0; isb" :: "r" (sgi) : "memory");''',
    '''  __asm__ volatile ("dsb ishst\\n\\tmsr icc_sgi1r_el1, %0\\n\\tisb" :: "r" (sgi) : "memory");   // v41 C: the MSR is emitted now''', 2)
# the self-probe
rep('''  __asm__ volatile ("mrs %0, daif; msr daifset, #2; isb" : "=r" (daif) :: "memory");''',
    '''  __asm__ volatile ("mrs %0, daif\\n\\tmsr daifset, #2\\n\\tisb" : "=r" (daif) :: "memory");   // v41 C''')
rep('''      __asm__ volatile ("dsb ishst; isb; mrs %0, cntvct_el0; isb" : "=r" (ta) :: "memory");
      __asm__ volatile ("msr icc_sgi1r_el1, %0; isb; mrs %1, cntvct_el0" : "=r" (tb) : "r" (sgi) : "memory");''',
    '''      __asm__ volatile ("dsb ishst\\n\\tisb\\n\\tmrs %0, cntvct_el0\\n\\tisb" : "=r" (ta) :: "memory");   // v41 C
      __asm__ volatile ("msr icc_sgi1r_el1, %1\\n\\tisb\\n\\tmrs %0, cntvct_el0" : "=r" (tb) : "r" (sgi) : "memory");   // v41 C: %1 = sgi (input), %0 = tb''')
rep('''      __asm__ volatile ("dsb ishst; msr icc_sgi0r_el1, %0; isb" :: "r" (sgi) : "memory");''',
    '''      __asm__ volatile ("dsb ishst\\n\\tmsr icc_sgi0r_el1, %0\\n\\tisb" :: "r" (sgi) : "memory");   // v41 C''')
rep('''    __asm__ volatile ("isb; mrs %0, cntvct_el0; isb; mrs %2, icc_pmr_el1; isb; mrs %1, cntvct_el0" : "=r" (ta), "=r" (tb), "=r" (v) :: "memory");''',
    '''    __asm__ volatile ("isb\\n\\tmrs %0, cntvct_el0\\n\\tisb\\n\\tmrs %2, icc_pmr_el1\\n\\tisb\\n\\tmrs %1, cntvct_el0" : "=r" (ta), "=r" (tb), "=r" (v) :: "memory");   // v41 C''')
open(dst, 'w').write(t)
print('armcpu v41c written')
