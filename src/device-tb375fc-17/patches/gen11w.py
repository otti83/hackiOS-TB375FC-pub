"""v11w: a real idle on the boot CPU with cpus=1, gated by the boot-arg hakios-idle=1 (see
notes/unixnu-analysis/stage2-v11w-idle.md).

Root cause [V]: cpu_idle() (osfmk/arm64/cpu.c) returns through idle_disallowed while the boot CPU's cpu_signal still
has SIGPdisabled set. Only the first IPI the CPU takes clears it (cpu_signal_handler_internal, osfmk/arm/cpu_common.c);
PE_cpu_machine_init sends a self-IPI for that, but on this board (cpus=1, ArmCpu's armcpu-self-ipi off) no IPI ever
arrives, so idle never reaches its WFI and the CPU spins (the wfi= boot-arg does not matter).

Change: with hakios-idle=1 AND cpus=1 (both boot-args), cpu_idle ignores SIGPdisabled. One CPU needs no IPI to be woken:
the next timer deadline is already programmed (rtclock), and WFI wakes on the pending timer interrupt even with DAIF
masked; cpu_idle_exit / Idle_load_context then take it through XNU's own path. idle_enable (jtag) still disables idle.
Diagnostics: hakios_after_wfi() right after the WFI counts the ticks spent in WFI; the first return writes
"K-idle: first WFI returned after <us> us" into the ring and the progress column; the status line shows idle=<n>%;
the 1 s pulse writes an "idle:" line into the ring every 10 s. Without hakios-idle=1 the kernel behaves as v11.
"""
from pathlib import Path
src = Path('/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches/make-hakios-ramoops-console.py')
t = src.read_text()


def rep(a, b, n=1):
    global t
    assert t.count(a) == n, (t.count(a), a[:100])
    t = t.replace(a, b)


rep('''15. The pulse checks the stall / limit / test deadlines BEFORE it kicks,''',
    '''v11w: hakios-idle=1 with cpus=1 lets cpu_idle WFI although SIGPdisabled is still set (no IPI ever clears it with
    cpus=1); hakios_after_wfi() measures the time in WFI (status idle=<n>%, ring "idle:" every 10 s) and marks the first
    return ("K-idle: first WFI returned"). Without hakios-idle=1 nothing changes.
15. The pulse checks the stall / limit / test deadlines BEFORE it kicks,''')

rep('''static uint64_t hk_tk3, hk_wfis;   /* v8: CNTPCT at K3 (ring mapped); WFIs executed by cpu_idle */
''', '''static uint64_t hk_tk3, hk_wfis;   /* v8: CNTPCT at K3 (ring mapped); WFIs executed by cpu_idle */
static uint64_t hk_wfi_t0, hk_wfi_ticks, hk_wfi_first;   /* v11w: CNTPCT at the last WFI entry, ticks in WFI, first WFI */
static uint32_t hk_idle_arg;       /* v11w: hakios-idle=1 and cpus=1: cpu_idle may WFI although SIGPdisabled is set */
static volatile int hk_wfi_back;   /* v11w: the first WFI has returned */
''')

rep('''	(void)PE_parse_boot_argn("hakios-test", &hk_test, sizeof(hk_test));
''', '''	(void)PE_parse_boot_argn("hakios-test", &hk_test, sizeof(hk_test));
	{
		uint32_t idle = 0, cpus = 0;   /* v11w */
		(void)PE_parse_boot_argn("hakios-idle", &idle, sizeof(idle));
		(void)PE_parse_boot_argn("cpus", &cpus, sizeof(cpus));
		hk_idle_arg = (idle == 1 && cpus == 1);
	}
''')

rep('''	hk_cat(s, HK_SCOLS, " wfi=");
	hk_cat_dec(s, HK_SCOLS, hk_wfis);
''', '''	hk_cat(s, HK_SCOLS, " wfi=");
	hk_cat_dec(s, HK_SCOLS, hk_wfis);
	if (hk_wfi_first != 0) {   /* v11w */
		uint64_t span = hk_now() - hk_wfi_first;
		hk_cat(s, HK_SCOLS, " idle=");
		hk_cat_dec(s, HK_SCOLS, span ? hk_wfi_ticks * 100 / span : 0);
		hk_cat(s, HK_SCOLS, "%");
	}
''')

