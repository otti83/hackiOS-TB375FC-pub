#!/usr/bin/env python3
r'''HakiOS v53c on top of v53b (ba11ec4), after the reviewer v53b review (still CHANGES REQUIRED):
1. The PERF_STATE restore is its own kernel thread (hkPerfRestoreThread, started with the measurement thread): it waits on the uptime clock for
   hakios-stop-after - 15 s (150 s without the arg) and writes the boot values back; it does not depend on the measurement thread.
2. Only the registers of cpufreq-hw domains 0 and 1 are touched (no domain 2, no DVFSRC at all: hkPerfDvfsrc and its calls are gone).
3. The request is the LUT row closest to 75 % of the domain's maximum MHz (not the maximum); the chosen row and both MHz values are logged.
hperf keeps its meaning for bits 0 and 1; bits 2 and 3 are ignored.
Usage: v53c-patch.py <device repo>'''
import sys
root = sys.argv[1]
p = root + '/package/LegacyDisplayProbe.cpp'
s = open(p).read()


def rep(a, b):
    global s
    assert s.count(a) == 1, a[:90]
    s = s.replace(a, b)


# 2. domains 0 and 1 only in the domain reader; the DVFSRC reader is removed
rep('''    for (unsigned i = 0; i < 3; i++) {
        volatile uint32_t *d = (volatile uint32_t *)((uintptr_t)hkCsram + (uintptr_t)(dom[i] - 0x11b000ULL));
        uint32_t lut[32];''', '''    for (unsigned i = 0; i < 2; i++) {   // v53c: domains 0 and 1 only (no prime domain)
        volatile uint32_t *d = (volatile uint32_t *)((uintptr_t)hkCsram + (uintptr_t)(dom[i] - 0x11b000ULL));
        uint32_t lut[32];''')
a = s.index('static void hkPerfDvfsrc(')
b = s.index('// Write the boot PERF_STATE back')
s = s[:a] + s[b:]
for call in ('    hkPerfDvfsrc("before", false);\n', '        if (perf & 8) hkPerfDvfsrc("request", true);\n',
             '        hkPerfDvfsrc("after", false);\n', '    hkPerfDvfsrc("+60s", false);\n'):
    rep(call, '')
rep('hkPerfDomains("before", perf & 7, false);', 'hkPerfDomains("before", perf & 3, false);')
rep('hkPerfDomains("request", perf & 7, true);', 'hkPerfDomains("request", perf & 3, true);')

# 3. a moderate request: the row closest to 75 % of the maximum
rep(r'''        d[0x88 / 4] = best;
        IOLog("K-perf: %s dom%u: requested row %u (%u MHz)\n", tag, i, best, lut[best]);''',
    r'''        unsigned want = lut[best] * 3 / 4, pick = best, bestDiff = ~0u;
        for (unsigned r = 0; r < rows; r++) {
            const unsigned diff = lut[r] > want ? lut[r] - want : want - lut[r];
            if (diff < bestDiff) {bestDiff = diff; pick = r;}
        }
        d[0x88 / 4] = pick;
        IOLog("K-perf: %s dom%u: requested row %u (%u MHz): the row closest to 75 %% (%u MHz) of the maximum %u MHz (row %u); boot row %u\n", tag, i, pick, lut[pick], want, lut[best], best, perf);''')

# 1. the restore in its own thread
a = s.index('    // v53b: keep the request for the run')
b = s.index('}\n', s.index('hkPerfDomains("restored", 0, false);', a)) + 2
s = s[:a] + '}\n' + s[b:]
rep('static void hakios_perf_start(void) {\n    void *th = nullptr;\n    if (hk_kernel_thread_start(hkPerfThread, nullptr, &th) == 0) hk_thread_deallocate(th);\n    else IOLog("K-perf: kernel_thread_start failed\\n");\n}',
    r'''// The restore does not depend on the measurement thread: it waits on the uptime clock and writes the boot PERF_STATE back 15 s before the STOP.
static void hkPerfRestoreThread(void *, int) {
    unsigned stop = 0;
    PE_parse_boot_argn("hakios-stop-after", &stop, sizeof stop);
    const uint64_t at = stop > 15 ? stop - 15 : 150;
    for (;;) {
        uint64_t ns = 0;
        absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
        if (ns / 1000000000ULL >= at) break;
        IOSleep(500);
    }
    hkPerfRestore();
    IOSleep(300);
    hkPerfDomains("restored", 0, false);
}
static void hakios_perf_start(void) {
    void *th = nullptr;
    if (hk_kernel_thread_start(hkPerfThread, nullptr, &th) == 0) hk_thread_deallocate(th);
    else IOLog("K-perf: kernel_thread_start failed\n");
    th = nullptr;
    if (hk_kernel_thread_start(hkPerfRestoreThread, nullptr, &th) == 0) hk_thread_deallocate(th);
    else IOLog("K-perf: restore kernel_thread_start failed\n");
}''')
open(p, 'w').write(s)

t = open(root + '/scripts/v53b-menu.sh').read()
a = "(hperf=3: A510 and A715 domains)"
assert t.count(a) == 1
t = t.replace(a, "(hperf=3: A510 and A715 domains at ~75 % of their maximum)")
t = t.replace('GPU + FLIP + CPU/DRAM FREQUENCY MEASURED AND HIGHEST OPP REQUESTED', 'GPU + FLIP + CPU FREQUENCY MEASURED, OPP REQUESTED')
t = t.replace("'HakiOS v53 ", "'HakiOS v53c ")
t = t.replace('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v53c: v53b menu, only the title of m8g (hperf=3 now requests ~75 % of the maximum; no DVFSRC, no domain 2).\n', 1)
open(root + '/scripts/v53c-menu.sh', 'w').write(t)
print('v53c patch applied')
