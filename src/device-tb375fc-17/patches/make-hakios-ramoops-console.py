#!/usr/bin/env python3
"""Make patches/xnu/hakios-ramoops-console.patch (HakiOS stage 2, v5 diagnostics + v6 early markers and watchdog).

  make-hakios-ramoops-console.py XNU_TREE

XNU_TREE is a git checkout of xnu-10063.141.1 with the whole resolved series applied and committed
(UniXNU 5dc00d2 arch/OS series + soc/mt6897 series). The script edits three files there and prints
nothing but errors; `git -C XNU_TREE diff` is the patch.

1. pexpert/arm/pe_init.c: a writer for one Linux ramoops zone ("DBGC" ring: sig, start, size, data;
   ecc 0, the layout Android's ramoops and our loader/UEFI use). Enabled only by the boot-args
   hakios-prz=<physical address> [hakios-prz-size=<bytes>] [hakios-panic-reset=<seconds>]; mapped with
   ml_io_map (device memory, so every byte reaches DRAM) at the start of PE_create_console, which is
   the first point where XNU can map I/O and where the video console starts. A valid ring is appended
   to (the UEFI's log in the pmsg zone stays). `boot_progress_panic_text` is defined here: the payload
   panic screen (scripts/xnu-panic-screen.c) copies its message into it, and finds the ring through the
   area right behind the 2048 text bytes.
2. osfmk/console/serial_console.c: _cnputc, the funnel of printf/kprintf to the console, also writes
   each character into the ring.
3. osfmk/arm64/sleh.c: the implementation-specific (SError / platform) error names its ESR and FAR.

v6 (after the v5 device run of 2026-11-29 10:51, which hung with no log: a long press is a cold reset):
4. osfmk/arm64/start.s: at the top of start_first_cpu (MMU off, physical) arm the MT6897 TOPRGU watchdog
   (0x1c00a000, the loader's proven values: LENGTH 31 s, RESTART, MODE key|0x81) and write marker K1 into the
   PMSG ring at physical 0x480f0000; marker K2 just before the MMU is enabled (boot CPU only). XNU never kicks
   the watchdog: 31 s after the kernel entry the board resets through AEE_LK, whose kedump copies the whole
   pstore region (with this ring) into expdb when expdb's header is clear (docs/PSTORE_ANALYSIS.md).
v7 (after the v6 device run: no watchdog reset, dark screen, a power-only long press did nothing; the user's
instruction: log so that neither DRAM survival nor a working reset is needed, or avoid the failure):
6. A screen log drawn by the kernel itself with XNU's 8x16 iso_font at 2x, below the three entry bands (y >= 380):
   left column = progress (K markers, kernel_bootstrap/bsd_init stages merged into one line each, exec/exit events,
   user faults, HAKIOS-INIT lines), right column = the last console lines (every console byte), bottom = status
   (LIVE/STOPPED, seconds since the pulse start, IRQ count, last IRQ PC, pulse count, latest stage). The left column's
   first row is a fixed legend; the progress list wraps below it.
   It runs through UniXNU's boot_progress hooks (osfmk/kern/boot_progress.h, compiled as no-ops without the
   boot-progress layer): boot_progress_active() is 1 once the ring is up, so XNU's video console never draws (the
   log cannot be overwritten), boot_progress_bind() gives the framebuffer mapping that initialize_screen made (no
   second mapping: the first v7 draft's own 21 MB early io_map made initialize_screen panic in QEMU).
7. The TOPRGU watchdog (armed at K1, and by HakiosEbs.efi at ExitBootServices) is kicked by every marker and by a
   1 s pulse (thread call, started just before K11). A hang that stops the scheduler stops the kicks: reset 31 s later.
8. A deliberate stop that keeps the screen: on a panic (the panic screen hands over to hakios_panic_finish), on
   hakios-stall=<s> seconds without progress, or hakios-stop-after=<s> seconds after the pulse start (K11), the kernel masks
   interrupts, switches the watchdog off (MODE = key, as the FD's SEC does), repaints the log with the reason and
   spins without WFI/WFE. hakios-panic-reset=<s> (0 in v7) would still reset after a panic instead.
9. sleh: the implementation-specific error names ESR, FAR and PC.
v8 (confirmation run after v7 reached launchd with wfi=0; two menu entries, boot-args only):
10. osfmk/arm64/cpu.c: hakios_before_wfi() right before cpu_idle's WFI counts WFIs; the first one draws (and puts
    into the ring) "FIRST WFI now: <s> s after K3 ..." BEFORE the instruction executes. Entry A (wfi=1) shows whether
    the screen dies right there. The status line shows wfi=<count> (0 with wfi=0) and k3=<s since K3>.
11. hakios-wdt=0 (entry B): the banner row "B: WATCHDOG NOT KICKED since K1 (armed 31 s) ..." and a status-line
    countdown "reset expected in ~<n> s" (31 s after K3, K1 being a few ms earlier). The kernel never maps TOPRGU,
    so nothing kicks or stops the watchdog armed at K1.
12. hakios-test-reset=<s> (entry C): when k3 >= s the pulse draws "C: PSCI SYSTEM_RESET now ..." and does PSCI
    SYSTEM_RESET (SMC 0x84000009) from the running kernel; the status line counts down to it.
v9 (FD with the DarwinBoot hand-off fix, which writes K0a/K0b into the PMSG ring):
13. At K3 the kernel looks for "K0a DarwinEnter" and "K0b DarwinEnter" in the last 4 KiB of the ring and shows
    them as the first progress rows (or that they are missing: an FD without the fix).
v10 (every run returns to Android by itself; notes/review-autoreturn/DESIGN-v10.md, reviews by two reviewers):
14. hk_freeze is gone. Every end (STOP at hakios-stop-after, a stall, a panic, a nested panic, test C) calls hk_exit:
    DAIF masked, latched once; the TOPRGU BACKSTOP is armed (LENGTH hold+10 s, RESTART 0x1971, MODE 0x2200007D (v11), dsb);
    the reason and a red "RETURNING TO ANDROID in <n> s" status stay on screen for hakios-hold=<s> (default 15, max 20)
    with NO watchdog kick; then hk_reset: "[HAKIOS-XNU] reset: PSCI SYSTEM_RESET" into the ring, dsb, smc #0 with
    x0=0x84000009, x1..x3=0. If the SMC returns, the ring says so and the CPU spins without kicking: the backstop
    resets the board. Nothing writes MODE=0x22000000 (watchdog off) any more; hakios-panic-reset is retired.
v11 (notes/review-wdt/SYNTHESIS.md): every kernel MODE write (K1, hk_backstop) is 0x2200007D, the preloader's own
    value (EN, EXTEN, IRQ, DUAL, ...): the first expiry goes to ATF (wdt_isr, AEE), a second one is a hardware reset.
    0x22000081 was wrong here (bit 7 is not DDR reserve on MT6897; EXTEN missing). The FD's DarwinBoot pre-K1 arms
    still write 0x22000081 (FD unchanged); K1 overrides them, so a hang before K1 still takes the old path.
v11w: hakios-idle=1 with cpus=1 lets cpu_idle WFI although SIGPdisabled is still set (no IPI ever clears it with
    cpus=1); hakios_after_wfi() measures the time in WFI (status idle=<n>%, ring "idle:" every 10 s) and marks the first
    return ("K-idle: first WFI returned"). Without hakios-idle=1 nothing changes.
15. The pulse checks the stall / limit / test deadlines BEFORE it kicks, and after the pulse start (K11) markers no
    longer kick: the pulse is the only feeder, so a dead scheduler lets the K1/K3 watchdog expire.
16. hakios-wdt=0 (entry B) still maps TOPRGU (for the backstop) but never kicks it.
17. QEMU-only test hooks, hakios-test=<n>: 1 panic from the pulse 10 s after K11; 2 the same panic, then a nested
    panic inside the panic handler; 3 a panic in hakios_prz_init before the panic area is valid (the panic screen's own timed reset);
    4 hk_reset issues an unknown PSCI function (0x8400001f) instead, so the SMC returns (the no-kick spin).
    v10c: hk_reset issues the SMC at most once; a second entry (the SMC trapped and came back as a panic) only logs
    and spins without a kick.
5. The ring is mapped right after arm_vm_init (ml_io_map's early path), not in PE_create_console, and
   markers K3..K13 trace arm_init, the panic-region lookup, the console, kernel_bootstrap and the
   bootstrap thread up to bsd_init.
"""
import sys
from pathlib import Path

tree = Path(sys.argv[1])


def edit(path, old, new, count=1):
    file = tree / path
    text = file.read_text()
    if text.count(old) != count:
        raise SystemExit(f'{path}: expected {count} match(es) of {old[:60]!r}, found {text.count(old)}')
    file.write_text(text.replace(old, new))


