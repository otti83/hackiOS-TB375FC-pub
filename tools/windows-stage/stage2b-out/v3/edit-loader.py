p = '/home/<user>/hakios/xnu-kernel-mtk-helio/loader/mtkloader.c'
t = open(p).read()


def sub(o, n):
    global t
    assert t.count(o) == 1, o[:200]
    t = t.replace(o, n)


# --- the payload struct, LZMA, the MMU bracket
sub('''extern uint32_t crc32_range(uint32_t crc, uint64_t va, uint64_t len);
extern void copy_range16(uint64_t dst, uint64_t src, uint64_t len);

struct uefi_payload {
	uint64_t src, dest, size;
	uint32_t crc;
	struct fdt_initrd ri;
};
''', '''extern uint32_t crc32_range(uint32_t crc, uint64_t va, uint64_t len);
extern void copy_range16(uint64_t dst, uint64_t src, uint64_t len);
extern void mmu_off(void);

/*
 * An LZMA payload (UEPL_FLAG_LZMA) is decoded into a scratch area first: the board's XNU area, which the
 * UEFI path does not otherwise use (the loader has written XNU there on the device). Only a stream that
 * decodes completely, to exactly the FAT's size and CRC-32 and a FAT32 boot sector, is then copied to the
 * RAM-disk window as before: every failure until then starts Android, with Android's ramdisk untouched.
 */
#define UEFI_SCRATCH        HAKIOS_LOADER_XNU_BASE
#define UEFI_SCRATCH_SIZE   HAKIOS_LOADER_XNU_SIZE

struct uefi_payload {
	uint64_t src, dest, size;   /* src: the FAT as it is copied to dest (in the image, or the scratch) */
	uint32_t crc;
	int lzma;
	uint64_t csrc, csize, cstored;  /* the data in the image: the FAT, or the LZMA stream (cstored: in 16s) */
	uint32_t ccrc;
	struct fdt_initrd ri;
};

/* Igor Pavlov's public-domain LZMA decoder (lzma/README), for the UEFI payload only */
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Weverything"
#include "lzma/LzmaDec.c"
#pragma clang diagnostic pop

/* the probabilities, for lc + lp <= 4 (uepl_check refuses more): 1984 + (0x300 << 4) of 2 bytes */
static uint16_t lzma_probs[1984 + (0x300 << UEPL_LZMA_LCLP)] __attribute__((aligned(64)));
static void *lzma_alloc(ISzAllocPtr p, size_t n)
{
	(void)p;
	return n <= sizeof(lzma_probs) ? (void *)lzma_probs : NULL;
}
static void lzma_free(ISzAllocPtr p, void *a)
{
	(void)p;
	(void)a;
}

/* an identity map of the first 8 GiB, 1 GiB blocks (as the watcher's): 0..1 GiB device (MMIO), DRAM normal WB */
static uint64_t uefi_l1[512] __attribute__((aligned(4096)));

static uint64_t current_el(void)
{
	uint64_t el;

	__asm__ volatile("mrs %0, CurrentEL" : "=r"(el));
	return (el >> 2) & 3;
}
''')

# --- find: from the FD's info; the LZMA fields
sub('''static int uefi_payload_find(const struct uefi_header *uh, struct uefi_payload *pl, const char **why)
{
	const volatile uint64_t *hdr = (const volatile uint64_t *)_start;
	/* image_size, the UEPL offset (word 0x20), the blob's exact length (uepl_exact, written by chainboot.py) */
	uint64_t image_size = hdr[2], off = hdr[4], exact = uepl_exact.exact;
	uint64_t fd_end = (uint64_t)(uh + 1) + uh->size - KERNEL_PA;''', '''static int uefi_payload_find(const struct uefd_info *fi, struct uefi_payload *pl, const char **why)
{
	const volatile uint64_t *hdr = (const volatile uint64_t *)_start;
	/* image_size, the UEPL offset (word 0x20), the blob's exact length (uepl_exact, written by chainboot.py) */
	uint64_t image_size = hdr[2], off = hdr[4], exact = uepl_exact.exact;
	uint64_t fd_end = fi->data + fi->stored;''')
