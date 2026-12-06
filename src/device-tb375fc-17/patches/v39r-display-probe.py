#!/usr/bin/env python3
# v39 review fix (reviewer items 1, 2, 4): package/LegacyDisplayProbe.cpp and package/Tb375fcTouchDiag.cpp (on top of 895b4df).
import sys
root = sys.argv[1]
p = root + '/package/LegacyDisplayProbe.cpp'
s = open(p).read()


def rep(a, b, n=1):
    global s
    assert s.count(a) == n, (s.count(a), a[:120])
    s = s.replace(a, b)


# item 4: no overflow of absolute ticks * 1e6
rep('''    return freq ? (now * 1000000ULL) / freq : 0;
}''', '''    // v39 review fix (reviewer item 4): now * 1e6 overflowed after ~16.4 days of counter at 13 MHz; split into whole seconds and the rest.
    return freq ? (now / freq) * 1000000ULL + ((now % freq) * 1000000ULL) / freq : 0;
}''')

# item 1 + 2: keyed swap tracking and the unlock-window time series
old_start = s.index('struct SwapEvent { uint64_t submitted, offered, done; uint32_t number; };')
old_end = s.index('static volatile uint64_t vsyncEvents[6];')
new = r'''// v39 review fix (reviewer item 1): swaps are tracked by their request (the pointer validateSwap accepted and kickOnce transfers; the
// driver's own isValidated() uses the same identity). Stages: 0 accepted at validateSwap (stamped at its entry), 1 offered (path 0
// direct flip, 1 GPU copy, 2 CPU copy, 3 blank fill), 2 copy end (transfer success), 3 cancel (cancelSwapsAfterTimeout: every open
// one), 4 transfer failure or a later rejection of the same request (dropped). Only swaps with all three stamps on the same request
// count in the waits; the others are counted as cancelled / dropped / without offer / unknown. Racy plain fields (diagnostic only).
struct SwapEvent { const void *req; uint64_t submitted, offered, done; uint8_t state, path; };   // state 0 open, 1 offered, 2 done, 3 cancelled, 4 dropped
static SwapEvent swapEvents[64];
static uint32_t swapEventCount;
struct HkWait { uint64_t n, offer, offerMax, copy, copyMax; };
static HkWait hkWait[4];
static uint64_t hkSwapCancelled, hkSwapDropped, hkSwapNoOffer, hkSwapUnknown, hkSwapRevalidated;

static inline uint64_t hkTicks(void) {
    uint64_t now;
    __asm__ volatile("isb\n\tmrs %0, cntvct_el0" : "=r"(now));
    return now;
}
static inline uint64_t hkTicksToUs(uint64_t d) {   // a difference of ticks (no overflow for any difference below ~16 days)
    uint64_t freq;
    __asm__ volatile("mrs %0, cntfrq_el0" : "=r"(freq));
    return freq ? (d * 1000000ULL) / freq : 0;
}

static SwapEvent *hkFind(const void *req, uint8_t state) {
    const uint32_t total = swapEventCount;
    const uint32_t first = total > 64 ? total - 64 : 0;
    for (uint32_t i = total; i-- > first;) {
        SwapEvent &e = swapEvents[i % 64];
        if (e.req == req && e.state == state) return &e;
    }
    return nullptr;
}

// --- K-dtr: one time series for the unlock window (reviewer item 2). Armed by the touch diagnostics at the first synthetic swipe; records
// up to 768 events or 10 s, printed once at the next fb shot. Event time = CNTVCT us since arming.
struct HkDtr { uint32_t t, aux; char type; };
static HkDtr hkDtr[768];
static volatile uint32_t hkDtrN;
static volatile uint64_t hkDtrArm;   // CNTVCT ticks of the arming (0 = not armed)
static uint32_t hkDtrDumped;

extern "C" void hakios_disp_trace_arm(void) {
    if (!hkDtrArm) hkDtrArm = hkTicks();
}
extern "C" uint64_t native_legacy_disp_ticks(void) { return hkTicks(); }
static void hkDtrPut(char type, uint64_t t0, uint32_t aux) {
    const uint64_t arm = hkDtrArm;
    if (!arm || t0 < arm) return;
    const uint64_t at = hkTicksToUs(t0 - arm);
    if (at >= 10000000ULL) return;
    const uint32_t i = __atomic_fetch_add(&hkDtrN, 1, __ATOMIC_RELAXED);
    if (i >= sizeof hkDtr / sizeof hkDtr[0]) return;
    hkDtr[i] = {(uint32_t)at, aux, type};
}
// Event stamped t0 (CNTVCT); aux = us from t0 to this call (for 'T': vsync timer entry to after the notification).
extern "C" void native_legacy_disp_trace(unsigned type, uint64_t t0) {
    const uint64_t now = hkTicks();
    hkDtrPut((char)type, t0, now > t0 ? (uint32_t)hkTicksToUs(now - t0) : 0);
}

extern "C" void native_legacy_swap_mark(unsigned stage, const void *req, unsigned path) {
    const uint64_t now = hkTicks();
    if (stage == 1) {
        static const char kind[4] = {'D', 'G', 'P', 'B'};
        hkDtrPut(kind[path & 3], now, 0);
        if (SwapEvent *e = hkFind(req, 0)) { e->offered = now; e->path = (uint8_t)(path & 3); e->state = 1; }
        else hkSwapUnknown = hkSwapUnknown + 1;
        return;
    }
    if (stage == 2) {
        hkDtrPut('C', now, 0);
        if (SwapEvent *e = hkFind(req, 1)) {
            e->done = now; e->state = 2;
            if (e->submitted <= e->offered && e->offered <= now) {
                HkWait &w = hkWait[e->path & 3];
                const uint64_t o = hkTicksToUs(e->offered - e->submitted), c = hkTicksToUs(now - e->offered);
                w.n = w.n + 1; w.offer = w.offer + o; w.copy = w.copy + c;
                if (o > w.offerMax) w.offerMax = o;
                if (c > w.copyMax) w.copyMax = c;
            }
        } else if (SwapEvent *e = hkFind(req, 0)) { e->state = 4; hkSwapNoOffer = hkSwapNoOffer + 1; }
        else hkSwapUnknown = hkSwapUnknown + 1;
        return;
    }
    if (stage == 3) {
        hkDtrPut('X', now, 0);
        const uint32_t total = swapEventCount;
        for (uint32_t i = total > 64 ? total - 64 : 0; i < total; ++i) {
            SwapEvent &e = swapEvents[i % 64];
            if (e.state == 0 || e.state == 1) { e.state = 3; hkSwapCancelled = hkSwapCancelled + 1; }
        }
        return;
    }
    if (stage == 4) {   // transfer failure: drop
        hkDtrPut('F', now, 0);
        SwapEvent *e = hkFind(req, 1);
        if (!e) e = hkFind(req, 0);
        if (e) { e->state = 4; hkSwapDropped = hkSwapDropped + 1; }
    }
}

// validateSwap: t0 = its entry (the first point where the driver sees the client's swap).
extern "C" void native_legacy_disp_validated(uint64_t t0, bool accepted, const void *req) {
    const uint64_t now = hkTicks();
    hkDtrPut(accepted ? 'A' : 'R', t0, now > t0 ? (uint32_t)hkTicksToUs(now - t0) : 0);
    SwapEvent *open = hkFind(req, 0);
    if (!accepted) {
        if (open) { open->state = 4; hkSwapDropped = hkSwapDropped + 1; }
        return;
    }
    if (open) { hkSwapRevalidated = hkSwapRevalidated + 1; return; }   // validated again before its transfer: keep the first stamp
    if (SwapEvent *busy = hkFind(req, 1)) { busy->state = 4; hkSwapDropped = hkSwapDropped + 1; }
    const uint32_t total = swapEventCount;
    swapEvents[total % 64] = {req, t0, 0, 0, 0, 0};
    swapEventCount = total + 1;
}

// Kept for the upstream ABI (the board copy of GopFramebuffer no longer calls it).
void native_legacy_swap_stage(unsigned) {}

'''
s = s[:old_start] + new + s[old_end:]

