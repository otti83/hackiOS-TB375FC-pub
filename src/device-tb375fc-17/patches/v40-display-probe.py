#!/usr/bin/env python3
"""HakiOS v40 (reviewer: v39 round-2 items 1-4, v40 round-1 items 5-7; notes/cpu/v40-build.md): package/LegacyDisplayProbe.cpp on
top of v39 (0fe27c9). Goes with patches/gopfb/make-gopfb-v40.py (the board copy of GopFramebuffer calls the new hooks; NativeGOPHandoff.h).

1. Swap generations: every accepted validateSwap opens a new generation. An open generation of the same request validated again is
   closed as "revalidated" (excluded). kickOnce's transfer start (Q) looks up the generation of the request it transfers and hands that
   number to the offer, which checks it (same request, still open or failed) and returns it; the driver carries it to the completion
   (direct-flip latch, GPU completion); the CPU copy and the blank fill end inside the same kickOnce (native_legacy_transfer_observed).
   An end that names a generation that is no longer offered (cancelled, already ended) is only counted ("stale").
2. One lock (interrupts masked, a spin flag) around the generation numbering and every state change: validateSwap runs on the client's
   thread, the rest on the display work loop.
3. A failed GPU copy closes its attempt; the CPU copy of the same generation that follows is path "retry". A lost early-retired GPU
   frame is dropped. The direct flip ends at its latch.
4. K-dtr: slots published with a release store of their ready flag; the dump reads the reservation count with a relaxed atomic load
   and each flag with acquire (unpublished slots skipped, counted); 10 s deadline; generation per event; printed in time order; the
   header is split and every line stays below the console's 255 bytes (the remaining space, newline included, is checked first).
5. The GPU hand-off relay uses NativeGOPHandoff.h: it forwards the caller's format to the presenter (before, the relay's declaration had
   no format, so the presenter got whatever was in that register) and returns the presenter's sequence of the accepted offer.
"""
import sys
root = sys.argv[1]
p = root + '/package/LegacyDisplayProbe.cpp'
s = open(p).read()


def rep(a, b, n=1):
    global s
    assert s.count(a) == n, (s.count(a), a[:120])
    s = s.replace(a, b)


# 5. the relay
rep('extern "C" bool native_gop_gpu_offer(IOService *, void *display, IOMemoryDescriptor *, uint64_t stride, uint32_t width, uint32_t height);\n',
    '#include "NativeGOPHandoff.h"   // v40: the shared declaration of the GPU hand-off relay (drivers/GopFramebuffer board copy)\n')
rep('''bool native_legacy_gpu_offer(void *display, IOMemoryDescriptor *memory, uint64_t stride, uint32_t width, uint32_t height) {
    return gpuHandoffPresenter && native_gop_gpu_offer(gpuHandoffPresenter, display, memory, stride, width, height);''',
    '''// v40: forwards the caller's format and returns the presenter's sequence of the accepted offer (0 = refused or no presenter).
uint64_t native_legacy_gpu_offer(void *display, IOMemoryDescriptor *memory, uint64_t stride, uint32_t width, uint32_t height, uint32_t format) {
    return gpuHandoffPresenter ? native_gop_gpu_offer(gpuHandoffPresenter, display, memory, stride, width, height, format) : 0;''')

