p = '/home/<user>/hakios/xnu-kernel-mtk-helio/loader/mtkloader.c'
t = open(p).read()


def sub(o, n):
    global t
    assert t.count(o) == 1, o[:160]
    t = t.replace(o, n)


sub('''extern void mmu_off(void);
''', '''extern void mmu_off_ranges(uint64_t b0, uint64_t n0, uint64_t b1, uint64_t n1, uint64_t b2, uint64_t n2);
extern char uefi_vectors[];
extern char __bss_end[];

/*
 * Where the UEFI path is, for its exception vectors (start.S uefi_vectors, installed once the request's
 * nonce is recorded): every exception from then on, whatever the phase, is reported and ends in PSCI
 * SYSTEM_RESET (uefi_fault), never in Android: the nonce makes the next boot Android, with the ramdisk and
 * the Image LK loads again. The phase is only said in the report.
 */
#define UEFI_PHASE_CHECKS    1u   /* the FD's and payload's checks, the stream's CRC */
#define UEFI_PHASE_DECODE    2u   /* the LZMA decode, the MMU and caches on */
#define UEFI_PHASE_WINDOW    3u   /* the RAM-disk window written, /chosen */
#define UEFI_PHASE_HANDOVER  4u   /* the FD's fill, the stub */
volatile uint64_t uefi_phase;
''')

sub('''/* an identity map of the first 8 GiB, 1 GiB blocks (as the watcher's): 0..1 GiB device (MMIO), DRAM normal WB */
static uint64_t uefi_l1[512] __attribute__((aligned(4096)));
''', '''/*
 * The decode's identity map: 2 MiB blocks, normal write-back inner shareable, over exactly the three ranges the
 * decode uses (the loader's block: its code, data, BSS with these tables and the probabilities, and its stacks;
 * the stream; the scratch) and nothing else. A CPU allocates cache lines only for addresses it maps cacheable,
 * speculation and prefetch included, so cleaning and invalidating these three ranges by address after the MMU
 * and the D-cache are off leaves no line of the decode anywhere: no set/way operation is needed (start.S
 * mmu_off_ranges). Any other access faults (uefi_vectors: a reset).
 */
#define UEFI_MAP_RANGES  3
#define UEFI_BLOCK       0x200000ull
static uint64_t uefi_l1[512] __attribute__((aligned(4096)));
static uint64_t uefi_l2[UEFI_MAP_RANGES][512] __attribute__((aligned(4096)));

struct uefi_range {
	uint64_t base, len;
};

/* 1 when every range is mapped (2 MiB blocks, at most UEFI_MAP_RANGES second-level tables, below 2^39) */
static int uefi_map_build(const struct uefi_range *r, int n)
{
	int used = 0;

	for (int i = 0; i < 512; i++) {
		uefi_l1[i] = 0;
		for (int k = 0; k < UEFI_MAP_RANGES; k++) {
			uefi_l2[k][i] = 0;
		}
	}
	for (int i = 0; i < n; i++) {
		for (uint64_t pa = r[i].base; pa < r[i].base + r[i].len; pa += UEFI_BLOCK) {
			uint64_t gb = pa >> 30;
			uint64_t *l2;

			if (gb >= 512) {
				return 0;
			}
			if (!uefi_l1[gb]) {
				if (used == UEFI_MAP_RANGES) {
					return 0;
				}
				uefi_l1[gb] = (uint64_t)(uintptr_t)uefi_l2[used++] | 3u;               /* table */
			}
			l2 = (uint64_t *)(uintptr_t)(uefi_l1[gb] & ~0xfffull);
			l2[(pa >> 21) & 511] = pa | (1u << 10) | (3u << 8) | (1u << 2) | 1u;      /* block: AF, inner shareable, normal WB */
		}
	}
	return 1;
}
''')

