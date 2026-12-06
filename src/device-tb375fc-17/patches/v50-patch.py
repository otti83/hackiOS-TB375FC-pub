#!/usr/bin/env python3
r'''HakiOS v50 on top of v49 (4ee5bd9): STAGE 1 of notes/display/m4u-plan.md = READ-ONLY K-m4u diagnostics (no writes, no SMC).
1. GopFramebuffer noteSurface: also the highest physical end address of any segment of the first 4 surfaces (native_legacy_surf_maxpa).
2. LegacyDisplayProbe hakios_m4u_report (once, at the first shot after surfaces were seen): max surface PA; the power voter 0x10321410
   (everything else is skipped unless its bits 0x80000079 are all set); larb0/1/20/21 NONSEC_CON0..7 (+0x380..+0x39c); disp (0x1e802000) and
   mdp (0x1e810000) IOMMU bank0 registers and bank1 (0x1e803000 / 0x1e811000) PT_BASE and +0x120; SMI common (0x1e801000, 0x1e80f000);
   OVL0/OVL1 EN, L0_CON, FLOW_CTRL_DBG. 32-bit reads through ml_io_map pages. Bases/offsets: m4u-plan.md sections 2.1 and 6 (buntOS-TB375FC
   patches 0211/0213/0216, tb375fc-linux mtk_iommu.c / mtk-smi.c, vendor DTS), numbers only.
Usage: v50-patch.py <device repo>'''
import sys
root = sys.argv[1]
p = root + '/drivers/GopFramebuffer/NativeLegacyDisplay.cpp'
s = open(p).read()
def rep(a, b):
    global s
    assert s.count(a) == 1, a[:80]
    s = s.replace(a, b)
rep('extern "C" {volatile uint64_t native_legacy_surf2[16];}',
    'extern "C" {volatile uint64_t native_legacy_surf2[16];}\nextern "C" {volatile uint64_t native_legacy_surf_maxpa;}   // v50: highest segment end seen')
rep('uint64_t firstPa=0,firstLen=0,runs=0,prevEnd=0,walked=0;', 'uint64_t firstPa=0,firstLen=0,runs=0,prevEnd=0,walked=0,maxEnd=0;')
rep('prevEnd=segPa+length;walked=offset+length;', 'prevEnd=segPa+length;walked=offset+length;if(prevEnd>maxEnd)maxEnd=prevEnd;')
rep('native_legacy_surf2[4*k+3]=walked;', 'native_legacy_surf2[4*k+3]=walked;if(maxEnd>native_legacy_surf_maxpa)native_legacy_surf_maxpa=maxEnd;')
open(p, 'w').write(s)

