#!/usr/bin/env python3
"""v35: applied after gen21.py. The kernel half of the first SMP run (notes/cpu/smp-plan.md, notes/cpu/v35-build.md).

The secondary cores are started by UniXNU's own ArmCpu (drivers/ArmCpu/ArmCpu.cpp, boot-arg sheng-smp=1, PSCI CPU_ON over the
/psci conduit); nothing here starts a core. This file only makes our own diagnostics code safe with more than one CPU and makes it
report the bring-up:

1. The ramoops ring writer (hakios_prz_*) is shared by every core: console_write calls it BEFORE any XNU console lock, and our own
   lines call it directly. hk_out_enter/hk_out_exit: IRQ+FIQ masked on this core, an owner word (1 + core), re-entry on the same core
   passes (a fault or panic inside the writer), another core waits at most 2 ms and then writes anyway (counted, hk_out_steals), so a
   core that hangs inside the writer can never block the STOP / panic / PSCI path. console_write now hands the whole printf line to
   the ring under one hold (hakios_prz_write), so lines of two cores do not interleave. Uncontended (cpus=1) nothing changes but the
   mask while the ring is written.
2. The WFI accounting (v11w) is per core (hk_core(): MPIDR Aff1, or Aff0 on QEMU virt); the "idle=" figure is the mean of the cores
   that have idled. Per core, the first idle records MPIDR, CurrentEL and CNTVCT-CNTPCT (the virtual counter offset that core runs on).
3. hk_pulse returns at once while an exit is running (hk_frozen): with several CPUs the pulse can run on another core during the
   exit's hold and would otherwise start a second exit (immediate PSCI). The exit core holds with its interrupts masked and resets by
   itself; the TOPRGU backstop (hold + 10 s) is armed first, as before.
4. hakios-smp=1: K-smp lines from the pulse with ArmCpu's own bring-up evidence (armcpu_smp_* / armcpu_core_*: step, CPU_ON return,
   MPIDR seen by the new core, failure code, SGIs and timer interrupts taken), the topology XNU parsed, processor_avail_count, and an
   "smp:" line every 10 s. Read only; nothing is written to ArmCpu.
"""
from pathlib import Path
src = Path('/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches/make-hakios-ramoops-console.py')
t = src.read_text()


def T(s):
    """4-space indentation of the snippets below -> the tabs of the C source in the generator."""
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


# ---- 1. the ring lock -------------------------------------------------------------------------------------------------------
rep(r'''static uint32_t hk_keep_lo, hk_keep_hi, hk_keep_on, hk_keep_armed;

static void
hakios_prz_raw(char c)
''', r'''static uint32_t hk_keep_lo, hk_keep_hi, hk_keep_on, hk_keep_armed;

/* v35 (gen35.py): SMP. The ring is shared by every core (console_write reaches it before any XNU console lock). hk_out_enter masks
 * IRQ and FIQ on this core and takes the owner word (1 + core); the same core re-entering (a fault or a panic inside the writer)
 * passes; another core waits at most HK_OUT_SPIN_US and then writes anyway (hk_out_steals), so a core that hangs in here never
 * blocks the STOP / panic / PSCI path. Uncontended with one CPU. */
#define HK_OUT_SPIN_US 2000ULL
#define HK_OUT_NESTED  (1ULL << 63)
static volatile uint32_t hk_out_owner, hk_out_steals;

static inline uint32_t
hk_core(void)
{
    uint64_t mpidr = __builtin_arm_rsr64("MPIDR_EL1");
    return (uint32_t)(((mpidr >> 8) | mpidr) & 7);  /* MT6897: Aff1 = core 0..7, Aff0 = 0; QEMU virt: Aff0 */
}

static uint64_t
hk_out_enter(void)
{
    uint64_t daif, t0 = 0, now, limit = 0;
    uint32_t me, expect;

    __asm__ volatile ("mrs %0, daif" : "=r"(daif));
    __asm__ volatile ("msr daifset, #3" ::: "memory");
    me = hk_core() + 1;   /* review fix 4: after the mask, so the thread cannot migrate between reading the core and the CAS */
    if (__atomic_load_n(&hk_out_owner, __ATOMIC_RELAXED) == me) {
        return daif | HK_OUT_NESTED;
    }
    for (;;) {
        expect = 0;
        if (__atomic_compare_exchange_n(&hk_out_owner, &expect, me, 0, __ATOMIC_ACQUIRE, __ATOMIC_RELAXED)) {
            break;
        }
        __asm__ volatile ("isb; mrs %0, cntpct_el0" : "=r"(now) :: "memory");
        if (t0 == 0) {
            uint64_t f = __builtin_arm_rsr64("CNTFRQ_EL0");
            t0 = now;
            limit = (f ? f : 13000000ULL) * HK_OUT_SPIN_US / 1000000ULL;
        } else if (now - t0 > limit) {
            hk_out_steals = hk_out_steals + 1;
            __atomic_store_n(&hk_out_owner, me, __ATOMIC_SEQ_CST);
            break;
        }
    }
    return daif;
}

static void
hk_out_exit(uint64_t token)
{
    if ((token & HK_OUT_NESTED) == 0) {
        __atomic_store_n(&hk_out_owner, 0, __ATOMIC_RELEASE);
    }
    token &= ~HK_OUT_NESTED;
    __asm__ volatile ("msr daif, %0" :: "r"(token) : "memory");
}

static void
hakios_prz_raw(char c)
''')

