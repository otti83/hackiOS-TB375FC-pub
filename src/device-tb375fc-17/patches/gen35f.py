#!/usr/bin/env python3
"""v35f: applied after gen35.py, gen35b.py, gen35c.py (notes/cpu/v35f-build.md).

v35, v35b, v35c (si) and v35d (sk) all stopped ~1 s after K11 at the first pulse, the moment the first IRQ arrived; v35e (`u`, the
same kernel, no hakios-smp / hakios-irqsample) booted on. Every stopped run had hakios-smp=1 (and from v35b on the diagnostics that
it or hakios-irqsample=1 switch on); the run that went on had neither. Reading the code found nothing in those diagnostics that writes
a timer register, the decrementer or XNU's timer state, so the next run must tell by itself whether the diagnostics are the trigger.

1. hakios-diag-delay=<s> (default 0 = as v35c): every diagnostic that hakios-smp=1 / hakios-irqsample=1 switch on starts only <s>
   seconds after the pulse start: the GIC mapping and the first K-gic dump (moved from hakios_pulse_start into the pulse, thread
   context), the K-smp report, the K-gic/K-pulse lines of the pulse, the IRQ-entry K-irq sampler and the IRQ-exit K-irqx lines.
   A "K-diag: diagnostics start" line marks the moment. If a run with a delay of 20 s gets past 1 s and stops right after the
   K-diag line, the diagnostics are the trigger; if it still stops at ~1 s, they are not.
2. The K-smp lines no longer draw on the screen log (hk_prog_add): they go to the ring only, so the K-smp report touches nothing but
   its own statics, the ring and reads.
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


rep(r'''static uint32_t hk_irqs_arg;       /* v35b: hakios-irqsample=1, the K-irq lines from the IRQ entry */
''', r'''static uint32_t hk_irqs_arg;       /* v35b: hakios-irqsample=1, the K-irq lines from the IRQ entry */
static uint32_t hk_diag_delay;     /* v35f: hakios-diag-delay=<s>, the diagnostics above start <s> s after the pulse start */
static volatile uint32_t hk_diag_started;   /* v35f: set by the pulse once the delay has passed (the GIC is mapped first) */
''')
rep(r'''        (void)PE_parse_boot_argn("hakios-irqsample", &hk_irqs_arg, sizeof(hk_irqs_arg));   /* v35b */
''', r'''        (void)PE_parse_boot_argn("hakios-irqsample", &hk_irqs_arg, sizeof(hk_irqs_arg));   /* v35b */
        (void)PE_parse_boot_argn("hakios-diag-delay", &hk_diag_delay, sizeof(hk_diag_delay));   /* v35f */
''')
# IRQ entry and exit: nothing before the pulse has started the diagnostics.
rep(r'''    if (hk_irqs_arg == 1 && hk_t0 != 0) {   /* v35b: interrupts are masked here (sleh_irq entry) */
''', r'''    if (hk_irqs_arg == 1 && hk_t0 != 0 && hk_diag_started) {   /* v35b; v35f: only after the diagnostics start */
''')
rep(r'''    if (hk_irqs_arg != 1 || hk_t0 == 0) {
        return;
    }
''', r'''    if (hk_irqs_arg != 1 || hk_t0 == 0 || !hk_diag_started) {   /* v35f */
        return;
    }
''')
# The pulse: start the diagnostics once the delay has passed; gate the K-smp report and the K-pulse lines on it.
rep(r'''    if (hk_smp_arg == 1) {            /* v35 (gen35.py) */
        hk_smp_report(now, hz);
    }
    if (hk_irqs_arg == 1 && (hk_pulses <= 30 || (hk_pulses % 10) == 0)) {   /* v35c review 1 */
''', r'''    if ((hk_irqs_arg == 1 || hk_smp_arg == 1) && !hk_diag_started && now - hk_t0 >= (uint64_t)hk_diag_delay * hz) {   /* v35f */
        char dl[96];
        dl[0] = 0;
        hk_cat(dl, sizeof(dl) - 1, "K-diag: diagnostics start at t=");
        hk_cat_dec(dl, sizeof(dl) - 1, (now - hk_t0) / hz);
        hk_cat(dl, sizeof(dl) - 1, " s (hakios-diag-delay=");
        hk_cat_dec(dl, sizeof(dl) - 1, hk_diag_delay);
        hk_cat(dl, sizeof(dl) - 1, ")");
        hakios_prz_puts("[HAKIOS-XNU] ");
        hakios_prz_puts(dl);
        hakios_prz_putc('\n');
        hk_gic_map();                  /* thread context; was in hakios_pulse_start before v35f */
        {
            uint64_t dtok = hk_out_enter();
            hk_gic_dump("diag-start");
            hk_out_exit(dtok);
        }
        __atomic_store_n(&hk_diag_started, 1, __ATOMIC_RELEASE);
    }
    if (hk_smp_arg == 1 && hk_diag_started) {            /* v35 (gen35.py); v35f: after the diagnostics start */
        hk_smp_report(now, hz);
    }
    if (hk_irqs_arg == 1 && hk_diag_started && (hk_pulses <= 30 || (hk_pulses % 10) == 0)) {   /* v35c review 1; v35f gate */
''')
rep(r'''    if (hk_irqs_arg == 1 || hk_smp_arg == 1) {   /* v35b: before hk_t0 is set, so the IRQ sampler starts with the mapping in place */
        hk_gic_map();
        hk_gic_dump("pulse-start");
    }
''', r'''    /* v35f: the GIC mapping and the first K-gic dump moved into the pulse (when the diagnostics start, hakios-diag-delay). */
''')
# K-smp lines: ring only.
rep(r'''    hk_out_exit(tok);
    if (screen) {
        hk_prog_add(s, HK_GREEN, NULL);
    }
}
''', r'''    hk_out_exit(tok);
    (void)screen;   /* v35f: the K-smp lines no longer draw on the screen log (ring only) */
}
''')
src.write_text(t)
print('gen35f applied')