WRITER = r'''
#include <stdarg.h>
/*
 * HakiOS (TB375FC, stage 2 v5): XNU's console into a Linux ramoops zone.
 * The board has no UART and a long press on power is a cold reset that loses DRAM, so the kernel's
 * console text goes into a zone Android's pstore shows after a WARM reset (PSCI SYSTEM_RESET, done
 * by the payload panic screen after hakios-panic-reset seconds). The zone is a "DBGC" ring: u32 sig,
 * u32 start (next write), u32 size, then data, as Linux's persistent_ram_buffer with ecc 0.
 */
#define HAKIOS_PRZ_SIG          0x43474244u     /* "DBGC" */
#define HAKIOS_PANIC_AREA_MAGIC 0x5a504b48u     /* "HKPZ" */
#define HAKIOS_PANIC_TEXT_BYTES 2048

struct hakios_panic_area {
	uint32_t magic;
	uint32_t reset_seconds;
	uint64_t prz_va;
	uint64_t prz_bytes;
	uint64_t prz_pa;
	void (*finish)(const char *fmt, void *args);   /* called by the panic screen once it has drawn */
};

/* The payload panic screen (patch-xnu-entry-probe.py) gets this symbol's address as PANIC_TEXT. Our
 * screen (scripts/xnu-panic-screen.c of the device) does not copy text into it; it only reads the area
 * behind the 2048 text bytes and calls area->finish with panic()'s format and argument slots. */
__attribute__((aligned(64))) char boot_progress_panic_text[HAKIOS_PANIC_TEXT_BYTES + 64];

static volatile uint32_t *hakios_prz_hdr;
static volatile char *hakios_prz_data;
static uint32_t hakios_prz_cap;

void hakios_prz_putc(char c);

/* v18d (gen18d.py): the keep region [hk_keep_lo, hk_keep_hi) of the ring is written once; after the writer has passed its end
 * (hk_keep_armed), reaching its start jumps to its end. Set at ring init: 96 KiB before the cursor, 128 KiB after it. */
static uint32_t hk_keep_lo, hk_keep_hi, hk_keep_on, hk_keep_armed;

/* v35 (gen35.py): SMP. The ring is shared by every core (console_write reaches it before any XNU console lock). hk_out_enter masks
 * IRQ and FIQ on this core and takes the owner word (1 + core); the same core re-entering (a fault or a panic inside the writer)
 * passes; another core waits at most HK_OUT_SPIN_US and then writes anyway (hk_out_steals), so a core that hangs in here never
 * blocks the STOP / panic / PSCI path. Uncontended with one CPU. */
#define HK_OUT_SPIN_US 10000ULL   /* v38/v39: was 2000 */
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
		__asm__ volatile ("isb\n\tmrs %0, cntvct_el0" : "=r"(now) :: "memory");   /* v39: CNTVCT (CNTPCT reads are unreliable at EL1) */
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
{
	volatile uint32_t *h = hakios_prz_hdr;
	uint32_t at, size;

	if (h == NULL) {
		return;
	}
	at = h[1];
	size = h[2];
	if (h[0] != HAKIOS_PRZ_SIG || at >= hakios_prz_cap || size > hakios_prz_cap) {
		h[0] = HAKIOS_PRZ_SIG;
		at = 0;
		size = 0;
	}
	hakios_prz_data[at] = c;
	if (++at == hakios_prz_cap) {
		at = 0;
	}
	if (hk_keep_on) {
		if (at == hk_keep_hi) {
			hk_keep_armed = 1;
		} else if (hk_keep_armed && at == hk_keep_lo) {
			at = hk_keep_hi;          /* skip the kept early-boot region */
		}
	}
	if (size < hakios_prz_cap) {
		size++;
	}
	h[1] = at;
	h[2] = size;
}

/* v18d: line collapse. An identical repeat of the previous line only counts; the count is written when a different line comes
 * and at least every 10 s (hk_pulse), as "(last line repeated N times)". */
#define HK_LB 240
static char hk_lb[HK_LB], hk_prev[HK_LB];
static uint32_t hk_lbn, hk_prevn, hk_rep;

static void
hk_raw_n(const char *s, uint32_t n)
{
	for (uint32_t i = 0; i < n; i++) {
		hakios_prz_raw(s[i]);
	}
}

static void
hakios_prz_flush_repeats(void)
{
	uint64_t hk_tok = hk_out_enter();   /* v35 */
	if (hk_rep) {
		static const char head[] = "(last line repeated ", tail[] = " times)\n";
		char d[12];
		uint32_t v = hk_rep, n = 0;
		hk_rep = 0;
		do {
			d[n++] = (char)('0' + v % 10);
			v /= 10;
		} while (v && n < sizeof(d));
		hk_raw_n(head, sizeof(head) - 1);
		while (n) {
			hakios_prz_raw(d[--n]);
		}
		hk_raw_n(tail, sizeof(tail) - 1);
	}
	hk_out_exit(hk_tok);
}

static int
hk_lb_same(void)
{
	for (uint32_t i = 0; i < hk_lbn; i++) {
		if (hk_lb[i] != hk_prev[i]) {
			return 0;
		}
	}
	return 1;
}

static void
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
		if (hk_lbn < HK_LB) {
			hk_lb[hk_lbn++] = c;
			return;
		}
		/* an over-long line goes out raw, unmerged */
		hakios_prz_flush_repeats();
		hk_raw_n(hk_lb, hk_lbn);
		hk_lbn = 0;
		hk_prevn = 0;
		hk_lb[hk_lbn++] = c;
		return;
	}
	if (hk_lbn && hk_lbn == hk_prevn && hk_lb_same()) {
		hk_rep++;
		hk_lbn = 0;
		return;
	}
	hakios_prz_flush_repeats();
	hk_raw_n(hk_lb, hk_lbn);
	hakios_prz_raw('\n');
	for (uint32_t i = 0; i < hk_lbn; i++) {
		hk_prev[i] = hk_lb[i];
	}
	hk_prevn = hk_lbn;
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

static void
hakios_prz_hex(uint64_t v)
{
	static const char digits[] = "0123456789abcdef";
	hakios_prz_puts("0x");
	for (int shift = 60; shift >= 0; shift -= 4) {
		hakios_prz_putc(digits[(v >> shift) & 0xf]);
	}
}

/* ================= HakiOS v7: the screen log ================= */
extern unsigned char iso_font[256 * 16];        /* osfmk/console/iso_font.c, compiled into video_console.c */
extern void _doprnt(const char *fmt, va_list *argp, void (*putc)(char), int radix);
extern unsigned int vm_page_pages;
extern unsigned int vm_page_free_count;

#define HK_SCALE   2
#define HK_CW      (8 * HK_SCALE)
#define HK_CH      (16 * HK_SCALE)
#define HK_TOP     380u         /* below the green (DarwinBoot), blue (K1) and magenta (K2) bands, 3 x 115 px */
#define HK_ROWS    64
#define HK_COLS    120
#define HK_SCOLS   240
#define HK_BLACK   0xFF000000u
#define HK_WHITE   0xFFFFFFFFu
#define HK_YELLOW  0xFFFFFF00u
#define HK_CYAN    0xFF00FFFFu
#define HK_GREEN   0xFF00FF00u
#define HK_RED     0xFFFF4040u
#define HK_ORANGE  0xFFFF9000u
#define HK_TOPRGU  0x1c00a000ULL

struct hk_line {
	char text[HK_COLS + 1];
	uint32_t colour;
};

static struct hk_line hk_prog[HK_ROWS], hk_cons[HK_ROWS];
static uint32_t hk_prog_next = 1, hk_prog_last, hk_prog_repeat, hk_cons_next;
static char hk_prog_key[40];
static char hk_cons_buf[HK_COLS + 1];
static uint32_t hk_cons_len;
static char hk_stage[HK_COLS + 1];
static char hk_stop_reason[HK_COLS + 1];
static volatile uint8_t *hk_fb;
/* v43 (gen43.py): who owns the framebuffer. 0 the screen log may draw; 1 handed to the iOS display while holding hk_lock (no drawing in
 * progress); 2 handed over without the lock in 50 ms (handover failure). Written under hk_lock (or, for 2, after waiting for it);
 * hakios_bp_bind refuses once it is not 0. hk_stop_request: a reason the pulse turns into a STOP at its next tick. */
static uint32_t hk_fb_owner, hk_fb_owner_read, hk_rebind_refused;
static const char *hk_stop_request;
static uint32_t hk_w, hk_h, hk_rb, hk_rows = 44, hk_cols = 88, hk_scols = 180;
static volatile uint32_t hk_busy;
static volatile int hk_on, hk_frozen, hk_cleared;
static uint64_t hk_freq, hk_t0, hk_last_progress, hk_irqs, hk_irq_pc, hk_pulses, hk_kicks;
static volatile uint32_t *hk_wdt;
static uint32_t hk_stall_s = 45, hk_limit_s = 150;
static uint64_t hk_tk3, hk_wfis;   /* v8: CNTPCT at K3 (ring mapped); WFIs executed by cpu_idle */
static uint64_t hk_wfi_ticks, hk_wfi_first;   /* v11w: ticks in WFI (v35: summed over the cores), first WFI */
/* v35: per core (hk_core()): CNTPCT at its last WFI entry, its WFIs and ticks in WFI, and at its first idle: CNTPCT, MPIDR,
 * CurrentEL and CNTVCT-CNTPCT. Each core writes only its own slot (cpu_idle, interrupts masked). */
static uint64_t hk_wfi_t0c[8], hk_wfisc[8], hk_wfi_ticksc[8], hk_core_first[8];
/* v39/v40 (gen39.py, gen40.py): cross-core CNTVCT consistency (hakios-smp=1). The pulse publishes (T, its core) under a sequence lock
 * (v40; v39 packed (T << 3) | core into one word); each other core
 * consumes it on its idle path and publishes its own CNTVCT; minima < 0 show a core behind ("lag") or ahead ("lead") of the pulse
 * core. Results >= 0 mean only: no skew detected within the observed delivery delay. */
static uint64_t hk_xc_seq, hk_xc_t, hk_xc_r;   /* v40: (T, R) under a sequence lock, all accessed atomically (gen40.py) */
static uint64_t hk_xc_core_t[8];
static uint64_t hk_xc_seen[8], hk_xc_n[8], hk_xc_m[8], hk_xc_self[8], hk_vct_last[8], hk_vct_back[8], hk_vct_fwd[8];
static int64_t hk_xc_lag_min[8], hk_xc_lead_min[8], hk_vct_back_max[8];
static uint32_t hk_xc_ref_mask;
static uint64_t hk_xc_lag_jump[8], hk_xc_lead_jump[8];   /* v40: samples outside +-2^30 ticks: idle side (lag) and pulse side (lead) */
static int64_t hk_xc_lag_jump_last[8], hk_xc_lead_jump_last[8];
#define HK_XC_SANE (1LL << 30)
/* v41 (gen41.py): the idle side's statistics of core c, published as one consistent snapshot under hk_xc_pseq[c] (odd while writing). */
struct hk_xc_idle {
	uint64_t n, self, jump, back, fwd;
	int64_t lag_min, jump_last, back_max;
};
static struct hk_xc_idle hk_xc_pub[8];
static uint64_t hk_xc_pseq[8];
static void
hk_xc_publish(uint32_t c)   /* the core itself, interrupts masked (idle path) */
{
	struct hk_xc_idle *p = &hk_xc_pub[c];
	uint64_t s = __atomic_load_n(&hk_xc_pseq[c], __ATOMIC_RELAXED);
	__atomic_store_n(&hk_xc_pseq[c], s + 1, __ATOMIC_RELAXED);
	__atomic_thread_fence(__ATOMIC_RELEASE);
	__atomic_store_n(&p->n, hk_xc_n[c], __ATOMIC_RELAXED);
	__atomic_store_n(&p->self, hk_xc_self[c], __ATOMIC_RELAXED);
	__atomic_store_n(&p->jump, hk_xc_lag_jump[c], __ATOMIC_RELAXED);
	__atomic_store_n(&p->back, hk_vct_back[c], __ATOMIC_RELAXED);
	__atomic_store_n(&p->fwd, hk_vct_fwd[c], __ATOMIC_RELAXED);
	__atomic_store_n(&p->lag_min, hk_xc_lag_min[c], __ATOMIC_RELAXED);
	__atomic_store_n(&p->jump_last, hk_xc_lag_jump_last[c], __ATOMIC_RELAXED);
	__atomic_store_n(&p->back_max, hk_vct_back_max[c], __ATOMIC_RELAXED);
	__atomic_store_n(&hk_xc_pseq[c], s + 2, __ATOMIC_RELEASE);
}
static int
hk_xc_snapshot(uint32_t c, struct hk_xc_idle *o)   /* any core: 1 = consistent copy */
{
	const struct hk_xc_idle *p = &hk_xc_pub[c];
	for (int tries = 0; tries < 4; tries++) {
		uint64_t s1 = __atomic_load_n(&hk_xc_pseq[c], __ATOMIC_ACQUIRE);
		if (s1 & 1) {
			continue;
		}
		o->n = __atomic_load_n(&p->n, __ATOMIC_RELAXED);
		o->self = __atomic_load_n(&p->self, __ATOMIC_RELAXED);
		o->jump = __atomic_load_n(&p->jump, __ATOMIC_RELAXED);
		o->back = __atomic_load_n(&p->back, __ATOMIC_RELAXED);
		o->fwd = __atomic_load_n(&p->fwd, __ATOMIC_RELAXED);
		o->lag_min = __atomic_load_n(&p->lag_min, __ATOMIC_RELAXED);
		o->jump_last = __atomic_load_n(&p->jump_last, __ATOMIC_RELAXED);
		o->back_max = __atomic_load_n(&p->back_max, __ATOMIC_RELAXED);
		__atomic_thread_fence(__ATOMIC_ACQUIRE);
		if (__atomic_load_n(&hk_xc_pseq[c], __ATOMIC_RELAXED) == s1) {
			return 1;
		}
	}
	return 0;
}
/* v40: one CNTVCT read (the builtin emits ISB + MRS; inline asm with ';' did not, see gen40.py). */
static inline uint64_t
hk_vct_read(void)
{
	__builtin_arm_isb(0xf);
	return __builtin_arm_rsr64("CNTVCT_EL0");
}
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
static uint32_t hk_idle_arg;       /* v11w: hakios-idle=1 and cpus=1: cpu_idle may WFI although SIGPdisabled is set */
static uint32_t hk_smp_arg;        /* v35: hakios-smp=1, the K-smp lines of the pulse */
static uint32_t hk_irqs_arg;       /* v35b: hakios-irqsample=1, the K-irq lines from the IRQ entry */
static uint32_t hk_diag_delay;     /* v35f: hakios-diag-delay=<s>, the diagnostics above start <s> s after the pulse start */
static volatile uint32_t hk_diag_started;   /* v35f: set by the pulse once the delay has passed (the GIC is mapped first) */
static volatile int hk_wfi_back;   /* v11w: the first WFI has returned */
static int hk_nowdt;               /* v8: hakios-wdt=0, entry B */
static uint32_t hk_test_reset;     /* v8: hakios-test-reset=<s after K3>, entry C */
#define HK_VER "v14s"
static uint32_t hk_hold_s = 15;    /* v10: hakios-hold=<s>: the photo hold before the PSCI reset (max 20) */
static uint32_t hk_test;           /* v10: hakios-test=<n> (QEMU-only test hooks, see item 17) */
static volatile int hk_backstop_on;     /* v10: the TOPRGU backstop has been armed by hk_backstop */
static volatile uint32_t hk_exit_state; /* v10: 1 = holding, 2 = PSCI issued, 3 = PSCI returned */
static uint64_t hk_exit_t, hk_exit_hold;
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

static uint64_t
hk_now(void)
{
	__builtin_arm_isb(0xf);
	return __builtin_arm_rsr64("CNTVCT_EL0");   /* v39: XNU's timebase; CNTPCT read from EL1 jumped by ~6.86e10 in v38 */
}

static uint64_t
hk_hz(void)
{
	if (hk_freq == 0) {
		hk_freq = __builtin_arm_rsr64("CNTFRQ_EL0");
		if (hk_freq == 0) {
			hk_freq = 13000000;     /* TB375FC: 13 MHz */
		}
	}
	return hk_freq;
}

static uint32_t
hk_len(const char *s)
{
	uint32_t n = 0;
	while (s[n]) {
		n++;
	}
	return n;
}

static void
hk_copy(char *dst, const char *src, uint32_t cap)
{
	uint32_t i = 0;
	while (src != NULL && src[i] && i < cap) {
		char c = src[i];
		dst[i] = (c >= 32 && c <= 126) ? c : ' ';
		i++;
	}
	dst[i] = 0;
}

static void
hk_cat(char *dst, uint32_t cap, const char *src)
{
	uint32_t n = hk_len(dst);
	while (src != NULL && *src && n < cap) {
		dst[n++] = *src++;
	}
	dst[n] = 0;
}

static void
hk_cat_dec(char *dst, uint32_t cap, uint64_t v)
{
	char t[24], o[24];
	int i = 0, j = 0;
	do {
		t[i++] = (char)('0' + v % 10);
		v /= 10;
	} while (v && i < 23);
	while (i) {
		o[j++] = t[--i];
	}
	o[j] = 0;
	hk_cat(dst, cap, o);
}

static void
hk_cat_hex(char *dst, uint32_t cap, uint64_t v)
{
	static const char d[] = "0123456789abcdef";
	char o[20];
	int i = 0, started = 0;
	o[i++] = '0';
	o[i++] = 'x';
	for (int s = 60; s >= 0; s -= 4) {
		int n = (int)((v >> s) & 15);
		if (n || started || s == 0) {
			o[i++] = d[n];
			started = 1;
		}
	}
	o[i] = 0;
	hk_cat(dst, cap, o);
}

static int
hk_starts(const char *s, const char *p)
{
	while (*p) {
		if (*s++ != *p++) {
			return 0;
		}
	}
	return 1;
}

static int
hk_same(const char *a, const char *b)
{
	while (*a && *a == *b) {
		a++;
		b++;
	}
	return *a == *b;
}

static void
hk_fill(uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint32_t colour)
{
	volatile uint8_t *fb = __atomic_load_n(&hk_fb, __ATOMIC_ACQUIRE);   /* v35 review fix 1: read once */

	if (fb == NULL || x >= hk_w || y >= hk_h) {
		return;
	}
	if (x + w > hk_w) {
		w = hk_w - x;
	}
	if (y + h > hk_h) {
		h = hk_h - y;
	}
	for (uint32_t r = 0; r < h; r++) {
		volatile uint32_t *p = (volatile uint32_t *)(fb + (uint64_t)(y + r) * hk_rb) + x;
		for (uint32_t c = 0; c < w; c++) {
			p[c] = colour;
		}
	}
}

static void
hk_text(uint32_t x, uint32_t y, const char *s, uint32_t max, uint32_t colour)
{
	volatile uint8_t *fb = __atomic_load_n(&hk_fb, __ATOMIC_ACQUIRE);   /* v35 review fix 1: read once */

	if (fb == NULL || y + HK_CH > hk_h) {
		return;
	}
	for (uint32_t i = 0; s[i] && i < max; i++, x += HK_CW) {
		if (x + HK_CW > hk_w) {
			break;
		}
		const unsigned char *g = &iso_font[(unsigned char)s[i] * 16];
		for (uint32_t r = 0; r < 16; r++) {
			uint32_t bits = g[r];
			for (uint32_t k = 0; k < HK_SCALE; k++) {
				volatile uint32_t *p = (volatile uint32_t *)(fb + (uint64_t)(y + r * HK_SCALE + k) * hk_rb) + x;
				for (uint32_t c = 0; c < 8; c++) {
					uint32_t v = ((bits >> c) & 1) ? colour : HK_BLACK;   /* iso_font: bit 0 is the left pixel */
					p[2 * c] = v;
					p[2 * c + 1] = v;
				}
			}
		}
	}
}

static uint32_t
hk_colx(int right)
{
	return right ? hk_w / 2 + 16 : 16;
}

static void
hk_row(int right, uint32_t row, const struct hk_line *l)
{
	uint32_t y = HK_TOP + row * HK_CH;
	if (hk_fb == NULL || row >= hk_rows) {
		return;
	}
	hk_fill(hk_colx(right), y, hk_cols * HK_CW, HK_CH, HK_BLACK);
	if (l != NULL && l->text[0]) {
		hk_text(hk_colx(right), y, l->text, hk_cols, l->colour ? l->colour : HK_WHITE);
	}
}

static void
hk_status_draw(void)
{
	char s[HK_SCOLS + 1];
	uint64_t t = hk_t0 ? (hk_now() - hk_t0) / hk_hz() : 0;
	uint32_t y;

	if (hk_fb == NULL) {
		return;
	}
	s[0] = 0;
	if (hk_frozen) {
		hk_cat(s, HK_SCOLS, "[HAKIOS " HK_VER "] STOPPED: ");
		hk_cat(s, HK_SCOLS, hk_stop_reason);
		if (hk_exit_state == 1) {
			uint64_t gone = (hk_now() - hk_exit_t) / hk_hz();
			hk_cat(s, HK_SCOLS, " | RETURNING TO ANDROID in ");
			hk_cat_dec(s, HK_SCOLS, gone < hk_exit_hold ? hk_exit_hold - gone : 0);
			hk_cat(s, HK_SCOLS, " s (PSCI reset; watchdog backstop armed) | t=");
		} else if (hk_exit_state == 2) {
			hk_cat(s, HK_SCOLS, " | PSCI SYSTEM_RESET issued | t=");
		} else {
			hk_cat(s, HK_SCOLS, " | PSCI SYSTEM_RESET RETURNED: waiting for the watchdog backstop | t=");
		}
	} else {
		hk_cat(s, HK_SCOLS, "[HAKIOS " HK_VER "] LIVE t=");
	}
	hk_cat_dec(s, HK_SCOLS, t);
	hk_cat(s, HK_SCOLS, "s irq=");
	hk_cat_dec(s, HK_SCOLS, hk_irqs);
	hk_cat(s, HK_SCOLS, " pc=");
	hk_cat_hex(s, HK_SCOLS, hk_irq_pc);
	hk_cat(s, HK_SCOLS, " pulse=");
	hk_cat_dec(s, HK_SCOLS, hk_pulses);
	hk_cat(s, HK_SCOLS, " wdt-kick=");
	hk_cat_dec(s, HK_SCOLS, hk_kicks);
	hk_cat(s, HK_SCOLS, " wfi=");
	hk_cat_dec(s, HK_SCOLS, hk_wfis);
	if (hk_wfi_first != 0) {   /* v11w */
		uint64_t wf = __atomic_load_n(&hk_wfi_first, __ATOMIC_RELAXED), tn = hk_now();
		uint64_t span = wf < tn ? tn - wf : 0;   /* v35g: no unsigned wrap */
		hk_cat(s, HK_SCOLS, " idle=");
		hk_cat_dec(s, HK_SCOLS, hk_idle_pct(span));   /* v35 */
		hk_cat(s, HK_SCOLS, "%");
	}
	if (hk_tk3 != 0) {
		uint64_t k3 = (hk_now() - hk_tk3) / hk_hz();
		hk_cat(s, HK_SCOLS, " k3=");
		hk_cat_dec(s, HK_SCOLS, k3);
		if (hk_test_reset != 0 && !hk_frozen) {
			hk_cat(s, HK_SCOLS, k3 < hk_test_reset ? " | PSCI RESET TEST in ~" : " | PSCI RESET TEST issued ");
			hk_cat_dec(s, HK_SCOLS, k3 < hk_test_reset ? hk_test_reset - k3 : k3 - hk_test_reset);
			hk_cat(s, HK_SCOLS, k3 < hk_test_reset ? " s" : " s ago (no reset yet)");
		}
		if (hk_nowdt && !hk_frozen) {
			hk_cat(s, HK_SCOLS, k3 < 31 ? " | NO WDT KICK: reset expected in ~" : " | NO WDT KICK: reset OVERDUE by ");
			hk_cat_dec(s, HK_SCOLS, k3 < 31 ? 31 - k3 : k3 - 31);
			hk_cat(s, HK_SCOLS, " s");
		}
	}
	hk_cat(s, HK_SCOLS, " | ");
	hk_cat(s, HK_SCOLS, hk_stage);
	y = hk_h - HK_CH - 8;
	hk_fill(16, y, hk_w - 32, HK_CH, HK_BLACK);
	hk_text(16, y, s, hk_scols, hk_frozen ? HK_RED : HK_YELLOW);
}

static void
hk_repaint(void)
{
	if (hk_fb == NULL) {
		return;
	}
	for (uint32_t r = 0; r < hk_rows; r++) {
		hk_row(0, r, &hk_prog[r]);      /* row 0: the legend */
	}
	for (uint32_t r = 0; r < hk_rows; r++) {
		hk_row(1, r, &hk_cons[r]);
	}
	hk_status_draw();
	__builtin_arm_dsb(0xf);
}

static int
hk_lock(void)
{
	return !__atomic_exchange_n(&hk_busy, 1, __ATOMIC_ACQUIRE);
}

static void
hk_unlock(void)
{
	__atomic_store_n(&hk_busy, 0, __ATOMIC_RELEASE);
}

static void
hk_kick(void)
{
	if (hk_wdt != NULL && !hk_frozen && !hk_nowdt) {
		hk_wdt[2] = 0x1971u;    /* TOPRGU RESTART key (+8), as fbdiag/mtkloader */
		hk_kicks++;
	}
}

/* Store a progress line (no lock, no drawing). Consecutive lines with the same key share one row ([#n]). */
static uint32_t
hk_prog_store(const char *text, uint32_t colour, const char *key)
{
	char k[40], suffix[24];
	uint32_t row, cap = hk_cols < HK_COLS ? hk_cols : HK_COLS;

	k[0] = 0;
	if (key != NULL) {
		hk_copy(k, key, 39);
	}
	if (k[0] && hk_prog_last != 0 && hk_same(k, hk_prog_key)) {
		row = hk_prog_last;
		hk_prog_repeat++;
	} else {
		row = hk_prog_next;
		hk_prog_next = (row + 1 >= hk_rows) ? 1 : row + 1;
		hk_prog_last = row;
		hk_copy(hk_prog_key, k, 39);
		hk_prog_repeat = 1;
	}
	suffix[0] = 0;
	if (hk_prog_repeat > 1) {
		hk_cat(suffix, 23, " [#");
		hk_cat_dec(suffix, 23, hk_prog_repeat);
		hk_cat(suffix, 23, "]");
	}
	hk_copy(hk_prog[row].text, text, cap - hk_len(suffix));
	hk_cat(hk_prog[row].text, HK_COLS, suffix);
	hk_prog[row].colour = colour;
	hk_prog[hk_prog_next].text[0] = 0;      /* the empty row after the newest line shows where the list wraps */
	hk_last_progress = hk_now();
	return row;
}

static void
hk_prog_add(const char *text, uint32_t colour, const char *key)
{
	uint32_t row;
	if (hk_frozen || !hk_lock()) {
		return;
	}
	row = hk_prog_store(text, colour, key);
	hk_row(0, row, &hk_prog[row]);
	hk_row(0, hk_prog_next, &hk_prog[hk_prog_next]);
	__builtin_arm_dsb(0xf);
	hk_unlock();
}

/* Every console byte (console_write / console_write_unbuffered entry, next to the ring writer). */
void hakios_scr_putc(char c);

void
hakios_scr_putc(char c)
{
	if (!hk_on || hk_frozen || c == '\r') {
		return;
	}
	if (c != '\n') {
		if (c == '\t') {
			c = ' ';
		}
		if (c < 32 || c > 126) {
			return;
		}
		if (hk_cons_len < HK_COLS) {
			hk_cons_buf[hk_cons_len++] = c;
		}
		if (hk_cons_len < hk_cols) {
			return;
		}
	}
	hk_cons_buf[hk_cons_len] = 0;
	if (hk_lock()) {
		uint32_t row = hk_cons_next;
		hk_copy(hk_cons[row].text, hk_cons_buf, HK_COLS);
		hk_cons[row].colour = HK_WHITE;
		hk_cons_next = (row + 1 >= hk_rows) ? 0 : row + 1;
		hk_cons[hk_cons_next].text[0] = 0;
		hk_row(1, row, &hk_cons[row]);
		hk_row(1, hk_cons_next, &hk_cons[hk_cons_next]);
		hk_last_progress = hk_now();
		__builtin_arm_dsb(0xf);
		hk_unlock();
	}
	if (hk_starts(hk_cons_buf, "HAKIOS-INIT")) {
		char key[24];
		hk_copy(key, hk_cons_buf, 22);
		hk_prog_add(hk_cons_buf, HK_GREEN, key);
	}
	hk_cons_len = 0;
}

/*
 * v10: the way home. hk_backstop arms TOPRGU for <seconds> (the loader/fbdiag sequence: LENGTH, RESTART, MODE
 * key|0x80|EN = a direct reset, then dsb); from then on nothing kicks. hk_reset issues PSCI SYSTEM_RESET, which
 * returned this tablet to Android from EL1 twice (loader reset_board 2026-11-28, FD ResetSystem); if the SMC
 * returns, the backstop does it. hk_exit is the single end of every run: latch, backstop, hold N s for the photo,
 * reset. No code path writes MODE = key only (watchdog off) or spins forever with the watchdog stopped.
 */
static void
hk_backstop(uint32_t seconds)
{
	if (seconds < 2) {
		seconds = 2;
	}
	if (seconds > 31) {
		seconds = 31;
	}
	if (hk_wdt != NULL) {
		hk_wdt[1] = ((seconds * 64u) << 5) | 0x8u;      /* LENGTH (+4): 10 s = 0x5008, 31 s = 0xf808 */
		hk_wdt[2] = 0x1971u;                            /* RESTART (+8): reload with the new length */
		hk_wdt[0] = 0x2200007du;                        /* MODE (v11): key | 0x7d, the preloader's own value (EN, EXTEN, IRQ, DUAL) */
		__builtin_arm_dsb(0xf);
		hk_backstop_on = 1;
	}
}

static void __attribute__((noreturn))
hk_reset(const char *why)
{
	uint64_t fn = hk_test == 4 ? 0x8400001fULL : 0x84000009ULL;   /* test 4: an unknown PSCI function returns */

	static volatile int smc_tried;

	__asm__ volatile ("msr daifset, #0xf" ::: "memory");
	hakios_prz_flush();               /* v18d: the buffered line and the repeat count, before the reset */
	if (!hk_backstop_on) {
		hk_backstop(10);
	}
	if (__atomic_exchange_n(&smc_tried, 1, __ATOMIC_ACQ_REL)) {
		/* The SMC trapped (it came back as an exception, then a panic, then here): never retry it. */
		hakios_prz_puts("[HAKIOS-XNU] reset: the PSCI SMC already ran and did not reset (it trapped?); spinning without a kick (backstop): ");
		hakios_prz_puts(why);
		hakios_prz_putc('\n');
		__builtin_arm_dsb(0xf);
		hk_exit_state = 3;
		for (;;) {
			__asm__ volatile ("" ::: "memory");
		}
	}
	hakios_prz_puts("[HAKIOS-XNU] reset: PSCI SYSTEM_RESET (");
	hakios_prz_puts(why);
	hakios_prz_puts(hk_wdt != NULL ? "); TOPRGU backstop armed\n" : "); TOPRGU not mapped: K1's watchdog is the backstop\n");
	__builtin_arm_dsb(0xf);
	hk_exit_state = 2;
	{
		register uint64_t x0 __asm__("x0") = fn;
		register uint64_t x1 __asm__("x1") = 0;
		register uint64_t x2 __asm__("x2") = 0;
		register uint64_t x3 __asm__("x3") = 0;
		__asm__ volatile ("smc #0" : "+r"(x0), "+r"(x1), "+r"(x2), "+r"(x3) : :
		    "x4", "x5", "x6", "x7", "x8", "x9", "x10", "x11", "x12", "x13", "x14", "x15", "x16", "x17", "memory");
		hakios_prz_puts("[HAKIOS-XNU] PSCI SYSTEM_RESET returned x0=");
		hakios_prz_hex(x0);
	}
	hakios_prz_puts("; spinning without a watchdog kick (backstop) kicks=");
	hakios_prz_hex(hk_kicks);
	hakios_prz_putc('\n');
	hk_exit_state = 3;
	__builtin_arm_dsb(0xf);
	if (hk_fb != NULL) {
		hk_status_draw();
		__builtin_arm_dsb(0xf);
	}
	for (;;) {
		__asm__ volatile ("" ::: "memory");     /* no WFI/WFE, no kick: TOPRGU resets the board */
	}
}

static void __attribute__((noreturn))
hk_exit(const char *reason)
{
	char line[HK_COLS + 1];
	uint64_t hz, last = 0;

	__asm__ volatile ("msr daifset, #0xf" ::: "memory");
	{
		uint32_t me = hk_core() + 1, owner = 0;   /* v35 review fix 2 */
		if (!__atomic_compare_exchange_n(&hk_exit_core, &owner, me, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE) && owner != me) {
			hk_park_other("exit", owner);
		}
	}
	if (__atomic_exchange_n(&hk_frozen, 1, __ATOMIC_ACQ_REL)) {
		hk_reset("a second exit while the first one was running");
	}
	if (hk_hold_s > 20) {
		hk_hold_s = 20;
	}
	hk_backstop(hk_hold_s + 10);
	hk_exit_hold = hk_hold_s;
	hk_exit_t = hk_now();
	hk_exit_state = 1;
	hk_copy(hk_stop_reason, reason, HK_COLS);
	line[0] = 0;
	hk_cat(line, HK_COLS, "STOP: ");
	hk_cat(line, HK_COLS, reason);
	hk_cat(line, HK_COLS, " -> back to Android");
	(void)hk_prog_store(line, HK_RED, NULL);
	hakios_prz_puts("[HAKIOS-XNU] STOP: ");
	hakios_prz_puts(reason);
	hakios_prz_puts("; returning to Android: PSCI SYSTEM_RESET after hakios-hold s, TOPRGU backstop armed (hold + 10 s)\n");
	__builtin_arm_dsb(0xf);
	hk_busy = 1;            /* no one else draws from here on */
	hk_repaint();
	hz = hk_hz();
	while (hk_now() - hk_exit_t < hk_exit_hold * hz) {
		uint64_t s = (hk_now() - hk_exit_t) / hz;
		if (s != last && hk_fb != NULL) {
			last = s;
			hk_status_draw();
			__builtin_arm_dsb(0xf);
		}
	}
	hk_reset(reason);
}

/* Panic text for the right column: boot_progress_panic_text (2048 bytes). */
static uint32_t hk_ptext_len;

static void
hk_ptext_putc(char c)
{
	if (hk_ptext_len + 1 < HAKIOS_PANIC_TEXT_BYTES) {
		boot_progress_panic_text[hk_ptext_len++] = c;
		boot_progress_panic_text[hk_ptext_len] = 0;
	}
}

static void
hk_panic_column(void)
{
	uint32_t row = 0, col = 0;
	const char *p = boot_progress_panic_text;

	for (uint32_t r = 0; r < HK_ROWS; r++) {
		hk_cons[r].text[0] = 0;
	}
	hk_copy(hk_cons[0].text, "KERNEL PANIC (also in the pmsg ring):", HK_COLS);
	hk_cons[0].colour = HK_RED;
	row = 1;
	hk_cons[row].colour = HK_WHITE;
	for (; *p && row < hk_rows; p++) {
		char c = *p;
		if (c == '\n' || col >= hk_cols) {
			hk_cons[row].text[col] = 0;
			row++;
			col = 0;
			if (row >= hk_rows) {
				break;
			}
			hk_cons[row].colour = HK_WHITE;
			if (c == '\n') {
				continue;
			}
		}
		if (c == '\t') {
			c = ' ';
		}
		if (c < 32 || c > 126) {
			continue;
		}
		hk_cons[row].text[col++] = c;
		hk_cons[row].text[col] = 0;
	}
	hk_cons_next = row < hk_rows ? row : 0;
}

/*
 * Called by the payload panic screen (scripts/xnu-panic-screen.c) right at its start, with interrupts masked and
 * nothing else running, with panic()'s format and argument slots. v10: the TOPRGU backstop first, then frames,
 * pages and the message into the ring and the right column, then hk_exit (hold, PSCI SYSTEM_RESET to Android).
 */
void hakios_panic_finish(const char *fmt, void *args);

void
hakios_panic_finish(const char *fmt, void *args)
{
	struct hakios_panic_area *area = (struct hakios_panic_area *)(void *)(boot_progress_panic_text + HAKIOS_PANIC_TEXT_BYTES);
	static volatile int entered;
	const uint64_t *fp = (const uint64_t *)__builtin_frame_address(0);

	__asm__ volatile ("msr daifset, #0xf" ::: "memory");
	{
		uint32_t me = hk_core() + 1, owner = 0;   /* v35 review fix 2 */
		if (!__atomic_compare_exchange_n(&hk_panic_core, &owner, me, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE) && owner != me) {
			hk_park_other("panic", owner);
		}
	}
	if (__atomic_exchange_n(&entered, 1, __ATOMIC_ACQ_REL)) {
		hakios_prz_puts("\n[HAKIOS-XNU] nested panic while handling the first one\n");
		hk_exit("nested panic (handling the first panic faulted)");
	}
	/* v10: bound the time before anything risky (formatting reads the panic's arguments): reset within hold + 10 s. */
	if (hk_hold_s > 20) {
		hk_hold_s = 20;
	}
	hk_backstop(hk_hold_s + 10);
	if (hk_test == 5) {
		hk_test = 0;
		panic("HAKIOS test 2: a panic inside the panic handler");
	}
	/* Frames and page counts first: formatting the message reads its arguments, which could fault. */
	hakios_prz_puts("\n[HAKIOS-XNU] panic; frames");
	hk_ptext_len = 0;
	boot_progress_panic_text[0] = 0;
	for (int i = 0; i < 24; i++) {
		uint64_t at = (uint64_t)fp, next;
		if (at < 0xfffffff000000000ULL || (at & 15)) {
			break;
		}
		next = fp[0];
		hakios_prz_putc(' ');
		hakios_prz_hex(fp[1]);
		if (next <= at) {
			break;
		}
		fp = (const uint64_t *)next;
	}
	hakios_prz_puts("\n[HAKIOS-XNU] pages=");
	hakios_prz_hex(vm_page_pages);
	hakios_prz_puts(" free=");
	hakios_prz_hex(vm_page_free_count);
	if (hk_smp_arg == 1) {   /* v35 review fix 3 */
		extern void hk_smp_panic_lines(void);
		hakios_prz_putc('\n');
		hk_smp_panic_lines();
		hakios_prz_puts("[HAKIOS-XNU] (end of K-smp panic lines)");
	}
	hakios_prz_puts("\n[HAKIOS-XNU] panic: ");
	__builtin_arm_dsb(0xf);
	if (fmt != NULL) {
		va_list ap = (va_list)args;     /* Darwin arm64: a va_list is the pointer to the 8-byte slots */
		_doprnt(fmt, &ap, hakios_prz_putc, 16);
		hakios_prz_putc('\n');
		ap = (va_list)args;
		_doprnt(fmt, &ap, hk_ptext_putc, 16);
	}
	__builtin_arm_dsb(0xf);
	hk_panic_column();
	(void)area;
	hk_exit("kernel panic (message in the right column)");
}

void hakios_prz_init(void);
void hakios_mark(const char *s);

void
hakios_mark(const char *s)
{
	hakios_prz_puts("[HAKIOS-XNU] ");
	hakios_prz_puts(s);
	hakios_prz_putc('\n');
	__builtin_arm_dsb(0xf);
	if (hk_t0 == 0) {
		hk_kick();      /* v10: before the pulse start only; afterwards the pulse is the only feeder */
	}
	if (hk_starts(s, "bsd_init: ")) {
		hk_prog_add(s, HK_CYAN, "bsd_init");
	} else {
		hk_prog_add(s, HK_WHITE, NULL);
	}
}

/* v9: is <needle> in the last 4 KiB of the ring (this boot's tail: DarwinBoot's K0a/K0b, then K1/K2)? */
static int
hk_ring_recent(const char *needle)
{
	static char tmp[4096 + 1];
	volatile uint32_t *h = hakios_prz_hdr;
	uint32_t at, size, n, pos, i;

	if (h == NULL) {
		return 0;
	}
	at = h[1];
	size = h[2];
	n = size < 4096 ? size : 4096;
	pos = (at + hakios_prz_cap - n) % hakios_prz_cap;
	for (i = 0; i < n; i++) {
		tmp[i] = hakios_prz_data[pos];
		if (++pos == hakios_prz_cap) {
			pos = 0;
		}
	}
	tmp[n] = 0;
	for (i = 0; i < n; i++) {
		if (hk_starts(&tmp[i], needle)) {
			return 1;
		}
	}
	return 0;
}

void
hakios_prz_init(void)
{
	uint64_t pa = 0, bytes = 0x80000;
	uint32_t seconds = 0, screen = 1, wdt = 1;
	vm_offset_t va;
	struct hakios_panic_area *area = (struct hakios_panic_area *)(void *)(boot_progress_panic_text + HAKIOS_PANIC_TEXT_BYTES);

	if (hakios_prz_hdr != NULL || !PE_parse_boot_argn("hakios-prz", &pa, sizeof(pa)) || pa == 0) {
		return;
	}
	(void)PE_parse_boot_argn("hakios-prz-size", &bytes, sizeof(bytes));
	(void)PE_parse_boot_argn("hakios-panic-reset", &seconds, sizeof(seconds));
	(void)PE_parse_boot_argn("hakios-screen", &screen, sizeof(screen));
	(void)PE_parse_boot_argn("hakios-wdt", &wdt, sizeof(wdt));
	(void)PE_parse_boot_argn("hakios-hold", &hk_hold_s, sizeof(hk_hold_s));
	(void)PE_parse_boot_argn("hakios-test", &hk_test, sizeof(hk_test));
	{
		uint32_t idle = 0, cpus = 0;   /* v11w */
		(void)PE_parse_boot_argn("hakios-idle", &idle, sizeof(idle));
		(void)PE_parse_boot_argn("cpus", &cpus, sizeof(cpus));
		hk_idle_arg = (idle == 1 && cpus == 1);
		(void)PE_parse_boot_argn("hakios-smp", &hk_smp_arg, sizeof(hk_smp_arg));   /* v35 */
		(void)PE_parse_boot_argn("hakios-irqsample", &hk_irqs_arg, sizeof(hk_irqs_arg));   /* v35b */
		(void)PE_parse_boot_argn("hakios-diag-delay", &hk_diag_delay, sizeof(hk_diag_delay));   /* v35f */
	}
	if (hk_hold_s > 20) {
		hk_hold_s = 20;
	}
	if ((pa & 0xfff) || (bytes & 0xfff) || bytes < 0x1000 || bytes > 0x200000 || pa > ~0ULL - bytes) {
		return;
	}
	va = ml_io_map(pa, bytes);
	if (va == 0) {
		return;
	}
	hakios_prz_data = (volatile char *)(va + 12);
	hakios_prz_cap = (uint32_t)bytes - 12;
	hakios_prz_hdr = (volatile uint32_t *)va;
	{
		/* v18d: the keep region: 96 KiB before the cursor (UEFI log, Android's run-ID line), 128 KiB after it (early boot). */
		volatile uint32_t *h = hakios_prz_hdr;
		uint32_t cur = 0, pre = 0;
		if (h[0] == HAKIOS_PRZ_SIG && h[1] < hakios_prz_cap && h[2] <= hakios_prz_cap) {
			cur = h[1];
			pre = h[2] < 0x18000u ? h[2] : 0x18000u;
		}
		if (hakios_prz_cap > 0x40000u) {
			hk_keep_lo = (cur + hakios_prz_cap - pre) % hakios_prz_cap;
			hk_keep_hi = (cur + 0x20000u) % hakios_prz_cap;
			hk_keep_armed = 0;
			hk_keep_on = 1;
		}
	}
	area->prz_va = va;
	area->prz_bytes = bytes;
	area->prz_pa = pa;
	area->reset_seconds = hk_hold_s;
	area->finish = hakios_panic_finish;
	__builtin_arm_dsb(0xf);
	if (hk_test == 3) {
		hk_test = 0;
		hakios_prz_puts("\n[HAKIOS-XNU] test 3: a panic before the panic area is valid (the panic screen's own reset)\n");
		panic("HAKIOS test 3: an early panic");
	}
	area->magic = HAKIOS_PANIC_AREA_MAGIC;
	hakios_prz_puts("\n[HAKIOS-XNU] console -> ramoops zone ");
	hakios_prz_hex(pa);
	hakios_prz_puts(" + ");
	hakios_prz_hex(bytes);
	(void)seconds;
	hakios_prz_puts(", every end (STOP, stall, panic) returns to Android: hold hakios-hold s, then PSCI SYSTEM_RESET\n");
	hk_tk3 = hk_now();
	hk_nowdt = !wdt;
	hk_wdt = (volatile uint32_t *)ml_io_map(HK_TOPRGU, 0x1000);    /* 4 KiB, device memory; v10: always (the backstop) */
	hakios_prz_puts(hk_wdt == NULL ? "[HAKIOS-XNU] TOPRGU map failed\n" : wdt
	    ? "[HAKIOS-XNU] TOPRGU mapped: markers until K11, then only the 1 s pulse kick the watchdog\n"
	    : "[HAKIOS-XNU] TOPRGU mapped for the backstop only (hakios-wdt=0: never kicked)\n");
	if (screen) {
		hk_on = 1;      /* boot_progress_active(): XNU's video console stays silent, the screen log owns the panel */
		hk_copy(hk_prog[0].text, "HAKIOS " HK_VER " | left: progress | right: console | bottom: status | every end returns to Android", HK_COLS);
		hk_prog[0].colour = HK_YELLOW;
		{
			int k0a = hk_ring_recent("K0a DarwinEnter"), k0b = hk_ring_recent("K0b DarwinEnter");
			(void)hk_prog_store(k0a ? "K0a DarwinBoot: window, own code and green band cleaned to PoC (pmsg)"
			    : "K0a NOT in the pmsg ring (FD without the v9 hand-off fix?)", k0a ? HK_GREEN : HK_ORANGE, NULL);
			(void)hk_prog_store(k0b ? "K0b DarwinBoot: MMU off, ic iallu, branching to the kernel (pmsg)"
			    : "K0b NOT in the pmsg ring", k0b ? HK_GREEN : HK_ORANGE, NULL);
			hakios_prz_puts(k0a && k0b ? "[HAKIOS-XNU] K0a and K0b found in the ring\n" : "[HAKIOS-XNU] K0a/K0b missing in the ring tail\n");
		}
		(void)hk_prog_store("K1 kernel entry, MMU off: TOPRGU watchdog armed, 31 s (blue band)", HK_WHITE, NULL);
		(void)hk_prog_store("K2 boot CPU: MMU and caches on next (magenta band)", HK_WHITE, NULL);
		if (!wdt) {
			(void)hk_prog_store("B: WATCHDOG NOT KICKED since K1 (armed 31 s): expect a RESET ~31 s after K3 (status k3=)", HK_RED, NULL);
			hakios_prz_puts("[HAKIOS-XNU] B: hakios-wdt=0: TOPRGU is never kicked after K1; reset expected ~31 s after K3\n");
		}
	}
}

/* ---- UniXNU boot_progress hooks (osfmk/kern/boot_progress.h, the non-XNU_BOOT_PROGRESS branch) ---- */
int hakios_bp_active(void);
void hakios_bp_bind(uintptr_t base, unsigned w, unsigned h, unsigned rb, unsigned depth);
void hakios_bp_stage(const char *s);
void hakios_bp_irq(uint64_t pc);
void hakios_bp_user_fault(int kind, uint64_t pc, uint64_t esr, uint64_t far);
void hakios_bp_user_fault2(int kind, uint64_t pc, uint64_t lr, uint64_t sp, uint64_t x0, uint64_t x1, uint64_t x2, uint64_t esr, uint64_t far, uint64_t slide);
void hakios_bp_exit2(int pid, const char *name, int rv, unsigned ns, uint64_t code);
void hakios_bp_critical_exit(int pid, const char *what);
void hakios_bp_exit(int pid, const char *name, int rv);
void hakios_bp_process_stage(int pid, const char *name, const char *stage);

int
hakios_bp_active(void)
{
	return hk_on;
}

void
hakios_bp_bind(uintptr_t base, unsigned w, unsigned h, unsigned rb, unsigned depth)
{
	if (!hk_on || hk_frozen || base == 0 || depth != 32 || w < 640 || h < HK_TOP + 8 * HK_CH || rb < w * 4) {
		return;
	}
	if (!hk_lock()) {
		return;
	}
	if (__atomic_load_n(&hk_fb_owner, __ATOMIC_ACQUIRE) != 0) {   /* v43: the display owns the buffer: no re-attach */
		uint32_t n = __atomic_add_fetch(&hk_rebind_refused, 1, __ATOMIC_RELAXED);
		hk_unlock();
		if (n == 1) {
			hakios_prz_puts("[HAKIOS-XNU] screen: re-attach refused (the iOS display owns the framebuffer)\n");
		}
		return;
	}
	hk_fb = (volatile uint8_t *)base;
	hk_w = w;
	hk_h = h;
	hk_rb = rb;
	hk_rows = (h - HK_TOP - HK_CH - 16) / HK_CH;
	if (hk_rows > HK_ROWS) {
		hk_rows = HK_ROWS;
	}
	hk_cols = (w / 2 - 32) / HK_CW;
	if (hk_cols > HK_COLS) {
		hk_cols = HK_COLS;
	}
	hk_scols = (w - 32) / HK_CW;
	if (hk_scols > HK_SCOLS) {
		hk_scols = HK_SCOLS;
	}
	if (hk_prog_next >= hk_rows) {
		hk_prog_next = 1;
	}
	if (hk_prog_last >= hk_rows) {
		hk_prog_last = 0;
	}
	if (hk_cons_next >= hk_rows) {
		hk_cons_next = 0;
	}
	if (!hk_cleared) {
		/* Clear the menu below the bands. */
		hk_fill(0, HK_TOP - 12, w, h - HK_TOP + 12, HK_BLACK);
		hk_cleared = 1;
	}
	hk_repaint();
	hk_unlock();
	hakios_prz_puts("[HAKIOS-XNU] screen log on the framebuffer mapping ");
	hakios_prz_hex(base);
	hakios_prz_puts("\n");
}

void
hakios_bp_stage(const char *s)
{
	char line[HK_COLS + 1];
	hk_copy(hk_stage, s, HK_COLS);
	hakios_prz_puts("[HAKIOS-XNU] stage: ");
	hakios_prz_puts(s);
	hakios_prz_putc('\n');
	line[0] = 0;
	hk_cat(line, HK_COLS, "stage: ");
	hk_cat(line, HK_COLS, s);
	hk_prog_add(line, HK_CYAN, "stage");
	if (hk_fb != NULL && !hk_frozen && hk_lock()) {
		hk_status_draw();
		hk_unlock();
	}
}

/* v8: called by cpu_idle right before WFI (interrupts masked). The first call draws its line before the WFI. */
void hakios_before_wfi(void);

int hakios_idle_uniproc(void);

/* v11w: cpu_idle asks this when SIGPdisabled is still set: nonzero = idle (WFI) anyway (hakios-idle=1 and cpus=1). */
int
hakios_idle_uniproc(void)
{
	return hk_idle_arg != 0;
}

void
hakios_before_wfi(void)
{
	uint32_t c = hk_core();   /* v35 */
	uint64_t t0 = hk_now();   /* v11w */

	hk_wfi_t0c[c] = t0;
	hk_wfisc[c]++;
	if (hk_smp_arg == 1) {   /* v39: the core side of the cross-core CNTVCT check (own slots only, interrupts masked) */
		uint64_t s1 = __atomic_load_n(&hk_xc_seq, __ATOMIC_ACQUIRE), v;   /* v40: sequence lock, even = (T, R) complete */
		if (s1 != 0 && (s1 & 1) == 0 && s1 != hk_xc_seen[c]) {
			uint64_t tp = __atomic_load_n(&hk_xc_t, __ATOMIC_RELAXED), rp = __atomic_load_n(&hk_xc_r, __ATOMIC_RELAXED);
			__atomic_thread_fence(__ATOMIC_ACQUIRE);
			if (__atomic_load_n(&hk_xc_seq, __ATOMIC_RELAXED) == s1) {   /* not rewritten meanwhile */
				hk_xc_seen[c] = s1;
				if ((uint32_t)rp == c) {
					hk_xc_self[c]++;                  /* the pulse ran on this core: no cross-core information */
				} else {
					v = hk_vct_read();
					int64_t d = (int64_t)(v - tp);
					if (d <= -HK_XC_SANE || d >= HK_XC_SANE) {
						hk_xc_lag_jump[c]++;
						hk_xc_lag_jump_last[c] = d;
					} else {
						if (hk_xc_n[c] == 0 || d < hk_xc_lag_min[c]) {
							hk_xc_lag_min[c] = d;
						}
						hk_xc_n[c]++;
					}
				}
			}
		}
		v = hk_vct_read();
		if (hk_vct_last[c] != 0) {
			int64_t step = (int64_t)(v - hk_vct_last[c]);   /* v40: signed */
			if (step < 0) {
				hk_vct_back[c]++;
				if (step < hk_vct_back_max[c]) {
					hk_vct_back_max[c] = step;          /* the most negative step */
				}
			} else if (step >= HK_XC_SANE) {
				hk_vct_fwd[c]++;
			}
		}
		hk_vct_last[c] = v;
		__atomic_store_n(&hk_xc_core_t[c], v, __ATOMIC_RELEASE);
		hk_xc_publish(c);   /* v41: the report reads this snapshot only */
	}
	if (hk_core_first[c] == 0) {   /* v35: this core's first idle */
		uint64_t el, vct, pct;
		__asm__ volatile ("mrs %0, CurrentEL" : "=r"(el));
		__asm__ volatile ("isb\n\tmrs %0, cntvct_el0\n\tmrs %1, cntpct_el0" : "=r"(vct), "=r"(pct) :: "memory");
		hk_core_el[c] = (uint32_t)((el >> 2) & 3);
		hk_core_cntoff[c] = (int64_t)(vct - pct);
		hk_core_mpidr[c] = (uint32_t)__builtin_arm_rsr64("MPIDR_EL1");
		__atomic_store_n(&hk_core_first[c], t0, __ATOMIC_RELEASE);
	}
	if (hk_wfi_first == 0) {
		hk_wfi_first = t0;
	}
	if (__atomic_fetch_add(&hk_wfis, 1, __ATOMIC_RELAXED) == 0) {
		char line[HK_COLS + 1];
		line[0] = 0;
		hk_cat(line, HK_COLS, "FIRST WFI now: k3=");
		hk_cat_dec(line, HK_COLS, hk_tk3 ? (hk_now() - hk_tk3) / hk_hz() : 0);
		hk_cat(line, HK_COLS, " s. If the screen dies here, WFI is the cause");
		hakios_prz_puts("[HAKIOS-XNU] ");
		hakios_prz_puts(line);
		hakios_prz_putc('\n');
		hk_prog_add(line, HK_ORANGE, NULL);
		if (hk_fb != NULL && !hk_frozen && hk_lock()) {
			hk_status_draw();
			hk_unlock();
		}
		__builtin_arm_dsb(0xf);
	}
}

/* v11w: called by cpu_idle right after its WFI (interrupts still masked). */
void hakios_after_wfi(void);

void
hakios_after_wfi(void)
{
	uint64_t now = hk_now();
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
		hk_cat(line, HK_COLS, " us (woken by an interrupt)");
		hakios_prz_puts("[HAKIOS-XNU] ");
		hakios_prz_puts(line);
		hakios_prz_putc('\n');
		hk_prog_add(line, HK_GREEN, NULL);
		if (hk_fb != NULL && !hk_frozen && hk_lock()) {
			hk_status_draw();
			hk_unlock();
		}
		__builtin_arm_dsb(0xf);
	}
}

static void hk_irq_sample(uint64_t pc);   /* v35b, in the pulse block */

void
hakios_bp_irq(uint64_t pc)
{
	__atomic_fetch_add(&hk_irqs, 1, __ATOMIC_RELAXED);   /* v35: every core */
	hk_irq_pc = pc;
	if (hk_irqs_arg == 1 && hk_t0 != 0 && hk_diag_started) {   /* v35b; v35f: only after the diagnostics start */
		hk_irq_sample(pc);
	}
}

void
hakios_bp_user_fault(int kind, uint64_t pc, uint64_t esr, uint64_t far)
{
	char line[HK_COLS + 1];
	line[0] = 0;
	hk_cat(line, HK_COLS, kind ? "EL0 abort pc=" : "EL0 breakpoint pc=");
	hk_cat_hex(line, HK_COLS, pc);
	hk_cat(line, HK_COLS, " esr=");
	hk_cat_hex(line, HK_COLS, esr);
	if (kind) {
		hk_cat(line, HK_COLS, " far=");
		hk_cat_hex(line, HK_COLS, far);
	}
	hakios_prz_puts("[HAKIOS-XNU] ");
	hakios_prz_puts(line);
	hakios_prz_putc('\n');
	hk_prog_add(line, HK_RED, NULL);
}

void
hakios_bp_critical_exit(int pid, const char *what)
{
	char line[HK_COLS + 1];
	line[0] = 0;
	hk_cat(line, HK_COLS, "critical exit pid ");
	hk_cat_dec(line, HK_COLS, (uint64_t)(uint32_t)pid);
	hk_cat(line, HK_COLS, ": ");
	hk_cat(line, HK_COLS, what);
	hakios_prz_puts("[HAKIOS-XNU] ");
	hakios_prz_puts(line);
	hakios_prz_putc('\n');
	hk_prog_add(line, HK_RED, NULL);
}

void
hakios_bp_exit(int pid, const char *name, int rv)
{
	char line[HK_COLS + 1];
	line[0] = 0;
	hk_cat(line, HK_COLS, "exit pid ");
	hk_cat_dec(line, HK_COLS, (uint64_t)(uint32_t)pid);
	hk_cat(line, HK_COLS, " ");
	hk_cat(line, HK_COLS, name);
	hk_cat(line, HK_COLS, " rv=");
	hk_cat_hex(line, HK_COLS, (uint64_t)(uint32_t)rv);
	hk_prog_add(line, HK_ORANGE, "exit");
}

/* v19 (gen19.py): crash visibility, after billyham07/UniXNU-tb375fc cc4da0e package/Tb375fcDiagGlue.c (BSD-2-Clause-Patent). */
extern int proc_selfpid(void);
extern void proc_selfname(char *buf, int size);
static uint32_t hk_ufault_lines;
static uint32_t hk_jetsam_exits, hk_exec_count, hk_exec_lines;   /* v20 (gen20.py) */

void
hakios_bp_user_fault2(int kind, uint64_t pc, uint64_t lr, uint64_t sp, uint64_t x0, uint64_t x1, uint64_t x2, uint64_t esr,
    uint64_t far, uint64_t slide)
{
	char line[320], name[24];
	if (__atomic_fetch_add(&hk_ufault_lines, 1, __ATOMIC_RELAXED) >= 400) {
		hakios_bp_user_fault(kind, pc, esr, far);   /* the short form, which collapses */
		return;
	}
	name[0] = 0;
	proc_selfname(name, sizeof(name));
	line[0] = 0;
	hk_cat(line, sizeof(line) - 1, kind ? "EL0 abort pid=" : "EL0 brk pid=");
	hk_cat_dec(line, sizeof(line) - 1, (uint64_t)(uint32_t)proc_selfpid());
	hk_cat(line, sizeof(line) - 1, " ");
	hk_cat(line, sizeof(line) - 1, name);
	hk_cat(line, sizeof(line) - 1, " pc=");
	hk_cat_hex(line, sizeof(line) - 1, pc);
	hk_cat(line, sizeof(line) - 1, " lr=");
	hk_cat_hex(line, sizeof(line) - 1, lr);
	hk_cat(line, sizeof(line) - 1, " sp=");
	hk_cat_hex(line, sizeof(line) - 1, sp);
	hk_cat(line, sizeof(line) - 1, " x0=");
	hk_cat_hex(line, sizeof(line) - 1, x0);
	hk_cat(line, sizeof(line) - 1, " x1=");
	hk_cat_hex(line, sizeof(line) - 1, x1);
	hk_cat(line, sizeof(line) - 1, " x2=");
	hk_cat_hex(line, sizeof(line) - 1, x2);
	hk_cat(line, sizeof(line) - 1, " esr=");
	hk_cat_hex(line, sizeof(line) - 1, esr);
	if (kind) {
		hk_cat(line, sizeof(line) - 1, " far=");
		hk_cat_hex(line, sizeof(line) - 1, far);
	}
	hk_cat(line, sizeof(line) - 1, " slide=");
	hk_cat_hex(line, sizeof(line) - 1, slide);
	hakios_prz_puts("[HAKIOS-XNU] ");
	hakios_prz_puts(line);
	hakios_prz_putc('\n');
	line[HK_COLS] = 0;
	hk_prog_add(line, HK_RED, NULL);
}

void
hakios_bp_exit2(int pid, const char *name, int rv, unsigned ns, uint64_t code)
{
	if (ns == 1) {
		__atomic_fetch_add(&hk_jetsam_exits, 1, __ATOMIC_RELAXED);   /* v20: OS_REASON_JETSAM */
	}
	if (rv != 0 || ns != 0) {
		char line[200];
		line[0] = 0;
		hk_cat(line, sizeof(line) - 1, "exit pid=");
		hk_cat_dec(line, sizeof(line) - 1, (uint64_t)(uint32_t)pid);
		hk_cat(line, sizeof(line) - 1, " ");
		hk_cat(line, sizeof(line) - 1, name ? name : "?");
		hk_cat(line, sizeof(line) - 1, " rv=");
		hk_cat_hex(line, sizeof(line) - 1, (uint64_t)(uint32_t)rv);
		hk_cat(line, sizeof(line) - 1, " reason=");
		hk_cat_dec(line, sizeof(line) - 1, ns);
		hk_cat(line, sizeof(line) - 1, "/");
		hk_cat_hex(line, sizeof(line) - 1, code);
		hakios_prz_puts("[HAKIOS-XNU] ");
		hakios_prz_puts(line);
		hakios_prz_putc('\n');
	}
	hakios_bp_exit(pid, name, rv);
}

/* v19: the launch policy default. The display archive (kits/tb375fc/BootWatchdogPolicy.c, UniXNU-sirius ac0c900) defines the
 * strong sheng_boot_watchdog_policy; without that archive this weak one does nothing. kern_exec.c calls it after the Data mount
 * (gen19.py). XNU_NATIVE_LEGACY_DISPLAY is only defined for bsd_init.o and IOUserClient.cpo, hence a weak default. */
__attribute__((weak)) int sheng_boot_watchdog_policy(void *process, uint64_t scratch);
__attribute__((weak)) int
sheng_boot_watchdog_policy(void *process, uint64_t scratch)
{
	(void)process;
	(void)scratch;
	return 0;
}

/* v19: the iOS display (kits/tb375fc/LegacyDisplayStubs.c boot_progress_prepare_scanout) takes the framebuffer; the screen log
 * stops drawing so it does not overwrite iOS frames. The ring log continues. hakios-screen-yield=0 keeps the screen log. */
void hakios_screen_yield(void);
uint32_t hakios_screen_owner(void);
void hakios_request_stop(const char *reason);

/* v43: the owner as the display sees it, read once after its first prepare_scanout (from then on a 2 is not upgraded). */
uint32_t
hakios_screen_owner(void)
{
	__atomic_store_n(&hk_fb_owner_read, 1, __ATOMIC_RELEASE);
	return __atomic_load_n(&hk_fb_owner, __ATOMIC_ACQUIRE);
}

/* v43: the first request wins; the pulse ends the run with it at its next tick (the existing STOP: hold, PSCI SYSTEM_RESET). */
void
hakios_request_stop(const char *reason)
{
	const char *none = NULL;
	if (__atomic_compare_exchange_n(&hk_stop_request, &none, reason, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE)) {
		hakios_prz_puts("[HAKIOS-XNU] STOP requested: ");
		hakios_prz_puts(reason);
		hakios_prz_puts("\n");
	}
}

void
hakios_screen_yield(void)
{
	uint32_t yield = 1;
	(void)PE_parse_boot_argn("hakios-screen-yield", &yield, sizeof(yield));
	if (yield == 0) {
		return;                     /* the screen log keeps the buffer: owner stays 0 (the display then uses no WC path) */
	}
	if (__atomic_load_n(&hk_fb_owner, __ATOMIC_ACQUIRE) == 1) {
		return;                     /* v43: handed over already (prepare_scanout runs before every frame) */
	}
	if (hk_fb != NULL) {
		hakios_prz_puts("[HAKIOS-XNU] screen: the GOP framebuffer is handed to the iOS display (screen log stops; ring log continues)\n");
	}
	{
		/* v35 review fix 1: under hk_lock (every draw outside an exit holds it), waiting at most 50 ms; an exit keeps hk_busy for
		 * good, and its own drawing reads hk_fb once per hk_fill/hk_text, so storing NULL without the lock is then still safe.
		 * v43: the owner is recorded with the release: 1 under the lock, 2 when the lock was not had in 50 ms (2 becomes 1 at a
		 * later call only while the display has not read the owner yet). */
		uint64_t t0 = hk_now(), lim = hk_hz() / 20;
		int locked;
		while (!(locked = hk_lock()) && hk_now() - t0 < lim) {
		}
		__atomic_store_n(&hk_fb, (volatile uint8_t *)NULL, __ATOMIC_RELEASE);
		if (locked) {
			if (!__atomic_load_n(&hk_fb_owner_read, __ATOMIC_ACQUIRE) || hk_fb_owner == 0) {
				__atomic_store_n(&hk_fb_owner, 1, __ATOMIC_RELEASE);
			}
			hk_unlock();
		} else if (__atomic_load_n(&hk_fb_owner, __ATOMIC_ACQUIRE) == 0) {
			__atomic_store_n(&hk_fb_owner, 2, __ATOMIC_RELEASE);
			hakios_prz_puts("[HAKIOS-XNU] screen: hand-over without the screen lock in 50 ms (the display keeps its uncached path)\n");
		}
	}
}

void
hakios_bp_process_stage(int pid, const char *name, const char *stage)
{
	char line[HK_COLS + 1];
	int refused = 0;
	for (const char *p = stage; p && *p; p++) {
		if (hk_starts(p, "REFUSED")) {
			refused = 1;
		}
	}
	line[0] = 0;
	hk_cat(line, HK_COLS, "exec pid ");
	hk_cat_dec(line, HK_COLS, (uint64_t)(uint32_t)pid);
	hk_cat(line, HK_COLS, " ");
	hk_cat(line, HK_COLS, name);
	hk_cat(line, HK_COLS, ": ");
	hk_cat(line, HK_COLS, stage);
	if (refused) {
		hakios_prz_puts("[HAKIOS-XNU] ");
		hakios_prz_puts(line);
		hakios_prz_putc('\n');
	} else if (stage && hk_starts(stage, "exec process signature accepted")) {
		/* v20 (gen20.py): every accepted image into the ring (budget 1000) */
		__atomic_fetch_add(&hk_exec_count, 1, __ATOMIC_RELAXED);
		if (__atomic_fetch_add(&hk_exec_lines, 1, __ATOMIC_RELAXED) < 1000) {
			char el[96];
			el[0] = 0;
			hk_cat(el, sizeof(el) - 1, "exec pid=");
			hk_cat_dec(el, sizeof(el) - 1, (uint64_t)(uint32_t)pid);
			hk_cat(el, sizeof(el) - 1, " ");
			hk_cat(el, sizeof(el) - 1, name ? name : "?");
			hakios_prz_puts("[HAKIOS-XNU] ");
			hakios_prz_puts(el);
			hakios_prz_putc('\n');
		}
	}
	hk_prog_add(line, refused ? HK_RED : HK_GREEN, refused ? NULL : "exec");
}

/* v20 (gen20.py): the kernel's VM and jetsam counters for the "mem:" line (4 KiB pages; unlocked snapshot). */
extern unsigned int vm_page_free_count, vm_page_active_count, vm_page_inactive_count, vm_page_wire_count;
/* v21 (gen21.py): the span XNU manages (arm_vm_init.c gPhysBase, max_mem; vm_resident.c vm_page_pages). */
extern unsigned long gPhysBase;
extern uint32_t vm_page_pages;
extern unsigned int memorystatus_available_pages, memorystatus_available_pages_critical;
extern uint32_t c_segment_pages_compressed;

/* ---- the 1 s pulse (thread call, started just before K11): status line, watchdog kick, stall / limit stop ---- */
#include <kern/thread_call.h>
#include <kern/clock.h>
void hakios_pulse_start(void);
static thread_call_t hk_pulse_call;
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
	(void)screen;   /* v35f: the K-smp lines no longer draw on the screen log (ring only) */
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
				uint64_t cf = __atomic_load_n(&hk_core_first[c], __ATOMIC_RELAXED);
				uint64_t span = (cf != 0 && cf < now) ? now - cf : 0;   /* v35g: no unsigned wrap */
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

/* ---- v35b (gen35b.py): the GIC at the ADT's address, and the IRQ-entry sampler (neither can be starved by a thread) ---- */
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
	hk_gicr = (volatile uint32_t *)ml_io_map(hk_gicr_pa, 0x40000);   /* v35h: frames 0 and 1 (the cores of cpus=2) */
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

/* ---- v35c (gen35c.py): the end of each IRQ (sleh_irq, after the handler), hakios-irqsample=1; reads only ---- */
void hakios_bp_irq_exit(void);
static uint32_t hk_irqx_n;
static uint64_t hk_irqx_next[8];

void
hakios_bp_irq_exit(void)
{
	char l[232];
	uint32_t c;
	uint64_t now, hz, sre, rpr = ~0ULL, hppir = ~0ULL, ctl, cval, vct, tok;

	if (hk_irqs_arg != 1 || hk_t0 == 0 || !hk_diag_started) {   /* v35f */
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
	__asm__ volatile ("isb\n\tmrs %0, cntvct_el0" : "=r"(vct) :: "memory");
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

/* ---- v35h (gen35h.py): IPI diagnostics (ArmCpu records, GICR frames 0/1, a Group 1 self-SGI probe per core) ---- */
extern volatile uint64_t armcpu_last_ipi;
extern volatile uint32_t armcpu_last_ipi_core, armcpu_spi_ipi_base, armcpu_spi_ipi_cfg[8];
extern volatile uint64_t armcpu_spi_ipi_router[8];
static uint8_t hk_sgi_probed[8];
extern volatile uint64_t armcpu_sgi_other[16], armcpu_sgi0_first_t[8];   /* v35i: board ArmCpu */
extern volatile uint32_t armcpu_sgi_other_last;
static uint64_t hk_sgi_probe_t[8];   /* v35i: CNTVCT at the probe's SGI 0 write, per core */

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

/* v35i (gen35i.py): thread context (the pulse); IRQs masked inside. SGI 0 only (ArmCpu takes a late one as an IPI), to this core
 * with ICC_SGI1R_EL1 (never ICC_SGI0R); measures how long until the SGI shows (HPPIR1 or the GICR ISPENDR0 bit), up to 1 ms. */

static void
hk_sgi_probe(void)
{
	char l[232];
	uint64_t daif, mpidr, sre, h = 1023, v = 1023, ta, tb, tw = 0, seen_t = 0, wt, rt, sgi;
	uint32_t c, how = 0;   /* 0 not seen in 1 ms, 1 HPPIR1 (taken here), 2 GICR pending only */
	volatile uint32_t *r;

	__asm__ volatile ("mrs %0, daif\n\tmsr daifset, #3\n\tisb" : "=r"(daif) :: "memory");   /* first: no migration from here on */
	mpidr = __builtin_arm_rsr64("MPIDR_EL1");
	c = hk_core();
	__asm__ volatile ("mrs %0, icc_sre_el1" : "=r"(sre));
	if (hk_sgi_probed[c] || (sre & 1) == 0 || (mpidr & 0xff) >= 16) {
		__asm__ volatile ("msr daif, %0\n\tisb" :: "r"(daif) : "memory");
		return;
	}
	hk_sgi_probed[c] = 1;
	r = hk_gicr_frame_of(mpidr);
	sgi = ((mpidr & 0xff00000000ULL) << 16) | ((mpidr & 0xff0000) << 16) | ((mpidr & 0xff00) << 8) | (1ULL << (mpidr & 0xff));
	__asm__ volatile ("dsb ishst\n\tisb\n\tmrs %0, cntvct_el0\n\tisb" : "=r"(ta) :: "memory");
	__asm__ volatile ("msr icc_sgi1r_el1, %1\n\tisb\n\tmrs %0, cntvct_el0" : "=r"(tb) : "r"(sgi) : "memory");
	wt = tb - ta;
	hk_sgi_probe_t[c] = ta;
	for (;;) {
		__asm__ volatile ("isb\n\tmrs %0, cntvct_el0" : "=r"(tw) :: "memory");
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
			__asm__ volatile ("msr icc_eoir1_el1, %0\n\tisb" :: "r"(v) : "memory");
		}
	}
	__asm__ volatile ("isb\n\tmrs %0, cntvct_el0\n\tisb\n\tmrs %1, icc_pmr_el1\n\tisb\n\tmrs %2, cntvct_el0" : "=r"(ta), "=r"(h), "=r"(tb) :: "memory");
	rt = tb - ta;
	__asm__ volatile ("msr daif, %0\n\tisb" :: "r"(daif) : "memory");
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

/* v40 (gen40.py): the pulse side of the cross-core check, interrupts masked (one core R throughout, the only writer of (T, R)):
 * "lead" for every other core, then (T, R) under the sequence lock for the other cores to consume. */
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
		p = hk_vct_read();
		int64_t d = (int64_t)(p - ct);
		if (d <= -HK_XC_SANE || d >= HK_XC_SANE) {
			hk_xc_lead_jump[c]++;
			hk_xc_lead_jump_last[c] = d;
			continue;
		}
		if (hk_xc_m[c] == 0 || d < hk_xc_lead_min[c]) {
			hk_xc_lead_min[c] = d;
		}
		hk_xc_m[c]++;
	}
	{
		uint64_t s = __atomic_load_n(&hk_xc_seq, __ATOMIC_RELAXED);
		__atomic_store_n(&hk_xc_seq, s + 1, __ATOMIC_RELAXED);   /* odd: writing */
		__atomic_thread_fence(__ATOMIC_RELEASE);
		__atomic_store_n(&hk_xc_t, hk_vct_read(), __ATOMIC_RELAXED);
		__atomic_store_n(&hk_xc_r, (uint64_t)r, __ATOMIC_RELAXED);
		__atomic_store_n(&hk_xc_seq, s + 2, __ATOMIC_RELEASE);   /* even: complete */
	}
	ml_set_interrupts_enabled(ie);
}

static void
hk_xc_report(uint32_t n)
{
	char l[232];

	l[0] = 0;
	hk_cat(l, sizeof(l) - 1, "K-xc: CNTVCT vs the pulse core, ticks, |d| < 2^30 only (>= 0: no skew detected within the delivery delay); pulse cores mask ");
	hk_cat_dec(l, sizeof(l) - 1, hk_xc_ref_mask);
	hakios_prz_puts("[HAKIOS-XNU] ");
	hakios_prz_puts(l);
	hakios_prz_putc('\n');
	for (uint32_t c = 0; c < n; c++) {
		struct hk_xc_idle s;
		int ok = hk_xc_snapshot(c, &s);   /* v41: one consistent copy of core c's idle-side statistics */
		l[0] = 0;
		hk_cat(l, sizeof(l) - 1, "K-xc: c");
		hk_cat_dec(l, sizeof(l) - 1, c);
		if (!ok) {
			hk_cat(l, sizeof(l) - 1, " idle snapshot busy");
		} else {
			hk_cat(l, sizeof(l) - 1, " lag ");
			hk_cat_sdec(l, sizeof(l) - 1, s.n ? s.lag_min : 0);
			hk_cat(l, sizeof(l) - 1, " n");
			hk_cat_dec(l, sizeof(l) - 1, s.n);
			hk_cat(l, sizeof(l) - 1, "+self");
			hk_cat_dec(l, sizeof(l) - 1, s.self);
			hk_cat(l, sizeof(l) - 1, " jump");
			hk_cat_dec(l, sizeof(l) - 1, s.jump);
			if (s.jump != 0) {
				hk_cat(l, sizeof(l) - 1, "(");
				hk_cat_sdec(l, sizeof(l) - 1, s.jump_last);
				hk_cat(l, sizeof(l) - 1, ")");
			}
		}
		hk_cat(l, sizeof(l) - 1, "; lead ");
		hk_cat_sdec(l, sizeof(l) - 1, hk_xc_m[c] ? hk_xc_lead_min[c] : 0);
		hk_cat(l, sizeof(l) - 1, " n");
		hk_cat_dec(l, sizeof(l) - 1, hk_xc_m[c]);
		hk_cat(l, sizeof(l) - 1, " jump");
		hk_cat_dec(l, sizeof(l) - 1, hk_xc_lead_jump[c]);
		if (hk_xc_lead_jump[c] != 0) {
			hk_cat(l, sizeof(l) - 1, "(");
			hk_cat_sdec(l, sizeof(l) - 1, hk_xc_lead_jump_last[c]);
			hk_cat(l, sizeof(l) - 1, ")");
		}
		if (ok) {
			hk_cat(l, sizeof(l) - 1, "; back ");
			hk_cat_dec(l, sizeof(l) - 1, s.back);
			if (s.back != 0) {
				hk_cat(l, sizeof(l) - 1, "(");
				hk_cat_sdec(l, sizeof(l) - 1, s.back_max);
				hk_cat(l, sizeof(l) - 1, ")");
			}
			hk_cat(l, sizeof(l) - 1, " fwd ");
			hk_cat_dec(l, sizeof(l) - 1, s.fwd);
		}
		hakios_prz_puts("[HAKIOS-XNU] ");
		hakios_prz_puts(l);
		hakios_prz_putc('\n');
	}
}

/* v35c review 1+3 (gen35c.py): the thread-context view from the pulse (it still runs when IRQs no longer arrive). Reads only. */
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
	__asm__ volatile ("isb\n\tmrs %0, cntvct_el0" : "=r"(vct) :: "memory");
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
		/* v35: an exit is running on some core (it holds with its interrupts masked and resets by itself; the backstop is armed).
		 * With several CPUs this pulse may run on another core meanwhile: no second exit, no kick, not re-armed. */
		return;
	}
	hk_pulses++;
	if ((hk_pulses % 10) == 0) {      /* v18d: a collapsed repeat count is written at least every 10 s */
		hakios_prz_flush_repeats();
	}
	if (hk_wfi_first != 0 && (hk_pulses % 10) == 0) {   /* v11w: the idle figures into the ring every 10 s */
		char line[HK_COLS + 1];
		uint64_t wf = __atomic_load_n(&hk_wfi_first, __ATOMIC_RELAXED);
		uint64_t span = wf < now ? now - wf : 0;   /* v35g: no unsigned wrap */
		line[0] = 0;
		hk_cat(line, HK_COLS, "idle: wfi=");
		hk_cat_dec(line, HK_COLS, hk_wfis);
		hk_cat(line, HK_COLS, " idle=");
		hk_cat_dec(line, HK_COLS, hk_idle_pct(span));   /* v35 */
		hk_cat(line, HK_COLS, "% irq=");
		hk_cat_dec(line, HK_COLS, hk_irqs);
		hk_cat(line, HK_COLS, " pulse=");
		hk_cat_dec(line, HK_COLS, hk_pulses);
		hakios_prz_puts("[HAKIOS-XNU] ");
		hakios_prz_puts(line);
		hakios_prz_putc('\n');
	}
	if (hk_pulses == 10) {            /* v21 (gen21.py): the managed span, once */
		char sl[160];
		sl[0] = 0;
		hk_cat(sl, sizeof(sl) - 1, "mem: span phys=");
		hk_cat_hex(sl, sizeof(sl) - 1, (uint64_t)gPhysBase);
		hk_cat(sl, sizeof(sl) - 1, " max_mem=");
		hk_cat_hex(sl, sizeof(sl) - 1, (uint64_t)max_mem);
		hk_cat(sl, sizeof(sl) - 1, " pages=");
		hk_cat_dec(sl, sizeof(sl) - 1, vm_page_pages);
		hk_cat(sl, sizeof(sl) - 1, " (4 KiB)");
		hakios_prz_puts("[HAKIOS-XNU] ");
		hakios_prz_puts(sl);
		hakios_prz_putc('\n');
	}
	if ((hk_pulses % 10) == 0) {      /* v20 (gen20.py): memory figures every 10 s, 4 KiB pages */
		char ml[200];
		ml[0] = 0;
		hk_cat(ml, sizeof(ml) - 1, "mem: t=");
		hk_cat_dec(ml, sizeof(ml) - 1, hk_pulses);
		hk_cat(ml, sizeof(ml) - 1, "s free=");
		hk_cat_dec(ml, sizeof(ml) - 1, vm_page_free_count);
		hk_cat(ml, sizeof(ml) - 1, " active=");
		hk_cat_dec(ml, sizeof(ml) - 1, vm_page_active_count);
		hk_cat(ml, sizeof(ml) - 1, " inactive=");
		hk_cat_dec(ml, sizeof(ml) - 1, vm_page_inactive_count);
		hk_cat(ml, sizeof(ml) - 1, " wire=");
		hk_cat_dec(ml, sizeof(ml) - 1, vm_page_wire_count);
		hk_cat(ml, sizeof(ml) - 1, " avail=");
		hk_cat_dec(ml, sizeof(ml) - 1, memorystatus_available_pages);
		hk_cat(ml, sizeof(ml) - 1, " crit=");
		hk_cat_dec(ml, sizeof(ml) - 1, memorystatus_available_pages_critical);
		hk_cat(ml, sizeof(ml) - 1, " compressed=");
		hk_cat_dec(ml, sizeof(ml) - 1, c_segment_pages_compressed);
		hk_cat(ml, sizeof(ml) - 1, " jetsam=");
		hk_cat_dec(ml, sizeof(ml) - 1, hk_jetsam_exits);
		hk_cat(ml, sizeof(ml) - 1, " execs=");
		hk_cat_dec(ml, sizeof(ml) - 1, hk_exec_count);
		hakios_prz_puts("[HAKIOS-XNU] ");
		hakios_prz_puts(ml);
		hakios_prz_putc('\n');
	}
	if ((hk_irqs_arg == 1 || hk_smp_arg == 1) && !hk_diag_started && now - hk_t0 >= (uint64_t)hk_diag_delay * hz) {   /* v35f */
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
		{
			static uint8_t hk_ipi_step7_done, hk_ipi_base_done;   /* v35i */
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
			if (once || hk_pulses <= 3 || (hk_pulses % 60) == 0) {   /* v36b: every 60 pulses (was 10) */
				hk_ipi_report();
			}
			hk_out_exit(itok);
		}
		{   /* v39: the cross-core CNTVCT check, every pulse; its report every 10 s */
			uint32_t xn = ml_get_cpu_count() > 8 ? 8 : ml_get_cpu_count();
			hk_xc_pulse(xn);
			if ((hk_pulses % 10) == 0) {
				uint64_t xtok = hk_out_enter();
				hk_xc_report(xn);
				hk_out_exit(xtok);
			}
		}
		if (hk_irqs_arg == 1) {             /* v36 (gen36.py): the self-SGI probe only with hakios-irqsample=1 */
			hk_sgi_probe();                  /* v35h: once per core (masks IRQs itself, writes the ring after) */
		}
	}
	if (hk_irqs_arg == 1 && hk_diag_started && (hk_pulses <= 30 || (hk_pulses % 10) == 0)) {   /* v35c review 1; v35f gate */
		uint64_t tok = hk_out_enter();
		hk_pulse_irqstate();
		hk_out_exit(tok);
	}
	/* v10: every deadline is checked BEFORE the kick, so a stop never buys itself another 31 s. */
	if (hk_test_reset != 0 && hk_tk3 != 0 && (now - hk_tk3) >= (uint64_t)hk_test_reset * hz) {
		hk_reason[0] = 0;
		hk_cat(hk_reason, HK_COLS, "C: PSCI reset test at k3=");
		hk_cat_dec(hk_reason, HK_COLS, (now - hk_tk3) / hz);
		hk_cat(hk_reason, HK_COLS, " s");
		hk_exit(hk_reason);
	}
	if ((hk_test == 1 || hk_test == 2) && now - hk_t0 > 10 * hz) {
		hk_test = hk_test == 2 ? 5 : 0;         /* 5: the panic handler panics again (test 2) */
		panic("HAKIOS test %u: a panic from the pulse, 10 s after K11", hk_test == 5 ? 2 : 1);
	}
	{
		/* v35g (gen35g.py, reviewer): hk_last_progress may be newer than `now` (a line written during this pulse, e.g. K-smp's
		 * hk_prog_add); the unsigned difference then wrapped and faked a stall. Read it once; count only an older stamp. */
		uint64_t last = __atomic_load_n(&hk_last_progress, __ATOMIC_RELAXED);
		if (hk_stall_s != 0 && last < now && now - last > (uint64_t)hk_stall_s * hz) {
			hk_reason[0] = 0;
			hk_cat(hk_reason, HK_COLS, "no new log line for ");
			hk_cat_dec(hk_reason, HK_COLS, hk_stall_s);
			hk_cat(hk_reason, HK_COLS, " s (stall; last line ");
			hk_cat_dec(hk_reason, HK_COLS, (now - last) / hz);
			hk_cat(hk_reason, HK_COLS, " s ago); the kernel was still scheduling");
			hk_exit(hk_reason);
		}
	}
	{
		const char *req = __atomic_load_n(&hk_stop_request, __ATOMIC_ACQUIRE);   /* v43 (gen43.py) */
		if (req != NULL) {
			hk_reason[0] = 0;
			hk_cat(hk_reason, HK_COLS, "requested: ");
			hk_cat(hk_reason, HK_COLS, req);
			hk_exit(hk_reason);
		}
	}
	if (hk_limit_s != 0 && now - hk_t0 > (uint64_t)hk_limit_s * hz) {
		hk_reason[0] = 0;
		hk_cat(hk_reason, HK_COLS, "observation limit, ");
		hk_cat_dec(hk_reason, HK_COLS, hk_limit_s);
		hk_cat(hk_reason, HK_COLS, " s after the pulse start (K11)");
		hk_exit(hk_reason);
	}
	hk_kick();
	if (hk_fb != NULL && hk_lock()) {
		hk_status_draw();
		__builtin_arm_dsb(0xf);
		hk_unlock();
	}
	clock_interval_to_deadline(1, NSEC_PER_SEC, &deadline);
	thread_call_enter_delayed(hk_pulse_call, deadline);
}

/* ==== HAKIOS-UFS-PROBE BEGIN (v13: read-only; no SCSI write/unmap opcode may appear in this block) ==== */
#define HKU_PA        0x112b0000ULL
#define HKU_CAP       0x00u
#define HKU_VER       0x08u
#define HKU_AHIT      0x18u
#define HKU_MCQCAP    0x1cu
#define HKU_IS        0x20u
#define HKU_IE        0x24u
#define HKU_HCS       0x30u
#define HKU_HCE       0x34u
#define HKU_BA        0x50u
#define HKU_BAU       0x54u
#define HKU_DBR       0x58u
#define HKU_CLR       0x5cu
#define HKU_RSR       0x60u
#define HKU_CNR       0x64u
#define HKU_TMBA      0x70u
#define HKU_TMBAU     0x74u
#define HKU_TMDBR     0x78u
#define HKU_TMRSR     0x80u
#define HKU_CONFIG    0x300u
#define HKU_FATAL     ((1u << 11) | (1u << 12) | (1u << 16) | (1u << 17))
#define HKU_LUN       2u
#define HKU_RESP      512u      /* response UPIU offset in the UCD */
#define HKU_PRDT      1024u     /* PRDT offset in the UCD */
#define HKU_BLK       4096u

static uint32_t hku_list[256] __attribute__((aligned(16384)));
static uint8_t hku_ucd[2048] __attribute__((aligned(16384)));
static uint8_t hku_buf[HKU_BLK] __attribute__((aligned(16384)));
static volatile uint8_t *hku_base;
static uint64_t hku_list_pa, hku_ucd_pa, hku_buf_pa;
static thread_call_t hku_call;
static uint32_t hku_arg;
static void hki_start(void);   /* v14: HAKIOS-UFS-INIT block */

static uint32_t
hku_rd(uint32_t r)
{
	return *(volatile uint32_t *)(hku_base + r);
}

static void
hku_wr(uint32_t r, uint32_t v)
{
	*(volatile uint32_t *)(hku_base + r) = v;
	__builtin_arm_dsb(0xf);
}

static void
hku_civac(const void *p, uint32_t n)
{
	uint64_t ctr, step, a, end = (uint64_t)p + n;
	__asm__ volatile ("mrs %0, ctr_el0" : "=r"(ctr));
	step = 4ULL << ((ctr >> 16) & 15);
	for (a = (uint64_t)p & ~(step - 1); a < end; a += step) {
		__asm__ volatile ("dc civac, %0" : : "r"(a) : "memory");
	}
	__builtin_arm_dsb(0xf);
}

static int
hku_wait(uint32_t r, uint32_t mask, uint32_t want, uint64_t deadline)
{
	do {
		if ((hku_rd(r) & mask) == want) {
			return 1;
		}
	} while (hk_now() < deadline);
	return 0;
}

static void
hku_zero(void *p, uint32_t n)
{
	uint8_t *b = p;
	while (n--) {
		*b++ = 0;
	}
}

static uint32_t
hku_be32(const uint8_t *p)
{
	return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3];
}

static uint32_t
hku_le32(const uint8_t *p)
{
	return (uint32_t)p[3] << 24 | (uint32_t)p[2] << 16 | (uint32_t)p[1] << 8 | p[0];
}

static uint64_t
hku_le64(const uint8_t *p)
{
	return (uint64_t)hku_le32(p + 4) << 32 | hku_le32(p);
}

static void
hku_log(const char *line)
{
	hakios_prz_puts("[HAKIOS-XNU] ");
	hakios_prz_puts(line);
	hakios_prz_putc('\n');
}

static void
hku_fail(const char *step, uint32_t v)
{
	char line[HK_COLS + 1];
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs: FAILED ");
	hk_cat(line, HK_COLS, step);
	hk_cat(line, HK_COLS, " ");
	hk_cat_hex(line, HK_COLS, v);
	hku_log(line);
	hk_prog_add(line, HK_RED, NULL);
}

/* One SCSI command on LUN 2, read direction or none. cdb is 10 bytes or less. dlen: expected data bytes (0 = none).
 * Returns 0, or a nonzero step code; *status gets OCS << 32 | SCSI status << 24 | key << 16 | ASC << 8 | ASCQ. */
static uint32_t
hku_cmd(const uint8_t *cdb, uint32_t cdblen, uint32_t dlen, uint64_t *status)
{
	uint32_t lo, hi, cnr, is0, rc = 0, ocs = 0xff, st = 0xff, sk = 0;
	uint64_t hz = hk_hz(), deadline = hk_now() + 2 * hz, cleanup;
	const uint8_t *q;

	*status = ~0ULL;
	if (cdblen > 16 || dlen > HKU_BLK || (dlen & 3)) {
		return 0x10;
	}
	lo = hku_rd(HKU_BA);
	hi = hku_rd(HKU_BAU);
	cnr = hku_rd(HKU_CNR);
	is0 = hku_rd(HKU_IS);
	if (hku_rd(HKU_HCE) != 1 || (hku_rd(HKU_HCS) & 3u) != 3u || hku_rd(HKU_RSR) != 1 || hku_rd(HKU_DBR) != 0 ||
	    hku_rd(HKU_TMDBR) != 0 || hku_rd(HKU_IE) != 0 || (is0 & HKU_FATAL)) {
		return 0x11;
	}
	hku_zero(hku_list, sizeof(hku_list));
	hku_zero(hku_ucd, sizeof(hku_ucd));
	hku_ucd[0] = 0x01;                              /* COMMAND UPIU */
	hku_ucd[1] = dlen ? 0x40 : 0x00;                /* R flag only */
	hku_ucd[2] = HKU_LUN;
	hku_ucd[3] = 0;                                 /* task tag */
	hku_ucd[12] = (uint8_t)(dlen >> 24);
	hku_ucd[13] = (uint8_t)(dlen >> 16);
	hku_ucd[14] = (uint8_t)(dlen >> 8);
	hku_ucd[15] = (uint8_t)dlen;
	for (uint32_t i = 0; i < cdblen; i++) {
		hku_ucd[16 + i] = cdb[i];
	}
	if (dlen) {
		uint32_t *prdt = (uint32_t *)(void *)(hku_ucd + HKU_PRDT);
		prdt[0] = (uint32_t)hku_buf_pa;
		prdt[1] = (uint32_t)(hku_buf_pa >> 32);
		prdt[3] = dlen - 1;
	}
	/* UTRD: CT=1 (UFS storage), DD=2 (device to memory) or 0, I=0 (no interrupt), CE=0 (no inline crypto) */
	hku_list[0] = (1u << 28) | ((dlen ? 2u : 0u) << 25);
	hku_list[2] = 0xf;                              /* OCS: invalid until the controller writes it */
	hku_list[4] = (uint32_t)hku_ucd_pa;
	hku_list[5] = (uint32_t)(hku_ucd_pa >> 32);
	hku_list[6] = (HKU_RESP / 4u) << 16 | (HKU_RESP / 4u);
	hku_list[7] = (HKU_PRDT / 4u) << 16 | (dlen ? 1u : 0u);
	for (uint32_t i = 0; i < HKU_BLK; i++) {
		hku_buf[i] = 0xa5;
	}
	hku_civac(hku_list, sizeof(hku_list));
	hku_civac(hku_ucd, sizeof(hku_ucd));
	hku_civac(hku_buf, sizeof(hku_buf));

	hku_wr(HKU_RSR, 0);
	if (!hku_wait(HKU_RSR, 1, 0, deadline) || hku_rd(HKU_DBR) != 0) {
		rc = 0x20;
	} else {
		hku_wr(HKU_BA, (uint32_t)hku_list_pa);
		hku_wr(HKU_BAU, (uint32_t)(hku_list_pa >> 32));
		hku_wr(HKU_RSR, 1);
		if (!hku_wait(HKU_RSR, 1, 1, deadline)) {
			rc = 0x21;
		} else {
			hku_wr(HKU_DBR, 1);
			if (!hku_wait(HKU_DBR, 1, 0, deadline)) {
				rc = 0x22;              /* timeout: the slot is cleared below */
			}
		}
	}
	/* put LK's list back, whatever happened */
	cleanup = hk_now() + hz / 5;
	if ((hku_rd(HKU_DBR) & 1u) && hku_rd(HKU_BA) == (uint32_t)hku_list_pa) {
		hku_wr(HKU_CLR, ~1u);                   /* UTRLCLR: writing 0 to bit 0 clears slot 0 */
		(void)hku_wait(HKU_DBR, 1, 0, cleanup);
	}
	hku_wr(HKU_RSR, 0);
	if (!hku_wait(HKU_RSR, 1, 0, cleanup) || hku_rd(HKU_DBR) != 0) {
		rc = rc ? rc : 0x30;
	}
	hku_wr(HKU_CNR, (hku_rd(HKU_CNR) & ~cnr) & 1u);
	hku_wr(HKU_IS, (hku_rd(HKU_IS) & ~is0) & 1u);  /* only UTRCS, if we raised it */
	hku_wr(HKU_BA, lo);
	hku_wr(HKU_BAU, hi);
	hku_wr(HKU_RSR, 1);
	if (!hku_wait(HKU_RSR, 1, 1, cleanup) || hku_rd(HKU_BA) != lo || hku_rd(HKU_BAU) != hi) {
		rc = rc ? rc : 0x31;
	}
	hku_civac(hku_list, sizeof(hku_list));
	hku_civac(hku_ucd, sizeof(hku_ucd));
	hku_civac(hku_buf, sizeof(hku_buf));
	ocs = hku_list[2] & 0xff;
	q = hku_ucd + HKU_RESP;
	if (q[0] == 0x21) {                             /* RESPONSE UPIU */
		st = q[7];
		if (st == 0x02 && ((uint32_t)q[32] << 8 | q[33]) >= 3) {
			sk = (uint32_t)(q[34 + 2] & 0x0f) << 16 | (uint32_t)q[34 + 12] << 8 | q[34 + 13];   /* key, ASC, ASCQ */
		}
	}
	*status = (uint64_t)ocs << 32 | (uint64_t)st << 24 | sk;   /* OCS, SCSI status, sense key, ASC, ASCQ */
	if (rc == 0 && (ocs != 0 || q[0] != 0x21 || q[6] != 0 || st != 0)) {
		rc = 0x40;
	}
	return rc;
}

static void
hku_status_line(const char *what, uint32_t rc, uint64_t status)
{
	char line[HK_COLS + 1];
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs: ");
	hk_cat(line, HK_COLS, what);
	hk_cat(line, HK_COLS, rc ? " ERR rc=" : " ok rc=");
	hk_cat_hex(line, HK_COLS, rc);
	hk_cat(line, HK_COLS, " ocs/st/sense=");
	hk_cat_hex(line, HK_COLS, status);
	hku_log(line);
}

static uint32_t
hku_read_block(uint32_t lba, uint64_t *status)
{
	uint8_t cdb[10] = { 0x28, 0, (uint8_t)(lba >> 24), (uint8_t)(lba >> 16), (uint8_t)(lba >> 8), (uint8_t)lba,
		            0, 0, 1, 0 };   /* READ(10), one block */
	return hku_cmd(cdb, 10, HKU_BLK, status);
}

static void
hku_regs(void)
{
	static const struct { uint32_t off; const char *name; } r[] = {
		{ HKU_CAP, "CAP" }, { HKU_VER, "VER" }, { HKU_AHIT, "AHIT" }, { HKU_MCQCAP, "MCQCAP" },
		{ HKU_IS, "IS" }, { HKU_IE, "IE" }, { HKU_HCS, "HCS" }, { HKU_HCE, "HCE" },
		{ HKU_BA, "UTRLBA" }, { HKU_BAU, "UTRLBAU" }, { HKU_DBR, "UTRLDBR" }, { HKU_RSR, "UTRLRSR" },
		{ HKU_CNR, "UTRLCNR" }, { HKU_TMBA, "UTMRLBA" }, { HKU_TMBAU, "UTMRLBAU" }, { HKU_TMDBR, "UTMRLDBR" },
		{ HKU_TMRSR, "UTMRLRSR" }, { HKU_CONFIG, "CONFIG" },
	};
	char line[HK_COLS + 1];
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs: regs");
	for (uint32_t i = 0; i < sizeof(r) / sizeof(r[0]); i++) {
		if (hk_len(line) > HK_COLS - 24) {
			hku_log(line);
			line[0] = 0;
			hk_cat(line, HK_COLS, "K-ufs: regs");
		}
		hk_cat(line, HK_COLS, " ");
		hk_cat(line, HK_COLS, r[i].name);
		hk_cat(line, HK_COLS, "=");
		hk_cat_hex(line, HK_COLS, hku_rd(r[i].off));
	}
	hku_log(line);
}

static void
hku_probe(thread_call_param_t p0 __unused, thread_call_param_t p1 __unused)
{
	char line[HK_COLS + 1];
	uint64_t status;
	uint32_t rc, blocks = 0, bsize = 0, ent_lba = 0, ent_n = 0, ent_sz = 0;
	static const uint8_t tur[6] = { 0x00, 0, 0, 0, 0, 0 };          /* TEST UNIT READY */
	static const uint8_t rcap[10] = { 0x25, 0, 0, 0, 0, 0, 0, 0, 0, 0 };   /* READ CAPACITY(10) */

	hk_prog_add("K-ufs: read-only UFS probe (hakios-ufs=1): LUN 2, TUR, READ CAPACITY, READ(10) of the GPT", HK_CYAN, NULL);
	hku_base = (volatile uint8_t *)ml_io_map(HKU_PA, 0x3000);
	if (hku_base == NULL) {
		hku_fail("map", 0);
		return;
	}
	hku_regs();
	if (hku_rd(HKU_HCE) != 1 || (hku_rd(HKU_HCS) & 3u) != 3u || hku_rd(HKU_RSR) != 1 || hku_rd(HKU_DBR) != 0 ||
	    hku_rd(HKU_TMDBR) != 0 || (hku_rd(HKU_IS) & HKU_FATAL)) {
		hku_fail("precondition (HCE/HCS/RSR/DBR/TMDBR/IS)", hku_rd(HKU_HCS));
		return;
	}
	if (hku_rd(HKU_CONFIG) & 1u) {
		hku_fail("MCQ enabled (CONFIG bit 0): legacy doorbell unusable", hku_rd(HKU_CONFIG));
		return;
	}
	if (hku_rd(HKU_IE) != 0 || hku_rd(HKU_AHIT) != 0) {
		hku_fail("IE or AHIT not zero (interrupts / auto-hibernate active)", hku_rd(HKU_IE) << 16 | (hku_rd(HKU_AHIT) & 0xffff));
		return;
	}
	hku_list_pa = ml_static_vtop((vm_offset_t)hku_list);
	hku_ucd_pa = ml_static_vtop((vm_offset_t)hku_ucd);
	hku_buf_pa = ml_static_vtop((vm_offset_t)hku_buf);
	if (!hku_list_pa || !hku_ucd_pa || !hku_buf_pa || (hku_buf_pa & (HKU_BLK - 1)) ||
	    (!(hku_rd(HKU_CAP) & (1u << 24)) && ((hku_list_pa | hku_ucd_pa | hku_buf_pa) >> 32))) {
		hku_fail("DMA addresses", (uint32_t)hku_buf_pa);
		return;
	}
	for (int i = 0; i < 3; i++) {
		rc = hku_cmd(tur, 6, 0, &status);
		hku_status_line("TEST UNIT READY", rc, status);
		if (rc == 0 || rc != 0x40) {
			break;
		}
	}
	rc = hku_cmd(rcap, 10, 8, &status);
	hku_status_line("READ CAPACITY(10)", rc, status);
	if (rc) {
		hku_fail("READ CAPACITY", rc);
		return;
	}
	blocks = hku_be32(hku_buf) + 1;
	bsize = hku_be32(hku_buf + 4);
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs: LUN 2 capacity ");
	hk_cat_dec(line, HK_COLS, blocks);
	hk_cat(line, HK_COLS, " blocks of ");
	hk_cat_dec(line, HK_COLS, bsize);
	hk_cat(line, HK_COLS, " B = ");
	hk_cat_dec(line, HK_COLS, (uint64_t)blocks * bsize >> 20);
	hk_cat(line, HK_COLS, " MiB");
	hku_log(line);
	hk_prog_add(line, HK_GREEN, NULL);
	if (bsize != HKU_BLK) {
		hku_fail("block size is not 4096", bsize);
		return;
	}
	rc = hku_read_block(0, &status);
	hku_status_line("READ(10) LBA 0", rc, status);
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs: LBA0 protective MBR sig ");
	hk_cat_hex(line, HK_COLS, (uint32_t)hku_buf[510] << 8 | hku_buf[511]);
	hk_cat(line, HK_COLS, " type ");
	hk_cat_hex(line, HK_COLS, hku_buf[450]);
	hku_log(line);
	rc = hku_read_block(1, &status);
	hku_status_line("READ(10) LBA 1", rc, status);
	if (rc) {
		hku_fail("READ(10) LBA 1", rc);
		return;
	}
	if (!(hku_buf[0] == 'E' && hku_buf[1] == 'F' && hku_buf[2] == 'I' && hku_buf[3] == ' ' &&
	    hku_buf[4] == 'P' && hku_buf[5] == 'A' && hku_buf[6] == 'R' && hku_buf[7] == 'T')) {
		hku_fail("no EFI PART at LBA 1", hku_le32(hku_buf));
		return;
	}
	ent_lba = (uint32_t)hku_le64(hku_buf + 72);
	ent_n = hku_le32(hku_buf + 80);
	ent_sz = hku_le32(hku_buf + 84);
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs: GPT 'EFI PART' rev ");
	hk_cat_hex(line, HK_COLS, hku_le32(hku_buf + 8));
	hk_cat(line, HK_COLS, " my ");
	hk_cat_dec(line, HK_COLS, hku_le64(hku_buf + 24));
	hk_cat(line, HK_COLS, " alt ");
	hk_cat_dec(line, HK_COLS, hku_le64(hku_buf + 32));
	hk_cat(line, HK_COLS, " usable ");
	hk_cat_dec(line, HK_COLS, hku_le64(hku_buf + 40));
	hk_cat(line, HK_COLS, "..");
	hk_cat_dec(line, HK_COLS, hku_le64(hku_buf + 48));
	hk_cat(line, HK_COLS, " entries@");
	hk_cat_dec(line, HK_COLS, ent_lba);
	hk_cat(line, HK_COLS, " n=");
	hk_cat_dec(line, HK_COLS, ent_n);
	hk_cat(line, HK_COLS, " size=");
	hk_cat_dec(line, HK_COLS, ent_sz);
	hk_cat(line, HK_COLS, " crc=");
	hk_cat_hex(line, HK_COLS, hku_le32(hku_buf + 88));
	hku_log(line);
	hk_prog_add(line, HK_GREEN, NULL);
	if (ent_sz < 128 || ent_sz > 512 || ent_lba < 2 || ent_lba >= blocks) {
		hku_fail("GPT entry geometry", ent_sz);
		return;
	}
	rc = hku_read_block(ent_lba, &status);
	hku_status_line("READ(10) entries", rc, status);
	if (rc) {
		hku_fail("READ(10) entries", rc);
		return;
	}
	for (uint32_t i = 0; i < 8 && (i + 1) * ent_sz <= HKU_BLK; i++) {
		const uint8_t *e = hku_buf + i * ent_sz;
		char name[40];
		uint32_t k;
		for (k = 0; k < 36 && e[56 + 2 * k]; k++) {
			uint8_t c = e[56 + 2 * k];
			name[k] = (c >= 0x20 && c < 0x7f && e[57 + 2 * k] == 0) ? (char)c : '?';
		}
		name[k] = 0;
		line[0] = 0;
		hk_cat(line, HK_COLS, "K-ufs: part ");
		hk_cat_dec(line, HK_COLS, i + 1);
		hk_cat(line, HK_COLS, " ");
		hk_cat(line, HK_COLS, name);
		hk_cat(line, HK_COLS, " lba ");
		hk_cat_dec(line, HK_COLS, hku_le64(e + 32));
		hk_cat(line, HK_COLS, "..");
		hk_cat_dec(line, HK_COLS, hku_le64(e + 40));
		hk_cat(line, HK_COLS, " type ");
		hk_cat_hex(line, HK_COLS, hku_le32(e));
		hk_cat(line, HK_COLS, "-");
		hk_cat_hex(line, HK_COLS, hku_le32(e + 4));
		hku_log(line);
	}
	hku_regs();
	hku_log("K-ufs: done (read-only; LK's transfer list restored)");
	hk_prog_add("K-ufs: done (GPT read from UFS, read-only)", HK_GREEN, NULL);
}

static void
hku_start(void)
{
	uint64_t deadline;
	(void)PE_parse_boot_argn("hakios-ufs", &hku_arg, sizeof(hku_arg));
	if (hku_arg == 2) {
		hki_start();   /* v14: own controller bring-up (HAKIOS-UFS-INIT block) */
		return;
	}
	if (hku_arg != 1) {
		return;
	}
	hku_call = thread_call_allocate_with_options(hku_probe, NULL, THREAD_CALL_PRIORITY_KERNEL, THREAD_CALL_OPTIONS_ONCE);
	if (hku_call == NULL) {
		hakios_prz_puts("[HAKIOS-XNU] K-ufs: thread_call_allocate failed\n");
		return;
	}
	clock_interval_to_deadline(3, NSEC_PER_SEC, &deadline);
	thread_call_enter_delayed(hku_call, deadline);
	hakios_prz_puts("[HAKIOS-XNU] K-ufs: probe scheduled 3 s after the pulse start (hakios-ufs=1)\n");
}
/* ==== HAKIOS-UFS-PROBE END ==== */

/* ==== HAKIOS-UFS-INIT BEGIN (v14: controller bring-up, read-only toward the media; see gen14.py) ==== */
static void hki_s1(void);   /* v14s: HAKIOS-UFS-S1 block, defined after this block */
#define HKI_UICCMD    0x90u
#define HKI_UICARG1   0x94u
#define HKI_UICARG2   0x98u
#define HKI_UICARG3   0x9cu
#define HKI_UECPA     0x38u
#define HKI_UTRIACR   0x4cu
#define HKI_XOUFS     0x140u
#define HKI_REFCLK    0x144u
#define HKI_MMIOOPT   0x160u
#define HKI_MPHYCTRL  0x2200u
#define HKI_IPVER     0x2240u
#define HKI_IS_UCCS   (1u << 10)
#define HKI_IS_UE     (1u << 2)
#define HKI_IS_UTRCS  (1u << 0)
#define HKI_SIP       0xc2000276ULL     /* MTK_SIP_UFS_CONTROL (SMC64, SiP 0x276) */
#define HKI_SIP_DEVRST 2ULL             /* UFS_MTK_SIP_DEVICE_RESET */
#define HKI_SIP_REFCLK 8ULL             /* UFS_MTK_SIP_REF_CLK_NOTIFICATION */
#define HKI_SIP_MTCMOS 0x200ULL         /* UFS_MTK_SIP_MTCMOS_CTRL */
#define HKI_DME_GET   0x01u
#define HKI_DME_SET   0x02u
#define HKI_LINKUP    0x16u
#define HKI_A_UNIPROPDC 0xd0a8u         /* VS_UNIPROPOWERDOWNCONTROL */
#define HKI_A_TXLCC   0x155eu           /* PA_LOCAL_TX_LCC_ENABLE */
#define HKI_A_SAVEPC  0xd0a6u           /* VS_SAVEPOWERCONTROL */
#define HKI_A_DBGCLK  0xd0a1u           /* VS_DEBUGCLOCKENABLE */

static uint32_t hki_tmlist[256] __attribute__((aligned(1024)));
static volatile uint8_t *hki_ao, *hki_pdn;
static uint64_t hki_t0;

static void
hki_delay_us(uint64_t us)
{
	uint64_t end = hk_now() + hk_hz() * us / 1000000ULL + 1;
	while (hk_now() < end) {
	}
}

static uint64_t
hki_ms(uint64_t ms)
{
	return hk_now() + hk_hz() * ms / 1000ULL + 1;
}

static uint64_t
hki_sip(uint64_t cmd, uint64_t a1, uint64_t a2)
{
	register uint64_t x0 __asm__("x0") = HKI_SIP;
	register uint64_t x1 __asm__("x1") = cmd;
	register uint64_t x2 __asm__("x2") = a1;
	register uint64_t x3 __asm__("x3") = a2;
	__asm__ volatile ("smc #0" : "+r"(x0), "+r"(x1), "+r"(x2), "+r"(x3) : :
	    "x4", "x5", "x6", "x7", "x8", "x9", "x10", "x11", "x12", "x13", "x14", "x15", "x16", "x17", "memory");
	return x0;
}

/* "K-ufs2: <what> t=<ms since start> a=<hex> b=<hex>" */
static void
hki_step(const char *what, uint64_t a, uint64_t b)
{
	char line[HK_COLS + 1];
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs2: ");
	hk_cat(line, HK_COLS, what);
	hk_cat(line, HK_COLS, " t=");
	hk_cat_dec(line, HK_COLS, (hk_now() - hki_t0) * 1000ULL / hk_hz());
	hk_cat(line, HK_COLS, "ms a=");
	hk_cat_hex(line, HK_COLS, a);
	hk_cat(line, HK_COLS, " b=");
	hk_cat_hex(line, HK_COLS, b);
	hku_log(line);
}

static void
hki_fail(const char *what, uint64_t a, uint64_t b)
{
	char line[HK_COLS + 1];
	hki_step(what, a, b);
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs2: FAILED ");
	hk_cat(line, HK_COLS, what);
	hk_cat(line, HK_COLS, " ");
	hk_cat_hex(line, HK_COLS, a);
	hku_log(line);
	hk_prog_add(line, HK_RED, NULL);
}

static void
hki_syscon(const char *name, volatile uint8_t *b)
{
	static const uint32_t off[] = { 0, 4, 8, 12, 16, 20, 24, 28, 72, 76 };   /* 0x00..0x1c, 0x48, 0x4c */
	char line[HK_COLS + 1];
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs2: ");
	hk_cat(line, HK_COLS, name);
	for (uint32_t i = 0; i < sizeof(off) / sizeof(off[0]); i++) {
		hk_cat(line, HK_COLS, " ");
		hk_cat_hex(line, HK_COLS, *(volatile uint32_t *)(b + off[i]));
	}
	hku_log(line);
}

/* One UIC command; returns 0, 1 (not ready), 2 (no completion), 3 (result code != 0, in *val). */
static uint32_t
hki_uic(uint32_t cmd, uint32_t a1, uint32_t a2, uint32_t a3, uint32_t *val, uint64_t ms)
{
	uint64_t deadline = hki_ms(ms);
	uint32_t res;

	if (!hku_wait(HKU_HCS, 1u << 3, 1u << 3, hki_ms(100))) {          /* HCS.UCRDY */
		return 1;
	}
	hku_wr(HKU_IS, HKI_IS_UCCS | HKI_IS_UE);
	hku_wr(HKI_UICARG1, a1);
	hku_wr(HKI_UICARG2, a2);
	hku_wr(HKI_UICARG3, a3);
	hku_wr(HKI_UICCMD, cmd);
	if (!hku_wait(HKU_IS, HKI_IS_UCCS, HKI_IS_UCCS, deadline)) {
		return 2;
	}
	res = hku_rd(HKI_UICARG2) & 0xffu;
	if (val) {
		*val = res ? res : hku_rd(HKI_UICARG3);
	}
	hku_wr(HKU_IS, HKI_IS_UCCS);
	return res ? 3 : 0;
}

static uint32_t
hki_dme_get(uint32_t attr, uint32_t *val)
{
	return hki_uic(HKI_DME_GET, attr << 16, 0, 0, val, 100);
}

static uint32_t
hki_dme_set(uint32_t attr, uint32_t v)
{
	uint32_t r;
	return hki_uic(HKI_DME_SET, attr << 16, 0, v, &r, 100);
}

static void
hki_refclk_on(void)
{
	uint32_t v = hku_rd(HKI_REFCLK);
	uint64_t s1, s2, deadline;

	if ((v & 3u) == 3u) {
		hki_step("refclk already on", v, 0);
		return;
	}
	s1 = hki_sip(HKI_SIP_REFCLK, 1, 0);                    /* on, PRE_CHANGE */
	hku_wr(HKI_REFCLK, 1u);                               /* REFCLK_REQUEST */
	deadline = hki_ms(3);
	do {
		v = hku_rd(HKI_REFCLK);
		if (((v & 2u) >> 1) == (v & 1u)) {
			break;
		}
	} while (hk_now() < deadline);
	hki_delay_us(32);
	s2 = hki_sip(HKI_SIP_REFCLK, 1, 1);                    /* on, POST_CHANGE */
	hki_step(((v & 3u) == 3u) ? "refclk on (ack)" : "refclk NO ACK", v, s1 << 32 | (s2 & 0xffffffffULL));
}

static void
hki_devreset(void)
{
	uint64_t s1, s2;
	s1 = hki_sip(HKI_SIP_DEVRST, 0, 0);
	hki_delay_us(15);
	s2 = hki_sip(HKI_SIP_DEVRST, 1, 0);
	hki_delay_us(15000);
	hki_step("device reset (SiP 0 then 1)", s1, s2);
}

static int
hki_hce(void)
{
	uint32_t ipver = hku_rd(HKI_IPVER);

	if (hku_rd(HKU_HCE) & 1u) {
		hku_wr(HKU_HCE, 0);
		if (!hku_wait(HKU_HCE, 1, 0, hki_ms(10))) {
			hki_fail("HCE did not clear", hku_rd(HKU_HCE), 0);
			return 0;
		}
	}
	hku_wr(HKI_XOUFS, hku_rd(HKI_XOUFS) | 0x80u);         /* CLK_CG early (ERR_CHK bypass) */
	if (ipver >= 0x10450000u) {
		hki_step("IP >= MT6989: DDR_EN not implemented, skipped", ipver, 0);
	}
	hku_wr(HKU_HCE, 1);
	hki_delay_us(1000);
	if (!hku_wait(HKU_HCE, 1, 1, hki_ms(50))) {
		hki_fail("HCE did not set", hku_rd(HKU_HCE), hku_rd(HKU_HCS));
		return 0;
	}
	hki_step("HCE=1", hku_rd(HKU_HCS), hku_rd(HKI_XOUFS));
	return 1;
}

static int
hki_link(void)
{
	uint32_t v = 0, r;

	r = hki_dme_set(HKI_A_UNIPROPDC, 0);
	r = r << 4 | hki_dme_set(HKI_A_TXLCC, 0);
	r = r << 4 | hki_dme_get(HKI_A_SAVEPC, &v);
	r = r << 4 | hki_dme_set(HKI_A_SAVEPC, v & ~(1u << 6));
	hki_step("pre-link DME (rc nibbles: unipropdc, txlcc, get savepc, set savepc)", r, v);
	if (r) {
		return 0;
	}
	r = hki_uic(HKI_LINKUP, 0, 0, 0, &v, 500);
	hki_step("DME_LINKSTARTUP rc/res, HCS", (uint64_t)r << 32 | v, hku_rd(HKU_HCS));
	if (r || !(hku_rd(HKU_HCS) & 1u)) {
		return 0;
	}
	return 1;
}

static uint32_t
hki_xfer(uint32_t dd, uint32_t dlen, uint64_t ms, uint32_t *ocs_out)
{
	uint32_t rc = 0;

	hku_list[0] = (1u << 28) | (dd << 25);
	hku_list[1] = 0;
	hku_list[2] = 0xf;
	hku_list[3] = 0;
	hku_list[4] = (uint32_t)hku_ucd_pa;
	hku_list[5] = (uint32_t)(hku_ucd_pa >> 32);
	hku_list[6] = (HKU_RESP / 4u) << 16 | (HKU_RESP / 4u);
	hku_list[7] = (HKU_PRDT / 4u) << 16 | (dlen ? 1u : 0u);
	if (dlen) {
		uint32_t *prdt = (uint32_t *)(void *)(hku_ucd + HKU_PRDT);
		prdt[0] = (uint32_t)hku_buf_pa;
		prdt[1] = (uint32_t)(hku_buf_pa >> 32);
		prdt[2] = 0;
		prdt[3] = dlen - 1;
	}
	hku_civac(hku_list, sizeof(hku_list));
	hku_civac(hku_ucd, sizeof(hku_ucd));
	hku_civac(hku_buf, sizeof(hku_buf));
	hku_wr(HKU_IS, HKI_IS_UTRCS);
	hku_wr(HKU_DBR, 1);
	if (!hku_wait(HKU_DBR, 1, 0, hki_ms(ms))) {
		hku_wr(HKU_CLR, ~1u);
		(void)hku_wait(HKU_DBR, 1, 0, hki_ms(20));
		rc = 0x22;
	}
	hku_wr(HKU_IS, HKI_IS_UTRCS);
	hku_wr(HKU_CNR, 1);
	hku_civac(hku_list, sizeof(hku_list));
	hku_civac(hku_ucd, sizeof(hku_ucd));
	hku_civac(hku_buf, sizeof(hku_buf));
	*ocs_out = hku_list[2] & 0xffu;
	if (rc == 0 && *ocs_out != 0) {
		rc = 0x43;
	}
	return rc;
}

static uint32_t
hki_nop(void)
{
	uint32_t ocs = 0xff, rc = 0;
	for (int i = 0; i < 5; i++) {
		hku_zero(hku_ucd, sizeof(hku_ucd));
		hku_ucd[0] = 0x00;                                    /* NOP OUT */
		rc = hki_xfer(0, 0, 100, &ocs);
		if (rc == 0 && hku_ucd[HKU_RESP] == 0x20 && hku_ucd[HKU_RESP + 6] == 0) {
			hki_step("NOP OUT -> NOP IN", i, ocs);
			return 0;
		}
	}
	hki_fail("NOP OUT", rc, (uint64_t)ocs << 8 | hku_ucd[HKU_RESP]);
	return 1;
}

/* QUERY flag fDeviceInit (IDN 1): fn 0x81 + opcode 0x06 SET_FLAG, or fn 0x01 + opcode 0x05 READ_FLAG. */
static uint32_t
hki_flag(int set, uint32_t *flag)
{
	uint32_t ocs = 0xff, rc;
	hku_zero(hku_ucd, sizeof(hku_ucd));
	hku_ucd[0] = 0x16;                                        /* QUERY REQUEST */
	hku_ucd[5] = set ? 0x81 : 0x01;
	hku_ucd[12] = set ? 0x06 : 0x05;
	hku_ucd[13] = 0x01;                                       /* fDeviceInit */
	rc = hki_xfer(0, 0, 200, &ocs);
	if (rc == 0 && (hku_ucd[HKU_RESP] != 0x36 || hku_ucd[HKU_RESP + 6] != 0)) {
		rc = 0x50;
	}
	if (flag) {
		*flag = hku_ucd[HKU_RESP + 31] & 1u;
	}
	return rc ? rc : 0;
}

static uint32_t
hki_scsi(const uint8_t *cdb, uint32_t cdblen, uint32_t dlen, uint64_t *status)
{
	uint32_t ocs = 0xff, rc, st = 0xff, sk = 0;
	const uint8_t *q = hku_ucd + HKU_RESP;

	hku_zero(hku_ucd, sizeof(hku_ucd));
	hku_ucd[0] = 0x01;                                        /* COMMAND UPIU */
	hku_ucd[1] = dlen ? 0x40 : 0x00;                          /* R flag only */
	hku_ucd[2] = HKU_LUN;
	hku_ucd[12] = (uint8_t)(dlen >> 24);
	hku_ucd[13] = (uint8_t)(dlen >> 16);
	hku_ucd[14] = (uint8_t)(dlen >> 8);
	hku_ucd[15] = (uint8_t)dlen;
	for (uint32_t i = 0; i < cdblen && i < 16; i++) {
		hku_ucd[16 + i] = cdb[i];
	}
	for (uint32_t i = 0; i < HKU_BLK; i++) {
		hku_buf[i] = 0xa5;
	}
	rc = hki_xfer(dlen ? 2u : 0u, dlen, 2000, &ocs);
	if (q[0] == 0x21) {
		st = q[7];
		if (st == 0x02 && ((uint32_t)q[32] << 8 | q[33]) >= 3) {
			sk = (uint32_t)(q[34 + 2] & 0x0f) << 16 | (uint32_t)q[34 + 12] << 8 | q[34 + 13];
		}
	}
	*status = (uint64_t)ocs << 32 | (uint64_t)st << 24 | sk;
	if (rc == 0 && (q[0] != 0x21 || q[6] != 0 || st != 0)) {
		rc = 0x40;
	}
	return rc;
}

static uint32_t
hki_read_block(uint32_t lba, uint64_t *status)
{
	uint8_t cdb[10] = { 0x28, 0, (uint8_t)(lba >> 24), (uint8_t)(lba >> 16), (uint8_t)(lba >> 8), (uint8_t)lba,
		            0, 0, 1, 0 };   /* READ(10), one block */
	return hki_scsi(cdb, 10, HKU_BLK, status);
}

static void
hki_gpt(void)
{
	char line[HK_COLS + 1];
	uint64_t status;
	uint32_t rc, blocks, bsize, ent_lba, ent_n, ent_sz;
	static const uint8_t tur[6] = { 0x00, 0, 0, 0, 0, 0 };
	static const uint8_t rcap[10] = { 0x25, 0, 0, 0, 0, 0, 0, 0, 0, 0 };

	for (int i = 0; i < 3; i++) {
		rc = hki_scsi(tur, 6, 0, &status);
		hku_status_line("TEST UNIT READY", rc, status);
		if (rc == 0) {
			break;
		}
	}
	rc = hki_scsi(rcap, 10, 8, &status);
	hku_status_line("READ CAPACITY(10)", rc, status);
	if (rc) {
		hki_fail("READ CAPACITY", rc, status);
		return;
	}
	blocks = hku_be32(hku_buf) + 1;
	bsize = hku_be32(hku_buf + 4);
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs2: LUN 2 capacity ");
	hk_cat_dec(line, HK_COLS, blocks);
	hk_cat(line, HK_COLS, " blocks of ");
	hk_cat_dec(line, HK_COLS, bsize);
	hk_cat(line, HK_COLS, " B = ");
	hk_cat_dec(line, HK_COLS, (uint64_t)blocks * bsize >> 20);
	hk_cat(line, HK_COLS, " MiB");
	hku_log(line);
	hk_prog_add(line, HK_GREEN, NULL);
	if (bsize != HKU_BLK) {
		hki_fail("block size is not 4096", bsize, 0);
		return;
	}
	rc = hki_read_block(0, &status);
	hku_status_line("READ(10) LBA 0", rc, status);
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs2: LBA0 protective MBR sig ");
	hk_cat_hex(line, HK_COLS, (uint32_t)hku_buf[510] << 8 | hku_buf[511]);
	hk_cat(line, HK_COLS, " type ");
	hk_cat_hex(line, HK_COLS, hku_buf[450]);
	hku_log(line);
	rc = hki_read_block(1, &status);
	hku_status_line("READ(10) LBA 1", rc, status);
	if (rc) {
		hki_fail("READ(10) LBA 1", rc, status);
		return;
	}
	if (!(hku_buf[0] == 'E' && hku_buf[1] == 'F' && hku_buf[2] == 'I' && hku_buf[3] == ' ' &&
	    hku_buf[4] == 'P' && hku_buf[5] == 'A' && hku_buf[6] == 'R' && hku_buf[7] == 'T')) {
		hki_fail("no EFI PART at LBA 1", hku_le32(hku_buf), 0);
		return;
	}
	ent_lba = (uint32_t)hku_le64(hku_buf + 72);
	ent_n = hku_le32(hku_buf + 80);
	ent_sz = hku_le32(hku_buf + 84);
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs2: GPT 'EFI PART' rev ");
	hk_cat_hex(line, HK_COLS, hku_le32(hku_buf + 8));
	hk_cat(line, HK_COLS, " my ");
	hk_cat_dec(line, HK_COLS, hku_le64(hku_buf + 24));
	hk_cat(line, HK_COLS, " alt ");
	hk_cat_dec(line, HK_COLS, hku_le64(hku_buf + 32));
	hk_cat(line, HK_COLS, " usable ");
	hk_cat_dec(line, HK_COLS, hku_le64(hku_buf + 40));
	hk_cat(line, HK_COLS, "..");
	hk_cat_dec(line, HK_COLS, hku_le64(hku_buf + 48));
	hk_cat(line, HK_COLS, " entries@");
	hk_cat_dec(line, HK_COLS, ent_lba);
	hk_cat(line, HK_COLS, " n=");
	hk_cat_dec(line, HK_COLS, ent_n);
	hk_cat(line, HK_COLS, " size=");
	hk_cat_dec(line, HK_COLS, ent_sz);
	hk_cat(line, HK_COLS, " crc=");
	hk_cat_hex(line, HK_COLS, hku_le32(hku_buf + 88));
	hku_log(line);
	hk_prog_add(line, HK_GREEN, NULL);
	if (ent_sz < 128 || ent_sz > 512 || ent_lba < 2 || ent_lba >= blocks) {
		hki_fail("GPT entry geometry", ent_sz, ent_lba);
		return;
	}
	rc = hki_read_block(ent_lba, &status);
	hku_status_line("READ(10) entries", rc, status);
	if (rc) {
		hki_fail("READ(10) entries", rc, status);
		return;
	}
	for (uint32_t i = 0; i < 8 && (i + 1) * ent_sz <= HKU_BLK; i++) {
		const uint8_t *e = hku_buf + i * ent_sz;
		char name[40];
		uint32_t k;
		for (k = 0; k < 36 && e[56 + 2 * k]; k++) {
			uint8_t c = e[56 + 2 * k];
			name[k] = (c >= 0x20 && c < 0x7f && e[57 + 2 * k] == 0) ? (char)c : '?';
		}
		name[k] = 0;
		line[0] = 0;
		hk_cat(line, HK_COLS, "K-ufs2: part ");
		hk_cat_dec(line, HK_COLS, i + 1);
		hk_cat(line, HK_COLS, " ");
		hk_cat(line, HK_COLS, name);
		hk_cat(line, HK_COLS, " lba ");
		hk_cat_dec(line, HK_COLS, hku_le64(e + 32));
		hk_cat(line, HK_COLS, "..");
		hk_cat_dec(line, HK_COLS, hku_le64(e + 40));
		hk_cat(line, HK_COLS, " type ");
		hk_cat_hex(line, HK_COLS, hku_le32(e));
		hk_cat(line, HK_COLS, "-");
		hk_cat_hex(line, HK_COLS, hku_le32(e + 4));
		hku_log(line);
	}
	hku_log("K-ufs2: GPT read done");
	hk_prog_add("K-ufs2: GPT read from UFS after our own controller init (read-only)", HK_GREEN, NULL);
}

static void
hki_leave(void)
{
	hku_wr(HKU_RSR, 0);
	hku_wr(HKU_TMRSR, 0);
	hku_wr(HKU_HCE, 0);
	(void)hku_wait(HKU_HCE, 1, 0, hki_ms(10));
	hki_step("left as found: RSR=0 TMRSR=0 HCE=0", hku_rd(HKU_HCE), hku_rd(HKU_HCS));
}

static int
hki_bringup(void)
{
	for (int t = 0; t < 3; t++) {
		if (!hki_hce()) {
			return 0;
		}
		if (hki_link()) {
			return 1;
		}
		hki_step("link startup try failed", t, hku_rd(HKU_IS));
	}
	return 0;
}

static void
hki_probe(thread_call_param_t p0 __unused, thread_call_param_t p1 __unused)
{
	uint32_t v = 0, r, flag = 1;
	uint64_t deadline;

	hki_t0 = hk_now();
	hk_prog_add("K-ufs2: UFS controller bring-up (hakios-ufs=2), then read-only GPT reads on LUN 2", HK_CYAN, NULL);
	hku_base = (volatile uint8_t *)ml_io_map(HKU_PA, 0x3000);
	hki_ao = (volatile uint8_t *)ml_io_map(0x112b8000ULL, 0x1000);
	hki_pdn = (volatile uint8_t *)ml_io_map(0x112bb000ULL, 0x1000);
	if (hku_base == NULL || hki_ao == NULL || hki_pdn == NULL) {
		hki_fail("map", (uint64_t)(uintptr_t)hku_base, 0);
		return;
	}
	/* S1: read-only snapshot */
	hku_regs();
	hki_step("MTK XOUFS/REFCLK", hku_rd(HKI_XOUFS) , hku_rd(HKI_REFCLK));
	hki_step("MTK MMIO_OPT/MPHYCTRL", hku_rd(HKI_MMIOOPT), hku_rd(HKI_MPHYCTRL));
	hki_step("MTK IP_VER/UECPA", hku_rd(HKI_IPVER), hku_rd(HKI_UECPA));
	hki_syscon("ufscfg_ao 0x112b8000 [00..1c,48,4c]", hki_ao);
	hki_syscon("ufscfg_pdn 0x112bb000 [00..1c,48,4c]", hki_pdn);
	if (hku_rd(HKU_CONFIG) & 1u) {
		hki_fail("MCQ enabled (CONFIG bit 0)", hku_rd(HKU_CONFIG), 0);
		return;
	}
	hku_list_pa = ml_static_vtop((vm_offset_t)hku_list);
	hku_ucd_pa = ml_static_vtop((vm_offset_t)hku_ucd);
	hku_buf_pa = ml_static_vtop((vm_offset_t)hku_buf);
	{
		uint64_t tm_pa = ml_static_vtop((vm_offset_t)hki_tmlist);
		if (!hku_list_pa || !hku_ucd_pa || !hku_buf_pa || !tm_pa || (hku_buf_pa & (HKU_BLK - 1)) ||
		    (!(hku_rd(HKU_CAP) & (1u << 24)) && ((hku_list_pa | hku_ucd_pa | hku_buf_pa | tm_pa) >> 32))) {
			hki_fail("DMA addresses", hku_buf_pa, tm_pa);
			return;
		}
		hku_zero(hki_tmlist, sizeof(hki_tmlist));
		hku_civac(hki_tmlist, sizeof(hki_tmlist));
		/* S2..S5 */
		hku_wr(HKU_IE, 0);
		hku_wr(HKU_IS, hku_rd(HKU_IS));
		hki_refclk_on();
		hki_devreset();
		if (!hki_bringup()) {
			uint64_t m0 = hki_sip(HKI_SIP_MTCMOS, 0, 0);
			uint64_t m1 = hki_sip(HKI_SIP_MTCMOS, 1, 0);
			hki_step("fallback: SiP MTCMOS_CTRL 0 then 1", m0, m1);
			hki_devreset();
			if (!hki_bringup()) {
				hki_fail("link startup (3 tries + MTCMOS fallback)", hku_rd(HKU_HCS), hku_rd(HKU_IS));
				hki_leave();
				return;
			}
		}
		r = hki_dme_get(HKI_A_SAVEPC, &v);
		r = r << 4 | hki_dme_set(HKI_A_SAVEPC, v | (1u << 0) | (1u << 2) | (1u << 3));
		{
			uint32_t d = 0;
			r = r << 4 | hki_dme_get(HKI_A_DBGCLK, &d);
			r = r << 4 | hki_dme_set(HKI_A_DBGCLK, d & ~(1u << 5));
		}
		hki_step("link up; post-link unipro CG (rc nibbles)", r, hku_rd(HKI_UECPA));
		hk_prog_add("K-ufs2: link up (DME_LINKSTARTUP ok, device present)", HK_GREEN, NULL);
		/* S6: operational, polled */
		hku_wr(HKI_UTRIACR, 0);
		hku_wr(HKU_BA, (uint32_t)hku_list_pa);
		hku_wr(HKU_BAU, (uint32_t)(hku_list_pa >> 32));
		hku_wr(HKU_TMBA, (uint32_t)tm_pa);
		hku_wr(HKU_TMBAU, (uint32_t)(tm_pa >> 32));
		if (!hku_wait(HKU_HCS, 0xeu, 0xeu, hki_ms(100))) {
			hki_fail("lists not ready (HCS UTRLRDY|UTMRLRDY|UCRDY)", hku_rd(HKU_HCS), 0);
			hki_leave();
			return;
		}
		hku_wr(HKU_TMRSR, 1);
		hku_wr(HKU_RSR, 1);
		hki_step("operational: lists running", hku_rd(HKU_HCS), hku_rd(HKU_RSR));
	}
	/* S7, S8 */
	if (hki_nop()) {
		hki_leave();
		return;
	}
	r = hki_flag(1, NULL);
	hki_step("QUERY SET_FLAG fDeviceInit", r, hku_ucd[HKU_RESP + 6]);
	deadline = hki_ms(1500);
	while (r == 0 && flag && hk_now() < deadline) {
		r = hki_flag(0, &flag);
	}
	hki_step("fDeviceInit cleared? (rc, flag)", r, flag);
	if (r || flag) {
		hki_fail("fDeviceInit", r, flag);
		hki_leave();
		return;
	}
	/* S9 (v14s: S1 diagnostics first) */
	hki_s1();
	hki_gpt();
	hku_regs();
	hki_leave();
	hku_log("K-ufs2: done");
}

static void
hki_start(void)
{
	uint64_t deadline;
	hku_call = thread_call_allocate_with_options(hki_probe, NULL, THREAD_CALL_PRIORITY_KERNEL, THREAD_CALL_OPTIONS_ONCE);
	if (hku_call == NULL) {
		hakios_prz_puts("[HAKIOS-XNU] K-ufs2: thread_call_allocate failed\n");
		return;
	}
	clock_interval_to_deadline(3, NSEC_PER_SEC, &deadline);
	thread_call_enter_delayed(hku_call, deadline);
	hakios_prz_puts("[HAKIOS-XNU] K-ufs2: controller bring-up probe scheduled 3 s after the pulse start (hakios-ufs=2)\n");
}
/* ==== HAKIOS-UFS-INIT END ==== */

/* ==== HAKIOS-UFS-S1 BEGIN (v14s: read-only diagnostics; see gen14s.py) ==== */
#define HKS_PEER_GET   0x03u     /* UIC DME_PEER_GET */
#define HKS_DESC_FN    0x01u     /* QUERY function: standard read request */
#define HKS_DESC_OP    0x01u     /* QUERY opcode: READ DESCRIPTOR */
#define HKS_IDN_DEVICE 0x00u
#define HKS_IDN_UNIT   0x02u
#define HKS_IDN_GEOM   0x07u

static void
hks_line2(const char *what, uint32_t a, uint32_t b, uint32_t c, uint32_t d)
{
	char line[HK_COLS + 1];
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs-s1: ");
	hk_cat(line, HK_COLS, what);
	hk_cat(line, HK_COLS, " ");
	hk_cat_hex(line, HK_COLS, a);
	hk_cat(line, HK_COLS, " ");
	hk_cat_hex(line, HK_COLS, b);
	hk_cat(line, HK_COLS, " ");
	hk_cat_hex(line, HK_COLS, c);
	hk_cat(line, HK_COLS, " ");
	hk_cat_hex(line, HK_COLS, d);
	hku_log(line);
}

static uint32_t
hks_peer_get(uint32_t attr, uint32_t *val)
{
	return hki_uic(HKS_PEER_GET, attr << 16, 0, 0, val, 100);
}

/* QUERY READ DESCRIPTOR idn/index; on success the descriptor starts at hku_ucd + HKU_RESP + 32, length in *len. */
static uint32_t
hks_desc(uint32_t idn, uint32_t index, uint32_t *len)
{
	uint32_t ocs = 0xff, rc;
	const uint8_t *q = hku_ucd + HKU_RESP;

	hku_zero(hku_ucd, sizeof(hku_ucd));
	hku_ucd[0] = 0x16;                                        /* QUERY REQUEST */
	hku_ucd[5] = HKS_DESC_FN;
	hku_ucd[12] = HKS_DESC_OP;
	hku_ucd[13] = (uint8_t)idn;
	hku_ucd[14] = (uint8_t)index;
	hku_ucd[18] = 0;
	hku_ucd[19] = 0xff;                                       /* LENGTH: up to 255 bytes */
	rc = hki_xfer(0, 0, 200, &ocs);
	if (rc == 0 && (q[0] != 0x36 || q[6] != 0)) {
		rc = 0x50 | ((uint32_t)q[6] << 8);
	}
	*len = (uint32_t)q[10] << 8 | q[11];                      /* data segment length */
	if (rc == 0 && (*len < 2 || *len > 255)) {
		rc = 0x51;
	}
	return rc;
}

static void
hki_s1(void)
{
	static const uint16_t attrs[] = { 0x1560, 0x1561, 0x1568, 0x156a, 0x1571, 0x1580, 0x1581, 0x1583, 0x1587 };
	const uint8_t *d = hku_ucd + HKU_RESP + 32;
	uint32_t rc, len, lv, pv, lr, pr;

	/* 1 + 4: capability, MCQ capability and auto-hibernate after HCE=1 */
	hks_line2("regs after HCE: CAP MCQCAP AHIT HCS", hku_rd(HKU_CAP), hku_rd(HKU_MCQCAP), hku_rd(HKU_AHIT), hku_rd(HKU_HCS));
	/* 2: local and peer PA attributes (rc in the high bits of the first pair word) */
	for (uint32_t i = 0; i < sizeof(attrs) / sizeof(attrs[0]); i++) {
		lv = pv = 0xffffffffu;
		lr = hki_dme_get(attrs[i], &lv);
		pr = hks_peer_get(attrs[i], &pv);
		hks_line2("attr local(rc,val) peer(rc,val)", (uint32_t)attrs[i] << 16 | lr, lv, pr, pv);
	}
	/* 3: descriptors */
	len = 0;
	rc = hks_desc(HKS_IDN_DEVICE, 0, &len);
	if (rc == 0 && len >= 26) {
		hks_line2("device desc: len bNumberLU wSpecVersion wManufacturerID", len, d[6],
		    (uint32_t)d[16] << 8 | d[17], (uint32_t)d[24] << 8 | d[25]);
	} else {
		hks_line2("device desc FAILED rc len", rc, len, 0, 0);
	}
	len = 0;
	rc = hks_desc(HKS_IDN_GEOM, 0, &len);
	if (rc == 0 && len >= 25) {
		hks_line2("geometry desc: len bMaxNumberLU bAllocationUnitSize bMinAddrBlockSize", len, d[12], d[23], d[24]);
	} else {
		hks_line2("geometry desc FAILED rc len", rc, len, 0, 0);
	}
	len = 0;
	rc = hks_desc(HKS_IDN_UNIT, 2, &len);
	if (rc == 0 && len >= 19) {
		uint64_t cnt = 0;
		for (uint32_t i = 0; i < 8; i++) {
			cnt = cnt << 8 | d[11 + i];
		}
		hks_line2("unit desc LU2: len LUEnable<<8|WriteProtect bLogicalBlockSize(log2) count_lo", len,
		    (uint32_t)d[3] << 8 | d[5], d[10], (uint32_t)cnt);
		hks_line2("unit desc LU2: count_hi unit-index", (uint32_t)(cnt >> 32), d[2], 0, 0);
	} else {
		hks_line2("unit desc LU2 FAILED rc len", rc, len, 0, 0);
	}
	hku_log("K-ufs-s1: done");
}
/* ==== HAKIOS-UFS-S1 END ==== */

void
hakios_pulse_start(void)
{
	uint64_t deadline;

	/* v35f: the GIC mapping and the first K-gic dump moved into the pulse (when the diagnostics start, hakios-diag-delay). */
	hk_t0 = hk_now();
	hk_last_progress = hk_t0;
	(void)PE_parse_boot_argn("hakios-stall", &hk_stall_s, sizeof(hk_stall_s));
	(void)PE_parse_boot_argn("hakios-stop-after", &hk_limit_s, sizeof(hk_limit_s));
	(void)PE_parse_boot_argn("hakios-test-reset", &hk_test_reset, sizeof(hk_test_reset));
	if (hk_test_reset != 0) {
		hk_prog_add("C: PSCI reset test armed: the exit (hold, PSCI SYSTEM_RESET) at k3=hakios-test-reset s", HK_RED, NULL);
	}
	hk_pulse_call = thread_call_allocate_with_options(hk_pulse, NULL, THREAD_CALL_PRIORITY_KERNEL_HIGH, 0);
	if (hk_pulse_call == NULL) {
		hakios_prz_puts("[HAKIOS-XNU] pulse: thread_call_allocate failed\n");
		return;
	}
	clock_interval_to_deadline(1, NSEC_PER_SEC, &deadline);
	thread_call_enter_delayed(hk_pulse_call, deadline);
	hakios_prz_puts("[HAKIOS-XNU] pulse armed (1 s): deadlines first (stall, stop-after), then the watchdog kick; markers no longer kick\n");
	hku_start();   /* v13: the read-only UFS probe (hakios-ufs=1 only) */
}
'''

