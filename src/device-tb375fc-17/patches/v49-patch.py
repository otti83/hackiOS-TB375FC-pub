#!/usr/bin/env python3
"""HakiOS v49 on top of v48 (f3be75b): READ-ONLY scanout diagnostics (notes/cpu/v49-build.md).
1. GopFramebuffer noteSurface (first 4 distinct surfaces the render server swaps): also records the first physical segment (PA, length), the
   number of physically contiguous RUNS (adjacent segments merged) and how many bytes the walk covered (native_legacy_surf2[4*k..]).
2. LegacyDisplayProbe hakios_disp_pacing_line: at most twice (shots where surfaces were seen), K-scan lines: per surface size / segments / runs /
   first PA / largest / whole-surface-contiguous; and read-only dumps of OVL0 (0x14402000) and OVL1 (0x14602000) through ml_io_map (one 4 KiB page
   each, 32-bit reads only, no writes). Offsets from Linux drivers/gpu/drm/mediatek/mtk_disp_ovl.c: STA 0x000, EN 0x00c, ROI_SIZE 0x020,
   DATAPATH_CON 0x024, SRC_CON 0x02c, L0_CON 0x030, L0_SRC_SIZE 0x038, L0_OFFSET 0x03c, L0_PITCH 0x044, L0_ADDR 0xf40 (layer n: +0x20*n).
Usage: v49-patch.py <device repo>"""
import sys
root = sys.argv[1]

p = root + '/drivers/GopFramebuffer/NativeLegacyDisplay.cpp'
s = open(p).read()
def rep(a, b):
    global s
    assert s.count(a) == 1, a[:80]
    s = s.replace(a, b)
rep('extern "C" {volatile uint32_t native_legacy_surfaces[14];}',
    'extern "C" {volatile uint32_t native_legacy_surfaces[14];}\n'
    '// HakiOS v49 (read-only diagnostic): per surface {first segment PA, its length, contiguous runs, bytes walked}.\n'
    'extern "C" {volatile uint64_t native_legacy_surf2[16];}')
rep('''    uint32_t segments=0;uint64_t largest=0;
    for(IOByteCount offset=0,length=0;offset<memory->getLength() && segments<100000;offset+=length,++segments) {
        if(!memory->getPhysicalSegment(offset,&length,kIOMemoryMapperNone) || !length)break;
        if(length>largest)largest=length;
    }
    memory->complete();''',
'''    uint32_t segments=0;uint64_t largest=0;
    uint64_t firstPa=0,firstLen=0,runs=0,prevEnd=0,walked=0;   // v49
    for(IOByteCount offset=0,length=0;offset<memory->getLength() && segments<100000;offset+=length,++segments) {
        const addr64_t segPa=memory->getPhysicalSegment(offset,&length,kIOMemoryMapperNone);
        if(!segPa || !length)break;
        if(length>largest)largest=length;
        if(!segments){firstPa=segPa;firstLen=length;}
        if(!runs || segPa!=prevEnd)++runs;
        prevEnd=segPa+length;walked=offset+length;
    }
    memory->complete();
    native_legacy_surf2[4*k]=firstPa;native_legacy_surf2[4*k+1]=firstLen;native_legacy_surf2[4*k+2]=runs;native_legacy_surf2[4*k+3]=walked;''')
open(p, 'w').write(s)

p = root + '/package/LegacyDisplayProbe.cpp'
s = open(p).read()
rep('''    // v44: virtual-timer interrupts per core (ArmCpu: total''',
'''    hakios_scan_report(shot);   // v49
    // v44: virtual-timer interrupts per core (ArmCpu: total''')
