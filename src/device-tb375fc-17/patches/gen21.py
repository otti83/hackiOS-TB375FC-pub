#!/usr/bin/env python3
"""v21: applied after gen20.py. The kernel half of the v21 memory change (the FD describes all 8 GiB and DarwinBoot takes a
4.75 GiB window in the high bank; board.toml owned_memory_size 0x130000000).

1. The v20 "mem:" comments said 16 KiB pages; this kernel uses 4 KiB pages (QEMU s0 v20: free 73399 + wire 20721 pages =
   368 MiB = the window). Comments corrected; the line is unchanged.
2. The first "mem:" line (t=10 s) is preceded once by "mem: span phys=<gPhysBase> max_mem=<bytes> pages=<vm_page_pages>":
   the window XNU actually runs on, as the kernel sees it (gPhysBase from boot_args.physBase; arm_vm_init.c), next to the
   loader's own log of the window and the UEFI map.
"""
from pathlib import Path
src = Path('/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches/make-hakios-ramoops-console.py')
t = src.read_text()


def rep(a, b, n=1):
    global t
    assert t.count(a) == n, (t.count(a), a[:120])
    t = t.replace(a, b)


rep(r'''/* v20 (gen20.py): the kernel's VM and jetsam counters for the "mem:" line (16 KiB pages; unlocked snapshot). */
extern unsigned int vm_page_free_count, vm_page_active_count, vm_page_inactive_count, vm_page_wire_count;
''', r'''/* v20 (gen20.py): the kernel's VM and jetsam counters for the "mem:" line (4 KiB pages; unlocked snapshot). */
extern unsigned int vm_page_free_count, vm_page_active_count, vm_page_inactive_count, vm_page_wire_count;
/* v21 (gen21.py): the span XNU manages (arm_vm_init.c gPhysBase, max_mem; vm_resident.c vm_page_pages). */
extern unsigned long gPhysBase;
extern uint32_t vm_page_pages;
''')
rep(r'''	if ((hk_pulses % 10) == 0) {      /* v20 (gen20.py): memory figures every 10 s, 16 KiB pages */
		char ml[200];
''', r'''	if (hk_pulses == 10) {            /* v21 (gen21.py): the managed span, once */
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
''')
src.write_text(t)
print('gen21 applied')
