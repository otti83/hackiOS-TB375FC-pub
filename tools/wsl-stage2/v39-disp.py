#!/usr/bin/env python3
# v39: K-disp2 frame-pacing diagnostic (own code). Patches package/LegacyDisplayProbe.cpp and package/Tb375fcTouchDiag.cpp.
import sys
root = sys.argv[1]
p = root + '/package/LegacyDisplayProbe.cpp'
s = open(p).read()

def rep(s, a, b):
    assert s.count(a) == 1, a
    return s.replace(a, b)

# 1) probeNowUs on CNTVCT (v38: CNTPCT read at EL1 jumps on this board; XNU itself uses CNTVCT)
s = rep(s, '__asm__ volatile("isb\\n\\tmrs %0, cntpct_el0" : "=r"(now));\n    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(freq));\n    return freq',
        '__asm__ volatile("isb\\n\\tmrs %0, cntvct_el0" : "=r"(now));   // v39: was cntpct_el0 (jumps at EL1 on this board, notes/cpu/v38-build.md)\n    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(freq));\n    return freq')

# 2) gap / latency stats
gap = r'''
// HakiOS v39 (own diagnostic, notes/cpu/v39-build.md §K-disp2): v38f frames came ~60 ms apart although CPU + GPU + commit-to-complete were
// ~20 ms. Intervals (CNTVCT us) between consecutive accepted swaps, finished copies and vsync ticks, plus how long a swap waited between its
// submission, the offer to the display and the end of its copy (the swapEvents above). Gaps of 1 s or more (idle screen) only count in the
// last bucket. Plain counters, racy by design (diagnostic only); a reordered pair (last >= now) is skipped. Nothing waits.
struct HkGap { uint64_t last, n, sum, max, b[6]; };
static HkGap hkGapSwap, hkGapCopy, hkGapTick;
static uint64_t hkLatN, hkLatOffer, hkLatCopy, hkLatOfferMax, hkLatCopyMax;
static void hkGap(HkGap &g, uint64_t now) {
    const uint64_t last = g.last;
    g.last = now;
    if (!last || last >= now) return;
    const uint64_t d = now - last;
    const unsigned k = d < 20000 ? 0 : d < 40000 ? 1 : d < 70000 ? 2 : d < 150000 ? 3 : d < 1000000 ? 4 : 5;
    g.b[k] = g.b[k] + 1;
    if (k == 5) return;
    g.n = g.n + 1;
    g.sum = g.sum + d;
    if (d > g.max) g.max = d;
}
'''
s = rep(s, '\nstruct SwapEvent { uint64_t submitted, offered, done; uint32_t number; };', gap + '\nstruct SwapEvent { uint64_t submitted, offered, done; uint32_t number; };')

s = rep(s, '        if (stage == 2 && !e.done) { e.done = now; if (!e.offered) e.offered = now; return; }',
        '        if (stage == 2 && !e.done) {\n'
        '            e.done = now; if (!e.offered) e.offered = now;\n'
        '            if (e.submitted && e.submitted <= e.offered && e.offered <= now) {   // v39\n'
        '                const uint64_t o = e.offered - e.submitted, c = now - e.offered;\n'
        '                hkLatN = hkLatN + 1; hkLatOffer = hkLatOffer + o; hkLatCopy = hkLatCopy + c;\n'
        '                if (o > hkLatOfferMax) hkLatOfferMax = o;\n'
        '                if (c > hkLatCopyMax) hkLatCopyMax = c;\n'
        '            }\n'
        '            return;\n'
        '        }')

s = rep(s, '    if (event < 6) vsyncEvents[event] = vsyncEvents[event] + 1;\n',
        '    if (event < 6) vsyncEvents[event] = vsyncEvents[event] + 1;\n    if (event == 1) hkGap(hkGapTick, probeNowUs());   // v39\n')
s = rep(s, '    if (accepted) native_legacy_swap_stage(0);\n',
        '    if (accepted) native_legacy_swap_stage(0);\n    if (accepted) hkGap(hkGapSwap, probeNowUs());   // v39\n')
s = rep(s, '    native_legacy_copy_bytes_last = bytes;\n',
        '    hkGap(hkGapCopy, probeNowUs());   // v39\n    native_legacy_copy_bytes_last = bytes;\n')

line = r'''
// v39: one line per fb shot (from Tb375fcTouchDiag.cpp dispLine), next to K-disp.
void hakios_disp_pacing_line(unsigned shot) {
    const HkGap *g[3] = {&hkGapSwap, &hkGapCopy, &hkGapTick};
    const char *name[3] = {"swap", "copy", "tick"};
    for (unsigned i = 0; i < 3; i++) {
        const HkGap &x = *g[i];
        IOLog("K-disp2: shot %u %s gaps n %llu mean %llu us max %llu us [<20 %llu <40 %llu <70 %llu <150 %llu <1000 %llu >=1000 ms %llu]\n",
              shot, name[i], x.n, x.n ? x.sum / x.n : 0, x.max, x.b[0], x.b[1], x.b[2], x.b[3], x.b[4], x.b[5]);
    }
    IOLog("K-disp2: shot %u vsync %u Hz events arm %llu tick %llu idle %llu late %llu start %llu attr %llu; swap wait n %llu submit->offer mean %llu "
          "max %llu us, offer->copy-end mean %llu max %llu us\n", shot, vsyncHz, vsyncEvents[0], vsyncEvents[1], vsyncEvents[2], vsyncEvents[3],
          vsyncEvents[4], vsyncEvents[5], hkLatN, hkLatN ? hkLatOffer / hkLatN : 0, hkLatOfferMax, hkLatN ? hkLatCopy / hkLatN : 0, hkLatCopyMax);
}
'''
anchor = '\n__attribute__((noinline)) void native_legacy_transfer_observed('
s = rep(s, anchor, line + anchor)
open(p, 'w').write(s)

q = root + '/package/Tb375fcTouchDiag.cpp'
t = open(q).read()
t = rep(t, 'extern volatile uint32_t hakios_copy_gpu[3];\n}', 'extern volatile uint32_t hakios_copy_gpu[3];\nvoid hakios_disp_pacing_line(unsigned shot);   // v39, LegacyDisplayProbe.cpp\n}')
t = rep(t, '          hakios_copy_gpu[2]);\n}', '          hakios_copy_gpu[2]);\n    hakios_disp_pacing_line(s);   // v39\n}')
open(q, 'w').write(t)
print('ok')
