#!/usr/bin/env python3
r'''HakiOS v53 on top of v52 (248211e): CPU and DRAM frequency measurement + optional requests (boot-arg hperf=<mask>, default entry hperf=15).
hperf bits: 0,1,2 = request the highest OPP of cpufreq-hw performance domain 0 (cpu0-3 A510), 1 (cpu4-6 A715), 2 (cpu7); bit 3 = request the highest
DVFSRC level (vcore 800 mV, DRAM 8533 Mbit/s) but only if the DVFSRC block is already enabled (BASIC_CONTROL bit0). hperf=0 or absent: measurement only.
package/LegacyDisplayProbe.cpp: hakios_perf_start() from the phase-4 display start (always): a kernel thread that, 3 s later,
  - reads the cpufreq-hw performance domains in CSRAM (MCUSYS SRAM): domain bases 0x11bc10 / 0x11bd30 / 0x11be50 (vendor DT performance-controller@11bc00),
    registers from Linux drivers/cpufreq/mediatek-cpufreq-hw.c (cpufreq_mtk_base_variant): LUT 0x0 (32 rows, bits 11:0 = MHz, same-as-previous ends the table),
    ENABLE 0x84, PERF_STATE 0x88, HW_STATE 0x8c (bit0 CPUFREQ_HW_STATUS), LATENCY 0x110;
  - measures every core's speed (dependent adds, 1 cycle each; the thread is bound to each core in turn: thread_bind + thread_block);
  - reads DVFSRC 0x1c00f000: BASIC_CONTROL 0x0, SW_REQ 0x18, +0x80, LEVEL 0x5f0 (buntOS-TB375FC patch 0220 mtk-dvfsrc MT6897: level register counts from the
    highest level in bits 5:0; SW_REQ vcore level bits 6:4, DRAM level bits 3:0; levels: vcore 0..5 = 575..800 mV, DRAM 0..9 = 800..8533 Mbit/s);
  - with hperf: writes ENABLE=1 first only if HW_STATE bit0 is clear (as the Linux cpu_init does; reverted if the hardware does not come up in 50 ms), then
    PERF_STATE = the row with the highest MHz; DVFSRC SW_REQ = vcore 5 / DRAM 9 only if BASIC_CONTROL bit0 is already set (the SMC INIT call is NOT made);
  - 0.3 s later and again at +60 s reads everything again and re-measures. No SMC anywhere.
Usage: v53-patch.py <device repo>'''
import sys
root = sys.argv[1]


def patch(path, edits):
    s = open(path).read()
    for a, b in edits:
        assert s.count(a) == 1, (path, a[:90])
        s = s.replace(a, b)
    open(path, 'w').write(s)


