#!/usr/bin/env python3
"""v20: memory and launch visibility for the v19 jetsam storm. Applied after gen19.py.

v19 (logs/stage2b-v19-run1): 313 exits with reason 1/0x4 (JETSAM, VM page shortage) in the 256 MiB window, backboardd and
SpringBoard among them, UFS read rate ~5,800 commands/s (page-in thrash). v20 raises the window (board.toml) and adds:
1. A "mem:" ring line every 10 s (with the idle line): vm_page_free/active/inactive/wire counts, memorystatus_available_pages
   and its critical level, pages held by the compressor, jetsam exits so far, execs so far. Units are 4 KiB pages (QEMU s0:
   free 73399 + wire 20721 = 368 MiB, the window); the C comments emitted by this v20 file say 16 KiB by mistake (fix in v21).
   The counters are the kernel's own globals (osfmk/vm/vm_resident.c, vm_compressor.c, bsd/kern/kern_memorystatus.c), read
   without locks (a snapshot for diagnostics).
2. Every exec into the ring: "exec pid=N name" at "exec process signature accepted" (one line per accepted image; budget 1000,
   identical lines collapse). Refused ones were already in the ring.
3. The jetsam counter is bumped by hakios_bp_exit2 for exit reason namespace 1.
Own code (diagnostics only; the line writers are the v19 ones).
"""
from pathlib import Path
src = Path('/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches/make-hakios-ramoops-console.py')
t = src.read_text()


def rep(a, b, n=1):
    global t
    assert t.count(a) == n, (t.count(a), a[:120])
    t = t.replace(a, b)


rep(r'''static uint32_t hk_ufault_lines;
''', r'''static uint32_t hk_ufault_lines;
static uint32_t hk_jetsam_exits, hk_exec_count, hk_exec_lines;   /* v20 (gen20.py) */
''')

rep(r'''	if (rv != 0 || ns != 0) {
		char line[200];''', r'''	if (ns == 1) {
		__atomic_fetch_add(&hk_jetsam_exits, 1, __ATOMIC_RELAXED);   /* v20: OS_REASON_JETSAM */
	}
	if (rv != 0 || ns != 0) {
		char line[200];''')

rep(r'''	if (refused) {
		hakios_prz_puts("[HAKIOS-XNU] ");
		hakios_prz_puts(line);
		hakios_prz_putc('\n');
	}
	hk_prog_add(line, refused ? HK_RED : HK_GREEN, refused ? NULL : "exec");''', r'''	if (refused) {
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
	hk_prog_add(line, refused ? HK_RED : HK_GREEN, refused ? NULL : "exec");''')

rep(r'''/* ---- the 1 s pulse (thread call, started just before K11): status line, watchdog kick, stall / limit stop ---- */
''', r'''/* v20 (gen20.py): the kernel's VM and jetsam counters for the "mem:" line (16 KiB pages; unlocked snapshot). */
extern unsigned int vm_page_free_count, vm_page_active_count, vm_page_inactive_count, vm_page_wire_count;
extern unsigned int memorystatus_available_pages, memorystatus_available_pages_critical;
extern uint32_t c_segment_pages_compressed;

/* ---- the 1 s pulse (thread call, started just before K11): status line, watchdog kick, stall / limit stop ---- */
''')

rep(r'''		hk_cat(line, HK_COLS, " pulse=");
		hk_cat_dec(line, HK_COLS, hk_pulses);
		hakios_prz_puts("[HAKIOS-XNU] ");
		hakios_prz_puts(line);
		hakios_prz_putc('\n');
	}
''', r'''		hk_cat(line, HK_COLS, " pulse=");
		hk_cat_dec(line, HK_COLS, hk_pulses);
		hakios_prz_puts("[HAKIOS-XNU] ");
		hakios_prz_puts(line);
		hakios_prz_putc('\n');
	}
	if ((hk_pulses % 10) == 0) {      /* v20 (gen20.py): memory figures every 10 s, 16 KiB pages */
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
''')
src.write_text(t)
print('gen20 applied')