sub('''	pl->src = KERNEL_PA + off + h->data_off;
	pl->dest = h->dest;
	pl->size = h->size;
	pl->crc = h->crc32;
	return 1;''', '''	pl->csrc = KERNEL_PA + off + h->data_off;
	pl->csize = h->csize;
	pl->cstored = uepl_stored(h);
	pl->ccrc = h->ccrc32;
	pl->lzma = (h->flags & UEPL_FLAG_LZMA) != 0;
	pl->src = pl->lzma ? UEFI_SCRATCH : pl->csrc;
	pl->dest = h->dest;
	pl->size = h->size;
	pl->crc = h->crc32;
	return 1;''')

# --- prepare: the scratch's clash checks, the stored data's CRC, then the decode
sub('''	} else if (ranges_meet(pl->dest, pl->size, CHAIN_STUB_PA, UEFI_STUB_AREA)) {
		why = "meets the copy stub";
	} else if (!fdt_initrd_find(''', '''	} else if (ranges_meet(pl->dest, pl->size, CHAIN_STUB_PA, UEFI_STUB_AREA)) {
		why = "meets the copy stub";
	} else if (pl->lzma && (pl->size > UEFI_SCRATCH_SIZE || UEFI_SCRATCH + pl->size > 0x200000000ull ||
	                        ranges_meet(UEFI_SCRATCH, pl->size, KERNEL_PA, hdr[2]) ||
	                        ranges_meet(UEFI_SCRATCH, pl->size, pl->dest, pl->size) ||
	                        ranges_meet(UEFI_SCRATCH, pl->size, CHAIN_STUB_PA, UEFI_STUB_AREA) ||
	                        (clash = uefi_area_clash(UEFI_SCRATCH, pl->size)))) {
		why = "cannot be decoded in the scratch area (too large, or it meets the image, the window, the stub or ";
	} else if (!fdt_initrd_find(''')
sub('''	/* Its source, as LK inflated it: any line LK left dirty goes to DRAM first (harmless when clean). */
	t0 = dbg_ticks();
	dcache_clean_range(pl->src, pl->size);
	crc = crc32_of(pl->src, pl->size);
	if (crc != pl->crc) {
		out("boot: the UEFI payload in the image has CRC-32 ");
		out_hex(crc);
		out(", its header says ");
		out_hex(pl->crc);
		out(" (a damaged image): Android\\n");
		return 0;
	}
	out("UEFI: payload ");
	out_hex(pl->size);
	out(" bytes at ");
	out_hex(pl->src);
	out(", CRC-32 ");
	out_hex(crc);
	out(" checked in ");
	out_dec(ms_since(t0));''', '''	/* Its data, as LK inflated it: any line LK left dirty goes to DRAM first (harmless when clean). */
	t0 = dbg_ticks();
	dcache_clean_range(pl->csrc, pl->cstored);
	crc = crc32_of(pl->csrc, pl->cstored);
	if (crc != pl->ccrc) {
		out("boot: the UEFI payload in the image has CRC-32 ");
		out_hex(crc);
		out(", its header says ");
		out_hex(pl->ccrc);
		out(" (a damaged image): Android\\n");
		return 0;
	}
	if (pl->lzma && !uefi_payload_decode(pl)) {
		return 0;
	}
	out("UEFI: payload ");
	out_hex(pl->size);
	out(" bytes at ");
	out_hex(pl->src);
	out(pl->lzma ? " (decoded from LZMA), CRC-32 " : ", CRC-32 ");
	out_hex(pl->lzma ? pl->crc : crc);
	out(" checked in ");
	out_dec(ms_since(t0));''')