rep(r'''static void
hakios_prz_flush_repeats(void)
{
    if (hk_rep) {
''', r'''static void
hakios_prz_flush_repeats(void)
{
    uint64_t hk_tok = hk_out_enter();   /* v35 */
    if (hk_rep) {
''')
rep(r'''        hk_raw_n(tail, sizeof(tail) - 1);
    }
''', r'''        hk_raw_n(tail, sizeof(tail) - 1);
    }
    hk_out_exit(hk_tok);
''')
rep(r'''static void
hakios_prz_flush(void)
{
    hakios_prz_flush_repeats();
    if (hk_lbn) {
        hk_raw_n(hk_lb, hk_lbn);
        hk_lbn = 0;
        hk_prevn = 0;
    }
}

void
hakios_prz_putc(char c)
{
    if (hakios_prz_hdr == NULL || c == '\r') {
        return;
    }
    if (c != '\n') {
''', r'''static void
hakios_prz_flush(void)
{
    uint64_t hk_tok = hk_out_enter();   /* v35 */
    hakios_prz_flush_repeats();
    if (hk_lbn) {
        hk_raw_n(hk_lb, hk_lbn);
        hk_lbn = 0;
        hk_prevn = 0;
    }
    hk_out_exit(hk_tok);
}

static void
hakios_prz_putc_u(char c)   /* v35: the v18d writer; callers hold hk_out */
{
    if (c != '\n') {
''')
rep(r'''    hk_prevn = hk_lbn;
    hk_lbn = 0;
}

static void
hakios_prz_puts(const char *s)
{
    while (*s) {
        hakios_prz_putc(*s++);
    }
}
''', r'''    hk_prevn = hk_lbn;
    hk_lbn = 0;
}

void
hakios_prz_putc(char c)
{
    uint64_t hk_tok;

    if (hakios_prz_hdr == NULL || c == '\r') {
        return;
    }
    hk_tok = hk_out_enter();
    hakios_prz_putc_u(c);
    hk_out_exit(hk_tok);
}

/* v35: one console_write buffer (one printf line) under one hold, so the lines of two cores do not interleave. */
void hakios_prz_write(const char *s, int n);

void
hakios_prz_write(const char *s, int n)
{
    uint64_t hk_tok;

    if (hakios_prz_hdr == NULL || s == NULL || n <= 0) {
        return;
    }
    hk_tok = hk_out_enter();
    for (int i = 0; i < n; i++) {
        if (s[i] != '\r') {
            hakios_prz_putc_u(s[i]);
        }
    }
    hk_out_exit(hk_tok);
}

static void
hakios_prz_puts(const char *s)
{
    uint64_t hk_tok;

    if (hakios_prz_hdr == NULL) {
        return;
    }
    hk_tok = hk_out_enter();
    while (*s) {
        if (*s != '\r') {
            hakios_prz_putc_u(*s);
        }
        s++;
    }
    hk_out_exit(hk_tok);
}
''')

# console_write: the ring gets the whole buffer at once; the screen log keeps its per-byte feed (it has its own trylock for drawing).
rep(r"""     'extern void hakios_prz_putc(char c);\nextern void hakios_scr_putc(char c);\n\nvoid\nconsole_write(char *str, int size)\n{\n'
     '\tfor (int hakios_i = 0; str != NULL && hakios_i < size; hakios_i++) {\n\t\thakios_prz_putc(str[hakios_i]);  /* HakiOS: every console byte into the ramoops zone */\n'
     '\t\thakios_scr_putc(str[hakios_i]);  /* HakiOS v7: and into the screen log */\n\t}\n'""",
    r"""     'extern void hakios_prz_putc(char c);\nextern void hakios_prz_write(const char *s, int n);\nextern void hakios_scr_putc(char c);\n\nvoid\nconsole_write(char *str, int size)\n{\n'
     '\thakios_prz_write(str, size);  /* HakiOS: every console byte into the ramoops zone (v35: the whole buffer under the ring lock) */\n'
     '\tfor (int hakios_i = 0; str != NULL && hakios_i < size; hakios_i++) {\n'
     '\t\thakios_scr_putc(str[hakios_i]);  /* HakiOS v7: and into the screen log */\n\t}\n'""", raw=True)

# hk_smp_arg is parsed in hakios_prz_init, which comes before the pulse: declared next to hk_idle_arg.
rep(r'''static uint32_t hk_idle_arg;       /* v11w: hakios-idle=1 and cpus=1: cpu_idle may WFI although SIGPdisabled is set */
''', r'''static uint32_t hk_idle_arg;       /* v11w: hakios-idle=1 and cpus=1: cpu_idle may WFI although SIGPdisabled is set */
static uint32_t hk_smp_arg;        /* v35: hakios-smp=1, the K-smp lines of the pulse */
''')