edit('pexpert/arm/pe_init.c', '\nstatic void\ncheck_for_panic_log(void)\n', WRITER + '\nstatic void\ncheck_for_panic_log(void)\n')
edit('pexpert/arm/pe_init.c',
     '\tcheck_for_panic_log();\n\n\tif (PE_state.video.v_display) {',
     '\thakios_prz_init();   /* (v6: already done after arm_vm_init; kept for safety, it is idempotent) */\n'
     '\thakios_mark("K5b PE_create_console: panic-region lookup (CONFIG_XNU_DT_PANIC_REGION: ADT /pram only)");\n'
     '\tcheck_for_panic_log();\n'
     '\thakios_mark(gPanicBase ? "K5c panic region mapped (from the ADT)" : "K5c no panic region (none in the ADT)");\n'
     '\thakios_mark(PE_state.video.v_display ? "K5d initialize console: graphics mode" : "K5d initialize console: text mode");\n\n'
     '\tif (PE_state.video.v_display) {')
# v6: the hook sits at the entry of console_write / console_write_unbuffered, BEFORE their disableConsoleOutput
# check: in graphics mode XNU pauses the console after IOKit starts (gc_pause), and the v6 QEMU run showed that a
# hook below that check (v5: _cnputc) loses every printf from then on.
edit('osfmk/console/serial_console.c',
     'void\nconsole_write(char *str, int size)\n{\n\tif (disableConsoleOutput) {\n',
     'extern void hakios_prz_putc(char c);\nextern void hakios_prz_write(const char *s, int n);\nextern void hakios_scr_putc(char c);\n\nvoid\nconsole_write(char *str, int size)\n{\n'
     '\thakios_prz_write(str, size);  /* HakiOS: every console byte into the ramoops zone (v35: the whole buffer under the ring lock) */\n'
     '\tfor (int hakios_i = 0; str != NULL && hakios_i < size; hakios_i++) {\n'
     '\t\thakios_scr_putc(str[hakios_i]);  /* HakiOS v7: and into the screen log */\n\t}\n'
     '\tif (disableConsoleOutput) {\n')
