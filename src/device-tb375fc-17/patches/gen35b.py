#!/usr/bin/env python3
"""v35b: applied after gen35.py. Diagnostics for the v35 run 1 stall (logs/stage2b-v35-run1, notes/cpu/v35b-build.md).

v35 run 1 (entry s = m + cpus=2 sheng-smp=1 armcpu-self-ipi=1 hakios-smp=1): ArmCpu's cpu1 nub reached step 1, then no thread printed
anything for 150 s (not the GPU OPP flow, not the per-second K-smp pulse lines) until the pulse's stall STOP. The pulse only prints from a
thread (a thread call), so it cannot say what the boot CPU was doing. These additions report from the IRQ entry instead, which no
thread can starve, and read the GIC at the address the ADT gives:

1. hakios-irqsample=1: hakios_bp_irq (sleh_irq entry, every IRQ, interrupts masked) writes at most one "K-irq:" line per core per second
   for the first 60 s after the pulse start, then one per 10 s: the interrupted PC (unslid: pc - vm_kernel_slide, so it maps onto the
   unstripped kernel), the interrupted thread's id, the preemption level, the IRQ count, the pulse count, and ArmCpu's state for cpu1
   (step, CPU_ON rc, fail) plus the SGI counts, IPIs sent, processor_avail_count and real_ncpus. Ring writes go through hk_out (the
   interrupted code cannot hold it on this core: it masks IRQs while it does; another core is waited for 2 ms at most).
2. "K-gic" lines: GICD (CTLR, TYPER, IIDR, PIDR2), GICR frame 0 (TYPER, WAKER, CTLR; not frame 1: a powered-down core's frame is not read), the SGI frame of frame 0 (IGROUPR0,
   ISENABLER0, ISPENDR0, ISACTIVER0, IPRIORITYR0) and this core's ICC registers (PMR, IGRPEN1, SRE, CTLR, RPR, HPPIR1, BPR1). The
   physical addresses come from the ADT (/arm-io ranges, /arm-io/intc reg), mapped once in hakios_pulse_start (before IOKit, so before
   ArmCpu). Dumped at the pulse start (before ArmCpu touches the GIC) and once from the IRQ sampler after ArmCpu's cpu1 nub exists (or
   at the 5th sample). Reads only. (v35's "boot GIC" line printed ArmCpu's own snapshot array, which read 0 for GICD_CTLR/TYPER/PMR.)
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


rep(r'''static uint32_t hk_smp_arg;        /* v35: hakios-smp=1, the K-smp lines of the pulse */
''', r'''static uint32_t hk_smp_arg;        /* v35: hakios-smp=1, the K-smp lines of the pulse */
static uint32_t hk_irqs_arg;       /* v35b: hakios-irqsample=1, the K-irq lines from the IRQ entry */
''')
rep(r'''        (void)PE_parse_boot_argn("hakios-smp", &hk_smp_arg, sizeof(hk_smp_arg));   /* v35 */
''', r'''        (void)PE_parse_boot_argn("hakios-smp", &hk_smp_arg, sizeof(hk_smp_arg));   /* v35 */
        (void)PE_parse_boot_argn("hakios-irqsample", &hk_irqs_arg, sizeof(hk_irqs_arg));   /* v35b */
''')
rep(r'''void
hakios_bp_irq(uint64_t pc)
{
    __atomic_fetch_add(&hk_irqs, 1, __ATOMIC_RELAXED);   /* v35: every core */
    hk_irq_pc = pc;
}
''', r'''static void hk_irq_sample(uint64_t pc);   /* v35b, in the pulse block */

void
hakios_bp_irq(uint64_t pc)
{
    __atomic_fetch_add(&hk_irqs, 1, __ATOMIC_RELAXED);   /* v35: every core */
    hk_irq_pc = pc;
    if (hk_irqs_arg == 1 && hk_t0 != 0) {   /* v35b: interrupts are masked here (sleh_irq entry) */
        hk_irq_sample(pc);
    }
}
''')
rep(r'''/* v35 review fix 3: called by hakios_panic_finish (all exceptions masked; reads only). */
''', r'''/* ---- v35b (gen35b.py): the GIC at the ADT's address, and the IRQ-entry sampler (neither can be starved by a thread) ---- */
extern vm_offset_t vm_kernel_slide;
extern unsigned int real_ncpus;
extern uint64_t thread_tid(thread_t thread);
extern int get_preemption_level(void);
/* UniXNU ArmCpu's IRQ records (drivers/ArmCpu/ArmCpu.cpp, extern "C"; read only). */
extern volatile uint64_t armcpu_irq_long_drains, armcpu_spi_unhandled;
extern volatile uint32_t armcpu_irq_drain_most, armcpu_irq_phase, armcpu_irq_id, armcpu_spi_unhandled_id;
static volatile uint32_t *hk_gicd, *hk_gicr;
static uint64_t hk_gicd_pa, hk_gicr_pa;
static uint64_t hk_irqs_next[8];
static uint32_t hk_irqs_n, hk_gic_dumped;

static int
hk_adt_u64s(const char *path, const char *prop, uint64_t *out, unsigned int n)
{
    DTEntry e;
    void const *p = NULL;
    unsigned int size = 0;

    if (SecureDTLookupEntry(NULL, path, &e) != kSuccess || SecureDTGetProperty(e, prop, &p, &size) != kSuccess ||
        p == NULL || size < n * 8) {
        return 0;
    }
    for (unsigned int i = 0; i < n * 8; i++) {
        ((uint8_t *)out)[i] = ((const uint8_t *)p)[i];
    }
    return 1;
}

/* Thread context (hakios_pulse_start): map GICD (64 KiB) and GICR frame 0 (128 KiB, the boot core) as the ADT describes them. */
static void
hk_gic_map(void)
{
    uint64_t ranges[3], reg[4];

    if (!hk_adt_u64s("/arm-io", "ranges", ranges, 3) || !hk_adt_u64s("/arm-io/intc", "reg", reg, 4)) {
        hakios_prz_puts("[HAKIOS-XNU] K-gic: no /arm-io ranges or /arm-io/intc reg in the ADT\n");
        return;
    }
    hk_gicd_pa = ranges[1] + reg[0] - ranges[0];
    hk_gicr_pa = ranges[1] + reg[2] - ranges[0];
    if (reg[1] < 0x10000 || reg[3] < 0x40000) {
        hakios_prz_puts("[HAKIOS-XNU] K-gic: the ADT's GIC regions are too small\n");
        return;
    }
    hk_gicd = (volatile uint32_t *)ml_io_map(hk_gicd_pa, 0x10000);
    hk_gicr = (volatile uint32_t *)ml_io_map(hk_gicr_pa, 0x20000);
}

/* Reads only; thread or IRQ context. */
static void
hk_gic_dump(const char *when)
{
    char l[232];
    uint64_t pmr, ig, sre, ctlr, rpr, hppir, bpr;

    if (hk_gicd != NULL && hk_gicr != NULL) {
        volatile uint32_t *r0 = hk_gicr, *s0 = hk_gicr + 0x10000 / 4;   /* frame 0 only: another core's frame may be powered down */
        l[0] = 0;
        hk_cat(l, sizeof(l) - 1, "K-gic ");
        hk_cat(l, sizeof(l) - 1, when);
        hk_cat(l, sizeof(l) - 1, ": GICD pa ");
        hk_cat_hex(l, sizeof(l) - 1, hk_gicd_pa);
        hk_cat(l, sizeof(l) - 1, " CTLR ");
        hk_cat_hex(l, sizeof(l) - 1, hk_gicd[0]);
        hk_cat(l, sizeof(l) - 1, " TYPER ");
        hk_cat_hex(l, sizeof(l) - 1, hk_gicd[1]);
        hk_cat(l, sizeof(l) - 1, " IIDR ");
        hk_cat_hex(l, sizeof(l) - 1, hk_gicd[2]);
        hk_cat(l, sizeof(l) - 1, " PIDR2 ");
        hk_cat_hex(l, sizeof(l) - 1, hk_gicd[0xffe8 / 4]);
        hk_cat(l, sizeof(l) - 1, " | GICR0 pa ");
        hk_cat_hex(l, sizeof(l) - 1, hk_gicr_pa);
        hk_cat(l, sizeof(l) - 1, " CTLR ");
        hk_cat_hex(l, sizeof(l) - 1, r0[0]);
        hk_cat(l, sizeof(l) - 1, " TYPER ");
        hk_cat_hex(l, sizeof(l) - 1, ((uint64_t)r0[3] << 32) | r0[2]);
        hk_cat(l, sizeof(l) - 1, " WAKER ");
        hk_cat_hex(l, sizeof(l) - 1, r0[5]);
        hakios_prz_puts("[HAKIOS-XNU] ");
        hakios_prz_puts(l);
        hakios_prz_putc('\n');
        l[0] = 0;
        hk_cat(l, sizeof(l) - 1, "K-gic ");
        hk_cat(l, sizeof(l) - 1, when);
        hk_cat(l, sizeof(l) - 1, ": SGI0 IGROUPR0 ");
        hk_cat_hex(l, sizeof(l) - 1, s0[0x80 / 4]);
        hk_cat(l, sizeof(l) - 1, " ISENABLER0 ");
        hk_cat_hex(l, sizeof(l) - 1, s0[0x100 / 4]);
        hk_cat(l, sizeof(l) - 1, " ISPENDR0 ");
        hk_cat_hex(l, sizeof(l) - 1, s0[0x200 / 4]);
        hk_cat(l, sizeof(l) - 1, " ISACTIVER0 ");
        hk_cat_hex(l, sizeof(l) - 1, s0[0x300 / 4]);
        hk_cat(l, sizeof(l) - 1, " IPRIORITYR0 ");
        hk_cat_hex(l, sizeof(l) - 1, s0[0x400 / 4]);
        hakios_prz_puts("[HAKIOS-XNU] ");
        hakios_prz_puts(l);
        hakios_prz_putc('\n');
    }
    /* reviewer review (c3ef1f7) must-fix: ICC_SRE_EL1 first (always accessible at EL1). With SRE 0 (the pulse-start dump runs before
     * ArmCpu sets it) every other ICC system register access is UNDEFINED: print SRE 0 and read nothing else. */
    __asm__ volatile ("mrs %0, icc_sre_el1" : "=r"(sre));
    l[0] = 0;
    hk_cat(l, sizeof(l) - 1, "K-gic ");
    hk_cat(l, sizeof(l) - 1, when);
    hk_cat(l, sizeof(l) - 1, ": core ");
    hk_cat_dec(l, sizeof(l) - 1, hk_core());
    if ((sre & 1) == 0) {
        hk_cat(l, sizeof(l) - 1, " ICC SRE ");
        hk_cat_hex(l, sizeof(l) - 1, sre);
        hk_cat(l, sizeof(l) - 1, " (SRE 0: the other ICC registers are not read)");
        hakios_prz_puts("[HAKIOS-XNU] ");
        hakios_prz_puts(l);
        hakios_prz_putc('\n');
        return;
    }
    __asm__ volatile ("mrs %0, icc_pmr_el1" : "=r"(pmr));
    __asm__ volatile ("mrs %0, icc_igrpen1_el1" : "=r"(ig));
    __asm__ volatile ("mrs %0, icc_ctlr_el1" : "=r"(ctlr));
    __asm__ volatile ("mrs %0, icc_rpr_el1" : "=r"(rpr));
    __asm__ volatile ("mrs %0, icc_hppir1_el1" : "=r"(hppir));
    __asm__ volatile ("mrs %0, icc_bpr1_el1" : "=r"(bpr));
    hk_cat(l, sizeof(l) - 1, " ICC PMR ");
    hk_cat_hex(l, sizeof(l) - 1, pmr);
    hk_cat(l, sizeof(l) - 1, " IGRPEN1 ");
    hk_cat_hex(l, sizeof(l) - 1, ig);
    hk_cat(l, sizeof(l) - 1, " SRE ");
    hk_cat_hex(l, sizeof(l) - 1, sre);
    hk_cat(l, sizeof(l) - 1, " CTLR ");
    hk_cat_hex(l, sizeof(l) - 1, ctlr);
    hk_cat(l, sizeof(l) - 1, " RPR ");
    hk_cat_hex(l, sizeof(l) - 1, rpr);
    hk_cat(l, sizeof(l) - 1, " HPPIR1 ");
    hk_cat_hex(l, sizeof(l) - 1, hppir);
    hk_cat(l, sizeof(l) - 1, " BPR1 ");
    hk_cat_hex(l, sizeof(l) - 1, bpr);
    hakios_prz_puts("[HAKIOS-XNU] ");
    hakios_prz_puts(l);
    hakios_prz_putc('\n');
}

/* IRQ entry (sleh_irq), interrupts masked: at most one line per core per second for 60 s after the pulse start, then per 10 s. */
static void
hk_irq_sample(uint64_t pc)
{
    char l[232];
    uint32_t c = hk_core();
    uint64_t now = hk_now(), hz = hk_hz(), tok;

    if (now < hk_irqs_next[c]) {
        return;
    }
    hk_irqs_next[c] = now + (now - hk_t0 < 60 * hz ? hz : 10 * hz);
    hk_irqs_n++;
    l[0] = 0;
    hk_cat(l, sizeof(l) - 1, "K-irq: t=");
    hk_cat_dec(l, sizeof(l) - 1, (now - hk_t0) * 1000 / hz);
    hk_cat(l, sizeof(l) - 1, "ms c");
    hk_cat_dec(l, sizeof(l) - 1, c);
    hk_cat(l, sizeof(l) - 1, " pc ");
    hk_cat_hex(l, sizeof(l) - 1, pc - vm_kernel_slide);
    hk_cat(l, sizeof(l) - 1, " tid ");
    hk_cat_dec(l, sizeof(l) - 1, thread_tid(current_thread()));
    hk_cat(l, sizeof(l) - 1, " pl ");
    hk_cat_dec(l, sizeof(l) - 1, (uint64_t)get_preemption_level());
    hk_cat(l, sizeof(l) - 1, " irqs ");
    hk_cat_dec(l, sizeof(l) - 1, hk_irqs);
    hk_cat(l, sizeof(l) - 1, " pulses ");
    hk_cat_dec(l, sizeof(l) - 1, hk_pulses);
    hk_cat(l, sizeof(l) - 1, " | cpu1 step ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_smp_step[1]);
    hk_cat(l, sizeof(l) - 1, " rc ");
    hk_cat_sdec(l, sizeof(l) - 1, armcpu_smp_psci_rc[1]);
    hk_cat(l, sizeof(l) - 1, " fail ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_smp_fail[1]);
    hk_cat(l, sizeof(l) - 1, " sgi ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_core_sgi[0]);
    hk_cat(l, sizeof(l) - 1, "/");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_core_sgi[1]);
    hk_cat(l, sizeof(l) - 1, " sent ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_ipi_sent);
    hk_cat(l, sizeof(l) - 1, " avail ");
    hk_cat_dec(l, sizeof(l) - 1, processor_avail_count);
    hk_cat(l, sizeof(l) - 1, " ncpus ");
    hk_cat_dec(l, sizeof(l) - 1, real_ncpus);
    tok = hk_out_enter();
    hakios_prz_puts("[HAKIOS-XNU] ");
    hakios_prz_puts(l);
    hakios_prz_putc('\n');
    /* reviewer review (c3ef1f7) recommendation: ArmCpu's own records. hakios_bp_irq counts IRQ exceptions; ArmCpu::interrupt drains
     * in a loop while interrupts stay pending, so a storm inside that loop shows here (drain_most, long_drains, the last INTID and
     * phase, the boot core's timer and SGI counts), not in `irqs`. */
    l[0] = 0;
    hk_cat(l, sizeof(l) - 1, "K-irq2: c");
    hk_cat_dec(l, sizeof(l) - 1, c);
    hk_cat(l, sizeof(l) - 1, " armcpu timer0 ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_core_timer[0]);
    hk_cat(l, sizeof(l) - 1, " timer1 ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_core_timer[1]);
    hk_cat(l, sizeof(l) - 1, " ipi_taken ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_ipi_interrupts);
    hk_cat(l, sizeof(l) - 1, " drain_most ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_irq_drain_most);
    hk_cat(l, sizeof(l) - 1, " long_drains ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_irq_long_drains);
    hk_cat(l, sizeof(l) - 1, " last_id ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_irq_id);
    hk_cat(l, sizeof(l) - 1, " phase ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_irq_phase);
    hk_cat(l, sizeof(l) - 1, " spi_unhandled ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_spi_unhandled);
    hk_cat(l, sizeof(l) - 1, " id ");
    hk_cat_dec(l, sizeof(l) - 1, armcpu_spi_unhandled_id);
    hakios_prz_puts("[HAKIOS-XNU] ");
    hakios_prz_puts(l);
    hakios_prz_putc('\n');
    if (hk_irqs_n == 1) {
        hakios_prz_puts("[HAKIOS-XNU] K-irq: vm_kernel_slide ");
        hakios_prz_hex(vm_kernel_slide);
        hakios_prz_putc('\n');
    }
    if (!hk_gic_dumped && (armcpu_smp_step[1] >= 1 || hk_irqs_n >= 5)) {
        hk_gic_dumped = 1;
        hk_gic_dump("irq");
    }
    hk_out_exit(tok);
}

/* v35 review fix 3: called by hakios_panic_finish (all exceptions masked; reads only). */
''')
rep(r'''    hk_t0 = hk_now();
    hk_last_progress = hk_t0;
    (void)PE_parse_boot_argn("hakios-stall", &hk_stall_s, sizeof(hk_stall_s));
''', r'''    if (hk_irqs_arg == 1 || hk_smp_arg == 1) {   /* v35b: before hk_t0 is set, so the IRQ sampler starts with the mapping in place */
        hk_gic_map();
        hk_gic_dump("pulse-start");
    }
    hk_t0 = hk_now();
    hk_last_progress = hk_t0;
    (void)PE_parse_boot_argn("hakios-stall", &hk_stall_s, sizeof(hk_stall_s));
''')
src.write_text(t)
print('gen35b applied')
