#!/usr/bin/env python3
"""HakiOS v42 rev 2 (notes/cpu/v42-build.md): package/LegacyDisplayProbe.cpp and package/Tb375fcTouchDiag.cpp on top of v41.
1. reviewer v41 review item 2: the stale-GPU counter is read with a relaxed atomic load (the board copy adds with a relaxed atomic add).
2. K-fc line (the fast copy, gopfb-fastcopy=1; board copy hakios_fastcopy[], [3] read as a relaxed atomic: reviewer v42 item 6) and K-tmr
   line (ArmCpu v42 timer-interrupt diagnostics per core: total/fast/disabled/masked/spurious/past, sampled pid/tid) after the
   generation line, at each fb shot (hfb=385: shots 0, 7, 8).
3. reviewer v42 item 1: the K-fb thumbnail reader (Tb375fcTouchDiag.cpp fbThread) reads through the display's write-combining scanout
   mapping once the display has taken the buffer over (hakios_scanout_wc_va, for the same physical address), instead of
   ml_phys_read_word (a Device-attribute window), so every CPU access to the buffer then has one attribute. Handshake (seq_cst): the
   shot sets hakios_fb_phys_busy, then loads the VA; the take-over stores the VA, then waits while busy is set. Either the shot sees
   the VA, or the take-over waits for the shot to end.
"""
import sys
root = sys.argv[1]


def patch(path, pairs):
    s = open(path).read()
    for a, b in pairs:
        assert s.count(a) == 1, (path, s.count(a), a[:120])
        s = s.replace(a, b)
    open(path, 'w').write(s)


patch(root + '/package/LegacyDisplayProbe.cpp', [
    ('''extern "C" volatile uint32_t hakios_gpu_stale_completions;   // drivers/GopFramebuffer/NativeLegacyDisplay.cpp (board copy)
''', '''extern "C" volatile uint32_t hakios_gpu_stale_completions;   // drivers/GopFramebuffer/NativeLegacyDisplay.cpp (board copy)
extern "C" volatile uint64_t hakios_fastcopy[16];             // v42: the board copy's fast-copy counters (gopfb-fastcopy=1)
extern "C" volatile uint32_t armcpu_core_timer[8], armcpu_tmr_fast[8], armcpu_tmr_spurious[8], armcpu_tmr_past[8],
                             armcpu_tmr_disabled[8], armcpu_tmr_masked[8];   // v42: ArmCpu
extern "C" volatile uint64_t armcpu_tmr_tid[8];
extern "C" volatile int32_t armcpu_tmr_pid[8];
'''),
    ('''          "stale-gpu %u\\n", shot, genNext, cancelled, dropped, failed, revalidated, unknown, stale, hakios_gpu_stale_completions);
''', '''          "stale-gpu %u\\n", shot, genNext, cancelled, dropped, failed, revalidated, unknown, stale,
          __atomic_load_n(&hakios_gpu_stale_completions, __ATOMIC_RELAXED));   // v42: relaxed atomic (reviewer v41 item 2)
    // v42: the fast copy (gopfb-fastcopy=1). Plain reads of counters written by the display work loop only; [3] (helpers) is atomic.
    {
        const uint64_t n = hakios_fastcopy[0];
        IOLog("K-fc: shot %u map %llu par %016llx taken %llu (waited %llu ms) frames %llu bands %llu helpers %llu copy mean %llu max %llu "
              "last %llu us, helper wait mean %llu us, changed %llu/%llu samples, v41-path %llu, helper timeouts %llu, retire released %llu\\n",
              shot, hakios_fastcopy[1], hakios_fastcopy[2], hakios_fastcopy[14], hakios_fastcopy[15], n, hakios_fastcopy[8],
              __atomic_load_n(&hakios_fastcopy[3], __ATOMIC_RELAXED),
              n ? hkTicksToUs(hakios_fastcopy[5] / n) : 0, hkTicksToUs(hakios_fastcopy[6]), hkTicksToUs(hakios_fastcopy[11]),
              n ? hkTicksToUs(hakios_fastcopy[7] / n) : 0, hakios_fastcopy[4], hakios_fastcopy[10], hakios_fastcopy[9],
              hakios_fastcopy[12], hakios_fastcopy[13]);
    }
    // v42: virtual-timer interrupts per core (ArmCpu v42): total / < 100 us after the previous / ENABLE clear / IMASK set / ISTATUS clear
    // (enabled, unmasked) / deadline already due on exit, and the interrupted pid/tid sampled every 65536th.
    {
        char t[640];
        int at = 0;
        for (unsigned c = 0; c < 8 && at < (int)sizeof t - 1; c++) {
            const int w = snprintf(t + at, sizeof t - at, " c%u %u/%u/%u/%u/%u/%u p%d t%llu", c, armcpu_core_timer[c], armcpu_tmr_fast[c],
                                   armcpu_tmr_disabled[c], armcpu_tmr_masked[c], armcpu_tmr_spurious[c], armcpu_tmr_past[c],
                                   armcpu_tmr_pid[c], armcpu_tmr_tid[c]);
            if (w < 0) break;
            at += w;
        }
        t[sizeof t - 1] = 0;
        IOLog("K-tmr: shot %u tmr/fast/disabled/masked/spurious/past pid tid:%s\\n", shot, t);
    }
'''),
])

patch(root + '/package/Tb375fcTouchDiag.cpp', [
    ('''void fbThread(void *, wait_result_t) {''', '''// v42 (reviewer v42 item 1): the display's write-combining scanout once it has taken the buffer over (drivers/GopFramebuffer board copy).
extern "C" volatile uintptr_t hakios_scanout_wc_va;
extern "C" volatile uint64_t hakios_scanout_wc_pa;
extern "C" volatile uint32_t hakios_fb_phys_busy;
void fbThread(void *, wait_result_t) {'''),
    ('''    auto fbpx = [](uint32_t x, uint32_t y) -> uint32_t {return ml_phys_read_word((vm_offset_t)(FB_PHYS + y * FB_STRIDE + 4 * x));};''',
     '''    // v42: per shot, the physical window (Device attribute) or, after the display's take-over, its WC mapping of the same buffer.
    uintptr_t wc = 0;
    auto fbpx = [&wc](uint32_t x, uint32_t y) -> uint32_t {
        if (wc) return *(volatile uint32_t *)(wc + (uintptr_t)y * FB_STRIDE + 4 * (uintptr_t)x);
        return ml_phys_read_word((vm_offset_t)(FB_PHYS + y * FB_STRIDE + 4 * x));
    };'''),
    ('''        dispLine(s);   // v33
''', '''        dispLine(s);   // v33
        // v42: announce a physical-path shot first, then look for the take-over (the take-over stores the VA, then waits for busy = 0).
        __atomic_store_n(&hakios_fb_phys_busy, 1u, __ATOMIC_SEQ_CST);
        wc = __atomic_load_n(&hakios_scanout_wc_va, __ATOMIC_SEQ_CST);
        if (wc && __atomic_load_n(&hakios_scanout_wc_pa, __ATOMIC_SEQ_CST) != FB_PHYS) wc = 0;   // another buffer: no alias, keep the window
        if (wc) __atomic_store_n(&hakios_fb_phys_busy, 0u, __ATOMIC_SEQ_CST);
'''),
    ('''        IOLog("K-fb: shot %u end\\n", s);
''', '''        IOLog("K-fb: shot %u end%s\\n", s, wc ? " (WC mapping)" : "");
        __atomic_store_n(&hakios_fb_phys_busy, 0u, __ATOMIC_SEQ_CST);   // v42
'''),
])
print('v42 probe (rev 2) applied')
