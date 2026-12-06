#!/usr/bin/env python3
"""v39: applied after gen35..gen36b (it replaces gen38.py, which is not applied any more). notes/cpu/v39-build.md.

CORRECTION (v40 review 1, gen40.py): the "unreliable CNTPCT reads" below were our bug. For this Mach-O assembler ';' starts a comment,
so `isb; mrs ...` emitted only the ISB and the "read" value was a stale register. hk_now()'s builtin read was always right.

v38 run 1 (s8): the per-core CNTVCT - CNTPCT samples flipped between ~1 and ~6.86e10 on EVERY core, and a CNTPCT read in the pulse
gave 18446744005120247036 (~ -6.86e10): CNTPCT read from EL1 is sometimes ~6.86e10 too low (the bad reads came with interrupts
masked: the idle path and inside hk_out). XNU's own time and timers use the virtual counter (CNTVCT, CNTV_TVAL, PPI 27); only our
diagnostics read CNTPCT.

1. hk_now() and the hk_out spin limit use CNTVCT (XNU's timebase) instead of CNTPCT. Every age our code computes (pulse start, K3,
   stall: hk_last_progress, STOP: hk_t0, the exit hold: hk_exit_t, WFI accounting, K-smp times, hk_out's 10 ms) now comes from the
   same counter as XNU's. What CNTPCT jumps could have done before: a bad (too low, i.e. huge unsigned) read as `now` made
   `now - stamp` huge (a premature STOP/stall would follow, but v35g's guard and the pulse's IRQs-enabled reads kept that from
   happening on the device); a bad stamp (hk_last_progress) larger than every later `now` blinded the stall check (v35g's
   `last < now` guard then skips it); in hk_out_enter a bad read ended the 2 ms / 10 ms wait at once (the mixed ring lines of
   v37s/v38); in the exit hold a bad read could only shorten the 15 s photo hold (the TOPRGU backstop is armed first).
2. The ring lock waits up to 10 ms (as gen38).
3. Instead of v38's K-tb: a cross-core CNTVCT consistency check without IPIs (hakios-smp=1). Every pulse (1 s), with interrupts
   masked (so it stays on one core), publishes ONE 64-bit word (release): its CNTVCT T and its core number R, as (T << 3) | R.
   Each core, on its idle path (cpu_idle, interrupts masked, own slot only):
   - if it sees a new word (acquire) from another core (R != own core; same-core words are only counted), reads its own CNTVCT
     after that: d = own - T is >= 0 if the two counters agree (the core read its counter after the pulse's read, causally); the
     minimum per core ("lag") < 0 means that core's CNTVCT is behind core R's by at least that much;
   - publishes its own CNTVCT (release); the pulse, on another core, reading it later (acquire) and then its own CNTVCT, gets
     p - own >= 0 if they agree; the minimum per core ("lead") < 0 means that core is ahead;
   - counts reads of its own CNTVCT that are smaller than its previous one ("back", with the largest step back).
   A sample delivered late (the core was busy) only adds a positive delay, which can hide a skew smaller than that delay: results
   >= 0 read "no skew detected within the observed delay", not "no skew". The report carries the set of pulse cores (reference
   cores) seen so far. Every 10 s: "K-xc:" header + lines with 4 cores each: lag min / lead min, samples, back.
   (v39 review fix, reviewer item 3: v39's first build published T and a sequence number separately; an old sequence could
   pair with the next T, and samples taken on the pulse's own core were mixed in.)
"""
from pathlib import Path
src = Path('/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches/make-hakios-ramoops-console.py')
t = src.read_text()


def T(s):
    out = []
    for line in s.split('\n'):
        n = 0
        while line.startswith('    '):
            line = line[4:]
            n += 1
        out.append('\t' * n + line)
    return '\n'.join(out)


def rep(a, b, n=1):
    global t
    a, b = T(a), T(b)
    assert t.count(a) == n, (t.count(a), a[:160])
    t = t.replace(a, b)