# the decoder, before prepare
sub('''/* Everything that can still lead to Android, nothing written yet: 1 when the payload may be placed. */''',
'''/*
 * The LZMA payload into the scratch area, with the caches on: the identity map, and the D-cache cleaned and
 * invalidated by address over all the loader touches (its image and stacks, the stream, the scratch) before
 * (no stale line of LK's can be read) and after (all of it reaches DRAM); then the MMU and caches off again,
 * every level cleaned by set/way (mmu_off), as the rest of the loader expects. Nothing is printed while the
 * caches are on (the console and the framebuffer are not cleaned by address). 1 when the FAT in the scratch is
 * exactly the one the header describes; else 0, the reason said: Android, nothing written outside the scratch.
 */
static int uefi_payload_decode(struct uefi_payload *pl)
{
	ISzAlloc alloc = { lzma_alloc, lzma_free };
	SizeT out_len = pl->size, in_len = pl->csize - UEPL_LZMA_HDR;
	ELzmaStatus status = LZMA_STATUS_NOT_SPECIFIED;
	uint64_t t0 = dbg_ticks(), t1;
	int cached = current_el() == 1;
	const char *why = NULL;
	SRes res;
	uint32_t crc = 0;

	if (cached) {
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
	res = LzmaDecode((Byte *)UEFI_SCRATCH, &out_len, (const Byte *)(pl->csrc + UEPL_LZMA_HDR), &in_len,
	                 (const Byte *)pl->csrc, LZMA_PROPS_SIZE, LZMA_FINISH_END, &status, &alloc);
	if (res == SZ_OK && out_len == pl->size && in_len == pl->csize - UEPL_LZMA_HDR &&
	    status == LZMA_STATUS_FINISHED_WITH_MARK) {
		crc = crc32_of(UEFI_SCRATCH, pl->size);
	}
	t1 = dbg_ticks();
	if (cached) {
		dcache_clean_range(UEFI_SCRATCH, pl->size);
		dcache_clean_range(KERNEL_PA, CHAIN_OFFSET);
		mmu_off();
	}
	if (res != SZ_OK || out_len != pl->size || in_len != pl->csize - UEPL_LZMA_HDR ||
	    status != LZMA_STATUS_FINISHED_WITH_MARK) {
		why = "does not decode to its size with an end mark";
	} else if (crc != pl->crc) {
		why = "decodes to a FAT whose CRC-32 is not its header's";
	} else if (!uepl_fat_ok((const volatile uint8_t *)UEFI_SCRATCH, pl->size, &why)) {
		/* why: from uepl_fat_ok */
	}
	out("UEFI: LZMA ");
	out_hex(pl->csize);
	out(" -> ");
	out_hex(out_len);
	out(" bytes at ");
	out_hex(UEFI_SCRATCH);
	out(cached ? " (caches on), " : " (caches off: not at EL1), ");
	out_dec((t1 - t0) * 1000u / dbg_freq());
	out(" ms; result ");
	out_dec((uint64_t)res);
	out(", status ");
	out_dec((uint64_t)status);
	out("\\n");
	if (why) {
		out("boot: the UEFI payload ");
		out(why);
		out(" (a damaged image; the RAM-disk window untouched): Android\\n");
		return 0;
	}
	return 1;
}

/* Everything that can still lead to Android, nothing written yet: 1 when the payload may be placed. */''')