code = r'''// ---- HakiOS v53: CPU / DRAM frequency measurement and optional highest-OPP requests (see patches/v53-patch.py) ----
extern "C" vm_offset_t ml_io_map(vm_offset_t phys_addr, vm_size_t size);
extern "C" int hk_kernel_thread_start(void (*)(void *, int), void *, void **) __asm__("_kernel_thread_start");
extern "C" void hk_thread_deallocate(void *) __asm__("_thread_deallocate");
extern "C" void *hk_thread_bind(void *) __asm__("_thread_bind");
extern "C" void *hk_cpu_to_processor(int) __asm__("_cpu_to_processor");
extern "C" int hk_thread_block(void *) __asm__("_thread_block");
extern "C" uint32_t hk_snprintf(char *, size_t, const char *, ...) __asm__("_snprintf");

static uint64_t hkSpeedMhz(void) {   // a chain of dependent adds retires one per cycle on the A510 and the A715 alike
    uint64_t freq, best = 0;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(freq));
    for (unsigned pass = 0; pass < 3; pass++) {
        const uint64_t n = 250000;   // 8 adds per iteration
        uint64_t chain = 0, k = n, t0, t1;
        __asm__ volatile("isb\n\tmrs %0, cntvct_el0" : "=r"(t0));
        __asm__ volatile("1:\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\tadd %0, %0, #1\n\tsubs %1, %1, #1\n\tb.ne 1b"
                         : "+r"(chain), "+r"(k) : : "cc");
        __asm__ volatile("isb\n\tmrs %0, cntvct_el0" : "=r"(t1));
        const uint64_t mhz = t1 > t0 ? 8 * n * freq / (t1 - t0) / 1000000 : 0;
        if (mhz > best) best = mhz;
    }
    return best;
}
static void hkPerfSpeeds(const char *tag) {
    uint64_t mhz[8] = {};
    uint32_t seen[8] = {};
    for (unsigned c = 0; c < 8; c++) {
        void *proc = hk_cpu_to_processor((int)c);
        if (!proc) continue;
        hk_thread_bind(proc);
        hk_thread_block(nullptr);
        uint64_t mpidr;
        __asm__ volatile("mrs %0, mpidr_el1" : "=r"(mpidr));
        seen[c] = (uint32_t)((mpidr >> 8) & 0xff);
        mhz[c] = hkSpeedMhz();
    }
    hk_thread_bind(nullptr);
    hk_thread_block(nullptr);
    IOLog("K-perf: %s cpu speed MHz (dependent adds; bound core in brackets) c0 %llu[%u] c1 %llu[%u] c2 %llu[%u] c3 %llu[%u] c4 %llu[%u] c5 %llu[%u] c6 %llu[%u] c7 %llu[%u]\n", tag,
          mhz[0], seen[0], mhz[1], seen[1], mhz[2], seen[2], mhz[3], seen[3], mhz[4], seen[4], mhz[5], seen[5], mhz[6], seen[6], mhz[7], seen[7]);
}
static volatile uint32_t *hkCsram;
static void hkPerfDomains(const char *tag, unsigned mask, bool request) {
    static const uint64_t dom[3] = {0x11bc10ULL, 0x11bd30ULL, 0x11be50ULL};
    if (!hkCsram) hkCsram = (volatile uint32_t *)ml_io_map((vm_offset_t)0x11b000, 0x1000);
    if (!hkCsram) {IOLog("K-perf: %s ml_io_map of CSRAM failed\n", tag); return;}
    for (unsigned i = 0; i < 3; i++) {
        volatile uint32_t *d = (volatile uint32_t *)((uintptr_t)hkCsram + (uintptr_t)(dom[i] - 0x11b000ULL));
        uint32_t lut[32];
        unsigned rows = 0, best = 0;
        for (unsigned r = 0; r < 32; r++) {
            lut[r] = d[r] & 0xfff;
            if (r && lut[r] == lut[r - 1]) break;
            rows = r + 1;
            if (lut[r] > lut[best]) best = r;
        }
        char text[300];
        unsigned at = 0;
        for (unsigned r = 0; r < rows && at + 12 < sizeof text; r++) at += hk_snprintf(text + at, sizeof text - at, "%u:%u ", r, lut[r]);
        const uint32_t en = d[0x84 / 4], perf = d[0x88 / 4], hw = d[0x8c / 4], lat = d[0x110 / 4];
        IOLog("K-perf: %s cpufreq-hw dom%u @%#llx ENABLE %08x PERF_STATE %u HW_STATE %08x LATENCY %u -> expected %u MHz; LUT (row:MHz) %s\n", tag, i, dom[i], en, perf, hw, lat,
              lut[perf < rows ? perf : 0], text);
        if (!request || !(mask & (1u << i))) continue;
        if (!(hw & 1)) {
            d[0x84 / 4] = 1;   // cpu_init: "HW should be in enabled state to proceed"
            unsigned waited = 0;
            while (!(d[0x8c / 4] & 1) && waited < 50) {IOSleep(1); waited++;}
            if (!(d[0x8c / 4] & 1)) {d[0x84 / 4] = en; IOLog("K-perf: %s dom%u: the cpufreq hardware did not come up in 50 ms (HW_STATE %08x): ENABLE put back, no request\n", tag, i, d[0x8c / 4]); continue;}
            IOLog("K-perf: %s dom%u: ENABLE=1, hardware up after %u ms (HW_STATE %08x)\n", tag, i, waited, d[0x8c / 4]);
        }
        d[0x88 / 4] = best;
        IOLog("K-perf: %s dom%u: requested row %u (%u MHz)\n", tag, i, best, lut[best]);
    }
}
static void hkPerfDvfsrc(const char *tag, bool request) {
    static volatile uint32_t *dv;
    if (!dv) dv = (volatile uint32_t *)ml_io_map((vm_offset_t)0x1c00f000, 0x1000);
    if (!dv) {IOLog("K-perf: %s ml_io_map of DVFSRC failed\n", tag); return;}
    // the MT6897 pairs {vcore level, DRAM level}, LPDDR5X table (buntOS-TB375FC 0220): 42 rows, the level register counts from the last one
    uint8_t vc[42], dr[42];
    unsigned n = 0;
    for (unsigned dl = 0; dl < 4; dl++) for (unsigned v = 0; v < 6; v++) {vc[n] = v; dr[n++] = dl;}
    for (unsigned dl = 4; dl < 8; dl++) for (unsigned v = dl - 3; v < 6; v++) {vc[n] = v; dr[n++] = dl;}
    vc[n] = 4; dr[n++] = 7; vc[n] = 5; dr[n++] = 8; vc[n] = 4; dr[n++] = 7; vc[n] = 5; dr[n++] = 9;
    uint32_t ctrl = dv[0], req = dv[0x18 / 4], v80 = dv[0x80 / 4], lvl = dv[0x5f0 / 4];
    unsigned row = (lvl & 0x3f) + 1 <= n ? n - ((lvl & 0x3f) + 1) : 0;
    IOLog("K-perf: %s dvfsrc BASIC_CONTROL %08x (enabled %u) SW_REQ %08x +080 %08x LEVEL %08x -> row %u vcore level %u (0..5 = 575..800 mV), DRAM level %u (0..9 = 800..8533 Mbit/s)\n", tag, ctrl,
          ctrl & 1, req, v80, lvl, row, vc[row], dr[row]);
    if (!request) return;
    if (!(ctrl & 1)) {IOLog("K-perf: %s dvfsrc is not enabled (BASIC_CONTROL bit0 clear): no request (the SMC INIT call is not made)\n", tag); return;}
    dv[0x18 / 4] = (req & ~0x7fu) | (5u << 4) | 9u;
    IOSleep(20);
    lvl = dv[0x5f0 / 4];
    row = (lvl & 0x3f) + 1 <= n ? n - ((lvl & 0x3f) + 1) : 0;
    IOLog("K-perf: %s dvfsrc requested vcore 5 / DRAM 9: SW_REQ %08x LEVEL %08x -> vcore level %u DRAM level %u\n", tag, dv[0x18 / 4], lvl, vc[row], dr[row]);
}
static void hkPerfThread(void *, int) {
    unsigned perf = 0;
    PE_parse_boot_argn("hperf", &perf, sizeof perf);
    IOSleep(3000);
    IOLog("K-perf: start, hperf=%u\n", perf);
    hkPerfDomains("before", perf & 7, false);
    hkPerfDvfsrc("before", false);
    hkPerfSpeeds("before");
    if (perf) {
        hkPerfDomains("request", perf & 7, true);
        if (perf & 8) hkPerfDvfsrc("request", true);
        IOSleep(300);
        hkPerfDomains("after", 0, false);
        hkPerfDvfsrc("after", false);
        hkPerfSpeeds("after");
    }
    IOSleep(60000);
    hkPerfDomains("+60s", 0, false);
    hkPerfDvfsrc("+60s", false);
    hkPerfSpeeds("+60s");
}
static void hakios_perf_start(void) {
    void *th = nullptr;
    if (hk_kernel_thread_start(hkPerfThread, nullptr, &th) == 0) hk_thread_deallocate(th);
    else IOLog("K-perf: kernel_thread_start failed\n");
}

'''

