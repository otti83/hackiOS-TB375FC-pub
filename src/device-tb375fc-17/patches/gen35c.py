#!/usr/bin/env python3
"""v35c: applied after gen35.py and gen35b.py. What happens INSIDE the IRQs (notes/cpu/v35c-build.md).

v35b run 1 (logs/stage2b-v35b-run1): the first IRQ of the boot (the virtual timer, INTID 27, pending since early boot) was taken the
moment ArmCpu's enableGic set ICC_IGRPEN1_EL1 (sampled PC = enableGic+0xc8, between its own register reads), and after that no IRQ
entry was sampled for 150 s. The sampler only runs at the IRQ entry, so it cannot say how that IRQ ended.

1. hakios_bp_irq_exit(), called by sleh_irq right after the registered handler (ArmCpu::dispatch) returned (osfmk/arm64/sleh.c, before
   entropy_collect): with hakios-irqsample=1 it writes a "K-irqx:" line for each of the first 24 IRQs, then at most one per core per
   second: IRQ count, ArmCpu's records (timer and SGI counts of cores 0/1, IPIs taken, last INTID, phase, drain_most), the CPU
   interface after the handler (ICC_RPR = running priority: 0xff when nothing is active, ICC_HPPIR1, only when ICC_SRE_EL1.SRE is 1),
   the boot core's SGI/PPI frame (ISPENDR0, ISACTIVER0) and the virtual timer (CNTV_CTL, CNTV_CVAL - CNTVCT in ticks). So the line shows
   whether INTID 27 was acknowledged and deactivated (ISACTIVER0 bit 27 clear, RPR 0xff), whether the timer was re-armed, and what the
   self-SGI did.
Reads only; IRQ context (interrupts masked); ring through hk_out.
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


def rep(a, b, n=1, raw=False):
    global t
    if not raw:
        a, b = T(a), T(b)
    assert t.count(a) == n, (t.count(a), a[:160])
    t = t.replace(a, b)


rep(r'''/* v35 review fix 3: called by hakios_panic_finish (all exceptions masked; reads only). */
''', r'''/* ---- v35c (gen35c.py): the end of each IRQ (sleh_irq, after the handler), hakios-irqsample=1; reads only ---- */
void hakios_bp_irq_exit(void);
static uint32_t hk_irqx_n;
static uint64_t hk_irqx_next[8];

void
hakios_bp_irq_exit(void)
{
    char l[232];
    uint32_t c;
    uint64_t now, hz, sre, rpr = ~0ULL, hppir = ~0ULL, ctl, cval, vct, tok;

    if (hk_irqs_arg != 1 || hk_t0 == 0) {
        return;
    }
    c = hk_core();
    now = hk_now();
    hz = hk_hz();
    if (hk_irqx_n >= 24 && now < hk_irqx_next[c]) {
        return;
    }
    hk_irqx_next[c] = now + hz;
    hk_irqx_n++;
    __asm__ volatile ("mrs %0, icc_sre_el1" : "=r"(sre));
    if (sre & 1) {
        __asm__ volatile ("mrs %0, icc_rpr_el1" : "=r"(rpr));
        __asm__ volatile ("mrs %0, icc_hppir1_el1" : "=r"(hppir));
    }
    __asm__ volatile ("mrs %0, cntv_ctl_el0" : "=r"(ctl));
    __asm__ volatile ("mrs %0, cntv_cval_el0" : "=r"(cval));
    __asm__ volatile ("isb; mrs %0, cntvct_el0" : "=r"(vct) :: "memory");
    l[0] = 0;
    hk_cat(l, sizeof(l) - 1, "K-irqx: n=");
    hk_cat_dec(l, sizeof(l) - 1, hk_irqx_n);
    hk_cat(l, sizeof(l) - 1, " t=");
    hk_cat_dec(l, sizeof(l) - 1, (now - hk_t0) * 1000 / hz);
    hk_cat(l, sizeof(l) - 1, "ms c");
    hk_cat_dec(l, sizeof(l) - 1, c);
    hk_cat(l, sizeof(l) - 1, " irqs ");
    hk_cat_dec(l, sizeof(l) - 1, hk_irqs);
    hk_cat(l, sizeof(l) - 1, " tmr ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_core_timer[0]);
    hk_cat(l, sizeof(l) - 1, "/");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_core_timer[1]);
    hk_cat(l, sizeof(l) - 1, " sgi ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_core_sgi[0]);
    hk_cat(l, sizeof(l) - 1, "/");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_core_sgi[1]);
    hk_cat(l, sizeof(l) - 1, " sent ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_ipi_sent);
    hk_cat(l, sizeof(l) - 1, " last_id ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_irq_id);
    hk_cat(l, sizeof(l) - 1, " ph ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_irq_phase);
    hk_cat(l, sizeof(l) - 1, " drain ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_irq_drain_most);
    hk_cat(l, sizeof(l) - 1, " | RPR ");
    hk_cat_hex(l, sizeof(l) - 1, rpr);
    hk_cat(l, sizeof(l) - 1, " HPPIR1 ");
    hk_cat_hex(l, sizeof(l) - 1, hppir);
    if (hk_gicr != NULL) {
        volatile uint32_t *s0 = hk_gicr + 0x10000 / 4;
        hk_cat(l, sizeof(l) - 1, " PEND ");
        hk_cat_hex(l, sizeof(l) - 1, s0[0x200 / 4]);
        hk_cat(l, sizeof(l) - 1, " ACT ");
        hk_cat_hex(l, sizeof(l) - 1, s0[0x300 / 4]);
    }
    hk_cat(l, sizeof(l) - 1, " | CNTV_CTL ");
    hk_cat_hex(l, sizeof(l) - 1, ctl);
    hk_cat(l, sizeof(l) - 1, " cval-vct ");
    hk_cat_sdec(l, sizeof(l) - 1, (int64_t)(cval - vct));
    tok = hk_out_enter();
    hakios_prz_puts("[HAKIOS-XNU] ");
    hakios_prz_puts(l);
    hakios_prz_putc('\n');
    hk_out_exit(tok);
}

/* v35 review fix 3: called by hakios_panic_finish (all exceptions masked; reads only). */
''')

# ---- reviewer review of cbfe327 (CHANGES REQUIRED) ----
# 1 (must): after IRQs stop, only the pulse still runs (it issued v35b's stall STOP). With hakios-irqsample=1 the pulse writes, from
#   thread context, the GIC/CPU-interface state (hk_gic_dump "pulse") and a K-pulse line, every pulse for the first 30, then every 10th.
# 3: sleh_fiq counts FIQs (hakios_fiqs), printed in the K-pulse line, to rule out interrupts arriving as FIQ.
rep(r'''/* v35 review fix 3: called by hakios_panic_finish (all exceptions masked; reads only). */
''', r'''/* v35c review 1+3 (gen35c.py): the thread-context view from the pulse (it still runs when IRQs no longer arrive). Reads only. */
volatile uint64_t hakios_fiqs;   /* v35c review 3: incremented at the entry of sleh_fiq */

static void
hk_pulse_irqstate(void)
{
    char l[232];
    uint64_t daif, ctl, cval, vct;

    hk_gic_dump("pulse");
    __asm__ volatile ("mrs %0, daif" : "=r"(daif));
    __asm__ volatile ("mrs %0, cntv_ctl_el0" : "=r"(ctl));
    __asm__ volatile ("mrs %0, cntv_cval_el0" : "=r"(cval));
    __asm__ volatile ("isb; mrs %0, cntvct_el0" : "=r"(vct) :: "memory");
    l[0] = 0;
    hk_cat(l, sizeof(l) - 1, "K-pulse: n=");
    hk_cat_dec(l, sizeof(l) - 1, hk_pulses);
    hk_cat(l, sizeof(l) - 1, " c");
    hk_cat_dec(l, sizeof(l) - 1, hk_core());
    hk_cat(l, sizeof(l) - 1, " DAIF ");
    hk_cat_hex(l, sizeof(l) - 1, daif);
    hk_cat(l, sizeof(l) - 1, " irqs ");
    hk_cat_dec(l, sizeof(l) - 1, hk_irqs);
    hk_cat(l, sizeof(l) - 1, " fiqs ");
    hk_cat_dec(l, sizeof(l) - 1, hakios_fiqs);
    hk_cat(l, sizeof(l) - 1, " tmr0 ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_core_timer[0]);
    hk_cat(l, sizeof(l) - 1, " sgi0 ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_core_sgi[0]);
    hk_cat(l, sizeof(l) - 1, " sent ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_ipi_sent);
    hk_cat(l, sizeof(l) - 1, " last_id ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_irq_id);
    hk_cat(l, sizeof(l) - 1, " ph ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_irq_phase);
    hk_cat(l, sizeof(l) - 1, " | CNTV_CTL ");
    hk_cat_hex(l, sizeof(l) - 1, ctl);
    hk_cat(l, sizeof(l) - 1, " cval-vct ");
    hk_cat_sdec(l, sizeof(l) - 1, (int64_t)(cval - vct));
    hakios_prz_puts("[HAKIOS-XNU] ");
    hakios_prz_puts(l);
    hakios_prz_putc('\n');
}

/* v35 review fix 3: called by hakios_panic_finish (all exceptions masked; reads only). */
''')
rep(r'''    if (hk_smp_arg == 1) {            /* v35 (gen35.py) */
        hk_smp_report(now, hz);
    }
''', r'''    if (hk_smp_arg == 1) {            /* v35 (gen35.py) */
        hk_smp_report(now, hz);
    }
    if (hk_irqs_arg == 1 && (hk_pulses <= 30 || (hk_pulses % 10) == 0)) {   /* v35c review 1 */
        uint64_t tok = hk_out_enter();
        hk_pulse_irqstate();
        hk_out_exit(tok);
    }
''')

# sleh_irq: the hook right after the registered handler. Appended as one more edit() of the generator.
t = t.rstrip('\n') + r'''
# v35c (gen35c.py): sleh_irq calls hakios_bp_irq_exit() right after the registered interrupt handler returned.
edit('osfmk/arm64/sleh.c',
     '\t    cdp->interrupt_source);\n#endif\n\n\tentropy_collect();\n',
     '\t    cdp->interrupt_source);\n#endif\n\t{\n\t\textern void hakios_bp_irq_exit(void);\n'
     '\t\thakios_bp_irq_exit();   /* HakiOS v35c: the K-irqx line (hakios-irqsample=1) */\n\t}\n\n\tentropy_collect();\n')
# v35c (reviewer review 3): sleh_fiq counts its entries (hakios_fiqs, printed by the pulse's K-pulse line).
edit('osfmk/arm64/sleh.c',
     'sleh_fiq(arm_saved_state_t *state)\n{\n\tunsigned int type   = DBG_INTR_TYPE_UNKNOWN;\n',
     'sleh_fiq(arm_saved_state_t *state)\n{\n\tunsigned int type   = DBG_INTR_TYPE_UNKNOWN;\n'
     '\t{\n\t\textern volatile uint64_t hakios_fiqs;\n\t\thakios_fiqs = hakios_fiqs + 1;   /* HakiOS v35c */\n\t}\n')
'''
src.write_text(t)
print('gen35c applied')
