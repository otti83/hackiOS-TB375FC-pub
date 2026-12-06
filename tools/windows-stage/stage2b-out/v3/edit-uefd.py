p = '/home/<user>/hakios/xnu-kernel-mtk-helio/loader/uefipl.h'
t = open(p).read()
t = t.replace(" * container (fd_end, an offset), bounded by the blob's EXACT length `exact` (the program's word 0x40, which\n * chainboot.py writes for these images;",
              " * container (fd_end, an offset), bounded by the blob's EXACT length `exact` (after the program's\n * \"HAKIOS:UEPL-END\" marker, which chainboot.py writes for these images;")
t = t.replace('*why = "has no exact image length (word 0x40) within image_size";', '*why = "has no exact image length (the HAKIOS:UEPL-END slot) within image_size";')
a = t.index('/* ---- the FD\'s container ("UEFD"')
b = t.index('/* ---- LK\'s device tree: /chosen')
new = r'''/* ---- the FD's container, as mtkloader.c finds it ----
 *   "UEFD" {u32 magic, u32 size, u64 base} + the FD (16 bytes of header)
 *   "UEFT" {u32 magic, u32 stored, u64 base, u32 full, u32 fill, u64 0} + the FD's first `stored` bytes
 *          (32 bytes of header): a trimmed FD, whose last full - stored bytes are all `fill` (an FV's free
 *          space, 0xff); chainboot.py --uefi-trim. The loader fills them in at the FD's base itself. */

#define UEFD_MAGIC        0x44464555u /* "UEFD" */
#define UEFT_MAGIC        0x54464555u /* "UEFT" */
#define UEFD_XNUP_MAGIC   0x50554e58u /* "XNUP": an XNU payload {u32 magic, u32 size} first, then the FD's, 16-aligned */
#define UEFD_FULL_MAX     0x10000000u

struct uefd_info {
	uint64_t off;       /* the header's offset from base */
	uint64_t data;      /* the FD bytes' offset from base */
	uint64_t stored;    /* bytes there (the stub copies these) */
	uint64_t full;      /* the FD's size (stored, or more for UEFT) */
	uint64_t base;      /* where it runs */
	uint32_t fill;      /* UEFT: the byte of full - stored */
	uint32_t trimmed;
};

/*
 * The FD's container (res3 = `off`, after an XNU payload when there is one), every bound in subtraction
 * form so that no sum can wrap: 1 and *fi when one lies wholly inside image_size, else 0.
 */
static inline int uefd_find(uint64_t base, uint64_t image_size, uint64_t image_max, uint64_t off, struct uefd_info *fi)
{
	const volatile uint32_t *w;
	uint64_t step, hdr;

	if (image_size > image_max || off == 0 || (off & 15) || off > image_size || image_size - off < 16) {
		return 0;
	}
	w = (const volatile uint32_t *)(base + off);
	if (w[0] == UEFD_XNUP_MAGIC) {
		step = (8u + (uint64_t)w[1] + 15u) & ~15ull;    /* w[1] is 32 bits: no wrap */
		if (step > image_size - off || image_size - off - step < 16) {
			return 0;
		}
		off += step;
		w = (const volatile uint32_t *)(base + off);
	}
	if (w[0] == UEFD_MAGIC) {
		hdr = 16;
		fi->full = w[1];
		fi->fill = 0;
		fi->trimmed = 0;
	} else if (w[0] == UEFT_MAGIC) {
		hdr = 32;
		if (image_size - off < hdr) {
			return 0;
		}
		fi->full = w[4];
		fi->fill = w[5];
		fi->trimmed = 1;
		if (fi->fill > 0xffu || w[6] || w[7] || fi->full > UEFD_FULL_MAX || (fi->full & 15) || w[1] > fi->full) {
			return 0;
		}
	} else {
		return 0;
	}
	fi->stored = w[1];
	fi->base = (uint64_t)w[2] | (uint64_t)w[3] << 32;
	if (image_size - off - hdr < fi->stored) {
		return 0;
	}
	fi->off = off;
	fi->data = off + hdr;
	return 1;
}

/* (the offset alone, 0 when there is none) */
static inline uint64_t uefd_locate(uint64_t base, uint64_t image_size, uint64_t image_max, uint64_t off)
{
	struct uefd_info fi;

	return uefd_find(base, image_size, image_max, off, &fi) ? fi.off : 0;
}

'''
t = t[:a] + new + t[b:]
open(p, 'w').write(t)
print('ok')