rep('''    if (event == 1) hkGap(hkGapTick, probeNowUs());   // v39
''', '''    if (event == 1) hkGap(hkGapTick, probeNowUs());   // v39 (since boot; the unlock window's ticks are in K-dtr)
''')
rep('''    if (accepted) native_legacy_swap_stage(0);
    if (accepted) hkGap(hkGapSwap, probeNowUs());   // v39
''', '''    if (accepted) hkGap(hkGapSwap, probeNowUs());   // v39 (accepted swaps only; the request tracking is in native_legacy_disp_validated)
''')
rep('''    if (status == kIOReturnSuccess) native_legacy_swap_stage(2);
''', '''    native_legacy_swap_mark(status == kIOReturnSuccess ? 2 : 4, request, 0);   // v39 review fix: keyed by the request
''')

# the report: line 4 replaced, K-dtr dump appended
rep('''    IOLog("K-disp2: shot %u vsync %u Hz events arm %llu tick %llu idle %llu late %llu start %llu attr %llu; swap wait n %llu submit->offer mean %llu "
          "max %llu us, offer->copy-end mean %llu max %llu us\\n", shot, vsyncHz, vsyncEvents[0], vsyncEvents[1], vsyncEvents[2], vsyncEvents[3],
          vsyncEvents[4], vsyncEvents[5], hkLatN, hkLatN ? hkLatOffer / hkLatN : 0, hkLatOfferMax, hkLatN ? hkLatCopy / hkLatN : 0, hkLatCopyMax);
}''', '''    IOLog("K-disp2: shot %u vsync %u Hz events arm %llu tick %llu idle %llu late %llu start %llu attr %llu; swaps cancelled %llu dropped %llu "
          "no-offer %llu unknown %llu revalidated %llu\\n", shot, vsyncHz, vsyncEvents[0], vsyncEvents[1], vsyncEvents[2], vsyncEvents[3],
          vsyncEvents[4], vsyncEvents[5], hkSwapCancelled, hkSwapDropped, hkSwapNoOffer, hkSwapUnknown, hkSwapRevalidated);
    static const char *const pathName[4] = {"direct", "gpu", "cpu", "blank"};
    for (unsigned i = 0; i < 4; i++) {
        const HkWait &w = hkWait[i];
        if (!w.n) continue;
        IOLog("K-disp2: shot %u %s swaps %llu: submit->offer mean %llu max %llu us, offer->copy-end mean %llu max %llu us\\n", shot, pathName[i],
              w.n, w.offer / w.n, w.offerMax, w.copy / w.n, w.copyMax);
    }
    // K-dtr: once, at the first shot after the window (10 s or 768 events) closed.
    const uint64_t arm = hkDtrArm;
    if (!arm || hkDtrDumped) return;
    uint32_t n = hkDtrN;
    if (n < sizeof hkDtr / sizeof hkDtr[0] && hkTicksToUs(hkTicks() - arm) < 11000000ULL) return;
    if (n > sizeof hkDtr / sizeof hkDtr[0]) n = sizeof hkDtr / sizeof hkDtr[0];
    hkDtrDumped = 1;
    IOLog("K-dtr: unlock window from swipe 0, %u events (T vsync timer entry/us to after notify, A|R validateSwap entry = client submit/us to "
          "verdict, Q transfer start, D|G|P|B offer direct/GPU/CPU copy/blank, C copy end, F failed, X cancel); +us since the previous event\\n", n);
    char line[256];
    uint32_t prev = 0;
    for (uint32_t i = 0; i < n;) {
        unsigned at = (unsigned)snprintf(line, sizeof line, "K-dtr: %u", i);
        for (unsigned k = 0; k < 12 && i < n; k++, i++) {   // at most 12 x 18 + 12 chars: fits
            const HkDtr &e = hkDtr[i];
            const long long dt = (long long)e.t - (long long)prev;
            prev = e.t;
            if (e.type == 'T' || e.type == 'A' || e.type == 'R')
                at += (unsigned)snprintf(line + at, sizeof line - at, " %c%lld/%u", e.type, dt, e.aux);
            else
                at += (unsigned)snprintf(line + at, sizeof line - at, " %c%lld", e.type ? e.type : '?', dt);
            if (at >= sizeof line - 24) { i++; break; }
        }
        IOLog("%s\\n", line);
    }
}''')
# the old latency fields are gone
rep('''static uint64_t hkLatN, hkLatOffer, hkLatCopy, hkLatOfferMax, hkLatCopyMax;
''', '')
rep('''// ~20 ms. Intervals (CNTVCT us) between consecutive accepted swaps, finished copies and vsync ticks, plus how long a swap waited between its
// submission, the offer to the display and the end of its copy (the swapEvents above). Gaps of 1 s or more (idle screen) only count in the
// last bucket. Plain counters, racy by design (diagnostic only); a reordered pair (last >= now) is skipped. Nothing waits.''',
    '''// ~20 ms. Since-boot intervals (CNTVCT us) between consecutive accepted swaps, finished copies and vsync ticks; per-path waits of each
// swap (submit -> offer -> copy end, matched by request, below) and the unlock window's single time series (K-dtr, below). Gaps of 1 s or
// more (idle screen) only count in the last bucket. Plain counters, racy by design (diagnostic only); a reordered pair is skipped.''')
open(p, 'w').write(s)

q = root + '/package/Tb375fcTouchDiag.cpp'
t = open(q).read()
a = 'void synth_swipe(unsigned k) {\n'
assert t.count(a) == 1
t = t.replace(a, 'extern "C" void hakios_disp_trace_arm(void);   // v39 review fix: K-dtr, the unlock-window time series (LegacyDisplayProbe.cpp)\n'
              + a + '    if (k == 0) hakios_disp_trace_arm();   // v39 review fix (reviewer item 2)\n')
open(q, 'w').write(t)
print('ok')
