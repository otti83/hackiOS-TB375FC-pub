#!/usr/bin/env python3
"""v19: user-fault / exit crash visibility, the screen hand-off to the iOS display, and the launch policy hook. Applied after gen18d.py.

1. Crash visibility (port of billyham07/UniXNU-tb375fc cc4da0e package/Tb375fcDiagGlue.c tb375fc_glue_user_fault /
   tb375fc_glue_exit, BSD-2-Clause-Patent, into our ring hooks): the sleh.c user breakpoint/abort hooks now pass the whole saved
   state; the ring line carries pid, process name, pc, lr, sp, x0-x2, esr, far and the task's shared-region slide (so a shared
   cache PC can be symbolized offline). Exits with a nonzero rv or an exit reason go to the ring with namespace/code.
   Budget 400 fault lines; identical lines still collapse (distinct PCs/pids are distinct lines).
2. hakios_screen_yield(): the HakiOS screen log stops drawing (hk_fb = NULL) when the iOS display takes the framebuffer
   (called from kits/tb375fc/LegacyDisplayStubs.c boot_progress_prepare_scanout). hakios-screen-yield=0 keeps drawing.
3. kern_exec.c: without XNU_BOOT_PROGRESS the framework never calls sheng_boot_watchdog_policy (UniXNU-sirius ac0c900
   package/BootWatchdogPolicy.c, linked from the display archive): call it after the Data mount, and log instead of panicking on
   an error (the policy is a bring-up aid). A weak no-op default in pe_init.c covers a kernel without the display archive.
"""
from pathlib import Path
src = Path('/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches/make-hakios-ramoops-console.py')
t = src.read_text()


def rep(a, b, n=1):
    global t
    assert t.count(a) == n, (t.count(a), a[:120])
    t = t.replace(a, b)


# 1a. The boot_progress.h macros (both prototype lists, the macros themselves).
rep('void hakios_bp_user_fault(int kind, uint64_t pc, uint64_t esr, uint64_t far);\n',
    'void hakios_bp_user_fault(int kind, uint64_t pc, uint64_t esr, uint64_t far);\n'
    'void hakios_bp_user_fault2(int kind, uint64_t pc, uint64_t lr, uint64_t sp, uint64_t x0, uint64_t x1, uint64_t x2, '
    'uint64_t esr, uint64_t far, uint64_t slide);\n'
    'void hakios_bp_exit2(int pid, const char *name, int rv, unsigned ns, uint64_t code);\n', 2)
rep('#define boot_progress_user_breakpoint(state, esr) hakios_bp_user_fault(0, (uint64_t)get_saved_state_pc(state), (uint64_t)(esr), 0)\n'
    '#define boot_progress_user_abort(state, esr, far) hakios_bp_user_fault(1, (uint64_t)get_saved_state_pc(state), (uint64_t)(esr), (uint64_t)(far))\n',
    '/* v19 (gen19.py): the whole saved state and the task\'s shared-region slide (sleh.c sees struct task). */\n'
    '#define HAKIOS_UF(kind, state, esr, far) hakios_bp_user_fault2((kind), (uint64_t)get_saved_state_pc(state), '
    '(uint64_t)get_saved_state_lr(state), (uint64_t)get_saved_state_sp(state), (uint64_t)get_saved_state_reg((state), 0), '
    '(uint64_t)get_saved_state_reg((state), 1), (uint64_t)get_saved_state_reg((state), 2), (uint64_t)(esr), (uint64_t)(far), '
    '(uint64_t)(uint32_t)current_task()->task_shared_region_slide)\n'
    '#define boot_progress_user_breakpoint(state, esr) HAKIOS_UF(0, (state), (esr), 0)\n'
    '#define boot_progress_user_abort(state, esr, far) HAKIOS_UF(1, (state), (esr), (far))\n')
rep('#define boot_progress_exit(pid, name, rv, ns, code) hakios_bp_exit((pid), (name), (int)(rv))\n',
    '#define boot_progress_exit(pid, name, rv, ns, code) hakios_bp_exit2((pid), (name), (int)(rv), (unsigned)(ns), (uint64_t)(code))\n')

# 1b + 2. The new writer functions, before hakios_bp_process_stage's definition (inside WRITER, raw string).
rep('''void
hakios_bp_process_stage(int pid, const char *name, const char *stage)
{
''', '''/* v19 (gen19.py): crash visibility, after billyham07/UniXNU-tb375fc cc4da0e package/Tb375fcDiagGlue.c (BSD-2-Clause-Patent). */
extern int proc_selfpid(void);
extern void proc_selfname(char *buf, int size);
static uint32_t hk_ufault_lines;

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
	hakios_prz_putc('\\n');
	line[HK_COLS] = 0;
	hk_prog_add(line, HK_RED, NULL);
}

void
hakios_bp_exit2(int pid, const char *name, int rv, unsigned ns, uint64_t code)
{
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
		hakios_prz_putc('\\n');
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

void
hakios_screen_yield(void)
{
	uint32_t yield = 1;
	(void)PE_parse_boot_argn("hakios-screen-yield", &yield, sizeof(yield));
	if (yield == 0 || hk_fb == NULL) {
		return;
	}
	hakios_prz_puts("[HAKIOS-XNU] screen: the GOP framebuffer is handed to the iOS display (screen log stops; ring log continues)\\n");
	hk_fb = NULL;
}

void
hakios_bp_process_stage(int pid, const char *name, const char *stage)
{
''')

# 3. The launch policy after the Data mount (kern_exec.c), only for the display build and without BOOT_PROGRESS.
rep("edit('bsd/kern/bsd_init.c',", '''edit('bsd/kern/kern_exec.c',
     '\\tif (data_error) panic("offline scratch Data mount failed: %d", data_error);\\n#if defined(XNU_BOOT_PROGRESS) && XNU_BOOT_PROGRESS\\n',
     '\\tif (data_error) panic("offline scratch Data mount failed: %d", data_error);\\n'
     '#if !(defined(XNU_BOOT_PROGRESS) && XNU_BOOT_PROGRESS)\\n'
     '\\t{\\n\\t\\t/* HakiOS v19 (gen19.py): UniXNU-sirius ac0c900 BootWatchdogPolicy.c (skip-setup prefs, launchd job policy); logged, not fatal. */\\n'
     '\\t\\textern int sheng_boot_watchdog_policy(void *, uint64_t);\\n'
     '\\t\\tint hk_policy = sheng_boot_watchdog_policy(p, (uint64_t)scratch_addr);\\n'
     '\\t\\tprintf("HakiOS launch policy (sirius BootWatchdogPolicy): %d\\\\n", hk_policy);\\n\\t}\\n#endif\\n'
     '#if defined(XNU_BOOT_PROGRESS) && XNU_BOOT_PROGRESS\\n')
edit('bsd/kern/bsd_init.c',''', 1)
src.write_text(t)
print('gen19 applied')
