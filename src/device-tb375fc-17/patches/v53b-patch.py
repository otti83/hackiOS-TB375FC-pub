#!/usr/bin/env python3
r'''HakiOS v53b on top of v53 (a8bf557), after the reviewer v53 review (CHANGES REQUIRED):
1. CPU requests only for domains whose HW_STATE bit0 is already 1; ENABLE is never written (the domain is skipped and logged).
2. Default entry hperf=3 (domains 0 and 1 only; no prime domain 2, no DRAM bit 3). The code for domain 2 / DRAM stays behind the other bits.
3. The boot PERF_STATE of every domain that was requested is saved; the max request is kept during the run and written back
   15 s before the STOP (hakios-stop-after, measured on the uptime clock; if the arg is absent: at +60 s), then re-sampled.
Usage: v53b-patch.py <device repo>'''
import sys
root = sys.argv[1]
p = root + '/package/LegacyDisplayProbe.cpp'
s = open(p).read()


def rep(a, b):
    global s
    assert s.count(a) == 1, a[:90]
    s = s.replace(a, b)


# 1. never write ENABLE
a = s.index('        if (!(hw & 1)) {\n            d[0x84 / 4] = 1;')
b = s.index('        d[0x88 / 4] = best;', a)
s = s[:a] + r'''        if (!(hw & 1)) {IOLog("K-perf: %s dom%u: HW_STATE bit0 is clear: skipped (ENABLE is never written)\n", tag, i); continue;}
        hkBootPerf[i] = perf; hkRequested[i] = true;
''' + s[b:]
rep('static volatile uint32_t *hkCsram;\n', 'static volatile uint32_t *hkCsram;\nstatic uint32_t hkBootPerf[3];\nstatic bool hkRequested[3];\n')

# 3. restore before the STOP
rep('static void hkPerfThread(void *, int) {', r'''// Write the boot PERF_STATE back to every domain that was requested (the max request is kept during the run).
static void hkPerfRestore(void) {
    static const uint64_t dom[3] = {0x11bc10ULL, 0x11bd30ULL, 0x11be50ULL};
    if (!hkCsram) return;
    for (unsigned i = 0; i < 3; i++) {
        if (!hkRequested[i]) continue;
        volatile uint32_t *d = (volatile uint32_t *)((uintptr_t)hkCsram + (uintptr_t)(dom[i] - 0x11b000ULL));
        d[0x88 / 4] = hkBootPerf[i];
        hkRequested[i] = false;
        IOLog("K-perf: restore dom%u: PERF_STATE written back to the boot value %u (now %u)\n", i, hkBootPerf[i], d[0x88 / 4]);
    }
}
static void hkPerfThread(void *, int) {''')
rep('''    IOSleep(60000);
    hkPerfDomains("+60s", 0, false);
    hkPerfDvfsrc("+60s", false);
    hkPerfSpeeds("+60s");
}''', r'''    IOSleep(60000);
    hkPerfDomains("+60s", 0, false);
    hkPerfDvfsrc("+60s", false);
    hkPerfSpeeds("+60s");
    // v53b: keep the request for the run, put the boot value back 15 s before the STOP (uptime clock; without the arg, now)
    unsigned stop = 0;
    PE_parse_boot_argn("hakios-stop-after", &stop, sizeof stop);
    uint64_t ns = 0;
    absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
    const uint64_t nowS = ns / 1000000000ULL;
    if (stop > 15 && nowS + 15 < stop) IOSleep((uint32_t)((stop - 15 - nowS) * 1000));
    hkPerfRestore();
    IOSleep(300);
    hkPerfDomains("restored", 0, false);
}''')
open(p, 'w').write(s)

t = open(root + '/scripts/v53-menu.sh').read()
a = "m8g_args = m8g_args + ' hperf=15'"
assert t.count(a) == 1
t = t.replace(a, "m8g_args = m8g_args + ' hperf=3'")
a = "(hperf=15)"
assert t.count(a) == 1
t = t.replace(a, "(hperf=3: A510 and A715 domains)")
t = t.replace('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v53b: v53 menu, DEFAULT m8g hperf=3 (domains 0 and 1, no prime, no DRAM request).\n', 1)
open(root + '/scripts/v53b-menu.sh', 'w').write(t)
print('v53b patch applied')
