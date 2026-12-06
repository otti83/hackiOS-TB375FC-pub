/*
 * The UEFI path's payload: a FAT volume the loader copies to the board's RAM-disk window before it
 * starts the UEFI FD, and the two /chosen properties of LK's device tree it points at it, so that the
 * FD's UniXNURamDiskDxe publishes the volume as a block device (UniXNU's menu then reads
 * \EFI\UniXNU\unixnu.toml there). Plain C, no hardware: mtkloader.c uses it on the image and LK's
 * tree, tests/uefipl_test.c on made-up ones.
 *
 * In the boot image (chainboot.py --uefi-payload), after the "UEFD" container, at the next 4 KiB
 * boundary of the blob (which LK inflates to a 4 KiB-aligned address):
 *   "UEPL" header, 64 bytes, in a 4 KiB block of its own:
 *     u32 magic "UEPL", u32 flags (bit 0: crc32 is set; required), u64 size (of the FAT, bytes),
 *     u64 dest (where it must go), u8 sha256[32] (of the FAT, for the host's records),
 *     u32 crc32 (zlib's CRC-32 of the FAT: the loader checks it), u32 data_off (0x1000: the FAT's
 *     offset from the header)
 *   then the FAT, 4 KiB-aligned.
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
#define UEPL_FLAGS_KNOWN  UEPL_FLAG_CRC32
#define UEPL_DATA_OFF     0x1000u
#define UEPL_ALIGN        0x1000u
#define UEPL_SECTOR       512u

struct uepl_header {
	uint32_t magic;
	uint32_t flags;
	uint64_t size;
	uint64_t dest;
	uint8_t sha256[32];
	uint32_t crc32;
	uint32_t data_off;
};

_Static_assert(sizeof(struct uepl_header) == 64, "UEPL header is 64 bytes");

static inline uint32_t uepl_rd16(const volatile uint8_t *p)
{
	return (uint32_t)p[0] | (uint32_t)p[1] << 8;
}

static inline uint32_t uepl_rd32(const volatile uint8_t *p)
{
	return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
}

/*
 * The header at offset `off` of an image of image_size bytes whose first byte is at `base` (`base`
 * itself 4 KiB-aligned), checked: NULL and *why when it is not one this loader may copy to `dest`
 * (at most max_size bytes). The FAT then starts at the header + data_off.
 * Every offset is checked against image_size before anything there is read.
 */
static inline const volatile struct uepl_header *uepl_check(uint64_t base, uint64_t off, uint64_t image_size,
                                                            uint64_t dest, uint64_t max_size, const char **why)
{
	const volatile struct uepl_header *h;
	const volatile uint8_t *bs;
	uint64_t size, total;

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
	if ((h->flags & ~UEPL_FLAGS_KNOWN) || !(h->flags & UEPL_FLAG_CRC32)) {
		*why = "has unknown flags or no CRC-32";
		return 0;
	}
	if (h->data_off != UEPL_DATA_OFF) {
		*why = "has its FAT at an offset other than 0x1000";
		return 0;
	}
	size = h->size;
	if (size == 0 || (size % UEPL_SECTOR)) {
		*why = "has a size that is not a whole number of 512-byte sectors";
		return 0;
	}
	if (size > max_size) {
		*why = "is larger than the RAM-disk window";
		return 0;
	}
	if (image_size - off < UEPL_DATA_OFF || image_size - off - UEPL_DATA_OFF < size) {
		*why = "runs past the end of the image";
		return 0;
	}
	if (h->dest != dest) {
		*why = "is not meant for the RAM-disk window (dest)";
		return 0;
	}
	/* a FAT32 boot sector: 55 AA at 510, "FAT32   " at 82, 512-byte sectors, the volume inside size */
	bs = (const volatile uint8_t *)(base + off + UEPL_DATA_OFF);
	if (bs[510] != 0x55 || bs[511] != 0xaa || bs[82] != 'F' || bs[83] != 'A' || bs[84] != 'T' || bs[85] != '3' ||
	    bs[86] != '2') {
		*why = "does not start with a FAT32 boot sector";
		return 0;
	}
	total = uepl_rd32(bs + 32);         /* BPB_TotSec32 */
	if (uepl_rd16(bs + 11) != UEPL_SECTOR || total == 0 || total * UEPL_SECTOR > size) {
		*why = "has a FAT volume larger than its size, or sectors other than 512 bytes";
		return 0;
	}
	return h;
}

