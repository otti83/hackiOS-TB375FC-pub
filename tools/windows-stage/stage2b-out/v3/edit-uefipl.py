p = '/home/<user>/hakios/xnu-kernel-mtk-helio/loader/uefipl.h'
t = open(p).read()
a = t.index(' * In the boot image (chainboot.py --uefi-payload)')
b = t.index('/*\n * The UEFI payload of an image: the UEPL header at')
new_head = r''' * In the boot image (chainboot.py --uefi-payload), after the FD's container, at the next 4 KiB
 * boundary of the blob (which LK inflates to a 4 KiB-aligned address):
 *   "UEPL" header, 80 bytes, in a 4 KiB block of its own:
 *     u32 magic "UEPL", u32 flags (bit 0: crc32 is set, required; bit 1: the data is an LZMA stream),
 *     u64 size (of the FAT, bytes), u64 dest (where it must go), u8 sha256[32] (of the FAT, for the
 *     host's records), u32 crc32 (zlib's CRC-32 of the FAT: the loader checks it), u32 data_off (0x1000:
 *     the data's offset from the header), u64 csize (the data's length: the FAT's size, or the LZMA
 *     stream's), u32 ccrc32 (CRC-32 of the data as stored, csize rounded up to 16 with zeros), u32 0
 *   then the data, 4 KiB-aligned: the FAT itself, or (flag LZMA) an LZMA stream ("lzma_alone": 5 bytes
 *     of properties, the 8-byte size (the FAT's, or all ones), the range-coded data with an end mark)
 *     that the loader decodes into a scratch area and checks before anything goes to `dest`.
 *
 * LK's tree: /chosen linux,initrd-start and linux,initrd-end hold LK's own ramdisk (4-byte cells on
 * the TB375FC). They are overwritten in place, at the length they have (4 or 8 bytes, the lengths
 * UniXNURamDiskDxe reads); nothing is added, moved or resized. Missing or of another length: refused.
 */
#ifndef UEFIPL_H
#define UEFIPL_H
#include <stdint.h>

#define UEPL_MAGIC        0x4c504555u /* "UEPL" */
#define UEPL_FLAG_CRC32   0x1u
#define UEPL_FLAG_LZMA    0x2u
#define UEPL_FLAGS_KNOWN  (UEPL_FLAG_CRC32 | UEPL_FLAG_LZMA)
#define UEPL_DATA_OFF     0x1000u
#define UEPL_ALIGN        0x1000u
#define UEPL_SECTOR       512u
#define UEPL_LZMA_HDR     13u         /* properties (5) + size (8) */
#define UEPL_LZMA_LCLP    4u          /* lc + lp at most this: the loader's probability buffer is sized for it */

struct uepl_header {
	uint32_t magic;
	uint32_t flags;
	uint64_t size;
	uint64_t dest;
	uint8_t sha256[32];
	uint32_t crc32;
	uint32_t data_off;
	uint64_t csize;
	uint32_t ccrc32;
	uint32_t reserved;
};

_Static_assert(sizeof(struct uepl_header) == 80, "UEPL header is 80 bytes");

static inline uint32_t uepl_rd16(const volatile uint8_t *p)
{
	return (uint32_t)p[0] | (uint32_t)p[1] << 8;
}

static inline uint32_t uepl_rd32(const volatile uint8_t *p)
{
	return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

/* the data's length as stored and covered by ccrc32: csize rounded up to 16 (crc32_range works in 16s) */
static inline uint64_t uepl_stored(const volatile struct uepl_header *h)
{
	return (h->csize + 15u) & ~15ull;
}

/* 1 when bs (size bytes) starts with a FAT32 boot sector whose volume fits: 55 AA at 510, "FAT32" at 82,
 * 512-byte sectors, BPB_TotSec32 * 512 <= size; else 0 and *why */
static inline int uepl_fat_ok(const volatile uint8_t *bs, uint64_t size, const char **why)
{
	uint64_t total;

	if (bs[510] != 0x55 || bs[511] != 0xaa || bs[82] != 'F' || bs[83] != 'A' || bs[84] != 'T' || bs[85] != '3' ||
	    bs[86] != '2') {
		*why = "does not start with a FAT32 boot sector";
		return 0;
	}
	total = uepl_rd32(bs + 32);
	if (uepl_rd16(bs + 11) != UEPL_SECTOR || total == 0 || total * UEPL_SECTOR > size) {
		*why = "has a FAT volume larger than its size, or sectors other than 512 bytes";
		return 0;
	}
	return 1;
}

/*
 * The header at offset `off` of an image of image_size bytes whose first byte is at `base` (`base`
 * itself 4 KiB-aligned), checked: NULL and *why when it is not one this loader may put at `dest`
 * (at most max_size bytes). The data then starts at the header + data_off; uepl_stored() bytes of it.
 * Every offset is checked against image_size before anything there is read. An LZMA payload's FAT is
 * checked (uepl_fat_ok) once it is decoded.
 */
static inline const volatile struct uepl_header *uepl_check(uint64_t base, uint64_t off, uint64_t image_size,
                                                            uint64_t dest, uint64_t max_size, const char **why)
{
	const volatile struct uepl_header *h;
	const volatile uint8_t *d;
	uint64_t size, csize, stored;

	*why = 0;
	if ((off & (UEPL_ALIGN - 1)) || ((base + off) & (UEPL_ALIGN - 1))) {
		*why = "its header is not 4 KiB-aligned";
		return 0;
	}
	if (off > image_size || image_size - off < sizeof(struct uepl_header)) {
		*why = "its header lies outside the image";
		return 0;
	}
	h = (const volatile struct uepl_header *)(base + off);
	if (h->magic != UEPL_MAGIC) {
		*why = "has no \"UEPL\" magic";
		return 0;
	}
	if ((h->flags & ~UEPL_FLAGS_KNOWN) || !(h->flags & UEPL_FLAG_CRC32) || h->reserved) {
		*why = "has unknown flags or no CRC-32";
		return 0;
	}
	if (h->data_off != UEPL_DATA_OFF) {
		*why = "has its data at an offset other than 0x1000";
		return 0;
	}
	size = h->size;
	csize = h->csize;
	if (size == 0 || (size % UEPL_SECTOR)) {
		*why = "has a size that is not a whole number of 512-byte sectors";
		return 0;
	}
	if (size > max_size) {
		*why = "is larger than the RAM-disk window";
		return 0;
	}
	if (h->flags & UEPL_FLAG_LZMA) {
		if (csize < UEPL_LZMA_HDR + 5 || csize > max_size) {
			*why = "has an LZMA stream of an impossible length";
			return 0;
		}
	} else if (csize != size || h->ccrc32 != h->crc32) {
		*why = "is stored as is but says otherwise (csize, ccrc32)";
		return 0;
	}
	stored = uepl_stored(h);
	if (image_size - off < UEPL_DATA_OFF || image_size - off - UEPL_DATA_OFF < stored) {
		*why = "runs past the end of the image";
		return 0;
	}
	if (h->dest != dest) {
		*why = "is not meant for the RAM-disk window (dest)";
		return 0;
	}
	d = (const volatile uint8_t *)(base + off + UEPL_DATA_OFF);
	if (h->flags & UEPL_FLAG_LZMA) {
		/* properties: lc + lp within the loader's buffer, pb <= 4; the size field: the FAT's, or unknown */
		uint32_t props = d[0], lc = props % 9, lp = (props / 9) % 5, pb = props / 45;
		uint64_t hs = 0;

		for (int i = 7; i >= 0; i--) {
			hs = hs << 8 | d[5 + i];
		}
		if (props >= 225 || pb > 4 || lc + lp > UEPL_LZMA_LCLP || (hs != size && hs != ~0ull)) {
			*why = "has an LZMA header this loader does not take (lc+lp > 4, or another size)";
			return 0;
		}
		for (uint64_t i = csize; i < stored; i++) {
			if (d[i]) {
				*why = "has an LZMA stream not padded with zeros";
				return 0;
			}
		}
		return h;
	}
	if (!uepl_fat_ok(d, size, why)) {
		return 0;
	}
	return h;
}

'''
t = t[:a] + new_head + t[b:]
# uepl_locate: the end is the stored data's
old = '''	if (exact - off - UEPL_DATA_OFF != h->size) {     /* (uepl_check: off + 0x1000 + size <= exact) */'''
new = '''	if (exact - off - UEPL_DATA_OFF != uepl_stored(h)) {     /* (uepl_check: off + 0x1000 + stored <= exact) */'''
assert t.count(old) == 1
t = t.replace(old, new)
t = t.replace(' * inflated) and that length by image_size; the FAT must end the blob. NULL and *why otherwise.',
              ' * inflated) and that length by image_size; the data must end the blob. NULL and *why otherwise.')
open(p, 'w').write(t)
print('ok')