rep('''void
hakios_before_wfi(void)
{
	if (hk_wfis++ == 0) {
''', '''int hakios_idle_uniproc(void);

/* v11w: cpu_idle asks this when SIGPdisabled is still set: nonzero = idle (WFI) anyway (hakios-idle=1 and cpus=1). */
int
hakios_idle_uniproc(void)
{
	return hk_idle_arg != 0;
}

void
hakios_before_wfi(void)
{
	hk_wfi_t0 = hk_now();   /* v11w */
	if (hk_wfi_first == 0) {
		hk_wfi_first = hk_wfi_t0;
	}
	if (hk_wfis++ == 0) {
''')

rep('''void
hakios_bp_irq(uint64_t pc)
{''', '''/* v11w: called by cpu_idle right after its WFI (interrupts still masked). */
void hakios_after_wfi(void);

void
hakios_after_wfi(void)
{
	uint64_t now = hk_now();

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
		hk_cat(line, HK_COLS, " us (woken by an interrupt)");
		hakios_prz_puts("[HAKIOS-XNU] ");
		hakios_prz_puts(line);
		hakios_prz_putc('\\n');
		hk_prog_add(line, HK_GREEN, NULL);
		if (hk_fb != NULL && !hk_frozen && hk_lock()) {
			hk_status_draw();
			hk_unlock();
		}
		__builtin_arm_dsb(0xf);
	}
}

void
hakios_bp_irq(uint64_t pc)
{''')

rep('''	hk_pulses++;
''', '''	hk_pulses++;
	if (hk_wfi_first != 0 && (hk_pulses % 10) == 0) {   /* v11w: the idle figures into the ring every 10 s */
		char line[HK_COLS + 1];
		uint64_t span = now - hk_wfi_first;
		line[0] = 0;
		hk_cat(line, HK_COLS, "idle: wfi=");
		hk_cat_dec(line, HK_COLS, hk_wfis);
		hk_cat(line, HK_COLS, " idle=");
		hk_cat_dec(line, HK_COLS, span ? hk_wfi_ticks * 100 / span : 0);
		hk_cat(line, HK_COLS, "% irq=");
		hk_cat_dec(line, HK_COLS, hk_irqs);
		hk_cat(line, HK_COLS, " pulse=");
		hk_cat_dec(line, HK_COLS, hk_pulses);
		hakios_prz_puts("[HAKIOS-XNU] ");
		hakios_prz_puts(line);
		hakios_prz_putc('\\n');
	}
''')

# the two cpu.c edits, after the v8 first-WFI edit
rep('''# kprintf keeps its normal sink (console_write_unbuffered here: no UART), which feeds the ring and the screen log.
''', '''# v11w: hakios-idle=1 with cpus=1 ignores SIGPdisabled (never cleared without an IPI), and the time after each WFI.
edit('osfmk/arm64/cpu.c', '\\t} else if (__improbable(cpu_data_ptr->cpu_signal & SIGPdisabled)) {\\n\\t\\tidle_disallowed = true;\\n\\t}\\n',
     '\\t} else if (__improbable(cpu_data_ptr->cpu_signal & SIGPdisabled)) {\\n'
     '\\t\\t/* HakiOS v11w: with cpus=1 no IPI ever clears SIGPdisabled; one CPU needs none to be woken (the timer\\n'
     '\\t\\t * interrupt does it), so hakios-idle=1 lets it idle anyway. */\\n'
     '\\t\\textern int hakios_idle_uniproc(void);\\n\\t\\tif (!hakios_idle_uniproc()) {\\n\\t\\t\\tidle_disallowed = true;\\n\\t\\t}\\n\\t}\\n')
edit('osfmk/arm64/cpu.c', '\\t\\t__builtin_arm_wfi();\\n#endif\\n',
     '\\t\\t__builtin_arm_wfi();\\n#endif\\n\\t\\t{\\n\\t\\t\\textern void hakios_after_wfi(void);\\n\\t\\t\\thakios_after_wfi();   /* HakiOS v11w */\\n\\t\\t}\\n')
# kprintf keeps its normal sink (console_write_unbuffered here: no UART), which feeds the ring and the screen log.
''')
rep('#define HK_VER "v11"', '#define HK_VER "v11w"')
src.write_text(t)
print('gen11w: ok')
