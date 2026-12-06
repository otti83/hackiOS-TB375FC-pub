#!/usr/bin/env python3
"""HakiOS v44 (notes/cpu/v44-build.md): package changes on top of v43 (3a5b624).
1. K-tmr: per core, the ArmCpu timer counters + the kernel's timer-ended waits and their clock_delay_until share (gen44: counters only;
   the woken-thread tid/event/return addresses of v43 are gone).
2. Tb375fcTouchDiag.cpp: boot-arg htspin=1 (entry m8t) waits for the SPI transfer by polling the status register without IODelay(1)
   (each IODelay(1) blocks on a timer while cpu_idle_latency is 0), bounded by the same 20 ms of uptime and spin cap. Default: as v43.
Usage: v44-package.py <device repo>
"""
import re
import sys
root = sys.argv[1]


def patch(path, pairs):
    s = open(path).read()
    for a, b in pairs:
        if isinstance(a, re.Pattern):
            assert len(a.findall(s)) == 1, (path, a.pattern[:80])
            s = a.sub(lambda m: b, s)
            continue
        assert s.count(a) == 1, (path, s.count(a), a[:120])
        s = s.replace(a, b)
    open(path, 'w').write(s)


p = root + '/package/LegacyDisplayProbe.cpp'
s = open(p).read()
i = s.index('    // v42/v43: virtual-timer interrupts per core (ArmCpu)')
j = s.index('        }\n    }\n', i) + len('        }\n    }\n')
s = s[:i] + r'''    // v44: virtual-timer interrupts per core (ArmCpu: total / < 100 us after the previous / ENABLE clear / IMASK set / ISTATUS clear /
    // deadline already due on exit) and the kernel's waits ended by their timer, of which clock_delay_until (IODelay/IOSleep). One core per line.
    for (unsigned c = 0; c < 8; c++) {
        IOLog("K-tmr: shot %u c%u irq %u fast %u disabled %u masked %u spurious %u past %u | timer-ended waits %u delay %u\n", shot, c,
              armcpu_core_timer[c], armcpu_tmr_fast[c], armcpu_tmr_disabled[c], armcpu_tmr_masked[c], armcpu_tmr_spurious[c],
              armcpu_tmr_past[c], hakios_texp_count[c], hakios_texp_delay[c]);
    }
''' + s[j:]
a = '''extern "C" uint64_t hakios_texp_tid[8], hakios_texp_event[8], hakios_texp_lr[8][10];
'''
assert s.count(a) == 1
s = s.replace(a, '')
assert 'hakios_texp_lr' not in s and 'hakios_texp_tid' not in s
open(p, 'w').write(s)

patch(root + '/package/Tb375fcTouchDiag.cpp', [
    ('''    uint32_t status = 0, spin = 0;
    for (;; spin++) {''', '''    uint32_t status = 0, spin = 0;
    static int htspin = -1;   // v44: htspin=1 polls without IODelay(1) (which blocks on a timer while cpu_idle_latency is 0)
    if (htspin < 0) {unsigned v = 0; PE_parse_boot_argn("htspin", &v, sizeof v); htspin = v == 1;}
    for (;; spin++) {'''),
    ('''        if ((t - t0 > limit && spin >= 1000) || spin >= 2000000) break;
        IODelay(1);''', '''        if ((t - t0 > limit && spin >= 1000) || spin >= 2000000) break;
        if (!htspin) IODelay(1);'''),
])
print('v44 package applied')