# ---- 2. per-core WFI accounting ---------------------------------------------------------------------------------------------
rep(r'''static uint64_t hk_wfi_t0, hk_wfi_ticks, hk_wfi_first;   /* v11w: CNTPCT at the last WFI entry, ticks in WFI, first WFI */
''', r'''static uint64_t hk_wfi_ticks, hk_wfi_first;   /* v11w: ticks in WFI (v35: summed over the cores), first WFI */
/* v35: per core (hk_core()): CNTPCT at its last WFI entry, its WFIs and ticks in WFI, and at its first idle: CNTPCT, MPIDR,
 * CurrentEL and CNTVCT-CNTPCT. Each core writes only its own slot (cpu_idle, interrupts masked). */
static uint64_t hk_wfi_t0c[8], hk_wfisc[8], hk_wfi_ticksc[8], hk_core_first[8];
static int64_t hk_core_cntoff[8];
static uint32_t hk_core_mpidr[8], hk_core_el[8];

/* v35: idle percent over `span` ticks, the mean of the cores that have idled (one CPU: as v11w). */
static uint64_t
hk_idle_pct(uint64_t span)
{
    uint64_t cores = 0;
    for (int c = 0; c < 8; c++) {
        cores += hk_core_first[c] != 0;
    }
    if (span == 0 || cores == 0) {
        return 0;
    }
    return hk_wfi_ticks * 100 / (span * cores);
}
''')
rep(r'''        hk_cat_dec(s, HK_SCOLS, span ? hk_wfi_ticks * 100 / span : 0);
''', r'''        hk_cat_dec(s, HK_SCOLS, hk_idle_pct(span));   /* v35 */
''')
rep(r'''        hk_cat_dec(line, HK_COLS, span ? hk_wfi_ticks * 100 / span : 0);
''', r'''        hk_cat_dec(line, HK_COLS, hk_idle_pct(span));   /* v35 */
''')
rep(r'''void
hakios_before_wfi(void)
{
    hk_wfi_t0 = hk_now();   /* v11w */
    if (hk_wfi_first == 0) {
        hk_wfi_first = hk_wfi_t0;
    }
    if (hk_wfis++ == 0) {
''', r'''void
hakios_before_wfi(void)
{
    uint32_t c = hk_core();   /* v35 */
    uint64_t t0 = hk_now();   /* v11w */

    hk_wfi_t0c[c] = t0;
    hk_wfisc[c]++;
    if (hk_core_first[c] == 0) {   /* v35: this core's first idle */
        uint64_t el, vct, pct;
        __asm__ volatile ("mrs %0, CurrentEL" : "=r"(el));
        __asm__ volatile ("isb; mrs %0, cntvct_el0; mrs %1, cntpct_el0" : "=r"(vct), "=r"(pct) :: "memory");
        hk_core_el[c] = (uint32_t)((el >> 2) & 3);
        hk_core_cntoff[c] = (int64_t)(vct - pct);
        hk_core_mpidr[c] = (uint32_t)__builtin_arm_rsr64("MPIDR_EL1");
        __atomic_store_n(&hk_core_first[c], t0, __ATOMIC_RELEASE);
    }
    if (hk_wfi_first == 0) {
        hk_wfi_first = t0;
    }
    if (__atomic_fetch_add(&hk_wfis, 1, __ATOMIC_RELAXED) == 0) {
''')
rep(r'''    uint64_t now = hk_now();

    if (hk_wfi_t0 != 0 && now > hk_wfi_t0) {
        hk_wfi_ticks += now - hk_wfi_t0;
    }
    if (!hk_wfi_back) {
        char line[HK_COLS + 1];
        uint64_t hz = hk_hz();
        hk_wfi_back = 1;
        line[0] = 0;
        hk_cat(line, HK_COLS, "K-idle: first WFI returned after ");
        hk_cat_dec(line, HK_COLS, hz ? (now - hk_wfi_t0) * 1000000ULL / hz : 0);
''', r'''    uint64_t now = hk_now();
    uint32_t c = hk_core();   /* v35 */
    uint64_t t0 = hk_wfi_t0c[c];

    if (t0 != 0 && now > t0) {
        hk_wfi_ticksc[c] += now - t0;
        __atomic_fetch_add(&hk_wfi_ticks, now - t0, __ATOMIC_RELAXED);
    }
    if (!hk_wfi_back && !__atomic_exchange_n(&hk_wfi_back, 1, __ATOMIC_ACQ_REL)) {
        char line[HK_COLS + 1];
        uint64_t hz = hk_hz();
        line[0] = 0;
        hk_cat(line, HK_COLS, "K-idle: first WFI returned after ");
        hk_cat_dec(line, HK_COLS, hz ? (now - t0) * 1000000ULL / hz : 0);
''')
rep(r'''void
hakios_bp_irq(uint64_t pc)
{
    hk_irqs++;
''', r'''void
hakios_bp_irq(uint64_t pc)
{
    __atomic_fetch_add(&hk_irqs, 1, __ATOMIC_RELAXED);   /* v35: every core */
''')

