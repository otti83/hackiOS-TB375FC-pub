#!/usr/bin/env python3
"""v35i: applied after gen35..gen35h (notes/cpu/v35i-build.md).

v35h run 1: the K-sgi probe (SGIs 0..7 to itself, waiting ~2000 polls of ICC_HPPIR1 for each) gave up before the SGIs showed up;
they arrived later (SGI 0 was pending at the next IRQ and taken as an IPI; SGI 1 then hit ArmCpu's panic). So an SGI written to
ICC_SGI1R_EL1 on this board can arrive, but late.

1. The probe sends SGI 0 only (ArmCpu takes SGI 0 as an IPI, so a late one is harmless) and measures how late: it records the
   counter (CNTVCT) at the write and waits up to 13,000 ticks (1 ms at 13 MHz) for ICC_HPPIR1 = 0 or the core's GICR ISPENDR0 bit 0,
   IRQs masked; seen at the CPU interface -> acknowledged and ended here (taken by the probe); not seen -> left for ArmCpu, and the
   K-ipi line later gives ArmCpu's first SGI 0 time on that core (armcpu_sgi0_first_t, board ArmCpu v35i) minus the write time.
2. K-ipi also gives the SGIs 1..15 ArmCpu counted instead of panicking (armcpu_sgi_other) and the last such INTID.
3. K-ipi / K-gicr are printed at pulses 1..3, every 10th pulse, and additionally once when ArmCpu's cpu1 reaches step 7 and once
   when the IPI SPI base becomes non-zero (spiIpiConfigure ran).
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


# 1. the probe: replace the whole v35h function.
a = t.index(T('/* Thread context (the pulse); IRQs are masked inside. Group 1 SGIs 0..7 to this core only (ICC_SGI1R_EL1, never ICC_SGI0R). */\n'))
b = t.index(T('/* v35c review 1+3 (gen35c.py): the thread-context view from the pulse (it still runs when IRQs no longer arrive). Reads only. */\n'))
t = t[:a] + T(r'''/* v35i (gen35i.py): thread context (the pulse); IRQs masked inside. SGI 0 only (ArmCpu takes a late one as an IPI), to this core
 * with ICC_SGI1R_EL1 (never ICC_SGI0R); measures how long until the SGI shows (HPPIR1 or the GICR ISPENDR0 bit), up to 1 ms. */

static void
hk_sgi_probe(void)
{
    char l[232];
    uint64_t daif, mpidr, sre, h = 1023, v = 1023, ta, tb, tw = 0, seen_t = 0, wt, rt, sgi;
    uint32_t c, how = 0;   /* 0 not seen in 1 ms, 1 HPPIR1 (taken here), 2 GICR pending only */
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
    sgi = ((mpidr & 0xff00000000ULL) << 16) | ((mpidr & 0xff0000) << 16) | ((mpidr & 0xff00) << 8) | (1ULL << (mpidr & 0xff));
    __asm__ volatile ("dsb ishst; isb; mrs %0, cntvct_el0; isb" : "=r"(ta) :: "memory");
    __asm__ volatile ("msr icc_sgi1r_el1, %1; isb; mrs %0, cntvct_el0" : "=r"(tb) : "r"(sgi) : "memory");
    wt = tb - ta;
    hk_sgi_probe_t[c] = ta;
    for (;;) {
        __asm__ volatile ("isb; mrs %0, cntvct_el0" : "=r"(tw) :: "memory");
        __asm__ volatile ("mrs %0, icc_hppir1_el1" : "=r"(h));
        if ((h & 0xffffff) == 0) {
            how = 1;
            break;
        }
        if (r != NULL && ((r + 0x10000 / 4)[0x200 / 4] & 1U) && how == 0) {
            how = 2;   /* pending in the redistributor; keep waiting for the CPU interface within the 1 ms */
            seen_t = tw - ta;
        }
        if (tw - ta > 13000) {
            break;
        }
    }
    if (how == 1) {
        seen_t = tw - ta;
        __asm__ volatile ("mrs %0, icc_iar1_el1" : "=r"(v));
        if ((v & 0xffffff) < 1020) {
            __asm__ volatile ("msr icc_eoir1_el1, %0; isb" :: "r"(v) : "memory");
        }
    }
    __asm__ volatile ("isb; mrs %0, cntvct_el0; isb; mrs %1, icc_pmr_el1; isb; mrs %2, cntvct_el0" : "=r"(ta), "=r"(h), "=r"(tb) :: "memory");
    rt = tb - ta;
    __asm__ volatile ("msr daif, %0; isb" :: "r"(daif) : "memory");
    l[0] = 0;
    hk_cat(l, sizeof(l) - 1, "K-sgi: core ");
    hk_cat_dec(l, sizeof(l) - 1, c);
    hk_cat(l, sizeof(l) - 1, " mpidr ");
    hk_cat_hex(l, sizeof(l) - 1, mpidr);
    hk_cat(l, sizeof(l) - 1, " SGI1R ");
    hk_cat_hex(l, sizeof(l) - 1, sgi);
    hk_cat(l, sizeof(l) - 1, how == 1 ? " seen at the CPU interface after " : how == 2 ? " pending in GICR only, after " : " not seen within 1 ms");
    if (how != 0) {
        hk_cat_dec(l, sizeof(l) - 1, seen_t);
        hk_cat(l, sizeof(l) - 1, " ticks");
    }
    if (how == 1) {
        hk_cat(l, sizeof(l) - 1, " (IAR1 ");
        hk_cat_hex(l, sizeof(l) - 1, v);
        hk_cat(l, sizeof(l) - 1, ")");
    }
    hk_cat(l, sizeof(l) - 1, r != NULL ? "" : " (no GICR frame)");
    hk_cat(l, sizeof(l) - 1, " | SGI1R write ");
    hk_cat_dec(l, sizeof(l) - 1, wt);
    hk_cat(l, sizeof(l) - 1, " ticks, PMR read ");
    hk_cat_dec(l, sizeof(l) - 1, rt);
    hk_cat(l, sizeof(l) - 1, " ticks");
    hakios_prz_puts("[HAKIOS-XNU] ");
    hakios_prz_puts(l);
    hakios_prz_putc('\n');
}

''') + t[b:]

# declarations used by hk_ipi_report (which comes before the probe in the file)
rep(r'''static uint8_t hk_sgi_probed[8];
''', r'''static uint8_t hk_sgi_probed[8];
extern volatile uint64_t armcpu_sgi_other[16], armcpu_sgi0_first_t[8];   /* v35i: board ArmCpu */
extern volatile uint32_t armcpu_sgi_other_last;
static uint64_t hk_sgi_probe_t[8];   /* v35i: CNTVCT at the probe's SGI 0 write, per core */
''')

# 2. K-ipi: the SGI 1..15 counts and the SGI 0 delays (one more line).
rep(r'''    hakios_prz_puts("[HAKIOS-XNU] ");
    hakios_prz_puts(l);
    hakios_prz_putc('\n');
    if (hk_gicr == NULL) {
        return;
    }
''', r'''    hakios_prz_puts("[HAKIOS-XNU] ");
    hakios_prz_puts(l);
    hakios_prz_putc('\n');
    {   /* v35i */
        uint64_t others = 0;
        for (uint32_t i = 1; i < 16; i++) {
            others += armcpu_sgi_other[i];
        }
        l[0] = 0;
        hk_cat(l, sizeof(l) - 1, "K-ipi: SGI 1..15 taken ");
        hk_cat_dec(l, sizeof(l) - 1, others);
        hk_cat(l, sizeof(l) - 1, " (last INTID ");
        hk_cat_dec(l, sizeof(l) - 1, armcpu_sgi_other_last);
        hk_cat(l, sizeof(l) - 1, ")");
        for (uint32_t i = 0; i < 2; i++) {
            hk_cat(l, sizeof(l) - 1, " | core");
            hk_cat_dec(l, sizeof(l) - 1, i);
            hk_cat(l, sizeof(l) - 1, " SGI0 first ");
            if (armcpu_sgi0_first_t[i] == 0) {
                hk_cat(l, sizeof(l) - 1, "none");
            } else if (hk_sgi_probe_t[i] != 0 && armcpu_sgi0_first_t[i] >= hk_sgi_probe_t[i]) {
                hk_cat_dec(l, sizeof(l) - 1, armcpu_sgi0_first_t[i] - hk_sgi_probe_t[i]);
                hk_cat(l, sizeof(l) - 1, " ticks after the probe");
            } else {
                hk_cat(l, sizeof(l) - 1, "before the probe");
            }
        }
        hakios_prz_puts("[HAKIOS-XNU] ");
        hakios_prz_puts(l);
        hakios_prz_putc('\n');
    }
    if (hk_gicr == NULL) {
        return;
    }
''')
# 3. print also when cpu1 reaches step 7 and when the IPI SPI base is set.
rep(r'''            uint64_t itok = hk_out_enter();   /* v35h: IPI state */
            if (hk_pulses <= 3 || (hk_pulses % 10) == 0) {
                hk_ipi_report();
            }
            hk_out_exit(itok);
''', r'''            static uint8_t hk_ipi_step7_done, hk_ipi_base_done;   /* v35i */
            uint64_t itok = hk_out_enter();   /* v35h: IPI state */
            int once = 0;
            if (!hk_ipi_step7_done && armcpu_smp_step[1] == 7) {
                hk_ipi_step7_done = 1;
                once = 1;
            }
            if (!hk_ipi_base_done && armcpu_spi_ipi_base != 0) {
                hk_ipi_base_done = 1;
                once = 1;
            }
            if (once || hk_pulses <= 3 || (hk_pulses % 10) == 0) {
                hk_ipi_report();
            }
            hk_out_exit(itok);
''')
src.write_text(t)
print('gen35i applied')
