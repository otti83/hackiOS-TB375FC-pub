#!/usr/bin/env python3
r'''HakiOS v54 on top of v53c (28ebaee), after v53c run 2 (clocks raised, frames 24-28 ms):
1. Domain 2 (prime, cpufreq-hw @0x11be50) can be requested: hperf bit 2. Only the domains whose bit is set are read or written at all.
2. Thermal guard: NOT built. The MT6897 LVTS can be read (firmware-managed, read-only, buntOS patch 0078) but a temperature needs the
   efuse calibration decode of four nvmem cells (golden temperature, per-sensor counts, high-temperature variant) that cannot be validated
   without the device; a wrong constant reads too cold, which is worse than no guard. So, as agreed for that case: the default stays hperf=3
   (domains 0 and 1 at ~75 % of their maximum), the prime domain is behind bit 2, and the reason is logged at the start (K-perf: thermal guard).
3. Request/restore synchronisation (reviewer v53c): the restore thread is started first and publishes its deadline (hakios-stop-after - 15 s, uptime
   clock) and a ready flag; the measurement thread waits for that flag; every request is made under an IOLock, only if the restore thread is
   ready, not closed and the deadline has not passed; the restore takes the same lock, closes the gate, then writes the boot values back.
4. A ring marker before the CSRAM mapping and before the first access of each domain.
Usage: v54-patch.py <device repo>'''
import sys
root = sys.argv[1]
p = root + '/package/LegacyDisplayProbe.cpp'
s = open(p).read()


def rep(a, b):
    global s
    assert s.count(a) == 1, a[:90]
    s = s.replace(a, b)


rep('''static volatile uint32_t *hkCsram;
static uint32_t hkBootPerf[3];
static bool hkRequested[3];
static void hkPerfDomains(const char *tag, unsigned mask, bool request) {
    static const uint64_t dom[3] = {0x11bc10ULL, 0x11bd30ULL, 0x11be50ULL};
    if (!hkCsram) hkCsram = (volatile uint32_t *)ml_io_map((vm_offset_t)0x11b000, 0x1000);
    if (!hkCsram) {IOLog("K-perf: %s ml_io_map of CSRAM failed\\n", tag); return;}
    for (unsigned i = 0; i < 2; i++) {   // v53c: domains 0 and 1 only (no prime domain)
        volatile uint32_t *d = (volatile uint32_t *)((uintptr_t)hkCsram + (uintptr_t)(dom[i] - 0x11b000ULL));
''', r'''static volatile uint32_t *hkCsram;
static uint32_t hkBootPerf[3];
static bool hkRequested[3];
// v54: which domains this run touches at all (hperf bits 0..2), the lock that serialises request and restore, and the restore gate.
static unsigned hkMask;
static IOLock *hkLock;
static volatile bool hkRestoreReady, hkClosed;
static volatile uint64_t hkDeadlineS;
static bool hkMarked[3];
static uint64_t hkUptimeS(void) {
    uint64_t ns = 0;
    absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
    return ns / 1000000000ULL;
}
static void hkPerfDomains(const char *tag, unsigned mask, bool request) {
    static const uint64_t dom[3] = {0x11bc10ULL, 0x11bd30ULL, 0x11be50ULL};
    (void)mask;
    if (!hkMask) return;
    if (!hkCsram) {
        IOLog("K-perf: marker: about to map the CSRAM page 0x11b000\n");
        hkCsram = (volatile uint32_t *)ml_io_map((vm_offset_t)0x11b000, 0x1000);
    }
    if (!hkCsram) {IOLog("K-perf: %s ml_io_map of CSRAM failed\\n", tag); return;}
    for (unsigned i = 0; i < 3; i++) {   // v54: only the domains of hperf (default 3: 0 and 1)
        if (!(hkMask & (1u << i))) continue;
        volatile uint32_t *d = (volatile uint32_t *)((uintptr_t)hkCsram + (uintptr_t)(dom[i] - 0x11b000ULL));
        if (!hkMarked[i]) {hkMarked[i] = true; IOLog("K-perf: marker: about to read dom%u @%#llx (first access of this domain)\n", i, dom[i]);}
''')

rep('''        if (!request || !(mask & (1u << i))) continue;
        if (!(hw & 1)) {IOLog("K-perf: %s dom%u: HW_STATE bit0 is clear: skipped (ENABLE is never written)\\n", tag, i); continue;}
        hkBootPerf[i] = perf; hkRequested[i] = true;
        unsigned want''', '''        if (!request) continue;
        if (!(hw & 1)) {IOLog("K-perf: %s dom%u: HW_STATE bit0 is clear: skipped (ENABLE is never written)\\n", tag, i); continue;}
        unsigned want''')
rep('''        d[0x88 / 4] = pick;
        IOLog("K-perf: %s dom%u: requested row''', '''        bool ok = false;
        if (hkLock) {
            IOLockLock(hkLock);
            ok = hkRestoreReady && !hkClosed && hkUptimeS() < hkDeadlineS;   // v54: no request without a live restore, none after its deadline
            if (ok) {hkBootPerf[i] = perf; hkRequested[i] = true; d[0x88 / 4] = pick;}
            IOLockUnlock(hkLock);
        }
        if (!ok) {IOLog("K-perf: %s dom%u: NOT requested (restore thread not ready, gate closed or deadline passed)\\n", tag, i); continue;}
        IOLog("K-perf: %s dom%u: requested row''')

