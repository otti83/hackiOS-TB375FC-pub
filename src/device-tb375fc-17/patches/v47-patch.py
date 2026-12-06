#!/usr/bin/env python3
"""HakiOS v47 on top of v46 (2645c7c).
1. GopFramebuffer: the CPU path's source clean+invalidate (fcFlush) is timed on its own (CNTVCT before/after), and the source mapping's
   attribute is read once per frame (AT S1E1R -> PAR_EL1): hakios_fcx[] = {flush ticks total, frames, longest, last source PAR}. The copy
   loop itself stays timed by K-disp (copies mean). Counting only.
2. Package: K-fc2 line (flush mean/max us, frames, source PAR and its attribute byte).
3. Menu (scripts/v47-menu.sh from v46): m8f removed (v46f: no gain), DEFAULT m8g with hgpu-mhz=820 (OPP 36 sign-off point, 820 MHz).
Usage: v47-patch.py <device repo>"""
import sys
root = sys.argv[1]


def patch(path, pairs):
    s = open(path).read()
    for a, b in pairs:
        assert s.count(a) == 1, (path, s.count(a), a[:100])
        s = s.replace(a, b)
    open(path, 'w').write(s)


patch(root + '/drivers/GopFramebuffer/NativeLegacyDisplay.cpp', [
    ('''static bool fcIsWC(uint64_t par)''', '''// v47: AT S1E1R (the source is mapped read-only): its PAR_EL1, for the source attribute in K-fc2.
static uint64_t fcParR(uintptr_t va) {
    const boolean_t ie=ml_set_interrupts_enabled(FALSE);
    uint64_t par;
    __asm__ volatile("at s1e1r, %1\\n\\tisb\\n\\tmrs %0, par_el1" : "=r"(par) : "r"(va) : "memory");
    ml_set_interrupts_enabled(ie);
    return par;
}
// v47: {source flush ticks total, frames, longest, last source PAR}.
extern "C" {volatile uint64_t hakios_fcx[4];}
static bool fcIsWC(uint64_t par)'''),
    ('''        if(!hkFast)fcFlush(uintptr_t(source->getVirtualAddress()),source->getLength());''',
     '''        if(!hkFast) {
            uint64_t f0;__asm__ volatile("isb\\n\\tmrs %0, cntvct_el0":"=r"(f0));
            fcFlush(uintptr_t(source->getVirtualAddress()),source->getLength());
            uint64_t f1;__asm__ volatile("isb\\n\\tmrs %0, cntvct_el0":"=r"(f1));
            hakios_fcx[0]=hakios_fcx[0]+(f1-f0);hakios_fcx[1]=hakios_fcx[1]+1;
            if(f1-f0>hakios_fcx[2])hakios_fcx[2]=f1-f0;
            hakios_fcx[3]=fcParR(uintptr_t(source->getVirtualAddress()));   // v47
        }'''),
])
patch(root + '/package/LegacyDisplayProbe.cpp', [
    ('''extern "C" volatile uint64_t hakios_fastcopy[16];''', '''extern "C" volatile uint64_t hakios_fastcopy[16];
extern "C" volatile uint64_t hakios_fcx[4];                   // v47: source flush timing and attribute'''),
    ('''    // v44: virtual-timer interrupts per core''', '''    // v47: the CPU copy's source clean+invalidate on its own (the copy loop is K-disp's "copies mean") and the source's attribute.
    {
        const uint64_t n = hakios_fcx[1], par = hakios_fcx[3];
        IOLog("K-fc2: shot %u source flush mean %llu max %llu us (frames %llu) source PAR %016llx (F %llu attr %02llx)\\n", shot,
              n ? hkTicksToUs(hakios_fcx[0] / n) : 0, hkTicksToUs(hakios_fcx[2]), n, par, par & 1, par >> 56);
    }
    // v44: virtual-timer interrupts per core'''),
])
p = root + '/scripts/v46-menu.sh'
t = open(p).read()


def rep(a, b):
    global t
    assert t.count(a) == 1, a[:80]
    t = t.replace(a, b)


rep('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v47: v46 menu without m8f; DEFAULT m8g with hgpu-mhz=820 (OPP 36 sign-off), 300 s.\n')
rep("m8f_args = m8g_args + ' gopfb-fastcopy=1'   # v46\nassert len(m8f_args) < 1000, len(m8f_args)\n",
    "assert m8g_args.count(' hgpu-mhz=502') == 1, m8g_args\nm8g_args = m8g_args.replace(' hgpu-mhz=502', ' hgpu-mhz=820', 1)   # v47: OPP 36 (820 MHz)\n")
i = t.index("       + entry('m8f', ")
t = t[:i] + t[t.index('\n', i) + 1:]
rep("'HakiOS v45 GPU COMPOSITING ON 8 CPUs, SGI IPIs, 300 s (touch SPI wait htwait=20 us, K-tmr)", "'HakiOS v47 GPU COMPOSITING ON 8 CPUs, SGI IPIs, GPU 820 MHz (OPP 36), 300 s")
rep("assert dflt in ('m8f', 's8',", "assert dflt in ('s8',")
open(root + '/scripts/v47-menu.sh', 'w').write(t)
print('v47 patch applied')
