#!/usr/bin/env python3
"""HakiOS v41 (reviewer v40 review 2, item 5; notes/cpu/v41-build.md): package/LegacyDisplayProbe.cpp on top of v40 (d15007e).
fbThread printed hkGenNext, the generation counters and hkWait with plain reads outside hkGenLock, so a count and its sum could come
from different moments. Now hakios_disp_pacing_line copies them under hkGenLock and computes the means after unlocking. (The
since-boot gap histograms hkGap* stay plain single-writer counters, as stated in their comment.)
"""
import sys
root = sys.argv[1]
p = root + '/package/LegacyDisplayProbe.cpp'
s = open(p).read()


def rep(a, b, n=1):
    global s
    assert s.count(a) == n, (s.count(a), a[:120])
    s = s.replace(a, b)


rep('''    IOLog("K-disp2: shot %u generations %u: cancelled %llu dropped %llu failed-attempts %llu revalidated %llu offer-unknown %llu stale-ends %llu "
          "stale-gpu %u\\n", shot, hkGenNext, hkSwapCancelled, hkSwapDropped, hkSwapFailed, hkSwapRevalidated, hkSwapUnknown, hkSwapStale,
          hakios_gpu_stale_completions);
    static const char *const pathName[5] = {"direct", "gpu", "cpu", "blank", "retry"};
    for (unsigned i = 0; i < 5; i++) {
        const HkWait &w = hkWait[i];''', '''    // v41: one consistent copy of the generation statistics (taken under hkGenLock, printed after it).
    uint32_t genNext;
    uint64_t cancelled, dropped, failed, revalidated, unknown, stale;
    HkWait waits[5];
    {
        const boolean_t ie = hkGenLock();
        genNext = hkGenNext;
        cancelled = hkSwapCancelled; dropped = hkSwapDropped; failed = hkSwapFailed;
        revalidated = hkSwapRevalidated; unknown = hkSwapUnknown; stale = hkSwapStale;
        for (unsigned i = 0; i < 5; i++) waits[i] = hkWait[i];
        hkGenUnlock(ie);
    }
    IOLog("K-disp2: shot %u generations %u: cancelled %llu dropped %llu failed-attempts %llu revalidated %llu offer-unknown %llu stale-ends %llu "
          "stale-gpu %u\\n", shot, genNext, cancelled, dropped, failed, revalidated, unknown, stale, hakios_gpu_stale_completions);
    static const char *const pathName[5] = {"direct", "gpu", "cpu", "blank", "retry"};
    for (unsigned i = 0; i < 5; i++) {
        const HkWait &w = waits[i];''')
open(p, 'w').write(s)
print('v41 probe applied')
