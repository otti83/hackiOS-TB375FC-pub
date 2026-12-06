#!/usr/bin/env python3
"""HakiOS v45: package/Tb375fcTouchDiag.cpp on top of v44 (5e7fce6). The SPI completion wait spaces its status reads with a timer-free
busy-wait on the counter (mach_absolute_time) of htwait microseconds (default 20; 1..1000). htwait=0 = the old IODelay(1) wait (blocks on
a timer while cpu_idle_latency is 0: the core4 timer source, v44t). v44's htspin=1 (no spacing, many more SPI errors) is gone.
The 20 ms uptime bound and the spin cap are unchanged. Usage: v45-package.py <device repo>"""
import sys
p = sys.argv[1] + '/package/Tb375fcTouchDiag.cpp'
s = open(p).read()


def rep(a, b):
    global s
    assert s.count(a) == 1, a[:100]
    s = s.replace(a, b)


rep('''    static int htspin = -1;   // v44: htspin=1 polls without IODelay(1) (which blocks on a timer while cpu_idle_latency is 0)
    if (htspin < 0) {unsigned v = 0; PE_parse_boot_argn("htspin", &v, sizeof v); htspin = v == 1;}''',
    '''    // v45: htwait=<us> between status reads as a timer-free busy-wait (default 20); htwait=0 = the old IODelay(1).
    static int htwait = -1;
    static uint64_t htwaitTicks;
    if (htwait < 0) {
        unsigned v = 20; PE_parse_boot_argn("htwait", &v, sizeof v);
        htwait = v > 1000 ? 1000 : (int)v;
        nanoseconds_to_absolutetime((uint64_t)htwait * 1000ull, &htwaitTicks);
    }''')
rep('''        if (!htspin) IODelay(1);''', '''        if (htwait == 0) {
            IODelay(1);
        } else {
            const uint64_t w0 = mach_absolute_time();
            while (mach_absolute_time() - w0 < htwaitTicks) __asm__ volatile("yield" ::: "memory");
        }''')
open(p, 'w').write(s)
print('v45 package applied')