/* ---- LK's device tree: /chosen linux,initrd-start / linux,initrd-end, found and set in place ---- */

#define UPL_FDT_MAGIC       0xd00dfeedu
#define UPL_FDT_BEGIN_NODE  1u
#define UPL_FDT_END_NODE    2u
#define UPL_FDT_PROP        3u
#define UPL_FDT_NOP         4u
#define UPL_FDT_END         9u

struct fdt_initrd {
	uint64_t start_at, end_at;  /* the values' addresses */
	uint32_t start_len, end_len;
	uint64_t start, end;        /* the values found */
};

static inline uint32_t fdt_be32(const volatile uint8_t *p)
{
	return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3];
}

static inline uint64_t fdt_cell(const volatile uint8_t *p, uint32_t len)
{
	return len == 8 ? (uint64_t)fdt_be32(p) << 32 | fdt_be32(p + 4) : fdt_be32(p);
}

/* 1 if the strings block's string at nameoff (bounded by its size) is s */
static inline int fdt_name_is(const volatile uint8_t *strs, uint32_t strs_size, uint32_t nameoff, const char *s)
{
	uint32_t i = 0;

	for (; s[i]; i++) {
		if (nameoff + i >= strs_size || strs[nameoff + i] != (uint8_t)s[i]) {
			return 0;
		}
	}
	return nameoff + i < strs_size && strs[nameoff + i] == 0;
}

/*
 * Find the two properties directly in /chosen of the flattened tree at fdt (no more than max bytes are
 * read). 1 and *ri filled when both are there once, each 4 or 8 bytes long; else 0 and *why.
 */