edit('osfmk/console/serial_console.c',
     'void\nconsole_write_unbuffered(char c)\n{\n\tif (disableConsoleOutput) {\n',
     'void\nconsole_write_unbuffered(char c)\n{\n\thakios_prz_putc(c);  /* HakiOS */\n\thakios_scr_putc(c);\n\tif (disableConsoleOutput) {\n')
# v6: bsd_init's 46 stage notes (normally boot_progress_stage, a no-op here) become ring markers.
edit('bsd/kern/kern_exec.c',
     '\tif (data_error) panic("offline scratch Data mount failed: %d", data_error);\n#if defined(XNU_BOOT_PROGRESS) && XNU_BOOT_PROGRESS\n',
     '\tif (data_error) panic("offline scratch Data mount failed: %d", data_error);\n'
     '#if !(defined(XNU_BOOT_PROGRESS) && XNU_BOOT_PROGRESS)\n'
     '\t{\n\t\t/* HakiOS v19 (gen19.py): UniXNU-sirius ac0c900 BootWatchdogPolicy.c (skip-setup prefs, launchd job policy); logged, not fatal. */\n'
     '\t\textern int sheng_boot_watchdog_policy(void *, uint64_t);\n'
     '\t\tint hk_policy = sheng_boot_watchdog_policy(p, (uint64_t)scratch_addr);\n'
     '\t\tprintf("HakiOS launch policy (sirius BootWatchdogPolicy): %d\\n", hk_policy);\n\t}\n#endif\n'
     '#if defined(XNU_BOOT_PROGRESS) && XNU_BOOT_PROGRESS\n')
