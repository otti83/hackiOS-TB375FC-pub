#!/usr/bin/env python3
"""v41 patch D (4 of 4): the barriers after system-register writes. notes/cpu/v41-build.md. Applied after v41c.

The remaining ArmCpu asm strings with ';' have the important instruction first (so it was emitted) and lost only the barriers behind
it: ISB after ICC_SRE_EL1 / CNTV_CTL_EL0 / ICC_EOIRn_EL1 / the DAIF restore, DSB SY + ISB after ICC_IGRPEN1_EL1, and the ISB of
"dsb sy; isb". The architecture asks for an ISB after an ICC_SRE_EL1 write before dependent ICC accesses, and for context
synchronization after the others. Fix: "\\n\\t" separators. After this patch no ArmCpu asm string contains ';' (asserted).
Usage: make-armcpu-v41d.py SRC DST
"""
import re
import sys
src, dst = sys.argv[1:3]
t = open(src).read()
asm = re.compile(r'(__asm__ volatile \(\s*")([^"]*)(")')
fixed = []


def sep(m):
    body = m.group(2)
    if ';' not in body:
        return m.group(0)
    new = re.sub(r'\s*;\s*', r'\\n\\t', body)
    fixed.append((body, new))
    return m.group(1) + new + m.group(3)


t = asm.sub(sep, t)
for b, n in fixed:
    print('asm fixed:', b, '->', n)
assert all(re.match(r'^(msr [a-z0-9_]+, %0|dsb sy)', b) for b, _ in fixed), fixed   # only first-instruction-kept strings are left
assert not re.search(r'__asm__ volatile \(\s*"[^"]*;[^"]*"', t)
open(dst, 'w').write(t)
print('armcpu v41d written (%d strings)' % len(fixed))