static inline int fdt_initrd_find(uint64_t fdt, uint64_t max, struct fdt_initrd *ri, const char **why)
{
	const volatile uint8_t *h = (const volatile uint8_t *)fdt;
	uint32_t total, off_struct, off_strings, size_struct, size_strings, version;
	const volatile uint8_t *st, *strs;
	uint32_t pos = 0, depth = 0, in_chosen = 0, chosen_seen = 0, found_start = 0, found_end = 0;

	*why = 0;
	if (fdt == 0 || (fdt & 3) || max < 40 || fdt_be32(h) != UPL_FDT_MAGIC) {
		*why = "LK's device tree has no FDT header";
		return 0;
	}
	total = fdt_be32(h + 4);
	off_struct = fdt_be32(h + 8);
	off_strings = fdt_be32(h + 12);
	version = fdt_be32(h + 20);
	size_strings = fdt_be32(h + 32);
	size_struct = fdt_be32(h + 36);
	if (total < 40 || total > max || version < 17 || (off_struct & 3) || off_struct > total ||
	    size_struct > total - off_struct || off_strings > total || size_strings > total - off_strings) {
		*why = "LK's device tree has a header that does not hold together";
		return 0;
	}
	st = h + off_struct;
	strs = h + off_strings;
	for (;;) {
		uint32_t tok;

		if (pos + 4 > size_struct) {
			*why = "LK's device tree ends without UPL_FDT_END";
			return 0;
		}
		tok = fdt_be32(st + pos);
		pos += 4;
		if (tok == UPL_FDT_BEGIN_NODE) {
			uint32_t n = pos;
			int chosen;

			while (n < size_struct && st[n]) {
				n++;
			}
			if (n >= size_struct) {
				*why = "LK's device tree has an unterminated node name";
				return 0;
			}
			/* a child of the root named "chosen" (depth 1 once inside it) */
			chosen = depth == 1 && n - pos == 6 && st[pos] == 'c' && st[pos + 1] == 'h' && st[pos + 2] == 'o' &&
			         st[pos + 3] == 's' && st[pos + 4] == 'e' && st[pos + 5] == 'n';
			pos = (n + 1 + 3) & ~3u;
			depth++;
			if (chosen) {
				if (chosen_seen) {
					*why = "LK's device tree has /chosen twice";
					return 0;
				}
				chosen_seen = 1;
				in_chosen = depth;
			}
			if (depth > 64) {
				*why = "LK's device tree is nested too deep";
				return 0;
			}
		} else if (tok == UPL_FDT_END_NODE) {
			if (depth == 0) {
				*why = "LK's device tree closes more nodes than it opens";
				return 0;
			}
			if (in_chosen == depth) {
				in_chosen = 0;
			}
			depth--;
		} else if (tok == UPL_FDT_PROP) {
			uint32_t len, nameoff;

			if (pos + 8 > size_struct) {
				*why = "LK's device tree has a cut property";
				return 0;
			}
			len = fdt_be32(st + pos);
			nameoff = fdt_be32(st + pos + 4);
			pos += 8;
			if (len > size_struct - pos) {
				*why = "LK's device tree has a property longer than its structure block";
				return 0;
			}
			if (in_chosen && in_chosen == depth) {
				int is_start = fdt_name_is(strs, size_strings, nameoff, "linux,initrd-start");
				int is_end = fdt_name_is(strs, size_strings, nameoff, "linux,initrd-end");

				if ((is_start && found_start) || (is_end && found_end)) {
					*why = "LK's /chosen has an initrd property twice";
					return 0;
				}
				if ((is_start || is_end) && len != 4 && len != 8) {
					*why = "LK's /chosen has an initrd property that is neither 4 nor 8 bytes";
					return 0;
				}
				if (is_start) {
					found_start = 1;
					ri->start_at = fdt + off_struct + pos;
					ri->start_len = len;
					ri->start = fdt_cell(st + pos, len);
				} else if (is_end) {
					found_end = 1;
					ri->end_at = fdt + off_struct + pos;
					ri->end_len = len;
					ri->end = fdt_cell(st + pos, len);
				}
			}
			pos = (pos + len + 3) & ~3u;
		} else if (tok == UPL_FDT_NOP) {
			continue;
		} else if (tok == UPL_FDT_END) {
			break;
		} else {
			*why = "LK's device tree has an unknown token";
			return 0;
		}
	}
	if (depth != 0) {
		*why = "LK's device tree ends inside a node";
		return 0;
	}
	if (!chosen_seen) {
		*why = "LK's device tree has no /chosen";
		return 0;
	}
	if (!found_start || !found_end) {
		*why = "LK's /chosen has no linux,initrd-start or linux,initrd-end";
		return 0;
	}
	return 1;
}

/* big-endian, at the property's own length; a value that does not fit 4 bytes is refused (0) */
static inline int fdt_cell_set(uint64_t at, uint32_t len, uint64_t v)
{
	volatile uint8_t *p = (volatile uint8_t *)at;

	if (len == 4) {
		if (v >> 32) {
			return 0;
		}
		p[0] = (uint8_t)(v >> 24);
		p[1] = (uint8_t)(v >> 16);
		p[2] = (uint8_t)(v >> 8);
		p[3] = (uint8_t)v;
		return 1;
	}
	for (int i = 0; i < 8; i++) {
		p[i] = (uint8_t)(v >> (56 - 8 * i));
	}
	return 1;
}

/* Both values, in place; 1 when both were written (the caller cleans the lines and reads them back) */
static inline int fdt_initrd_set(const struct fdt_initrd *ri, uint64_t start, uint64_t end)
{
	if ((ri->start_len == 4 && (start >> 32)) || (ri->end_len == 4 && (end >> 32))) {
		return 0;
	}
	return fdt_cell_set(ri->start_at, ri->start_len, start) && fdt_cell_set(ri->end_at, ri->end_len, end);
}

#endif /* UEFIPL_H */