# 1 + 2: the counter of our own timing, and the ring wait
rep('#define HK_OUT_SPIN_US 2000ULL\n', '#define HK_OUT_SPIN_US 10000ULL   /* v38/v39: was 2000 */\n')
rep('''        __asm__ volatile ("isb; mrs %0, cntpct_el0" : "=r"(now) :: "memory");
''', '''        __asm__ volatile ("isb; mrs %0, cntvct_el0" : "=r"(now) :: "memory");   /* v39: CNTVCT (CNTPCT reads are unreliable at EL1) */
''')
rep('''static uint64_t
hk_now(void)
{
    __builtin_arm_isb(0xf);
    return __builtin_arm_rsr64("CNTPCT_EL0");
}
''', '''static uint64_t
hk_now(void)
{
    __builtin_arm_isb(0xf);
    return __builtin_arm_rsr64("CNTVCT_EL0");   /* v39: XNU's timebase; CNTPCT read from EL1 jumped by ~6.86e10 in v38 */
}
''')
# 3: the cross-core check (core side)
rep(r'''static uint64_t hk_wfi_t0c[8], hk_wfisc[8], hk_wfi_ticksc[8], hk_core_first[8];
''', r'''static uint64_t hk_wfi_t0c[8], hk_wfisc[8], hk_wfi_ticksc[8], hk_core_first[8];
/* v39 (gen39.py): cross-core CNTVCT consistency (hakios-smp=1). The pulse publishes one word (T << 3) | its core; each other core
 * consumes it on its idle path and publishes its own CNTVCT; minima < 0 show a core behind ("lag") or ahead ("lead") of the pulse
 * core. Results >= 0 mean only: no skew detected within the observed delivery delay. */
static volatile uint64_t hk_xc_tc;
static volatile uint64_t hk_xc_core_t[8];
static uint64_t hk_xc_seen[8], hk_xc_n[8], hk_xc_m[8], hk_xc_self[8], hk_vct_last[8], hk_vct_back[8];
static int64_t hk_xc_lag_min[8], hk_xc_lead_min[8], hk_vct_back_max[8];
static uint32_t hk_xc_ref_mask;
''')
rep(r'''    hk_wfi_t0c[c] = t0;
    hk_wfisc[c]++;
''', r'''    hk_wfi_t0c[c] = t0;
    hk_wfisc[c]++;
    if (hk_smp_arg == 1) {   /* v39: the core side of the cross-core CNTVCT check (own slots only, interrupts masked) */
        uint64_t s = __atomic_load_n(&hk_xc_tc, __ATOMIC_ACQUIRE), v;   /* one word: (T << 3) | pulse core */
        if (s != 0 && s != hk_xc_seen[c]) {
            hk_xc_seen[c] = s;
            if ((uint32_t)(s & 7) == c) {
                hk_xc_self[c]++;                  /* the pulse ran on this core: no cross-core information */
            } else {
                __asm__ volatile ("isb; mrs %0, cntvct_el0" : "=r"(v) :: "memory");
                int64_t d = (int64_t)(v - (s >> 3));
                if (hk_xc_n[c] == 0 || d < hk_xc_lag_min[c]) {
                    hk_xc_lag_min[c] = d;
                }
                hk_xc_n[c]++;
            }
        }
        __asm__ volatile ("isb; mrs %0, cntvct_el0" : "=r"(v) :: "memory");
        if (hk_vct_last[c] != 0 && v < hk_vct_last[c]) {
            hk_vct_back[c]++;
            if ((int64_t)(hk_vct_last[c] - v) > hk_vct_back_max[c]) {
                hk_vct_back_max[c] = (int64_t)(hk_vct_last[c] - v);
            }
        }
        hk_vct_last[c] = v;
        __atomic_store_n(&hk_xc_core_t[c], v, __ATOMIC_RELEASE);
    }
''')
# 3: the pulse side and the report
rep(r'''/* v35c review 1+3 (gen35c.py): the thread-context view from the pulse (it still runs when IRQs no longer arrive). Reads only. */
''', r'''/* v39 (gen39.py): the pulse side of the cross-core check, interrupts masked (one core R throughout): "lead" for every other core,
 * then a new word (T << 3) | R for the other cores to consume. */
static void
hk_xc_pulse(uint32_t n)
{
    boolean_t ie = ml_set_interrupts_enabled(FALSE);
    uint32_t r = hk_core() & 7;

    hk_xc_ref_mask |= 1u << r;
    for (uint32_t c = 0; c < n; c++) {
        uint64_t ct = __atomic_load_n(&hk_xc_core_t[c], __ATOMIC_ACQUIRE), p;
        if (ct == 0 || c == r) {
            continue;
        }
        __asm__ volatile ("isb; mrs %0, cntvct_el0" : "=r"(p) :: "memory");
        int64_t d = (int64_t)(p - ct);
        if (hk_xc_m[c] == 0 || d < hk_xc_lead_min[c]) {
            hk_xc_lead_min[c] = d;
        }
        hk_xc_m[c]++;
    }
    {
        uint64_t tp;
        __asm__ volatile ("isb; mrs %0, cntvct_el0" : "=r"(tp) :: "memory");
        __atomic_store_n(&hk_xc_tc, (tp << 3) | r, __ATOMIC_RELEASE);
    }
    ml_set_interrupts_enabled(ie);
}

static void
hk_xc_report(uint32_t n)
{
    char l[232];

    l[0] = 0;
    hk_cat(l, sizeof(l) - 1, "K-xc: CNTVCT vs the pulse core, ticks (>= 0: no skew detected within the delivery delay): lag min / lead min, samples (+ on the pulse core), back; pulse cores mask ");
    hk_cat_dec(l, sizeof(l) - 1, hk_xc_ref_mask);
    hakios_prz_puts("[HAKIOS-XNU] ");
    hakios_prz_puts(l);
    hakios_prz_putc('\n');
    for (uint32_t c0 = 0; c0 < n; c0 += 4) {
        l[0] = 0;
        hk_cat(l, sizeof(l) - 1, "K-xc:");
        for (uint32_t c = c0; c < c0 + 4 && c < n; c++) {
            hk_cat(l, sizeof(l) - 1, " c");
            hk_cat_dec(l, sizeof(l) - 1, c);
            hk_cat(l, sizeof(l) - 1, " ");
            hk_cat_sdec(l, sizeof(l) - 1, hk_xc_n[c] ? hk_xc_lag_min[c] : 0);
            hk_cat(l, sizeof(l) - 1, "/");
            hk_cat_sdec(l, sizeof(l) - 1, hk_xc_m[c] ? hk_xc_lead_min[c] : 0);
            hk_cat(l, sizeof(l) - 1, " n");
            hk_cat_dec(l, sizeof(l) - 1, hk_xc_n[c]);
            hk_cat(l, sizeof(l) - 1, "/");
            hk_cat_dec(l, sizeof(l) - 1, hk_xc_m[c]);
            hk_cat(l, sizeof(l) - 1, "+");
            hk_cat_dec(l, sizeof(l) - 1, hk_xc_self[c]);
            hk_cat(l, sizeof(l) - 1, " back ");
            hk_cat_dec(l, sizeof(l) - 1, hk_vct_back[c]);
            if (hk_vct_back[c] != 0) {
                hk_cat(l, sizeof(l) - 1, "(max ");
                hk_cat_sdec(l, sizeof(l) - 1, hk_vct_back_max[c]);
                hk_cat(l, sizeof(l) - 1, ")");
            }
            hk_cat(l, sizeof(l) - 1, ";");
        }
        hakios_prz_puts("[HAKIOS-XNU] ");
        hakios_prz_puts(l);
        hakios_prz_putc('\n');
    }
}

/* v35c review 1+3 (gen35c.py): the thread-context view from the pulse (it still runs when IRQs no longer arrive). Reads only. */
''')
rep(r'''        if (hk_irqs_arg == 1) {             /* v36 (gen36.py): the self-SGI probe only with hakios-irqsample=1 */
''', r'''        {   /* v39: the cross-core CNTVCT check, every pulse; its report every 10 s */
            uint32_t xn = ml_get_cpu_count() > 8 ? 8 : ml_get_cpu_count();
            hk_xc_pulse(xn);
            if ((hk_pulses % 10) == 0) {
                uint64_t xtok = hk_out_enter();
                hk_xc_report(xn);
                hk_out_exit(xtok);
            }
        }
        if (hk_irqs_arg == 1) {             /* v36 (gen36.py): the self-SGI probe only with hakios-irqsample=1 */
''')
src.write_text(t)
print('gen39 applied')