rep('''    if (!hkCsram) return;
    for (unsigned i = 0; i < 3; i++) {
        if (!hkRequested[i]) continue;
        volatile uint32_t *d = (volatile uint32_t *)((uintptr_t)hkCsram + (uintptr_t)(dom[i] - 0x11b000ULL));
        d[0x88 / 4] = hkBootPerf[i];
        hkRequested[i] = false;
        IOLog("K-perf: restore dom%u: PERF_STATE written back to the boot value %u (now %u)\\n", i, hkBootPerf[i], d[0x88 / 4]);
    }
}''', '''    if (!hkLock) return;
    IOLockLock(hkLock);
    hkClosed = true;   // v54: from here on no request can be made
    for (unsigned i = 0; i < 3 && hkCsram; i++) {
        if (!hkRequested[i]) continue;
        volatile uint32_t *d = (volatile uint32_t *)((uintptr_t)hkCsram + (uintptr_t)(dom[i] - 0x11b000ULL));
        d[0x88 / 4] = hkBootPerf[i];
        hkRequested[i] = false;
        IOLog("K-perf: restore dom%u: PERF_STATE written back to the boot value %u (now %u)\\n", i, hkBootPerf[i], d[0x88 / 4]);
    }
    IOLockUnlock(hkLock);
}''')

# the measurement thread: no argument parsing of its own, waits for the restore thread
rep('''static void hkPerfThread(void *, int) {
    unsigned perf = 0;
    PE_parse_boot_argn("hperf", &perf, sizeof perf);
    IOSleep(3000);
    IOLog("K-perf: start, hperf=%u\\n", perf);
    hkPerfDomains("before", perf & 3, false);
    hkPerfSpeeds("before");
    if (perf) {
        hkPerfDomains("request", perf & 3, true);''', '''static void hkPerfThread(void *, int) {
    const unsigned perf = hkMask;
    IOSleep(3000);
    IOLog("K-perf: start, hperf=%u\\n", perf);
    IOLog("K-perf: thermal guard: not available in this build (the MT6897 LVTS needs an efuse calibration decode that cannot be validated off the device); "
          "default hperf=3 = domains 0 and 1 at ~75 %% of their maximum, the prime domain only with hperf bit 2\\n");
    for (unsigned w = 0; w < 50 && !hkRestoreReady; w++) IOSleep(100);   // v54: the restore thread must be up before any request
    hkPerfDomains("before", perf, false);
    hkPerfSpeeds("before");
    if (perf) {
        hkPerfDomains("request", perf, true);''')

rep('''    unsigned stop = 0;
    PE_parse_boot_argn("hakios-stop-after", &stop, sizeof stop);
    const uint64_t at = stop > 15 ? stop - 15 : 150;
    for (;;) {
        uint64_t ns = 0;
        absolutetime_to_nanoseconds(mach_absolute_time(), &ns);
        if (ns / 1000000000ULL >= at) break;
        IOSleep(500);
    }''', '''    unsigned stop = 0;
    PE_parse_boot_argn("hakios-stop-after", &stop, sizeof stop);
    const uint64_t at = stop > 15 ? stop - 15 : 150;
    hkDeadlineS = at;
    __atomic_store_n(&hkRestoreReady, true, __ATOMIC_SEQ_CST);   // v54: published before any request is possible
    for (;;) {
        if (hkUptimeS() >= at) break;
        IOSleep(500);
    }''')

rep('''static void hakios_perf_start(void) {
    void *th = nullptr;
    if (hk_kernel_thread_start(hkPerfThread, nullptr, &th) == 0) hk_thread_deallocate(th);
    else IOLog("K-perf: kernel_thread_start failed\\n");
    th = nullptr;
    if (hk_kernel_thread_start(hkPerfRestoreThread, nullptr, &th) == 0) hk_thread_deallocate(th);
    else IOLog("K-perf: restore kernel_thread_start failed\\n");
}''', '''static void hakios_perf_start(void) {
    unsigned perf = 0;
    PE_parse_boot_argn("hperf", &perf, sizeof perf);
    hkMask = perf & 7;   // v54: bit 2 = the prime domain; bit 3 (DRAM) no longer exists
    hkLock = IOLockAlloc();
    void *th = nullptr;
    // v54: the restore thread first, so that it is the one that opens the gate for the requests
    if (hk_kernel_thread_start(hkPerfRestoreThread, nullptr, &th) == 0) hk_thread_deallocate(th);
    else IOLog("K-perf: restore kernel_thread_start failed: no request will be made\\n");
    th = nullptr;
    if (hk_kernel_thread_start(hkPerfThread, nullptr, &th) == 0) hk_thread_deallocate(th);
    else IOLog("K-perf: kernel_thread_start failed\\n");
}''')
open(p, 'w').write(s)

t = open(root + '/scripts/v53c-menu.sh').read()
a = "(hperf=3: A510 and A715 domains at ~75 % of their maximum)"
assert t.count(a) == 1
t = t.replace(a, "(hperf=3: A510 and A715 domains at ~75 % of their maximum; prime with hperf=7)")
t = t.replace("'HakiOS v53c ", "'HakiOS v54 ")
t = t.replace('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v54: v53c menu, only the title of m8g (hperf=3 unchanged; hperf bit 2 = prime domain, no thermal guard in this build).\n', 1)
open(root + '/scripts/v54-menu.sh', 'w').write(t)
print('v54 patch applied')