edit('bsd/kern/bsd_init.c',
     '#else\n#define bsd_init_kprintf(x, ...) boot_progress_stage("bsd_init: " x)\n#endif\n',
     '#else\nextern void hakios_mark(const char *s);\n#define bsd_init_kprintf(x, ...) hakios_mark("bsd_init: " x)   /* HakiOS v6 */\n#endif\n')
edit('osfmk/arm64/sleh.c',
     '#pragma unused (state, esr, far)\n\tpanic_plain("Unhandled implementation specific error\\n");',
     '\t/* HakiOS: name the syndrome and the PC; an SError reaches here through sleh_serror. */\n'
     '\tpanic_plain("Unhandled implementation specific error: ESR 0x%x FAR 0x%lx PC 0x%llx\\n", esr, (unsigned long)far,\n'
     '\t    (unsigned long long)get_saved_state_pc(state));')


# ---- v7: the boot_progress hooks drive the screen log ----
edit('osfmk/kern/boot_progress.h',
     """#else
#define boot_progress_init() ((void)0)
#define boot_progress_start() ((void)0)
#define boot_progress_active() 0
#define boot_progress_bind(...) ((void)0)
static inline void boot_progress_putc(char c) { (void)c; }
#define boot_progress_stage(s) ((void)0)
#define boot_progress_irq(...) ((void)0)
#define boot_progress_poll() ((void)0)
#define boot_progress_user_breakpoint(...) ((void)0)
#define boot_progress_user_abort(...) ((void)0)
#define boot_progress_critical_exit(...) ((void)0)
#define boot_progress_process_stage(...) ((void)0)
#define boot_progress_exit(...) ((void)0)
#endif""",
     """#else
/* HakiOS v7 (TB375FC): without the boot-progress layer these hooks drive the HakiOS screen log (pexpert/arm/pe_init.c). */
int hakios_bp_active(void);
void hakios_bp_bind(uintptr_t base, unsigned w, unsigned h, unsigned rb, unsigned depth);
void hakios_bp_stage(const char *s);
void hakios_bp_irq(uint64_t pc);
void hakios_bp_user_fault(int kind, uint64_t pc, uint64_t esr, uint64_t far);
void hakios_bp_user_fault2(int kind, uint64_t pc, uint64_t lr, uint64_t sp, uint64_t x0, uint64_t x1, uint64_t x2, uint64_t esr, uint64_t far, uint64_t slide);
void hakios_bp_exit2(int pid, const char *name, int rv, unsigned ns, uint64_t code);
void hakios_bp_critical_exit(int pid, const char *what);
void hakios_bp_exit(int pid, const char *name, int rv);
void hakios_bp_process_stage(int pid, const char *name, const char *stage);
#define boot_progress_init() ((void)0)
#define boot_progress_start() ((void)0)
#define boot_progress_active() hakios_bp_active()
#define boot_progress_bind(b, w, h, r, d) hakios_bp_bind((uintptr_t)(b), (w), (h), (r), (d))
static inline void boot_progress_putc(char c) { (void)c; }   /* console bytes reach the log at console_write */
#define boot_progress_stage(s) hakios_bp_stage(s)
#define boot_progress_irq(pc, cpsr, sp) hakios_bp_irq((uint64_t)(pc))
#define boot_progress_poll() ((void)0)
/* v19 (gen19.py): the whole saved state and the task's shared-region slide (sleh.c sees struct task). */
#define HAKIOS_UF(kind, state, esr, far) hakios_bp_user_fault2((kind), (uint64_t)get_saved_state_pc(state), (uint64_t)get_saved_state_lr(state), (uint64_t)get_saved_state_sp(state), (uint64_t)get_saved_state_reg((state), 0), (uint64_t)get_saved_state_reg((state), 1), (uint64_t)get_saved_state_reg((state), 2), (uint64_t)(esr), (uint64_t)(far), (uint64_t)(uint32_t)current_task()->task_shared_region_slide)
#define boot_progress_user_breakpoint(state, esr) HAKIOS_UF(0, (state), (esr), 0)
#define boot_progress_user_abort(state, esr, far) HAKIOS_UF(1, (state), (esr), (far))
#define boot_progress_critical_exit(pid, buf, size) hakios_bp_critical_exit((pid), (buf))
#define boot_progress_process_stage(pid, name, stage) hakios_bp_process_stage((pid), (name), (stage))
#define boot_progress_exit(pid, name, rv, ns, code) hakios_bp_exit2((pid), (name), (int)(rv), (unsigned)(ns), (uint64_t)(code))
#endif""")
# v8: the first-WFI marker, right before cpu_idle's WFI (wfi=1 only; wfi=0 never gets here).
edit('osfmk/arm64/cpu.c', '\t\t__builtin_arm_dsb(DSB_SY);\n#if HAS_RETENTION_STATE\n\t\tarm64_retention_wfi();\n',
     '\t\t{\n\t\t\textern void hakios_before_wfi(void);\n\t\t\thakios_before_wfi();   /* HakiOS v8 */\n\t\t}\n'
     '\t\t__builtin_arm_dsb(DSB_SY);\n#if HAS_RETENTION_STATE\n\t\tarm64_retention_wfi();\n')