a = s.index('// v39 review fix (reviewer item 1): swaps are tracked by their request')
b = s.index('void native_legacy_swap_stage(unsigned) {}\n') + len('void native_legacy_swap_stage(unsigned) {}\n')
new = r'''// v40: swaps are tracked by generation. validateSwap opens one per acceptance (stamped at its entry: the first point where this driver
// sees the client's swap; any wait before it is in the client or inside the family). kickOnce's transfer start takes the generation of
// the request it transfers and passes it to the offer; the driver carries it to the completion. States: 0 open, 1 offered, 2 done,
// 3 cancelled, 4 dropped (lost or rejected later), 5 attempt failed (a retry may follow), 6 revalidated (replaced by a newer generation
// of the same request). Paths: 0 direct flip, 1 GPU copy, 2 CPU copy, 3 blank fill, 4 retry after a failed attempt. Only generations
// with submit, offer and end count in the waits. Numbering and state changes under hkGenLock (interrupts masked, short).
struct SwapEvent { const void *req; uint64_t submitted, offered, done; uint32_t gen; uint8_t state, path; };
static SwapEvent swapEvents[64];
static uint32_t swapEventCount, hkGenNext;
struct HkWait { uint64_t n, offer, offerMax, copy, copyMax; };
static HkWait hkWait[5];
static uint64_t hkSwapCancelled, hkSwapDropped, hkSwapFailed, hkSwapUnknown, hkSwapRevalidated, hkSwapStale;
static uint32_t hkCurGen;   // the CPU copy / blank fill in progress (ended by native_legacy_transfer_observed)
static uint32_t hkGenLockFlag;
extern "C" volatile uint32_t hakios_gpu_stale_completions;   // drivers/GopFramebuffer/NativeLegacyDisplay.cpp (board copy)

static inline boolean_t hkGenLock(void) {
    const boolean_t ie = ml_set_interrupts_enabled(FALSE);
    while (__atomic_exchange_n(&hkGenLockFlag, 1u, __ATOMIC_ACQUIRE)) {
        __asm__ volatile("yield" ::: "memory");
    }
    return ie;
}
static inline void hkGenUnlock(boolean_t ie) {
    __atomic_store_n(&hkGenLockFlag, 0u, __ATOMIC_RELEASE);
    ml_set_interrupts_enabled(ie);
}

static inline uint64_t hkTicks(void) {
    uint64_t now;
    __asm__ volatile("isb\n\tmrs %0, cntvct_el0" : "=r"(now));   // "\n\t": ';' would start a comment for this assembler
    return now;
}
static inline uint64_t hkTicksToUs(uint64_t d) {   // a difference of ticks (no overflow for any difference below ~16 days)
    uint64_t freq;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(freq));
    return freq ? (d * 1000000ULL) / freq : 0;
}

// Under hkGenLock: the newest generation of req whose state is in the mask (bit = state); a generation by number.
static SwapEvent *hkFindReq(const void *req, unsigned mask) {
    const uint32_t total = swapEventCount;
    for (uint32_t i = total; i-- > (total > 64 ? total - 64 : 0);) {
        SwapEvent &e = swapEvents[i % 64];
        if (e.req == req && ((mask >> e.state) & 1)) return &e;
    }
    return nullptr;
}
static SwapEvent *hkFindGen(uint32_t gen) {
    if (!gen) return nullptr;
    SwapEvent &e = swapEvents[(gen - 1) % 64];   // generation g lives in slot (g - 1) % 64 until overwritten
    return e.gen == gen ? &e : nullptr;
}

// --- K-dtr: one time series for the unlock window. Armed by the touch diagnostics at the first synthetic swipe; records up to 768
// events or 10 s, printed once at the first fb shot after that, in time order. Event time = CNTVCT us since arming.
struct HkDtr { uint32_t t, aux, gen; char type; uint8_t ready; };
static HkDtr hkDtr[768];
static uint32_t hkDtrN;
static volatile uint64_t hkDtrArm;   // CNTVCT ticks of the arming (0 = not armed)
static uint32_t hkDtrDumped;
static uint16_t hkDtrOrder[768];

extern "C" void hakios_disp_trace_arm(void) {
    if (!hkDtrArm) hkDtrArm = hkTicks();
}
extern "C" uint64_t native_legacy_disp_ticks(void) { return hkTicks(); }
static void hkDtrPut(char type, uint64_t t0, uint32_t aux, uint32_t gen) {
    const uint64_t arm = hkDtrArm;
    if (!arm || t0 < arm) return;
    const uint64_t at = hkTicksToUs(t0 - arm);
    if (at >= 10000000ULL) return;
    const uint32_t i = __atomic_fetch_add(&hkDtrN, 1, __ATOMIC_RELAXED);   // reserves the slot
    if (i >= sizeof hkDtr / sizeof hkDtr[0]) return;
    HkDtr &e = hkDtr[i];
    e.t = (uint32_t)at; e.aux = aux; e.gen = gen; e.type = type;
    __atomic_store_n(&e.ready, (uint8_t)1, __ATOMIC_RELEASE);               // publishes it
}
// Event stamped t0 (CNTVCT); aux = us from t0 to this call (for 'T': vsync timer entry to after the notification).
extern "C" void native_legacy_disp_trace(unsigned type, uint64_t t0) {
    const uint64_t now = hkTicks();
    hkDtrPut((char)type, t0, now > t0 ? (uint32_t)hkTicksToUs(now - t0) : 0, 0);
}
// Transfer start: returns the generation kickOnce is about to transfer (the newest open or failed one of the request), for its offer.
extern "C" uint32_t native_legacy_disp_trace_req(unsigned type, const void *req) {
    const boolean_t ie = hkGenLock();
    const SwapEvent *e = hkFindReq(req, (1u << 0) | (1u << 5));
    const uint32_t gen = e ? e->gen : 0;
    hkGenUnlock(ie);
    hkDtrPut((char)type, hkTicks(), 0, gen);
    return gen;
}

// validateSwap (t0 = its entry). Returns the new generation (0 = rejected).
extern "C" uint32_t native_legacy_disp_validated(uint64_t t0, bool accepted, const void *req) {
    const uint64_t now = hkTicks();
    uint32_t gen = 0;
    const boolean_t ie = hkGenLock();
    SwapEvent *open = hkFindReq(req, (1u << 0) | (1u << 5));
    if (open) {   // an open generation of this request is replaced (accepted again) or rejected now: out of the waits
        open->state = accepted ? 6 : 4;
        if (accepted) hkSwapRevalidated = hkSwapRevalidated + 1; else hkSwapDropped = hkSwapDropped + 1;
    }
    if (accepted) {
        gen = ++hkGenNext;
        swapEvents[(gen - 1) % 64] = {req, t0, 0, 0, gen, 0, 0};
        swapEventCount = gen;
    }
    hkGenUnlock(ie);
    hkDtrPut(accepted ? 'A' : 'R', t0, now > t0 ? (uint32_t)hkTicksToUs(now - t0) : 0, gen);
    return gen;
}

// The driver chose a path for the generation it took at the transfer start. Returns it (0 = unknown: no such open generation of this
// request), which the driver carries to native_legacy_swap_end (direct flip, GPU); for the CPU copy and the blank fill it is kept here
// until native_legacy_transfer_observed.
extern "C" uint32_t native_legacy_swap_offer(uint32_t qgen, const void *req, unsigned path) {
    const uint64_t now = hkTicks();
    static const char kind[5] = {'D', 'G', 'P', 'B', 'Y'};
    uint32_t gen = 0;
    const boolean_t ie = hkGenLock();
    SwapEvent *e = hkFindGen(qgen);
    if (e && e->req == req && (e->state == 0 || e->state == 5)) {
        if (e->state == 5 && path == 2) path = 4;   // the CPU copy after a failed attempt: path "retry"
        e->offered = now; e->path = (uint8_t)(path > 4 ? 4 : path); e->state = 1; gen = e->gen;
    } else hkSwapUnknown = hkSwapUnknown + 1;
    if (path == 2 || path == 3 || path == 4) hkCurGen = gen;
    hkGenUnlock(ie);
    hkDtrPut(kind[path > 4 ? 4 : path], now, 0, gen);
    return gen;
}

// how: 0 done (copy end, latch, GPU completion), 1 attempt failed (a retry of the same generation may follow), 2 dropped (lost).
extern "C" void native_legacy_swap_end(uint32_t gen, unsigned how) {
    const uint64_t now = hkTicks();
    const boolean_t ie = hkGenLock();
    SwapEvent *e = hkFindGen(gen);
    if (!e || e->state != 1) {
        if (gen) hkSwapStale = hkSwapStale + 1;
    } else if (how == 1) {
        e->state = 5; hkSwapFailed = hkSwapFailed + 1;
    } else if (how == 2) {
        e->state = 4; hkSwapDropped = hkSwapDropped + 1;
    } else {
        e->done = now; e->state = 2;
        if (e->submitted <= e->offered && e->offered <= now) {
            HkWait &w = hkWait[e->path < 5 ? e->path : 4];
            const uint64_t o = hkTicksToUs(e->offered - e->submitted), c = hkTicksToUs(now - e->offered);
            w.n = w.n + 1; w.offer = w.offer + o; w.copy = w.copy + c;
            if (o > w.offerMax) w.offerMax = o;
            if (c > w.copyMax) w.copyMax = c;
        }
    }
    hkGenUnlock(ie);
    hkDtrPut(how == 0 ? 'C' : 'F', now, how, gen);
}

// cancelSwapsAfterTimeout: every open, offered or failed generation is cancelled (a later completion naming it is stale).
extern "C" void native_legacy_swap_cancel(void) {
    const boolean_t ie = hkGenLock();
    hkCurGen = 0;
    const uint32_t total = swapEventCount;
    for (uint32_t i = total > 64 ? total - 64 : 0; i < total; ++i) {
        SwapEvent &e = swapEvents[i % 64];
        if (e.state == 0 || e.state == 1 || e.state == 5) { e.state = 3; hkSwapCancelled = hkSwapCancelled + 1; }
    }
    hkGenUnlock(ie);
    hkDtrPut('X', hkTicks(), 0, 0);
}

// Kept for the upstream ABI (the board copy of GopFramebuffer no longer calls them).
void native_legacy_swap_stage(unsigned) {}
extern "C" void native_legacy_swap_mark(unsigned, const void *, unsigned) {}
'''
s = s[:a] + new + s[b:]

