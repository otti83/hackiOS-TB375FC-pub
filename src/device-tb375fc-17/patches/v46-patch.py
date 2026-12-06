#!/usr/bin/env python3
"""HakiOS v46 on top of v45 (ae24bbc). notes: MANIFEST v46 / notes/cpu/v46-review-brief.md.
1. GopFramebuffer board copy (on the v43 copy): the fast copy runs on the display work loop thread only (no helper threads: gopfb-fcthreads
   is ignored, fcStartHelpers creates none, so fcCopy always copies the single band itself and never waits for anyone; the
   helper-stop/hold path of reviewer v43 item 3 cannot occur). And reviewer v43 item 2: at the take-over, after both mappings exist, the
   attribute of the VA actually used (gFcMap, first and last page) is translated again with AT S1E1W; not 0x44 (Normal NC) or the
   same VA as the uncached boot mapping -> no fast path for good (K-fc taken 4).
2. Mt6897GpuPower.cpp: the OPP table line also prints the sign-off points OPP 16, 36 and 52 (kHz), for choosing hgpu-mhz later.
Usage: v46-patch.py <device repo>"""
import sys
root = sys.argv[1]


def patch(path, pairs):
    s = open(path).read()
    for a, b in pairs:
        assert s.count(a) == 1, (path, s.count(a), a[:100])
        s = s.replace(a, b)
    open(path, 'w').write(s)


patch(root + '/drivers/GopFramebuffer/NativeLegacyDisplay.cpp', [
    ('''    unsigned bands=4;PE_parse_boot_argn("gopfb-fcthreads",&bands,sizeof bands);
    if(bands<1)bands=1;
    if(bands>8)bands=8;''',
     '''    unsigned bands=1;   // HakiOS v46: no helper threads; the copy runs on the display work loop only (gopfb-fcthreads ignored)'''),
    ('''    owner=hakios_screen_owner();
    if(owner!=1){gFcWC=false;hakios_fastcopy[14]=2;hakios_fastcopy[2]=owner;return;}
    __atomic_store_n(&hakios_scanout_wc_pa''',
     '''    owner=hakios_screen_owner();
    if(owner!=1){gFcWC=false;hakios_fastcopy[14]=2;hakios_fastcopy[2]=owner;return;}
    // v46 (reviewer v43 item 2): the attribute of the VA every write path will use, re-checked now that both mappings exist.
    {
        const uintptr_t va=uintptr_t(gFcMap->getVirtualAddress());
        const uint64_t first=fcPar(va),last=fcPar(va+gFcMap->getLength()-1);
        if(!fcIsWC(first) || !fcIsWC(last) || va==uintptr_t(scanoutBootVA)){gFcWC=false;hakios_fastcopy[14]=4;hakios_fastcopy[2]=first;return;}
    }
    __atomic_store_n(&hakios_scanout_wc_pa'''),
    ('''static void fcTakeOver() {''', '''static uintptr_t scanoutBootVA;   // v46: the uncached boot mapping's VA (set by startHardware)
static void fcTakeOver() {'''),
    ('''        IOMemoryMap *mapping=provider->mapDeviceMemoryWithIndex(0,kIOMapInhibitCache);
        if(!mapping)return false;''', '''        IOMemoryMap *mapping=provider->mapDeviceMemoryWithIndex(0,kIOMapInhibitCache);
        if(!mapping)return false;
        scanoutBootVA=uintptr_t(mapping->getVirtualAddress());   // v46'''),
])
patch(root + '/package/Mt6897GpuPower.cpp', [
    ('''    IOLog("K-gpu: opp table: %d OPPs, OPP 0 %u kHz .. OPP %d %u kHz\\n", n, first_khz, n - 1, last_khz);''',
     '''    IOLog("K-gpu: opp table: %d OPPs, OPP 0 %u kHz .. OPP %d %u kHz; sign-off OPP 16 %u, 36 %u, 52 %u kHz\\n", n, first_khz, n - 1, last_khz,
          n > 16 ? opp_khz[16] : 0, n > 36 ? opp_khz[36] : 0, n > 52 ? opp_khz[52] : 0);   // v46'''),
])
# menu: v45 + non-default m8f = m8g + gopfb-fastcopy=1
p = root + '/scripts/v45-menu.sh'
t = open(p).read()


def rep(a, b):
    global t
    assert t.count(a) == 1, a[:80]
    t = t.replace(a, b)


rep('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v46: v45 menu + non-default m8f = m8g + gopfb-fastcopy=1 (single-thread NEON copy, confirmed WC). DEFAULT m8g 300 s.\n')
rep("m8t_args = m8g_args + ' htspin=1'\n", "m8t_args = m8g_args + ' htspin=1'\nm8f_args = m8g_args + ' gopfb-fastcopy=1'   # v46\nassert len(m8f_args) < 1000, len(m8f_args)\n")
i = t.index("       + entry('m8', ")
t = t[:i] + "       + entry('m8f', 'HakiOS v46 FAST COPY (not default): m8g + gopfb-fastcopy=1 (single-thread NEON copy into a confirmed WC scanout) (back after ~315 s)', m8f_args)\n" + t[i:]
rep("assert dflt in ('s8',", "assert dflt in ('m8f', 's8',")
open(root + '/scripts/v46-menu.sh', 'w').write(t)
print('v46 patch applied')