# v11w: hakios-idle=1 with cpus=1 ignores SIGPdisabled (never cleared without an IPI), and the time after each WFI.
edit('osfmk/arm64/cpu.c', '\t} else if (__improbable(cpu_data_ptr->cpu_signal & SIGPdisabled)) {\n\t\tidle_disallowed = true;\n\t}\n',
     '\t} else if (__improbable(cpu_data_ptr->cpu_signal & SIGPdisabled)) {\n'
     '\t\t/* HakiOS v11w: with cpus=1 no IPI ever clears SIGPdisabled; one CPU needs none to be woken (the timer\n'
     '\t\t * interrupt does it), so hakios-idle=1 lets it idle anyway. */\n'
     '\t\textern int hakios_idle_uniproc(void);\n\t\tif (!hakios_idle_uniproc()) {\n\t\t\tidle_disallowed = true;\n\t\t}\n\t}\n')
edit('osfmk/arm64/cpu.c', '\t\t__builtin_arm_wfi();\n#endif\n',
     '\t\t__builtin_arm_wfi();\n#endif\n\t\t{\n\t\t\textern void hakios_after_wfi(void);\n\t\t\thakios_after_wfi();   /* HakiOS v11w */\n\t\t}\n')
# kprintf keeps its normal sink (console_write_unbuffered here: no UART), which feeds the ring and the screen log.
edit('pexpert/arm/pe_kprintf.c', '\tif (boot_progress_active()) { PE_kputc = boot_progress_putc; return; }\n',
     '\t/* HakiOS v7: no boot-progress sink; kprintf goes to console_write_unbuffered, which feeds the ring and the screen log. */\n')