rep('''    native_legacy_swap_mark(status == kIOReturnSuccess ? 2 : 4, request, 0);   // v39 review fix: keyed by the request
''', '''    {   // v40: ends the CPU copy / blank fill in progress (a failure after its offer closes the attempt; kickOnce retries)
        const boolean_t ie = hkGenLock();
        const uint32_t gen = hkCurGen;
        hkCurGen = 0;
        hkGenUnlock(ie);
        if (gen) native_legacy_swap_end(gen, status == kIOReturnSuccess ? 0 : 1);
    }
''')

# report lines (each below 255 bytes)
rep('''    IOLog("K-disp2: shot %u vsync %u Hz events arm %llu tick %llu idle %llu late %llu start %llu attr %llu; swaps cancelled %llu dropped %llu "
          "no-offer %llu unknown %llu revalidated %llu\\n", shot, vsyncHz, vsyncEvents[0], vsyncEvents[1], vsyncEvents[2], vsyncEvents[3],
          vsyncEvents[4], vsyncEvents[5], hkSwapCancelled, hkSwapDropped, hkSwapNoOffer, hkSwapUnknown, hkSwapRevalidated);
    static const char *const pathName[4] = {"direct", "gpu", "cpu", "blank"};
    for (unsigned i = 0; i < 4; i++) {''', '''    IOLog("K-disp2: shot %u vsync %u Hz events arm %llu tick %llu idle %llu late %llu start %llu attr %llu\\n", shot, vsyncHz, vsyncEvents[0],
          vsyncEvents[1], vsyncEvents[2], vsyncEvents[3], vsyncEvents[4], vsyncEvents[5]);
    IOLog("K-disp2: shot %u generations %u: cancelled %llu dropped %llu failed-attempts %llu revalidated %llu offer-unknown %llu stale-ends %llu "
          "stale-gpu %u\\n", shot, hkGenNext, hkSwapCancelled, hkSwapDropped, hkSwapFailed, hkSwapRevalidated, hkSwapUnknown, hkSwapStale,
          hakios_gpu_stale_completions);
    static const char *const pathName[5] = {"direct", "gpu", "cpu", "blank", "retry"};
    for (unsigned i = 0; i < 5; i++) {''')

