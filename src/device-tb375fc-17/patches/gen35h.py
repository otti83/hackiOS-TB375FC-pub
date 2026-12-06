#!/usr/bin/env python3
"""v35h: applied after gen35, gen35b, gen35c, gen35f, gen35g (notes/cpu/v35h-build.md). IPI diagnostics; the fix itself is in the
board copy of ArmCpu (drivers/ArmCpu, patches/armcpu/make-armcpu-v35h.py: armcpu-spi-ipi-base).

With hakios-smp=1 (from the diagnostics start, every 10 pulses), the pulse writes:
1. "K-ipi:" ArmCpu's records: the IPI SPI base (0 = SGI mode or not configured), the last IPI value written (the ICC_SGI1R_EL1 word,
   or (1 << 63) | INTID for an SPI), its sender, IPIs sent/taken, and per logical core 0/1 the readback of its IPI SPI (group,
   enable, edge, priority) and GICD_IROUTER; plus GICD_ISPENDR of the IPI SPI word.
2. "K-gicr:" for each of GICR frames 0 and 1 (the two cores of cpus=2; mapped 0x40000 now): GICR_TYPER affinity, WAKER, and the SGI
   frame's ISENABLER0, ISPENDR0, ISACTIVER0.
3. "K-sgi:" once per core (on the core the pulse runs on), a self-SGI probe with ICC_SGI1R_EL1 only (Group 1; no ICC_SGI0R, so no
   secure Group 0 SGI is ever raised): SGIs 0..7 to this core, IRQs masked; for each, whether it became pending (ICC_HPPIR1 or the
   core's GICR ISPENDR0); a pending one is acknowledged and ended here. Also the counter ticks of one ICC_SGI1R_EL1 write and one
   ICC_PMR_EL1 read (a write trapped by EL2 costs far more).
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


rep(r'''    hk_gicr = (volatile uint32_t *)ml_io_map(hk_gicr_pa, 0x20000);
''', r'''    hk_gicr = (volatile uint32_t *)ml_io_map(hk_gicr_pa, 0x40000);   /* v35h: frames 0 and 1 (the cores of cpus=2) */
''')
rep(r'''/* v35c review 1+3 (gen35c.py): the thread-context view from the pulse (it still runs when IRQs no longer arrive). Reads only. */
''', r'''/* ---- v35h (gen35h.py): IPI diagnostics (ArmCpu records, GICR frames 0/1, a Group 1 self-SGI probe per core) ---- */
extern volatile uint64_t armcpu_last_ipi;
extern volatile uint32_t armcpu_last_ipi_core, armcpu_spi_ipi_base, armcpu_spi_ipi_cfg[8];
extern volatile uint64_t armcpu_spi_ipi_router[8];
static uint8_t hk_sgi_probed[8];

/* GICR frame (0 or 1, the mapping covers two) whose GICR_TYPER affinity is this MPIDR's Aff2.Aff1.Aff0, or NULL. */
static volatile uint32_t *
hk_gicr_frame_of(uint64_t mpidr)
{
    if (hk_gicr == NULL) {
        return NULL;
    }
    /* reviewer review of 68add12 (rec. 2): frame 1 only once cpu1 runs (ArmCpu step 7); with cpus=1 it belongs to a powered-off core. */
    for (uint32_t f = 0; f < (armcpu_smp_step[1] == 7 ? 2U : 1U); f++) {
        volatile uint32_t *r = hk_gicr + f * (0x20000 / 4);
        if ((r[3] & 0xffffff) == (uint32_t)(mpidr & 0xffffff)) {
            return r;
        }
    }
    return NULL;
}

static void
hk_ipi_report(void)
{
    char l[232];
    uint32_t base = armcpu_spi_ipi_base;

    l[0] = 0;
    hk_cat(l, sizeof(l) - 1, "K-ipi: spi-base ");
    hk_cat_dec(l, sizeof(l) - 1, base);
    hk_cat(l, sizeof(l) - 1, " last ");
    hk_cat_hex(l, sizeof(l) - 1, armcpu_last_ipi);
    hk_cat(l, sizeof(l) - 1, " from cpu");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_last_ipi_core);
    hk_cat(l, sizeof(l) - 1, " sent ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_ipi_sent);
    hk_cat(l, sizeof(l) - 1, " taken ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_ipi_interrupts);
    for (uint32_t i = 0; i < 2; i++) {
        hk_cat(l, sizeof(l) - 1, " | cpu");
        hk_cat_dec(l, sizeof(l) - 1, i);
        hk_cat(l, sizeof(l) - 1, " cfg ");
        hk_cat_hex(l, sizeof(l) - 1, armcpu_spi_ipi_cfg[i]);
        hk_cat(l, sizeof(l) - 1, " route ");
        hk_cat_hex(l, sizeof(l) - 1, armcpu_spi_ipi_router[i]);
    }
    if (base >= 32 && hk_gicd != NULL) {
        hk_cat(l, sizeof(l) - 1, " | ISPENDR ");
        hk_cat_hex(l, sizeof(l) - 1, hk_gicd[(0x200 + (base / 32) * 4) / 4]);
    }
    hakios_prz_puts("[HAKIOS-XNU] ");
    hakios_prz_puts(l);
    hakios_prz_putc('\n');
    if (hk_gicr == NULL) {
        return;
    }
    for (uint32_t f = 0; f < (armcpu_smp_step[1] == 7 ? 2U : 1U); f++) {   /* review rec. 2: frame 1 only with cpu1 running */
        volatile uint32_t *r = hk_gicr + f * (0x20000 / 4), *s = r + 0x10000 / 4;
        l[0] = 0;
        hk_cat(l, sizeof(l) - 1, "K-gicr: frame ");
        hk_cat_dec(l, sizeof(l) - 1, f);
        hk_cat(l, sizeof(l) - 1, " aff ");
        hk_cat_hex(l, sizeof(l) - 1, r[3]);
        hk_cat(l, sizeof(l) - 1, " WAKER ");
        hk_cat_hex(l, sizeof(l) - 1, r[5]);
        hk_cat(l, sizeof(l) - 1, " ISENABLER0 ");
        hk_cat_hex(l, sizeof(l) - 1, s[0x100 / 4]);
        hk_cat(l, sizeof(l) - 1, " ISPENDR0 ");
        hk_cat_hex(l, sizeof(l) - 1, s[0x200 / 4]);
        hk_cat(l, sizeof(l) - 1, " ISACTIVER0 ");
        hk_cat_hex(l, sizeof(l) - 1, s[0x300 / 4]);
        hakios_prz_puts("[HAKIOS-XNU] ");
        hakios_prz_puts(l);
        hakios_prz_putc('\n');
    }
}

/* Thread context (the pulse); IRQs are masked inside. Group 1 SGIs 0..7 to this core only (ICC_SGI1R_EL1, never ICC_SGI0R). */
static void
hk_sgi_probe(void)
{
    char l[232];
    uint64_t daif, mpidr, sre, h, v, ta, tb, wt = 0, rt = 0, odd = ~0ULL;
    uint32_t c, pend_h = 0, pend_r = 0, cleared = 0;
    volatile uint32_t *r;

    __asm__ volatile ("mrs %0, daif; msr daifset, #3; isb" : "=r"(daif) :: "memory");   /* first: no migration from here on */
    mpidr = __builtin_arm_rsr64("MPIDR_EL1");
    c = hk_core();
    __asm__ volatile ("mrs %0, icc_sre_el1" : "=r"(sre));
    if (hk_sgi_probed[c] || (sre & 1) == 0 || (mpidr & 0xff) >= 16) {
        __asm__ volatile ("msr daif, %0; isb" :: "r"(daif) : "memory");
        return;
    }
    hk_sgi_probed[c] = 1;
    r = hk_gicr_frame_of(mpidr);
    /* Without this core's GICR frame a leftover SGI could not be cleared: then only SGI 0 (ArmCpu takes it as an IPI) is probed. */
    for (uint64_t id = 0; id < (r != NULL ? 8 : 1); id++) {
        const uint64_t sgi = ((mpidr & 0xff00000000ULL) << 16) | ((mpidr & 0xff0000) << 16) | ((mpidr & 0xff00) << 8) |
            (1ULL << (mpidr & 0xff)) | (id << 24);
        __asm__ volatile ("dsb ishst; isb; mrs %0, cntvct_el0; isb" : "=r"(ta) :: "memory");
        __asm__ volatile ("msr icc_sgi1r_el1, %1; isb; mrs %0, cntvct_el0" : "=r"(tb) : "r"(sgi) : "memory");
        if (id == 0) {
            wt = tb - ta;
        }
        /* reviewer review of 68add12 (must): wait for the CPU interface itself (HPPIR1), bounded; the GICR bit alone does not end the
         * wait, so an SGI that is pending in the redistributor but not yet at the CPU interface is not left behind. */
        h = 1023;
        for (uint32_t polls = 0; polls < 2000; polls++) {
            __asm__ volatile ("mrs %0, icc_hppir1_el1" : "=r"(h));
            if ((h & 0xffffff) == id) {
                break;
            }
            __asm__ volatile ("isb" ::: "memory");
        }
        if (r != NULL && ((r + 0x10000 / 4)[0x200 / 4] & (1U << id))) {
            pend_r |= 1U << id;
        }
        if ((h & 0xffffff) == id) {
            pend_h |= 1U << id;
            __asm__ volatile ("mrs %0, icc_iar1_el1" : "=r"(v));
            if ((v & 0xffffff) != id && odd == ~0ULL) {
                odd = v;   /* (review fix C) IAR1 gave another INTID: logged; still ended below when it is a real one */
            }
            if ((v & 0xffffff) < 1020) {
                __asm__ volatile ("msr icc_eoir1_el1, %0; isb" :: "r"(v) : "memory");
            }
            if ((v & 0xffffff) != id && r != NULL) {   /* the SGI itself is still pending: clear it as below */
                (r + 0x10000 / 4)[0x280 / 4] = 1U << id;
                __asm__ volatile ("dsb sy; isb" ::: "memory");
                cleared |= 1U << id;
            }
        } else if (r != NULL) {
            /* (review fix B) not confirmed at the CPU interface: clear it in this core's SGI frame (GICR_ICPENDR0) before IRQs are
             * unmasked, so ArmCpu never sees SGI 1..7 (it panics on an unexpected architectural INTID). */
            (r + 0x10000 / 4)[0x280 / 4] = 1U << id;
            __asm__ volatile ("dsb sy; isb" ::: "memory");
            cleared |= 1U << id;
        }
    }
    __asm__ volatile ("isb; mrs %0, cntvct_el0; isb; mrs %1, icc_pmr_el1; isb; mrs %2, cntvct_el0" : "=r"(ta), "=r"(v), "=r"(tb) :: "memory");
    rt = tb - ta;
    __asm__ volatile ("msr daif, %0; isb" :: "r"(daif) : "memory");
    l[0] = 0;
    hk_cat(l, sizeof(l) - 1, "K-sgi: core ");
    hk_cat_dec(l, sizeof(l) - 1, c);
    hk_cat(l, sizeof(l) - 1, " mpidr ");
    hk_cat_hex(l, sizeof(l) - 1, mpidr);
    hk_cat(l, sizeof(l) - 1, " self SGI1R 0..7: pending via HPPIR1 ");
    hk_cat_hex(l, sizeof(l) - 1, pend_h);
    hk_cat(l, sizeof(l) - 1, " via GICR ");
    hk_cat_hex(l, sizeof(l) - 1, pend_r);
    hk_cat(l, sizeof(l) - 1, r != NULL ? "" : " (no GICR frame)");
    hk_cat(l, sizeof(l) - 1, " cleared ");
    hk_cat_hex(l, sizeof(l) - 1, cleared);
    if (odd != ~0ULL) {
        hk_cat(l, sizeof(l) - 1, " IAR1-other ");
        hk_cat_hex(l, sizeof(l) - 1, odd);
    }
    hk_cat(l, sizeof(l) - 1, " | SGI1R write ");
    hk_cat_dec(l, sizeof(l) - 1, wt);
    hk_cat(l, sizeof(l) - 1, " ticks, PMR read ");
    hk_cat_dec(l, sizeof(l) - 1, rt);
    hk_cat(l, sizeof(l) - 1, " ticks");
    hakios_prz_puts("[HAKIOS-XNU] ");
    hakios_prz_puts(l);
    hakios_prz_putc('\n');
}

/* v35c review 1+3 (gen35c.py): the thread-context view from the pulse (it still runs when IRQs no longer arrive). Reads only. */
''')
rep(r'''    if (hk_smp_arg == 1 && hk_diag_started) {            /* v35 (gen35.py); v35f: after the diagnostics start */
        hk_smp_report(now, hz);
    }
''', r'''    if (hk_smp_arg == 1 && hk_diag_started) {            /* v35 (gen35.py); v35f: after the diagnostics start */
        hk_smp_report(now, hz);
        {
            uint64_t itok = hk_out_enter();   /* v35h: IPI state */
            if (hk_pulses <= 3 || (hk_pulses % 10) == 0) {
                hk_ipi_report();
            }
            hk_out_exit(itok);
        }
        hk_sgi_probe();                      /* v35h: once per core (masks IRQs itself, writes the ring after) */
    }
''')
src.write_text(t)
print('gen35h applied')