# ---- v6: early markers (C) ----
MARK_DECL = 'extern void hakios_prz_init(void);\nextern void hakios_mark(const char *s);\n'
edit('osfmk/arm/arm_init.c', '\tarm_vm_init(xmaxmem, args);\n\tboot_progress_stage("arm_vm_init returned");\n',
     '\tarm_vm_init(xmaxmem, args);\n\tboot_progress_stage("arm_vm_init returned");\n'
     '\thakios_prz_init();   /* HakiOS v6: the ramoops ring, as early as ml_io_map works */\n'
     '\thakios_mark("K3 arm_init: arm_vm_init returned, MMU on, ring mapped");\n')
edit('osfmk/arm/arm_init.c', '\t/* Setup debugging output. */\n\tconst unsigned int serial_exists = serial_init();\n',
     '\t/* Setup debugging output. */\n\thakios_mark("K4 serial_init");\n\tconst unsigned int serial_exists = serial_init();\n')
edit('osfmk/arm/arm_init.c', '\tPE_create_console();\n\n\t/* setup console output */\n\tPE_init_printf(FALSE);\n',
     '\thakios_mark("K5 PE_create_console");\n\tPE_create_console();\n\thakios_mark("K6 PE_create_console returned");\n\n'
     '\t/* setup console output */\n\tPE_init_printf(FALSE);\n\thakios_mark("K7 PE_init_printf returned");\n')