a = s.index('    // K-dtr: once, at the first shot after the window (10 s or 768 events) closed.')
b = s.index('\n__attribute__((noinline)) void native_legacy_transfer_observed(')
dump = r'''    // K-dtr: once, at the first shot after the window (10 s or 768 events) closed; published slots only, in time order.
    const uint64_t arm = hkDtrArm;
    if (!arm || hkDtrDumped) return;
    const uint32_t cap = sizeof hkDtr / sizeof hkDtr[0];
    uint32_t n = __atomic_load_n(&hkDtrN, __ATOMIC_RELAXED);
    if (n < cap && hkTicksToUs(hkTicks() - arm) < 10000000ULL) return;
    if (n > cap) n = cap;
    hkDtrDumped = 1;
    uint32_t m = 0, unpublished = 0;
    for (uint32_t i = 0; i < n; i++) {
        if (!__atomic_load_n(&hkDtr[i].ready, __ATOMIC_ACQUIRE)) { unpublished++; continue; }
        uint32_t j = m++;   // insertion sort by stamp (at most 768 entries, once)
        while (j && hkDtr[hkDtrOrder[j - 1]].t > hkDtr[i].t) { hkDtrOrder[j] = hkDtrOrder[j - 1]; j--; }
        hkDtrOrder[j] = (uint16_t)i;
    }
    // Header in short lines (the console keeps at most 255 bytes per line).
    IOLog("K-dtr: unlock window from swipe 0: %u events in time order, %u unpublished skipped; +us since the previous event\n", m, unpublished);
    IOLog("K-dtr: T vsync timer entry/us to after notify; A|R validateSwap entry#gen/us to verdict (before A: client or family time)\n");
    IOLog("K-dtr: Q transfer start#gen; D|G|P|B|Y offer direct/GPU/CPU/blank/CPU retry#gen; C end#gen; F failed#gen/1 attempt 2 lost; X cancel\n");
    const unsigned limit = 240;   // bytes of one line before its newline
    char line[256], ev[48];
    uint32_t prev = 0;
    unsigned at = 0;
    for (uint32_t k = 0; k < m; k++) {
        const HkDtr &e = hkDtr[hkDtrOrder[k]];
        const unsigned dt = e.t - prev;
        prev = e.t;
        int len;
        if (e.type == 'T') len = snprintf(ev, sizeof ev, " T%u/%u", dt, e.aux);
        else if (e.type == 'A' || e.type == 'R' || e.type == 'F') len = snprintf(ev, sizeof ev, " %c%u#%u/%u", e.type, dt, e.gen, e.aux);
        else if (e.type == 'X') len = snprintf(ev, sizeof ev, " X%u", dt);
        else len = snprintf(ev, sizeof ev, " %c%u#%u", e.type ? e.type : '?', dt, e.gen);
        if (len < 0) len = 0;
        if ((unsigned)len >= sizeof ev) len = sizeof ev - 1;
        if (at && at + (unsigned)len + 1 > limit) { IOLog("%s\n", line); at = 0; }
        if (!at) at = (unsigned)snprintf(line, sizeof line, "K-dtr: %u", k);
        memcpy(line + at, ev, (size_t)len + 1);   // fits: at + len + 1 <= limit < sizeof line
        at += (unsigned)len;
    }
    if (at) IOLog("%s\n", line);
}
'''
s = s[:a] + dump + s[b:]
open(p, 'w').write(s)
print('v40 probe applied')