rep('''// v39: one line per fb shot (from Tb375fcTouchDiag.cpp dispLine), next to K-disp.''',
'''// HakiOS v49 (read-only diagnostic, notes/cpu/v49-build.md): can the panel scan the render server's surfaces directly (no M4U)? Needs the
// surfaces physically contiguous and OVL's L0_ADDR to take physical addresses. Reports at most twice, from the first shots after surfaces were seen.
extern "C" volatile uint32_t native_legacy_surfaces[14];
extern "C" volatile uint64_t native_legacy_surf2[16];
extern "C" vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);
static void hakios_ovl_line(const char *name, uint64_t phys, volatile uint32_t **map, unsigned shot) {
    if (!*map) *map = (volatile uint32_t *)ml_io_map((vm_offset_t)phys, 0x1000);   // one page, device mapping, only ever read
    volatile uint32_t *r = *map;
    if (!r) {IOLog("K-scan: shot %u %s @%#llx ml_io_map failed\\n", shot, name, phys); return;}
    // mtk_disp_ovl.c: STA 0x000, EN 0x00c, ROI_SIZE 0x020, DATAPATH_CON 0x024, SRC_CON 0x02c, L0_CON 0x030, L0_SRC_SIZE 0x038, L0_OFFSET 0x03c,
    // L0_PITCH 0x044, L0_ADDR 0xf40.
    const uint32_t sta = r[0x000 / 4], en = r[0x00c / 4], roi = r[0x020 / 4], dp = r[0x024 / 4], src = r[0x02c / 4], con = r[0x030 / 4];
    const uint32_t ssz = r[0x038 / 4], off = r[0x03c / 4], pitch = r[0x044 / 4], addr = r[0xf40 / 4], addr1 = r[0xf60 / 4];
    IOLog("K-scan: shot %u %s @%#llx STA %08x EN %08x ROI %08x DATAPATH %08x SRC_CON %08x (layers %x) L0_CON %08x L0_SRC_SIZE %08x L0_OFFSET %08x "
          "L0_PITCH %08x L0_ADDR %08x L1_ADDR %08x\\n", shot, name, phys, sta, en, roi, dp, src, src & 0xf, con, ssz, off, pitch, addr, addr1);
}
void hakios_scan_report(unsigned shot) {
    static unsigned reported;
    static volatile uint32_t *ovl0, *ovl1;
    const uint32_t seen = native_legacy_surfaces[0];
    if (reported >= 2 || !seen) return;
    ++reported;
    IOLog("K-scan: shot %u render-server surfaces seen %u (%u swaps); LK scanout 0xfc16f000 2944x1840 stride 11776\\n", shot, seen, native_legacy_surfaces[1]);
    for (unsigned k = 0; k < 4 && k < seen; k++) {
        const uint32_t size = native_legacy_surfaces[2 + 3 * k], segs = native_legacy_surfaces[3 + 3 * k], big = native_legacy_surfaces[4 + 3 * k];
        const uint64_t pa = native_legacy_surf2[4 * k], len = native_legacy_surf2[4 * k + 1], runs = native_legacy_surf2[4 * k + 2], walked = native_legacy_surf2[4 * k + 3];
        IOLog("K-scan: shot %u surface %u size %u B segments %u runs %llu first PA %#llx first len %llu B largest %u KiB walked %llu B one-contiguous-range %s\\n",
              shot, k, size, segs, runs, pa, len, big, walked, (runs == 1 && walked >= size) ? "YES" : "NO");
    }
    hakios_ovl_line("OVL0", 0x14402000ULL, &ovl0, shot);
    hakios_ovl_line("OVL1", 0x14602000ULL, &ovl1, shot);
}

// v39: one line per fb shot (from Tb375fcTouchDiag.cpp dispLine), next to K-disp.''')
open(p, 'w').write(s)

t = open(root + '/scripts/v48-menu.sh').read()
a = "'HakiOS v48 GPU COMPOSITING ON 8 CPUs, SGI IPIs, GPU 820 MHz, vsync 60 Hz published, 300 s (back after ~315 s)'"
assert t.count(a) == 1
t = t.replace(a, "'HakiOS v49 GPU COMPOSITING ON 8 CPUs, SGI IPIs, GPU 820 MHz, vsync 60 Hz, scanout diagnostics (read-only), 300 s (back after ~315 s)'")
assert t.startswith('#!/bin/bash\n')
t = t.replace('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v49: v48 menu, only the title of the DEFAULT entry m8g changed (args byte-identical). Display read-only scanout diagnostics (K-scan).\n', 1)
open(root + '/scripts/v49-menu.sh', 'w').write(t)
print('v49 patch applied')