edit('osfmk/arm/arm_init.c', '\t__stack_chk_guard &= ~(0xFFULL << 8);\n\tmachine_startup(args);\n',
     '\t__stack_chk_guard &= ~(0xFFULL << 8);\n\thakios_mark("K8 machine_startup");\n\tmachine_startup(args);\n')
edit('osfmk/arm/arm_init.c', '\nvoid\narm_init(\n', '\n' + MARK_DECL + '\nvoid\narm_init(\n')
edit('osfmk/kern/startup.c', '\nvoid\nkernel_bootstrap(void)\n{\n',
     '\nextern void hakios_mark(const char *s);\n\nvoid\nkernel_bootstrap(void)\n{\n')
edit('osfmk/kern/startup.c', '\tthread_t        thread;\n\tchar            namep[16];\n',
     '\tthread_t        thread;\n\tchar            namep[16];\n\n\thakios_mark("K9 kernel_bootstrap");\n')
edit('osfmk/kern/startup.c', 'kernel_bootstrap_thread(void)\n{\n\tprocessor_t processor = current_processor();\n',
     'kernel_bootstrap_thread(void)\n{\n\tprocessor_t processor = current_processor();\n\n\thakios_mark("K10 kernel_bootstrap_thread (the first thread; v4 stopped here)");\n')
edit('osfmk/kern/startup.c', '\tPE_init_iokit();\n',
     '\t{\n\t\textern void hakios_pulse_start(void);\n\t\thakios_pulse_start();   /* HakiOS v7: thread calls are up (STARTUP_SUB_THREAD_CALL) */\n\t}\n'
     '\thakios_mark("K11 PE_init_iokit");\n\tPE_init_iokit();\n\thakios_mark("K12 PE_init_iokit returned");\n')
edit('osfmk/kern/startup.c', '\tbsd_init();\n', '\thakios_mark("K13 bsd_init");\n\tbsd_init();\n')

# ---- v6: physical markers and the watchdog at the kernel entry (start.s, MMU off) ----
EARLY = r"""
/*
 * HakiOS v6 (TB375FC): hakios_early_mark appends the NUL-terminated string at x16 to the ramoops PMSG ring at
 * physical 0x480f0000 (DBGC: sig, start, size, data; 0x80000 bytes), as the UEFI and the C writer do. MMU off:
 * every data access is Device memory, so the bytes go straight to DRAM. Return through x17; clobbers x9-x15.
 */
	.text
	.align 2
	.globl EXT(hakios_early_mark)
LEXT(hakios_early_mark)
	movz	x9, #0x0000
	movk	x9, #0x480f, lsl #16
	ldr	w10, [x9]
	ldr	w11, [x9, #4]
	ldr	w12, [x9, #8]
	movz	w13, #0xfff4
	movk	w13, #0x7, lsl #16
	movz	w14, #0x4244
	movk	w14, #0x4347, lsl #16
	cmp	w10, w14
	b.ne	3f
	cmp	w11, w13
	b.hs	3f
	cmp	w12, w13
	b.ls	1f
3:
	str	w14, [x9]
	mov	w11, #0
	mov	w12, #0
1:
	ldrb	w15, [x16], #1
	cbz	w15, 2f
	add	x10, x9, #12
	strb	w15, [x10, w11, uxtw]
	add	w11, w11, #1
	cmp	w11, w13
	csel	w11, wzr, w11, eq
	cmp	w12, w13
	cinc	w12, w12, lo
	b	1b
2:
	str	w11, [x9, #4]
	str	w12, [x9, #8]
	dsb	sy
	br	x17

Lhakios_k1:
	.asciz "\n[HAKIOS-XNU] K1 kernel entry (start_first_cpu, MMU off); TOPRGU watchdog armed: reset in 31 s\n"
Lhakios_k2:
	.asciz "[HAKIOS-XNU] K2 boot CPU: MMU and caches on next\n"
	.align 2
"""
K1 = """	mov		x20, x0
	mov		x21, #0

	/* HakiOS v6: the MT6897 TOPRGU watchdog (0x1c00a000), with the values our loader proved on this board
	 * (fbdiag, 2026-11-27: the timeout reset the tablet through AEE_LK): LENGTH 31 s (the field's maximum),
	 * RESTART, MODE key|0x7d (v11: the preloader's own value, EN|EXTEN|IRQ|DUAL; was key|0x80|EN). The FD's DarwinBoot
	 * arms (still key|0x81) are overridden here. Nothing kicks it. Then marker K1, physical. */
	movz	x9, #0xa000
	movk	x9, #0x1c00, lsl #16
	movz	w10, #0xf808
	str	w10, [x9, #4]
	movz	w10, #0x1971
	str	w10, [x9, #8]
	movz	w10, #0x007d
	movk	w10, #0x2200, lsl #16
	str	w10, [x9]
	dsb	sy
	adrp	x16, Lhakios_k1@page
	add	x16, x16, Lhakios_k1@pageoff
	adr	x17, 9f
	b	EXT(hakios_early_mark)
9:
"""
edit('osfmk/arm64/start.s', '\tmov\t\tx20, x0\n\tmov\t\tx21, #0\n\n\t// Set low reset vector before attempting any loads\n',
     K1 + '\n\t// Set low reset vector before attempting any loads\n')
edit('osfmk/arm64/start.s', '\t// Enable caches, MMU, ROP and JOP\n\tMOV64   x0, SCTLR_EL1_DEFAULT\n',
     '\t/* HakiOS v6: marker K2, boot CPU only (x21 == 0), physical */\n\tcbnz\tx21, 8f\n'
     '\tadrp\tx16, Lhakios_k2@page\n\tadd\tx16, x16, Lhakios_k2@pageoff\n\tadr\tx17, 8f\n\tb\tEXT(hakios_early_mark)\n8:\n'
     '\t// Enable caches, MMU, ROP and JOP\n\tMOV64   x0, SCTLR_EL1_DEFAULT\n')
path = tree / 'osfmk/arm64/start.s'
path.write_text(path.read_text() + EARLY)
# v43 (gen43.py) / v44 (gen44.py): thread_timer_expire counts timer-ended waits per core (counters only).
edit('osfmk/kern/sched_prim.c', 'void\nthread_timer_expire(void *p0, __unused void *p1)\n', '/* HakiOS v44 (gen44.py): per core, waits ended by their timer (successful timeout wakeups) and how many of them were\n * clock_delay_until waits (IODelay/IOSleep/delay). Counters only. */\nuint32_t hakios_texp_count[8], hakios_texp_delay[8];\n\nvoid\nthread_timer_expire(void *p0, __unused void *p1)\n')
edit('osfmk/kern/sched_prim.c', '\tif (thread->wait_timer_armed) {\n\t\tthread->wait_timer_armed = false;\n\t\tclear_wait_internal(thread, THREAD_TIMED_OUT);\n', '\tif (thread->wait_timer_armed) {\n\t\tthread->wait_timer_armed = false;\n\t\t{\t/* HakiOS v44 (gen44.py) */\n\t\t\tconst int hk_delay = thread->wait_event == (event64_t)(uintptr_t)&clock_delay_until;\n\t\t\tif (clear_wait_internal(thread, THREAD_TIMED_OUT) == KERN_SUCCESS) {\n\t\t\t\tuint32_t hc = (uint32_t)cpu_number() & 7;\n\t\t\t\thakios_texp_count[hc]++;\n\t\t\t\tif (hk_delay) {\n\t\t\t\t\thakios_texp_delay[hc]++;\n\t\t\t\t}\n\t\t\t}\n\t\t}\n')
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