# ---- 3 + 4. the pulse: no second exit; K-smp ----------------------------------------------------------------------------------
rep(r'''static thread_call_t hk_pulse_call;
static char hk_reason[HK_COLS + 1];

static void
hk_pulse(thread_call_param_t p0 __unused, thread_call_param_t p1 __unused)
{
    uint64_t now = hk_now(), hz = hk_hz(), deadline;

    hk_pulses++;
''', r'''static thread_call_t hk_pulse_call;
static char hk_reason[HK_COLS + 1];

/* ---- v35 (gen35.py): hakios-smp=1, the bring-up of the secondary CPUs as UniXNU's ArmCpu records it (read only) ----
 * ArmCpu (drivers/ArmCpu/ArmCpu.cpp, sheng-smp=1) per logical CPU: step 1 nub started, 2 registered, 3 start thread, 4 PSCI CPU_ON
 * issued, 5 initCPU on the new core, 6 GIC redistributor ready, 7 running; the CPU_ON return; the MPIDR the new core read; a failure
 * (1 MPIDR mismatch, 2 redistributor not found, 3 remote redistributor, 4 ml_processor_register); SGI 0 and timer interrupts taken.
 * With cpus=N on this board the logical CPU i is the DT's cpu i (MPIDR i << 8), so logical i = hk_core() i. */
extern volatile uint32_t armcpu_smp_requested, armcpu_smp_running, armcpu_smp_conduit, armcpu_boot_mpidr;
extern volatile uint32_t armcpu_smp_step[8], armcpu_smp_mpidr[8], armcpu_smp_seen_mpidr[8], armcpu_smp_fail[8];
extern volatile int32_t armcpu_smp_psci_rc[8];
extern volatile uint32_t armcpu_core_timer[8], armcpu_core_sgi[8], armcpu_gic_boot[8];
extern volatile uint64_t armcpu_ipi_sent, armcpu_ipi_interrupts;
extern uint32_t processor_avail_count;
static uint32_t hk_smp_last[8][5], hk_smp_first_logged, hk_smp_all, hk_smp_warned;
static uint8_t hk_smp_core_logged[8];

static void
hk_smp_line(const char *s, int screen)
{
    uint64_t tok = hk_out_enter();
    hakios_prz_puts("[HAKIOS-XNU] ");
    hakios_prz_puts(s);
    hakios_prz_putc('\n');
    hk_out_exit(tok);
    if (screen) {
        hk_prog_add(s, HK_GREEN, NULL);
    }
}

static void
hk_cat_sdec(char *dst, uint32_t cap, int64_t v)
{
    if (v < 0) {
        hk_cat(dst, cap, "-");
        v = -v;
    }
    hk_cat_dec(dst, cap, (uint64_t)v);
}

static const char *
hk_smp_step_name(uint32_t s)
{
    static const char *const n[8] = {"-", "nub started", "registered", "start thread", "CPU_ON issued", "initCPU on the core",
                                      "GIC ready", "running"};
    return s < 8 ? n[s] : "?";
}

static const char *
hk_psci_name(int32_t rc)
{
    switch (rc) {
    case 0: return "SUCCESS";
    case -1: return "NOT_SUPPORTED";
    case -2: return "INVALID_PARAMETERS";
    case -3: return "DENIED";
    case -4: return "ALREADY_ON";
    case -5: return "ON_PENDING";
    case -6: return "INTERNAL_FAILURE";
    case -9: return "INVALID_ADDRESS";
    case -1000: return "start thread failed";
    case -1001: return "no /psci method";
    default: return "?";
    }
}

static void
hk_smp_report(uint64_t now, uint64_t hz)
{
    char l[232];
    uint32_t n = ml_get_cpu_count();

    if (n > 8) {
        n = 8;
    }
    if (!hk_smp_first_logged) {
        hk_smp_first_logged = 1;
        l[0] = 0;
        hk_cat(l, sizeof(l) - 1, "K-smp: topology cpus=");
        hk_cat_dec(l, sizeof(l) - 1, n);
        hk_cat(l, sizeof(l) - 1, " clusters=");
        hk_cat_dec(l, sizeof(l) - 1, ml_get_cluster_count());
        hk_cat(l, sizeof(l) - 1, " avail=");
        hk_cat_dec(l, sizeof(l) - 1, processor_avail_count);
        hk_cat(l, sizeof(l) - 1, " sheng-smp=");
        hk_cat_dec(l, sizeof(l) - 1, armcpu_smp_requested);
        hk_cat(l, sizeof(l) - 1, " conduit=");
        hk_cat(l, sizeof(l) - 1, armcpu_smp_conduit == 1 ? "smc" : armcpu_smp_conduit == 2 ? "hvc" : "none-yet");
        hk_cat(l, sizeof(l) - 1, " boot mpidr=");
        hk_cat_hex(l, sizeof(l) - 1, armcpu_boot_mpidr);
        hk_smp_line(l, 1);
        l[0] = 0;
        hk_cat(l, sizeof(l) - 1, "K-smp: boot GIC IGROUPR0=");
        hk_cat_hex(l, sizeof(l) - 1, armcpu_gic_boot[0]);
        hk_cat(l, sizeof(l) - 1, " ISENABLER0=");
        hk_cat_hex(l, sizeof(l) - 1, armcpu_gic_boot[1]);
        hk_cat(l, sizeof(l) - 1, " GICD_CTLR=");
        hk_cat_hex(l, sizeof(l) - 1, armcpu_gic_boot[2]);
        hk_cat(l, sizeof(l) - 1, " GICD_TYPER=");
        hk_cat_hex(l, sizeof(l) - 1, armcpu_gic_boot[3]);
        hk_cat(l, sizeof(l) - 1, " IGRPMODR0=");
        hk_cat_hex(l, sizeof(l) - 1, armcpu_gic_boot[4]);
        hk_cat(l, sizeof(l) - 1, " PMR=");
        hk_cat_hex(l, sizeof(l) - 1, armcpu_gic_boot[5]);
        hk_smp_line(l, 0);
    }
    for (uint32_t i = 0; i < n; i++) {
        uint32_t cur[5] = {armcpu_smp_step[i], (uint32_t)armcpu_smp_psci_rc[i], armcpu_smp_fail[i], armcpu_smp_seen_mpidr[i],
                           armcpu_core_sgi[i] != 0};
        int changed = 0;
        for (int k = 0; k < 5; k++) {
            changed |= cur[k] != hk_smp_last[i][k];
        }
        if (!changed) {
            continue;
        }
        l[0] = 0;
        hk_cat(l, sizeof(l) - 1, "K-smp: cpu");
        hk_cat_dec(l, sizeof(l) - 1, i);
        hk_cat(l, sizeof(l) - 1, " step ");
        hk_cat_dec(l, sizeof(l) - 1, cur[0]);
        hk_cat(l, sizeof(l) - 1, " (");
        hk_cat(l, sizeof(l) - 1, hk_smp_step_name(cur[0]));
        hk_cat(l, sizeof(l) - 1, ") mpidr ");
        hk_cat_hex(l, sizeof(l) - 1, armcpu_smp_mpidr[i]);
        hk_cat(l, sizeof(l) - 1, " CPU_ON rc ");
        hk_cat_sdec(l, sizeof(l) - 1, (int32_t)cur[1]);
        hk_cat(l, sizeof(l) - 1, " (");
        hk_cat(l, sizeof(l) - 1, cur[0] >= 4 ? hk_psci_name((int32_t)cur[1]) : "not issued");
        hk_cat(l, sizeof(l) - 1, ") seen mpidr ");
        hk_cat_hex(l, sizeof(l) - 1, cur[3]);
        hk_cat(l, sizeof(l) - 1, " fail ");
        hk_cat_dec(l, sizeof(l) - 1, cur[2]);
        hk_cat(l, sizeof(l) - 1, " sgi ");
        hk_cat_dec(l, sizeof(l) - 1, armcpu_core_sgi[i]);
        hk_cat(l, sizeof(l) - 1, " timer ");
        hk_cat_dec(l, sizeof(l) - 1, armcpu_core_timer[i]);
        hk_cat(l, sizeof(l) - 1, " t=");
        hk_cat_dec(l, sizeof(l) - 1, (now - hk_t0) / hz);
        hk_cat(l, sizeof(l) - 1, "s");
        hk_smp_line(l, cur[2] != 0 || cur[0] == 7 || (cur[4] && !hk_smp_last[i][4]));
        if (cur[4] && !hk_smp_last[i][4]) {
            l[0] = 0;
            hk_cat(l, sizeof(l) - 1, "K-smp: cpu");
            hk_cat_dec(l, sizeof(l) - 1, i);
            hk_cat(l, sizeof(l) - 1, " first IPI taken (SGI 0 count ");
            hk_cat_dec(l, sizeof(l) - 1, armcpu_core_sgi[i]);
            hk_cat(l, sizeof(l) - 1, ", IPIs sent ");
            hk_cat_dec(l, sizeof(l) - 1, armcpu_ipi_sent);
            hk_cat(l, sizeof(l) - 1, " taken ");
            hk_cat_dec(l, sizeof(l) - 1, armcpu_ipi_interrupts);
            hk_cat(l, sizeof(l) - 1, ")");
            hk_smp_line(l, 0);
        }
        for (int k = 0; k < 5; k++) {
            hk_smp_last[i][k] = cur[k];
        }
    }
    for (uint32_t c = 0; c < 8; c++) {
        if (hk_smp_core_logged[c] || __atomic_load_n(&hk_core_first[c], __ATOMIC_ACQUIRE) == 0) {
            continue;
        }
        hk_smp_core_logged[c] = 1;
        l[0] = 0;
        hk_cat(l, sizeof(l) - 1, "K-smp: core");
        hk_cat_dec(l, sizeof(l) - 1, c);
        hk_cat(l, sizeof(l) - 1, " first idle: mpidr ");
        hk_cat_hex(l, sizeof(l) - 1, hk_core_mpidr[c]);
        hk_cat(l, sizeof(l) - 1, " EL");
        hk_cat_dec(l, sizeof(l) - 1, hk_core_el[c]);
        hk_cat(l, sizeof(l) - 1, " cntvct-cntpct ");
        hk_cat_sdec(l, sizeof(l) - 1, hk_core_cntoff[c]);
        hk_cat(l, sizeof(l) - 1, " ticks");
        hk_smp_line(l, 0);
    }
    if (!hk_smp_all && n > 1 && processor_avail_count >= n) {
        hk_smp_all = 1;
        l[0] = 0;
        hk_cat(l, sizeof(l) - 1, "K-smp: all ");
        hk_cat_dec(l, sizeof(l) - 1, n);
        hk_cat(l, sizeof(l) - 1, " CPUs online: scheduler processor_avail_count=");
        hk_cat_dec(l, sizeof(l) - 1, processor_avail_count);
        hk_cat(l, sizeof(l) - 1, " ArmCpu running=");
        hk_cat_dec(l, sizeof(l) - 1, armcpu_smp_running + 1);
        hk_cat(l, sizeof(l) - 1, " t=");
        hk_cat_dec(l, sizeof(l) - 1, (now - hk_t0) / hz);
        hk_cat(l, sizeof(l) - 1, "s");
        hk_smp_line(l, 1);
    }
    if (!hk_smp_all && !hk_smp_warned && hk_pulses >= 60) {
        hk_smp_warned = 1;
        l[0] = 0;
        hk_cat(l, sizeof(l) - 1, "K-smp: WARNING only ");
        hk_cat_dec(l, sizeof(l) - 1, processor_avail_count);
        hk_cat(l, sizeof(l) - 1, " of ");
        hk_cat_dec(l, sizeof(l) - 1, n);
        hk_cat(l, sizeof(l) - 1, " CPUs online 60 s after K11 (the run goes on)");
        hk_smp_line(l, 1);
    }
    if ((hk_pulses % 10) == 0) {
        l[0] = 0;
        hk_cat(l, sizeof(l) - 1, "smp: avail=");
        hk_cat_dec(l, sizeof(l) - 1, processor_avail_count);
        hk_cat(l, sizeof(l) - 1, " running=");
        hk_cat_dec(l, sizeof(l) - 1, armcpu_smp_running + 1);
        hk_cat(l, sizeof(l) - 1, " ipi sent=");
        hk_cat_dec(l, sizeof(l) - 1, armcpu_ipi_sent);
        hk_cat(l, sizeof(l) - 1, " taken=");
        hk_cat_dec(l, sizeof(l) - 1, armcpu_ipi_interrupts);
        hk_cat(l, sizeof(l) - 1, " ring-steals=");
        hk_cat_dec(l, sizeof(l) - 1, hk_out_steals);
        hk_cat(l, sizeof(l) - 1, " pulse=");
        hk_cat_dec(l, sizeof(l) - 1, hk_pulses);
        hk_smp_line(l, 0);
        for (uint32_t c0 = 0; c0 < n; c0 += 4) {
            l[0] = 0;
            hk_cat(l, sizeof(l) - 1, "smp:");
            for (uint32_t c = c0; c < c0 + 4 && c < n; c++) {
                uint64_t span = hk_core_first[c] ? now - hk_core_first[c] : 0;
                hk_cat(l, sizeof(l) - 1, " c");
                hk_cat_dec(l, sizeof(l) - 1, c);
                hk_cat(l, sizeof(l) - 1, " wfi=");
                hk_cat_dec(l, sizeof(l) - 1, hk_wfisc[c]);
                hk_cat(l, sizeof(l) - 1, " idle=");
                hk_cat_dec(l, sizeof(l) - 1, span ? hk_wfi_ticksc[c] * 100 / span : 0);
                hk_cat(l, sizeof(l) - 1, "% tmr=");
                hk_cat_dec(l, sizeof(l) - 1, armcpu_core_timer[c]);
                hk_cat(l, sizeof(l) - 1, " sgi=");
                hk_cat_dec(l, sizeof(l) - 1, armcpu_core_sgi[c]);
                hk_cat(l, sizeof(l) - 1, ";");
            }
            hk_smp_line(l, 0);
        }
    }
}

static void
hk_pulse(thread_call_param_t p0 __unused, thread_call_param_t p1 __unused)
{
    uint64_t now = hk_now(), hz = hk_hz(), deadline;

    if (hk_frozen) {
        /* v35: an exit is running on some core (it holds with its interrupts masked and resets by itself; the backstop is armed).
         * With several CPUs this pulse may run on another core meanwhile: no second exit, no kick, not re-armed. */
        return;
    }
    hk_pulses++;
''')
rep(r'''        hk_cat_dec(ml, sizeof(ml) - 1, hk_exec_count);
        hakios_prz_puts("[HAKIOS-XNU] ");
        hakios_prz_puts(ml);
        hakios_prz_putc('\n');
    }
    /* v10: every deadline is checked BEFORE the kick, so a stop never buys itself another 31 s. */
''', r'''        hk_cat_dec(ml, sizeof(ml) - 1, hk_exec_count);
        hakios_prz_puts("[HAKIOS-XNU] ");
        hakios_prz_puts(ml);
        hakios_prz_putc('\n');
    }
    if (hk_smp_arg == 1) {            /* v35 (gen35.py) */
        hk_smp_report(now, hz);
    }
    /* v10: every deadline is checked BEFORE the kick, so a stop never buys itself another 31 s. */
''')
rep(r'''        hk_idle_arg = (idle == 1 && cpus == 1);
    }
''', r'''        hk_idle_arg = (idle == 1 && cpus == 1);
        (void)PE_parse_boot_argn("hakios-smp", &hk_smp_arg, sizeof(hk_smp_arg));   /* v35 */
    }
''')
# ---- reviewer review of 2d676b8 (CHANGES REQUIRED), fixes 1-3 (fix 4 is in hk_out_enter above) ------------------------------
# Fix 1: hakios_screen_yield set hk_fb = NULL with no lock while hk_fill/hk_text on another CPU re-read hk_fb after their NULL check.
# The draw side now reads hk_fb once into a local; the yield takes hk_lock (all drawing outside an exit holds it) for up to 50 ms.
rep(r'''    if (hk_fb == NULL || x >= hk_w || y >= hk_h) {
        return;
    }
''', r'''    volatile uint8_t *fb = __atomic_load_n(&hk_fb, __ATOMIC_ACQUIRE);   /* v35 review fix 1: read once */

    if (fb == NULL || x >= hk_w || y >= hk_h) {
        return;
    }
''')
rep(r'''        volatile uint32_t *p = (volatile uint32_t *)(hk_fb + (uint64_t)(y + r) * hk_rb) + x;
''', r'''        volatile uint32_t *p = (volatile uint32_t *)(fb + (uint64_t)(y + r) * hk_rb) + x;
''')
rep(r'''    if (hk_fb == NULL || y + HK_CH > hk_h) {
        return;
    }
''', r'''    volatile uint8_t *fb = __atomic_load_n(&hk_fb, __ATOMIC_ACQUIRE);   /* v35 review fix 1: read once */

    if (fb == NULL || y + HK_CH > hk_h) {
        return;
    }
''')
rep(r'''                volatile uint32_t *p = (volatile uint32_t *)(hk_fb + (uint64_t)(y + r * HK_SCALE + k) * hk_rb) + x;
''', r'''                volatile uint32_t *p = (volatile uint32_t *)(fb + (uint64_t)(y + r * HK_SCALE + k) * hk_rb) + x;
''')
rep(r'''    hk_fb = NULL;
}
''', r'''    {
        /* v35 review fix 1: under hk_lock (every draw outside an exit holds it), waiting at most 50 ms; an exit keeps hk_busy for
         * good, and its own drawing reads hk_fb once per hk_fill/hk_text, so storing NULL without the lock is then still safe. */
        uint64_t t0 = hk_now(), lim = hk_hz() / 20;
        int locked;
        while (!(locked = hk_lock()) && hk_now() - t0 < lim) {
        }
        __atomic_store_n(&hk_fb, (volatile uint8_t *)NULL, __ATOMIC_RELEASE);
        if (locked) {
            hk_unlock();
        }
    }
}
''')