p = root + '/package/LegacyDisplayProbe.cpp'
patch(p, [
    ('// HakiOS v52: one attempt; flipOff != 0 makes', code + '// HakiOS v52: one attempt; flipOff != 0 makes'),
    ('                        activeLegacyDisplay = display;', '                        hakios_perf_start();   // v53\n                        activeLegacyDisplay = display;'),
])

t = open(root + '/scripts/v52-menu.sh').read()
a = "'HakiOS v52 GPU COMPOSITING + GPU HAND-OFF + DOUBLE BUFFER FLIP (sheng-fb-gpu=1 sheng-fb-flip=1) ON 8 CPUs, 820 MHz, 300 s (back after ~315 s)'"
assert t.count(a) == 1
t = t.replace(a, "'HakiOS v53 GPU + FLIP + CPU/DRAM FREQUENCY MEASURED AND HIGHEST OPP REQUESTED (hperf=15) ON 8 CPUs, 820 MHz, 300 s (back after ~315 s)'")
b = "m8g_args = m8g_args + ' sheng-fb-flip=1'   # v52: option D stage 2\n"
assert t.count(b) == 1
t = t.replace(b, b + "m8g_args = m8g_args + ' hperf=15'   # v53: cpufreq-hw domains 0..2 and DVFSRC to their highest level (one arg: bits 0-2 CPU domains, 3 DRAM; the 1000 B budget)\n")
t = t.replace('#!/bin/bash\n', '#!/bin/bash\n# HakiOS v53: v52 menu, DEFAULT m8g + hperf=15; every other entry args-identical.\n', 1)
open(root + '/scripts/v53-menu.sh', 'w').write(t)
print('v53 patch applied')