sub('''	if (cached) {
		for (int i = 0; i < 512; i++) {
			uint64_t pa = (uint64_t)i << 30;

			uefi_l1[i] = i == 0 ? pa | (1u << 10) | (0u << 2) | 1 :                 /* MMIO: device */
			             i < 8 ? pa | (1u << 10) | (3u << 8) | (1u << 2) | 1 : 0;  /* DRAM: normal WB, inner shareable */
		}
		dcache_clean_range(KERNEL_PA, CHAIN_OFFSET);
		dcache_clean_range(pl->csrc, pl->cstored);
		dcache_clean_range(UEFI_SCRATCH, pl->size);
		mmu_on((uint64_t)uefi_l1);
	}
	res = LzmaDecode(''', '''	/* the loader's block (with __bss_end and the stacks inside it), the stream, the scratch: whole 2 MiB blocks */
	struct uefi_range r[UEFI_MAP_RANGES] = {
		{ KERNEL_PA & ~(UEFI_BLOCK - 1), 0 },
		{ pl->csrc & ~(UEFI_BLOCK - 1), 0 },
		{ UEFI_SCRATCH & ~(UEFI_BLOCK - 1), 0 },
	};
	r[0].len = ((KERNEL_PA + CHAIN_OFFSET + UEFI_BLOCK - 1) & ~(UEFI_BLOCK - 1)) - r[0].base;
	r[1].len = ((pl->csrc + pl->cstored + UEFI_BLOCK - 1) & ~(UEFI_BLOCK - 1)) - r[1].base;
	r[2].len = ((UEFI_SCRATCH + pl->size + UEFI_BLOCK - 1) & ~(UEFI_BLOCK - 1)) - r[2].base;
	if (cached && ((uint64_t)(uintptr_t)__bss_end > KERNEL_PA + CHAIN_OFFSET || !uefi_map_build(r, UEFI_MAP_RANGES))) {
		out("boot: the UEFI payload's decode cannot be mapped (BSS beyond the program's 256 KiB, or more tables): Android\\n");
		return 0;
	}
	if (cached) {
		uefi_phase = UEFI_PHASE_DECODE;
		for (int i = 0; i < UEFI_MAP_RANGES; i++) {
			dcache_clean_range(r[i].base, r[i].len);     /* no line of LK's in them can be hit */
		}
		mmu_on((uint64_t)uefi_l1);
#if UEFI_TEST_FAULT == 1
		/* host tests only (qemu-chain-test.sh uefi-payload-fault, FAULT=1): an access the map does not cover */
		(void)*(volatile uint64_t *)0x80000000ull;
#endif
	}
	res = LzmaDecode(''')

sub('''	if (cached) {
		dcache_clean_range(UEFI_SCRATCH, pl->size);
		dcache_clean_range(KERNEL_PA, CHAIN_OFFSET);
		mmu_off();
	}''', '''	if (cached) {
		for (int i = 0; i < UEFI_MAP_RANGES; i++) {
			dcache_clean_range(r[i].base, r[i].len);     /* (with the caches on) */
		}
		/* M and C off, then the same ranges again by address, from registers only (no stack read until done) */
		mmu_off_ranges(r[0].base, r[0].len, r[1].base, r[1].len, r[2].base, r[2].len);
		uefi_phase = UEFI_PHASE_CHECKS;
	}''')

sub(''' * The LZMA payload into the scratch area, with the caches on: the identity map, and the D-cache cleaned and
 * invalidated by address over all the loader touches (its image and stacks, the stream, the scratch) before
 * (no stale line of LK's can be read) and after (all of it reaches DRAM); then the MMU and caches off again,
 * every level cleaned by set/way (mmu_off), as the rest of the loader expects. Nothing is printed while the''',
''' * The LZMA payload into the scratch area, with the caches on: the identity map of exactly the ranges it uses
 * (uefi_map_build), the D-cache cleaned and invalidated by address over them before (no stale line of LK's can
 * be read) and after, then the MMU and the D-cache off and the same ranges once more by address (mmu_off_ranges):
 * no line of the decode is left, and no set/way operation is used. Nothing is printed while the''')

# the window copy: phase, test hook
sub('''	dcache_clean_range(pl->dest, pl->size);   /* no line of LK's ramdisk can come back over the copy */
	copy_range16(pl->dest, pl->src, pl->size);''', '''	uefi_phase = UEFI_PHASE_WINDOW;
	dcache_clean_range(pl->dest, pl->size);   /* no line of LK's ramdisk can come back over the copy */
#if UEFI_TEST_FAULT == 2
	/* host tests only (qemu-chain-test.sh uefi-payload-fault, FAULT=2): an exception with half the window written */
	copy_range16(pl->dest, pl->src, pl->size / 2);
	__asm__ volatile("udf #2");
#endif
	copy_range16(pl->dest, pl->src, pl->size);''')