# --- boot_uefi: the FD's info (UEFD or a trimmed UEFT), the fill
sub('''	const struct uefi_header *uh = uefi_find();
	uint64_t screen = fbc.base;
	const char *why = NULL, *clash = NULL;
	const volatile uint64_t *hdr = (const volatile uint64_t *)_start;

	fbc.base = 0;
	dbg_puts("boot: UEFI (requested)\\n");
	fbc.base = screen;
	if (!uh) {
		out("boot: no UEFI FD in this image (chainboot.py --uefi): Android\\n");
		return;
	}
	uint64_t src = (uint64_t)(uh + 1), dst = uh->base, len = uh->size;
	uint64_t stub_len = (uint64_t)(uefi_stub_end - uefi_stub);
	if (len == 0 || ((src | dst | len) & 15)) {
		why = "is not 16-aligned";
	} else if (dst > src) {
		why = "has its base above where it is";
	} else if (dst < KERNEL_PA || dst + len > KERNEL_PA + hdr[2]) {
		why = "would land outside the image LK loaded (only this program and its Image may be overwritten)";
	} else if (stub_len > UEFI_PARAMS_OFF || ranges_meet(CHAIN_STUB_PA, UEFI_STUB_AREA, dst, len) ||
	    ranges_meet(CHAIN_STUB_PA, UEFI_STUB_AREA, src, len) || ranges_meet(CHAIN_STUB_PA, UEFI_STUB_AREA, KERNEL_PA, hdr[2])) {
		why = "meets the copy stub";
	} else if ((clash = uefi_area_clash(dst, len)) || (clash = uefi_area_clash(src, len)) ||
	    (clash = uefi_area_clash(CHAIN_STUB_PA, UEFI_STUB_AREA))) {
		why = "or its stub would overwrite ";
	}''', '''	struct uefd_info fi;
	uint64_t screen = fbc.base;
	const char *why = NULL, *clash = NULL;
	const volatile uint64_t *hdr = (const volatile uint64_t *)_start;

	fbc.base = 0;
	dbg_puts("boot: UEFI (requested)\\n");
	fbc.base = screen;
	if (!uefi_find(&fi)) {
		out("boot: no UEFI FD in this image (chainboot.py --uefi): Android\\n");
		return;
	}
	/* len: the bytes the stub copies; full: the FD's size, whose tail beyond len a trimmed FD (UEFT) fills in */
	uint64_t src = KERNEL_PA + fi.data, dst = fi.base, len = fi.stored, full = fi.full;
	uint64_t stub_len = (uint64_t)(uefi_stub_end - uefi_stub);
	if (len == 0 || ((src | dst | len | full) & 15) || full < len) {
		why = "is not 16-aligned";
	} else if (dst > src) {
		why = "has its base above where it is";
	} else if (dst < KERNEL_PA || dst + full > KERNEL_PA + hdr[2]) {
		why = "would land outside the image LK loaded (only this program and its Image may be overwritten)";
	} else if (ranges_meet(dst, full, src, len)) {
		why = "would overwrite its own bytes in the image";
	} else if (stub_len > UEFI_PARAMS_OFF || ranges_meet(CHAIN_STUB_PA, UEFI_STUB_AREA, dst, full) ||
	    ranges_meet(CHAIN_STUB_PA, UEFI_STUB_AREA, src, len) || ranges_meet(CHAIN_STUB_PA, UEFI_STUB_AREA, KERNEL_PA, hdr[2])) {
		why = "meets the copy stub";
	} else if ((clash = uefi_area_clash(dst, full)) || (clash = uefi_area_clash(src, len)) ||
	    (clash = uefi_area_clash(CHAIN_STUB_PA, UEFI_STUB_AREA))) {
		why = "or its stub would overwrite ";
	}''')
sub('''	int has_payload = uefi_payload_find(uh, &pl, &why);''', '''	int has_payload = uefi_payload_find(&fi, &pl, &why);''')
sub('''	out("UEFI: FD ");
	out_hex(len);
	out(" bytes at ");''', '''	out("UEFI: FD ");
	out_hex(full);
	if (fi.trimmed) {
		out(" bytes (");
		out_hex(len);
		out(" stored, the rest ");
		out_hex(fi.fill);
		out(")");
	} else {
		out(" bytes");
	}
	out(" at ");''')
sub('''		uefi_payload_place(&pl);    /* returns only when the copy and /chosen are right */
	}
	marker_set(0);''', '''		uefi_payload_place(&pl);    /* returns only when the copy and /chosen are right */
	}
	/*
	 * A trimmed FD's tail, at its base: over Android's Image, so only now (no way back to Android is left).
	 * Clear of this program, its stacks and the FD's own bytes (checked above); the stub then copies the rest.
	 */
	if (fi.trimmed) {
		uint64_t pat = 0x0101010101010101ull * fi.fill;

		for (uint64_t a = dst + len; a < dst + full; a += 8) {
			*(volatile uint64_t *)a = pat;
		}
		dcache_clean_range(dst + len, full - len);
	}
	marker_set(0);''')
open(p, 'w').write(t)
print('ok')