# Fix 2: an exit or panic from ANOTHER CPU while the first one runs is not "nested": it parks (all exceptions masked, spinning) and
# leaves the hold, the panic text and the PSCI reset to the first CPU, with the TOPRGU backstop behind it. Only a re-entry on the
# same CPU (the exit or the panic handler itself faulted) resets at once, as before.
rep(r'''static uint64_t hk_exit_t, hk_exit_hold;
''', r'''static uint64_t hk_exit_t, hk_exit_hold;
static volatile uint32_t hk_exit_core, hk_panic_core;   /* v35 review fix 2: 1 + hk_core() of the CPU that runs the exit / panic */

/* v35 review fix 2: a second CPU arriving while another runs the exit or the panic: leave everything to that one. */
static void __attribute__((noreturn))
hk_park_other(const char *what, uint32_t owner)
{
    __asm__ volatile ("msr daifset, #0xf" ::: "memory");
    hakios_prz_puts("[HAKIOS-XNU] ");
    hakios_prz_puts(what);
    hakios_prz_puts(" on core ");
    hakios_prz_hex(hk_core());
    hakios_prz_puts(" while core ");
    hakios_prz_hex(owner - 1);
    hakios_prz_puts(" runs the first one: this core parks (the first one resets; TOPRGU backstop)\n");
    for (;;) {
        __asm__ volatile ("" ::: "memory");
    }
}
''')
rep(r'''    __asm__ volatile ("msr daifset, #0xf" ::: "memory");
    if (__atomic_exchange_n(&hk_frozen, 1, __ATOMIC_ACQ_REL)) {
        hk_reset("a second exit while the first one was running");
    }
''', r'''    __asm__ volatile ("msr daifset, #0xf" ::: "memory");
    {
        uint32_t me = hk_core() + 1, owner = 0;   /* v35 review fix 2 */
        if (!__atomic_compare_exchange_n(&hk_exit_core, &owner, me, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE) && owner != me) {
            hk_park_other("exit", owner);
        }
    }
    if (__atomic_exchange_n(&hk_frozen, 1, __ATOMIC_ACQ_REL)) {
        hk_reset("a second exit while the first one was running");
    }
''')
rep(r'''    __asm__ volatile ("msr daifset, #0xf" ::: "memory");
    if (__atomic_exchange_n(&entered, 1, __ATOMIC_ACQ_REL)) {
        hakios_prz_puts("\n[HAKIOS-XNU] nested panic while handling the first one\n");
''', r'''    __asm__ volatile ("msr daifset, #0xf" ::: "memory");
    {
        uint32_t me = hk_core() + 1, owner = 0;   /* v35 review fix 2 */
        if (!__atomic_compare_exchange_n(&hk_panic_core, &owner, me, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE) && owner != me) {
            hk_park_other("panic", owner);
        }
    }
    if (__atomic_exchange_n(&entered, 1, __ATOMIC_ACQ_REL)) {
        hakios_prz_puts("\n[HAKIOS-XNU] nested panic while handling the first one\n");
''')