# boot_uefi: nonce and vectors first
sub('''/* Returns only when it cannot start the FD (the reason is said): the caller starts Android. */
static void boot_uefi(uint64_t nonce)
{''', '''/*
 * An exception anywhere on the UEFI path (start.S uefi_vectors; the MMU and the D-cache are off already):
 * reported in ramoops and on the panel, then PSCI SYSTEM_RESET. Uses nothing of the decode's map and nothing a
 * copy or fill can reach (the fault stack is inside this program, which they are kept clear of).
 */
void uefi_fault(uint64_t vec, uint64_t esr, uint64_t elr, uint64_t far)
{
	static const char *const phase[] = { "?", "the checks", "the LZMA decode (MMU and caches on)",
	                                     "the RAM-disk window", "the hand-over (the FD's fill, the stub)" };
	static volatile int again;
	uint64_t ph = uefi_phase;

	if (again++) {
		psci_system_reset();
		for (;;) {
			__asm__ volatile("wfe");
		}
	}
	out("\\nUEFI: exception, vector ");
	out_hex(vec);
	out(" ESR ");
	out_hex(esr);
	out(" ELR ");
	out_hex(elr);
	out(" FAR ");
	out_hex(far);
	out(", during ");
	out(phase[ph < 5 ? ph : 0]);
	out(": a reset instead (PSCI SYSTEM_RESET); the nonce is recorded, the next boot is Android\\n");
	uefi_durable(RAMOOPS_CONSOLE, RAMOOPS_CONSOLE_SIZE);
	dbg_delay_ms(3000);
	psci_system_reset();
	for (;;) {
		__asm__ volatile("wfe");
	}
}

static uint64_t vbar_get(void)
{
	uint64_t v;

	if (current_el() == 2) {
		__asm__ volatile("mrs %0, vbar_el2" : "=r"(v));
	} else {
		__asm__ volatile("mrs %0, vbar_el1" : "=r"(v));
	}
	return v;
}

static void vbar_set(uint64_t v)
{
	if (current_el() == 2) {
		__asm__ volatile("msr vbar_el2, %0; isb" :: "r"(v) : "memory");
	} else {
		__asm__ volatile("msr vbar_el1, %0; isb" :: "r"(v) : "memory");
	}
}

static void boot_uefi_run(uint64_t nonce);

/*
 * A valid, new request: its nonce is recorded and made durable first, before anything else of the UEFI path,
 * so that no end of it (a reset, an exception, a hang) can let a restored pstore snapshot replay the request.
 * From here every exception resets (uefi_vectors). boot_uefi_run returns only before anything of the
 * RAM-disk window is written and with the MMU off: then Android, with the loader's own vectors again.
 */
static void boot_uefi(uint64_t nonce)
{
	uint64_t vbar = vbar_get();

	uefi_nonce_record((volatile void *)UEFI_NONCE_PA, nonce);
	uefi_durable(UEFI_NONCE_PA, UEFI_NONCE_COPIES * UEFI_NONCE_STRIDE);
	uefi_phase = UEFI_PHASE_CHECKS;
	vbar_set((uint64_t)(uintptr_t)uefi_vectors);
	boot_uefi_run(nonce);
	vbar_set(vbar);
	uefi_phase = 0;
}

/* Returns only when it cannot start the FD (the reason is said): the caller starts Android. */
static void boot_uefi_run(uint64_t nonce)
{''')

sub('''	/*
	 * The nonce is taken now, once: every check that could still start Android has passed, and nothing
	 * has been written yet outside ramoops and pmsg. From here on any end (a reset after a bad copy, a hang
	 * in the FD or XNU) leaves the record, so a pstore snapshot LK restores with the request in it is refused.
	 * (The record, marker + 0x800, lies in the marker's 4 KiB, which uefi_payload_prepare keeps the payload
	 * window clear of, as it is of the image, pstore, the DTB, the stub, the scratch and XNU's log.)
	 */
	uefi_nonce_record((volatile void *)UEFI_NONCE_PA, nonce);
	uefi_durable(UEFI_NONCE_PA, UEFI_NONCE_COPIES * UEFI_NONCE_STRIDE);
	/* the payload first''', '''	/*
	 * (The nonce was recorded by boot_uefi before anything else. The record, marker + 0x800, lies in the
	 * marker's 4 KiB, which the window, the scratch, the FD and its fill are all kept clear of.)
	 * The payload first''')

sub('''	if (fi.trimmed) {
		uint64_t pat = 0x0101010101010101ull * fi.fill;
''', '''	uefi_phase = UEFI_PHASE_HANDOVER;
	if (fi.trimmed) {
		uint64_t pat = 0x0101010101010101ull * fi.fill;
''')
open(p, 'w').write(t)
print('ok')
