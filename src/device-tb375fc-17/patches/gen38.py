#!/usr/bin/env python3
"""v38: applied after gen35..gen36b (notes/cpu/v38-build.md). Diagnostics only.

v37s: core7 (the A715 prime core, MPIDR 0x700) runs with CNTVCT - CNTPCT = -63,368,317,278 ticks (about 4,874 s at 13 MHz); cores
0..6 within +-13. XNU's time (mach_absolute_time, timers) is the virtual counter, so the next step needs to know whether that offset
is constant, whether it changes when the core sleeps (WFI, a possible power-down of the prime core), and what it equals.

1. hakios-smp=1: every core samples CNTVCT and CNTPCT on its own idle path (cpu_idle, interrupts masked, only its own slot is
   written): before each WFI and right after it. Per core it keeps the first, last, minimum and maximum of CNTVCT - CNTPCT, the
   CNTPCT of its first sample, and the number of WFIs across which the difference moved by more than 64 ticks (with the last such
   jump). The pulse writes every 10 s a "K-tb:" header (CNTPCT now, at K3 and at the pulse start) and one line per two cores.
2. The ring lock waits up to 10 ms (was 2 ms) before writing anyway: with 8 cores v37s showed mixed lines from such steals.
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


rep('#define HK_OUT_SPIN_US 2000ULL\n', '#define HK_OUT_SPIN_US 10000ULL   /* v38: was 2000 (8 cores: mixed lines from steals in v37s) */\n')
rep(r'''static uint64_t hk_wfi_t0c[8], hk_wfisc[8], hk_wfi_ticksc[8], hk_core_first[8];
''', r'''static uint64_t hk_wfi_t0c[8], hk_wfisc[8], hk_wfi_ticksc[8], hk_core_first[8];
/* v38 (gen38.py): per core, CNTVCT - CNTPCT around its WFIs (written only by that core, interrupts masked; hakios-smp=1). */
static int64_t hk_tb_first[8], hk_tb_last[8], hk_tb_min[8], hk_tb_max[8], hk_tb_pre[8], hk_tb_jump_last[8];
static uint64_t hk_tb_first_pct[8], hk_tb_jumps[8], hk_tb_samples[8];

static inline int64_t
hk_tb_read(uint64_t *pct_out)
{
    uint64_t v, p;
    __asm__ volatile ("isb; mrs %0, cntvct_el0; mrs %1, cntpct_el0" : "=r"(v), "=r"(p) :: "memory");
    if (pct_out != NULL) {
        *pct_out = p;
    }
    return (int64_t)(v - p);
}

static void
hk_tb_note(uint32_t c, int64_t d, uint64_t p)
{
    if (hk_tb_samples[c] == 0) {
        hk_tb_first[c] = hk_tb_min[c] = hk_tb_max[c] = d;
        hk_tb_first_pct[c] = p;
    }
    if (d < hk_tb_min[c]) {
        hk_tb_min[c] = d;
    }
    if (d > hk_tb_max[c]) {
        hk_tb_max[c] = d;
    }
    hk_tb_last[c] = d;
    hk_tb_samples[c]++;
}
''')
rep(r'''    hk_wfi_t0c[c] = t0;
    hk_wfisc[c]++;
''', r'''    hk_wfi_t0c[c] = t0;
    hk_wfisc[c]++;
    if (hk_smp_arg == 1) {   /* v38: CNTVCT - CNTPCT just before the WFI */
        uint64_t p;
        int64_t d = hk_tb_read(&p);
        hk_tb_pre[c] = d;
        hk_tb_note(c, d, p);
    }
''')
rep(r'''    uint64_t now = hk_now();
    uint32_t c = hk_core();   /* v35 */
    uint64_t t0 = hk_wfi_t0c[c];
''', r'''    uint64_t now = hk_now();
    uint32_t c = hk_core();   /* v35 */
    uint64_t t0 = hk_wfi_t0c[c];

    if (hk_smp_arg == 1 && hk_tb_samples[c] != 0) {   /* v38: the same right after the WFI; a move > 64 ticks counts */
        uint64_t p;
        int64_t d = hk_tb_read(&p), j = d - hk_tb_pre[c];
        if (j > 64 || j < -64) {
            hk_tb_jumps[c]++;
            hk_tb_jump_last[c] = j;
        }
        hk_tb_note(c, d, p);
    }
''')
# the pulse: with the smp: lines (every 10 pulses)
rep(r'''/* v35c review 1+3 (gen35c.py): the thread-context view from the pulse (it still runs when IRQs no longer arrive). Reads only. */
''', r'''/* v38 (gen38.py): the K-tb lines (reads only; the per-core slots are written by their own cores). */
static void
hk_tb_report(uint32_t n)
{
    char l[232];
    uint64_t pnow;

    (void)hk_tb_read(&pnow);
    l[0] = 0;
    hk_cat(l, sizeof(l) - 1, "K-tb: cntpct now ");
    hk_cat_dec(l, sizeof(l) - 1, pnow);
    hk_cat(l, sizeof(l) - 1, " at K3 ");
    hk_cat_dec(l, sizeof(l) - 1, hk_tk3);
    hk_cat(l, sizeof(l) - 1, " at pulse start ");
    hk_cat_dec(l, sizeof(l) - 1, hk_t0);
    hk_cat(l, sizeof(l) - 1, " (CNTVCT-CNTPCT per core: last [min,max] first@cntpct, WFIs with a jump >64)");
    hakios_prz_puts("[HAKIOS-XNU] ");
    hakios_prz_puts(l);
    hakios_prz_putc('\n');
    for (uint32_t c0 = 0; c0 < n; c0 += 2) {
        l[0] = 0;
        hk_cat(l, sizeof(l) - 1, "K-tb:");
        for (uint32_t c = c0; c < c0 + 2 && c < n; c++) {
            hk_cat(l, sizeof(l) - 1, " c");
            hk_cat_dec(l, sizeof(l) - 1, c);
            if (hk_tb_samples[c] == 0) {
                hk_cat(l, sizeof(l) - 1, " none;");
                continue;
            }
            hk_cat(l, sizeof(l) - 1, " ");
            hk_cat_sdec(l, sizeof(l) - 1, hk_tb_last[c]);
            hk_cat(l, sizeof(l) - 1, " [");
            hk_cat_sdec(l, sizeof(l) - 1, hk_tb_min[c]);
            hk_cat(l, sizeof(l) - 1, ",");
            hk_cat_sdec(l, sizeof(l) - 1, hk_tb_max[c]);
            hk_cat(l, sizeof(l) - 1, "] first ");
            hk_cat_sdec(l, sizeof(l) - 1, hk_tb_first[c]);
            hk_cat(l, sizeof(l) - 1, "@");
            hk_cat_dec(l, sizeof(l) - 1, hk_tb_first_pct[c]);
            hk_cat(l, sizeof(l) - 1, " jumps ");
            hk_cat_dec(l, sizeof(l) - 1, hk_tb_jumps[c]);
            if (hk_tb_jumps[c] != 0) {
                hk_cat(l, sizeof(l) - 1, " (last ");
                hk_cat_sdec(l, sizeof(l) - 1, hk_tb_jump_last[c]);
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
''', r'''        if ((hk_pulses % 10) == 0) {          /* v38: K-tb every 10 s */
            uint64_t ttok = hk_out_enter();
            hk_tb_report(ml_get_cpu_count() > 8 ? 8 : ml_get_cpu_count());
            hk_out_exit(ttok);
        }
        if (hk_irqs_arg == 1) {             /* v36 (gen36.py): the self-SGI probe only with hakios-irqsample=1 */
''')
src.write_text(t)
print('gen38 applied')