p = root + '/package/LegacyDisplayProbe.cpp'
s = open(p).read()
rep('    hakios_scan_report(shot);   // v49\n', '    hakios_scan_report(shot);   // v49\n    hakios_m4u_report(shot);   // v50\n')
rep('// v39: one line per fb shot (from Tb375fcTouchDiag.cpp dispLine), next to K-disp.', r'''// HakiOS v50 (m4u-plan.md stage 1, READ ONLY: no write, no SMC): the display IOMMUs' and larbs' current state. Every access is a 32-bit read
// of a page mapped with ml_io_map; a "reading" line goes out first so a stop can be localized from the ring. Nothing is read unless the
// power voter says the display domain is on.
extern "C" volatile uint64_t native_legacy_surf_maxpa;
static volatile uint32_t *hakios_m4u_map(uint64_t phys) {return (volatile uint32_t *)ml_io_map((vm_offset_t)phys, 0x1000);}
void hakios_m4u_report(unsigned shot) {
    static unsigned done;
    if (done || !native_legacy_surfaces[0]) return;
    done = 1;
    const uint64_t maxpa = native_legacy_surf_maxpa;
    IOLog("K-m4u: shot %u render-server surfaces: highest segment end PA %#llx (%s 4 GiB)\n", shot, maxpa, maxpa > 0x100000000ULL ? "ABOVE" : "below");
    volatile uint32_t *hv = hakios_m4u_map(0x10321000ULL);
    if (!hv) {IOLog("K-m4u: shot %u power voter map failed, nothing else read\n", shot); return;}
    const uint32_t pw = hv[0x410 / 4];   // hardware voter EN: 0x80000079 with MM_INFRA / DISP on (m4u-plan.md section 5)
    const bool on = (pw & 0x80000079u) == 0x80000079u;
    IOLog("K-m4u: shot %u power voter 0x10321410 = %08x (%s)\n", shot, pw, on ? "display domain on" : "NOT on: nothing else read");
    if (!on) return;
    static const struct {const char *name; uint64_t base;} larb[4] = {{"larb0", 0x1440c000ULL}, {"larb1", 0x1440d000ULL}, {"larb20", 0x1460c000ULL}, {"larb21", 0x1460d000ULL}};
    for (unsigned i = 0; i < 4; i++) {
        IOLog("K-m4u: shot %u reading %s @%#llx\n", shot, larb[i].name, larb[i].base);
        volatile uint32_t *r = hakios_m4u_map(larb[i].base);
        if (!r) {IOLog("K-m4u: shot %u %s map failed\n", shot, larb[i].name); continue;}
        IOLog("K-m4u: shot %u %s NONSEC_CON[0..7] (+0x380) %08x %08x %08x %08x %08x %08x %08x %08x (bit0 MMU_EN, 15:8 BANK_SEL)\n", shot, larb[i].name,
              r[0x380 / 4], r[0x384 / 4], r[0x388 / 4], r[0x38c / 4], r[0x390 / 4], r[0x394 / 4], r[0x398 / 4], r[0x39c / 4]);
    }
    static const struct {const char *name; uint64_t base, bank1;} mmu[2] = {{"disp-iommu", 0x1e802000ULL, 0x1e803000ULL}, {"mdp-iommu", 0x1e810000ULL, 0x1e811000ULL}};
    for (unsigned i = 0; i < 2; i++) {
        IOLog("K-m4u: shot %u reading %s @%#llx\n", shot, mmu[i].name, mmu[i].base);
        volatile uint32_t *r = hakios_m4u_map(mmu[i].base);
        if (!r) {IOLog("K-m4u: shot %u %s map failed\n", shot, mmu[i].name); continue;}
        IOLog("K-m4u: shot %u %s PT_BASE %08x +020 %08x +02c %08x MISC(+048) %08x DCM(+050) %08x +054 %08x CTRL(+110) %08x IVRP(+114) %08x +118 %08x\n", shot, mmu[i].name,
              r[0x000 / 4], r[0x020 / 4], r[0x02c / 4], r[0x048 / 4], r[0x050 / 4], r[0x054 / 4], r[0x110 / 4], r[0x114 / 4], r[0x118 / 4]);
        const uint32_t i120 = r[0x120 / 4], i124 = r[0x124 / 4], f134 = r[0x134 / 4], f13c = r[0x13c / 4], f140 = r[0x140 / 4], f150 = r[0x150 / 4];
        IOLog("K-m4u: shot %u reading %s bank1 @%#llx\n", shot, mmu[i].name, mmu[i].bank1);
        volatile uint32_t *b1 = hakios_m4u_map(mmu[i].bank1);
        IOLog("K-m4u: shot %u %s INT(+120) %08x INT(+124) %08x FAULT_ST1(+134) %08x fault VA(+13c) %08x PA(+140) %08x ID(+150) %08x | bank1 PT_BASE %08x INT(+120) %08x\n",
              shot, mmu[i].name, i120, i124, f134, f13c, f140, f150, b1 ? b1[0] : 0xdeadbeef, b1 ? b1[0x120 / 4] : 0xdeadbeef);
    }
    static const struct {const char *name; uint64_t base;} smi[2] = {{"smi-common-disp", 0x1e801000ULL}, {"smi-common-mdp", 0x1e80f000ULL}};
    for (unsigned i = 0; i < 2; i++) {
        IOLog("K-m4u: shot %u reading %s @%#llx\n", shot, smi[i].name, smi[i].base);
        volatile uint32_t *r = hakios_m4u_map(smi[i].base);
        if (!r) {IOLog("K-m4u: shot %u %s map failed\n", shot, smi[i].name); continue;}
        IOLog("K-m4u: shot %u %s +100 %08x +220 %08x +300 %08x +304 %08x +308 %08x +30c %08x\n", shot, smi[i].name,
              r[0x100 / 4], r[0x220 / 4], r[0x300 / 4], r[0x304 / 4], r[0x308 / 4], r[0x30c / 4]);
    }
    static const struct {const char *name; uint64_t base;} ovl[2] = {{"OVL0", 0x14402000ULL}, {"OVL1", 0x14602000ULL}};
    for (unsigned i = 0; i < 2; i++) {
        volatile uint32_t *r = hakios_m4u_map(ovl[i].base);
        if (!r) {IOLog("K-m4u: shot %u %s map failed\n", shot, ovl[i].name); continue;}
        IOLog("K-m4u: shot %u %s EN %08x L0_CON %08x FLOW_CTRL_DBG(+240) %08x (low 10 bits: bit0 IDLE, bit1 WAIT_SOF)\n", shot, ovl[i].name, r[0x00c / 4], r[0x030 / 4], r[0x240 / 4]);
    }
    IOLog("K-m4u: shot %u done\n", shot);
}

// v39: one line per fb shot (from Tb375fcTouchDiag.cpp dispLine), next to K-disp.''')
open(p, 'w').write(s)

t = open(root + '/scripts/v49-menu.sh').read()
a = "'HakiOS v49 GPU COMPOSITING ON 8 CPUs, SGI IPIs, GPU 820 MHz, vsync 60 Hz, scanout diagnostics (read-only), 300 s (back after ~315 s)'"
assert t.count(a) == 1
t = t.replace(a, "'HakiOS v50 GPU COMPOSITING ON 8 CPUs, SGI IPIs, GPU 820 MHz, vsync 60 Hz, K-m4u read-only diagnostics, 300 s (back after ~315 s)'")
t = t.replace('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v50: v49 menu, only the title of the DEFAULT entry m8g changed (args byte-identical). Display K-m4u read-only diagnostics.\n', 1)
open(root + '/scripts/v50-menu.sh', 'w').write(t)
print('v50 patch applied')
