#!/usr/bin/env python3
r'''HakiOS v54b on top of v54 (e0120ba), after the reviewer v54 safety review (NOT SAFE; its fixable points):
1. hkRestoreReady / hkClosed / hkDeadlineS are accessed only through __atomic loads and stores (release on publish, acquire on read).
2. The restore verifies by reading PERF_STATE back: up to 3 writes per domain; a domain that still does not read back stays marked as requested
   (logged "RESTORE NOT CONFIRMED") and the restore thread retries it 0.3 s and 5 s later (the gate stays closed, so no new request can intervene).
The missing thermal guard (the third point) is not fixable off the device and is unchanged: default hperf=3, prime only with bit 2.
Usage: v54b-patch.py <device repo>'''
import sys
root = sys.argv[1]
p = root + '/package/LegacyDisplayProbe.cpp'
s = open(p).read()


def rep(a, b):
    global s
    assert s.count(a) == 1, a[:90]
    s = s.replace(a, b)


rep('static volatile bool hkRestoreReady, hkClosed;\nstatic volatile uint64_t hkDeadlineS;',
    'static bool hkRestoreReady, hkClosed;   // v54b: only __atomic accesses\nstatic uint64_t hkDeadlineS;')
rep('ok = hkRestoreReady && !hkClosed && hkUptimeS() < hkDeadlineS;',
    'ok = __atomic_load_n(&hkRestoreReady, __ATOMIC_ACQUIRE) && !__atomic_load_n(&hkClosed, __ATOMIC_ACQUIRE) && hkUptimeS() < __atomic_load_n(&hkDeadlineS, __ATOMIC_ACQUIRE);')
rep('    hkClosed = true;   // v54: from here on no request can be made\n',
    '    __atomic_store_n(&hkClosed, true, __ATOMIC_RELEASE);   // v54: from here on no request can be made\n')
rep('    hkDeadlineS = at;\n    __atomic_store_n(&hkRestoreReady, true, __ATOMIC_SEQ_CST);',
    '    __atomic_store_n(&hkDeadlineS, at, __ATOMIC_RELEASE);\n    __atomic_store_n(&hkRestoreReady, true, __ATOMIC_RELEASE);')
rep('for (unsigned w = 0; w < 50 && !hkRestoreReady; w++) IOSleep(100);',
    'for (unsigned w = 0; w < 50 && !__atomic_load_n(&hkRestoreReady, __ATOMIC_ACQUIRE); w++) IOSleep(100);')
rep(r'''        d[0x88 / 4] = hkBootPerf[i];
        hkRequested[i] = false;
        IOLog("K-perf: restore dom%u: PERF_STATE written back to the boot value %u (now %u)\n", i, hkBootPerf[i], d[0x88 / 4]);''',
    r'''        unsigned tries = 0;
        for (; tries < 3; tries++) {   // v54b: confirmed by reading it back
            d[0x88 / 4] = hkBootPerf[i];
            IOSleep(2);
            if (d[0x88 / 4] == hkBootPerf[i]) break;
        }
        if (tries < 3) {
            hkRequested[i] = false;
            IOLog("K-perf: restore dom%u: PERF_STATE written back to the boot value %u (now %u, %u write(s))\n", i, hkBootPerf[i], d[0x88 / 4], tries + 1);
        } else {
            IOLog("K-perf: restore dom%u: RESTORE NOT CONFIRMED (boot value %u, reads %u): will retry\n", i, hkBootPerf[i], d[0x88 / 4]);
        }''')
rep('''    hkPerfRestore();
    IOSleep(300);
    hkPerfDomains("restored", 0, false);''', '''    hkPerfRestore();
    IOSleep(300);
    hkPerfRestore();   // v54b: retries what did not read back (nothing left in the normal case)
    hkPerfDomains("restored", 0, false);
    IOSleep(5000);
    hkPerfRestore();''')
open(p, 'w').write(s)

t = open(root + '/scripts/v54-menu.sh').read()
t = t.replace("'HakiOS v54 ", "'HakiOS v54b ")
t = t.replace('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v54b: v54 menu, only the title of m8g.\n', 1)
open(root + '/scripts/v54b-menu.sh', 'w').write(t)
print('v54b patch applied')