# Fix 3: a panic shortly after CPU_ON (before the next 1 s pulse) still leaves the SMP state: one read-only line per CPU.
rep(r'''    hakios_prz_hex(vm_page_free_count);
    hakios_prz_puts("\n[HAKIOS-XNU] panic: ");
''', r'''    hakios_prz_hex(vm_page_free_count);
    if (hk_smp_arg == 1) {   /* v35 review fix 3 */
        extern void hk_smp_panic_lines(void);
        hakios_prz_putc('\n');
        hk_smp_panic_lines();
        hakios_prz_puts("[HAKIOS-XNU] (end of K-smp panic lines)");
    }
    hakios_prz_puts("\n[HAKIOS-XNU] panic: ");
''')
rep(r'''static void
hk_pulse(thread_call_param_t p0 __unused, thread_call_param_t p1 __unused)
{
    uint64_t now = hk_now(), hz = hk_hz(), deadline;

    if (hk_frozen) {
''', r'''/* v35 review fix 3: called by hakios_panic_finish (all exceptions masked; reads only). */
void hk_smp_panic_lines(void);

void
hk_smp_panic_lines(void)
{
    char l[200];
    uint32_t n = ml_get_cpu_count();

    if (n > 8) {
        n = 8;
    }
    for (uint32_t i = 0; i < n; i++) {
        l[0] = 0;
        hk_cat(l, sizeof(l) - 1, "[HAKIOS-XNU] K-smp: panic: cpu");
        hk_cat_dec(l, sizeof(l) - 1, i);
        hk_cat(l, sizeof(l) - 1, " step ");
        hk_cat_dec(l, sizeof(l) - 1, armcpu_smp_step[i]);
        hk_cat(l, sizeof(l) - 1, " (");
        hk_cat(l, sizeof(l) - 1, hk_smp_step_name(armcpu_smp_step[i]));
        hk_cat(l, sizeof(l) - 1, ") CPU_ON rc ");
        hk_cat_sdec(l, sizeof(l) - 1, armcpu_smp_psci_rc[i]);
        hk_cat(l, sizeof(l) - 1, " seen mpidr ");
        hk_cat_hex(l, sizeof(l) - 1, armcpu_smp_seen_mpidr[i]);
        hk_cat(l, sizeof(l) - 1, " fail ");
        hk_cat_dec(l, sizeof(l) - 1, armcpu_smp_fail[i]);
        hk_cat(l, sizeof(l) - 1, " sgi ");
        hk_cat_dec(l, sizeof(l) - 1, armcpu_core_sgi[i]);
        hk_cat(l, sizeof(l) - 1, " avail ");
        hk_cat_dec(l, sizeof(l) - 1, processor_avail_count);
        hk_cat(l, sizeof(l) - 1, " panic core ");
        hk_cat_dec(l, sizeof(l) - 1, hk_core());
        hakios_prz_puts(l);
        hakios_prz_putc('\n');
    }
}

static void
hk_pulse(thread_call_param_t p0 __unused, thread_call_param_t p1 __unused)
{
    uint64_t now = hk_now(), hz = hk_hz(), deadline;

    if (hk_frozen) {
''')

src.write_text(t)
print('gen35 applied')
