/*
 * loader/uefipl.h on made-up images and device trees: the UEPL container checks (uepl_check) and the
 * in-place /chosen linux,initrd-start/end patch (fdt_initrd_find, fdt_initrd_set).
 *
 *   uefipl_test                       run every case
 *   uefipl_test patch IN OUT START END   (a tool for the host QEMU runs) set the initrd cells of the
 *                                     device tree IN, as the loader does, and write OUT
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "uefipl.h"

static int failed;

#define CHECK(cond, ...) do { if (!(cond)) { printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); \
	printf("\n"); failed = 1; } } while (0)

/* ---- a small FDT writer ---- */
struct fdtw {
	uint8_t st[4096], strs[512];
	uint32_t nst, nstrs;
};

static void put32(uint8_t *p, uint32_t v)
{
	p[0] = (uint8_t)(v >> 24); p[1] = (uint8_t)(v >> 16); p[2] = (uint8_t)(v >> 8); p[3] = (uint8_t)v;
}

static void tok(struct fdtw *w, uint32_t t)
{
	put32(w->st + w->nst, t);
	w->nst += 4;
}

static void node(struct fdtw *w, const char *name)
{
	tok(w, UPL_FDT_BEGIN_NODE);
	size_t n = strlen(name) + 1;
	memcpy(w->st + w->nst, name, n);
	w->nst += (uint32_t)((n + 3) & ~3u);
}

static uint32_t str_off(struct fdtw *w, const char *name);

static void prop(struct fdtw *w, const char *name, const void *v, uint32_t len)
{
	tok(w, UPL_FDT_PROP);
	put32(w->st + w->nst, len);
	put32(w->st + w->nst + 4, str_off(w, name));
	w->nst += 8;
	memcpy(w->st + w->nst, v, len);
	w->nst += (len + 3) & ~3u;
}

static uint32_t str_off(struct fdtw *w, const char *name)
{
	for (uint32_t i = 0; i < w->nstrs; i += (uint32_t)strlen((char *)w->strs + i) + 1) {
		if (!strcmp((char *)w->strs + i, name)) {
			return i;
		}
	}
	uint32_t at = w->nstrs;
	memcpy(w->strs + at, name, strlen(name) + 1);
	w->nstrs += (uint32_t)strlen(name) + 1;
	return at;
}

static void prop32(struct fdtw *w, const char *name, uint32_t v)
{
	uint8_t b[4];
	put32(b, v);
	prop(w, name, b, 4);
}

static void prop64(struct fdtw *w, const char *name, uint64_t v)
{
	uint8_t b[8];
	put32(b, (uint32_t)(v >> 32));
	put32(b + 4, (uint32_t)v);
	prop(w, name, b, 8);
}

/* the blob: header, empty reservation map, structure, strings; 8-aligned in a buffer of 16 KiB */
static uint8_t *finish(struct fdtw *w, uint32_t *total_out)
{
	static uint8_t buf[16384] __attribute__((aligned(8)));
	uint32_t off_rsv = 40, off_st = 56, off_strs = off_st + w->nst, total = off_strs + w->nstrs;

	memset(buf, 0, sizeof(buf));
	put32(buf, UPL_FDT_MAGIC);
	put32(buf + 4, total);
	put32(buf + 8, off_st);
	put32(buf + 12, off_strs);
	put32(buf + 16, off_rsv);
	put32(buf + 20, 17);
	put32(buf + 24, 16);
	put32(buf + 32, w->nstrs);
	put32(buf + 36, w->nst);
	memcpy(buf + off_st, w->st, w->nst);
	memcpy(buf + off_strs, w->strs, w->nstrs);
	*total_out = total;
	return buf;
}

enum { CELLS4, CELLS8, MISSING_END, LEN_2, NO_CHOSEN, IN_SUBNODE, TWICE, CHOSEN_NOT_AT_ROOT };

static uint8_t *make_tree(int kind, uint32_t *total)
{
	static struct fdtw w;
	memset(&w, 0, sizeof(w));
	node(&w, "");
	prop32(&w, "#address-cells", 2);
	tok(&w, UPL_FDT_NOP);
	node(&w, "cpus");
	prop32(&w, "linux,initrd-start", 0x11111111);   /* not in /chosen: never taken */
	tok(&w, UPL_FDT_END_NODE);
	if (kind == CHOSEN_NOT_AT_ROOT) {
		node(&w, "soc");
		node(&w, "chosen");
		prop32(&w, "linux,initrd-start", 0x66f00000);
		prop32(&w, "linux,initrd-end", 0x68b246ed);
		tok(&w, UPL_FDT_END_NODE);
		tok(&w, UPL_FDT_END_NODE);
	} else if (kind != NO_CHOSEN) {
		node(&w, "chosen");
		prop(&w, "bootargs", "console=ttyS0 androidboot.x=y", 30);
		if (kind == IN_SUBNODE) {
			node(&w, "sub");
		}
		if (kind == CELLS8) {
			prop64(&w, "linux,initrd-start", 0x66f00000);
		} else {
			prop32(&w, "linux,initrd-start", 0x66f00000);
		}
		if (kind == LEN_2) {
			prop(&w, "linux,initrd-end", "\x68\xb2", 2);
		} else if (kind == CELLS8) {
			prop64(&w, "linux,initrd-end", 0x68b246ed);
		} else if (kind != MISSING_END) {
			prop32(&w, "linux,initrd-end", 0x68b246ed);
		}
		if (kind == TWICE) {
			prop32(&w, "linux,initrd-end", 0x68b246ed);
		}
		if (kind == IN_SUBNODE) {
			tok(&w, UPL_FDT_END_NODE);
		}
		prop(&w, "kaslr-seed", "\0\0\0\0\0\0\0\0", 8);
		tok(&w, UPL_FDT_END_NODE);
	}
	node(&w, "memory@40000000");
	prop32(&w, "device_type", 0);
	tok(&w, UPL_FDT_END_NODE);
	tok(&w, UPL_FDT_END_NODE);
	tok(&w, UPL_FDT_END);
	return finish(&w, total);
}

static void test_fdt(void)
{
	struct fdt_initrd ri;
	const char *why;
	uint32_t total;
	uint8_t *t;

	t = make_tree(CELLS4, &total);
	CHECK(fdt_initrd_find((uint64_t)(uintptr_t)t, 0x400000, &ri, &why), "4-byte cells found (%s)", why);
	CHECK(ri.start == 0x66f00000 && ri.end == 0x68b246ed && ri.start_len == 4 && ri.end_len == 4, "4-byte values");
	uint8_t before[16384];
	memcpy(before, t, sizeof(before));
	CHECK(fdt_initrd_set(&ri, 0x66f00000, 0x6af00000), "4-byte set");
	struct fdt_initrd now;
	CHECK(fdt_initrd_find((uint64_t)(uintptr_t)t, 0x400000, &now, &why) && now.start == 0x66f00000 && now.end == 0x6af00000,
	      "4-byte cells read back");
	int changed = 0;
	for (uint32_t i = 0; i < total; i++) {
		changed += t[i] != before[i];
	}
	CHECK(changed >= 1 && changed <= 4, "only the end cell's bytes changed (%d)", changed);
	CHECK(fdt_be32(t + 4) == total, "totalsize unchanged");
	CHECK(!fdt_initrd_set(&ri, 0x66f00000, 0x16af00000ull), "a 4-byte cell refuses a value above 4 GiB");

	t = make_tree(CELLS8, &total);
	CHECK(fdt_initrd_find((uint64_t)(uintptr_t)t, 0x400000, &ri, &why) && ri.start_len == 8 && ri.end_len == 8 &&
	      ri.start == 0x66f00000 && ri.end == 0x68b246ed, "8-byte cells found");
	CHECK(fdt_initrd_set(&ri, 0x66f00000, 0x6af00000) && fdt_initrd_find((uint64_t)(uintptr_t)t, 0x400000, &now, &why) &&
	      now.end == 0x6af00000, "8-byte cells set");

	static const struct { int kind; const char *want; } bad[] = {
		{ MISSING_END, "no linux,initrd-start or linux,initrd-end" },
		{ LEN_2, "neither 4 nor 8" },
		{ NO_CHOSEN, "no /chosen" },
		{ IN_SUBNODE, "no linux,initrd-start or linux,initrd-end" },
		{ TWICE, "twice" },
		{ CHOSEN_NOT_AT_ROOT, "no /chosen" },
	};
	for (unsigned i = 0; i < sizeof(bad) / sizeof(bad[0]); i++) {
		t = make_tree(bad[i].kind, &total);
		int ok = fdt_initrd_find((uint64_t)(uintptr_t)t, 0x400000, &ri, &why);
		CHECK(!ok && why && strstr(why, bad[i].want), "bad tree %d refused with \"%s\" (got %s)", bad[i].kind, bad[i].want,
		      why ? why : "(accepted)");
	}

	/* broken headers and structure */
	t = make_tree(CELLS4, &total);
	CHECK(!fdt_initrd_find((uint64_t)(uintptr_t)t, total - 1, &ri, &why), "totalsize beyond the window is refused");
	put32(t, 0x12345678);
	CHECK(!fdt_initrd_find((uint64_t)(uintptr_t)t, 0x400000, &ri, &why) && strstr(why, "no FDT header"), "bad magic refused");
	t = make_tree(CELLS4, &total);
	put32(t + 36, fdt_be32(t + 36) - 8);   /* the structure block cut before UPL_FDT_END */
	CHECK(!fdt_initrd_find((uint64_t)(uintptr_t)t, 0x400000, &ri, &why), "a cut structure block is refused");
	t = make_tree(CELLS4, &total);
	put32(t + 56 + 12, 0x7fffffff);        /* the root's first property (after its 8-byte BEGIN_NODE): a length far past the block */
	CHECK(!fdt_initrd_find((uint64_t)(uintptr_t)t, 0x400000, &ri, &why), "an overlong property is refused (%s)", why);
	t = make_tree(CELLS4, &total);
	put32(t + 20, 16);
	CHECK(!fdt_initrd_find((uint64_t)(uintptr_t)t, 0x400000, &ri, &why), "a version-16 tree is refused");
}

/* ---- UEPL ---- */
static uint32_t crc32_sw(const uint8_t *p, uint64_t n)
{
	uint32_t c = ~0u;
	while (n--) {
		c ^= *p++;
		for (int k = 0; k < 8; k++) {
			c = c >> 1 ^ (0xedb88320u & -(c & 1));
		}
	}
	return ~c;
}

#define IMG_SIZE 0x40000u
static uint8_t img[IMG_SIZE] __attribute__((aligned(4096)));

static void make_image(uint64_t off, uint64_t size)
{
	struct uepl_header h = { UEPL_MAGIC, UEPL_FLAG_CRC32, size, 0x66f00000, { 0 }, 0, UEPL_DATA_OFF };
	uint8_t *fat = img + off + UEPL_DATA_OFF;

	memset(img, 0, sizeof(img));
	for (uint64_t i = 0; i < size; i++) {
		fat[i] = (uint8_t)(i * 7 + 3);
	}
	fat[11] = 0; fat[12] = 2;                     /* 512-byte sectors */
	uint32_t tot = (uint32_t)(size / 512);
	memcpy(fat + 32, &tot, 4);
	memcpy(fat + 82, "FAT32   ", 8);
	fat[510] = 0x55; fat[511] = 0xaa;
	h.crc32 = crc32_sw(fat, size);
	memcpy(img + off, &h, sizeof(h));
}

static void test_uepl(void)
{
	const char *why;
	uint64_t base = (uint64_t)(uintptr_t)img, off = 0x3000, size = 0x8000;

	make_image(off, size);
	CHECK(uepl_check(base, off, IMG_SIZE, 0x66f00000, 0x4000000, &why) != 0, "a good container is taken (%s)", why);
	CHECK(crc32_sw((uint8_t *)"123456789", 9) == 0xcbf43926u, "the CRC-32 is zlib's");

	struct { const char *what; int field; uint64_t v; const char *want; } bad[] = {
		{ "magic", 0, 0x4c504556, "magic" },
		{ "no crc flag", 1, 0, "flags" },
		{ "unknown flag", 1, 3, "flags" },
		{ "size 0", 2, 0, "512-byte" },
		{ "size odd", 2, 0x8001, "512-byte" },
		{ "size > window", 2, 0x4000200, "larger than" },
		{ "size past image", 2, IMG_SIZE, "past the end" },
		{ "dest", 3, 0x67000000, "dest" },
		{ "data_off", 5, 0x800, "0x1000" },
	};
	for (unsigned i = 0; i < sizeof(bad) / sizeof(bad[0]); i++) {
		make_image(off, size);
		struct uepl_header *h = (struct uepl_header *)(img + off);
		switch (bad[i].field) {
		case 0: h->magic = (uint32_t)bad[i].v; break;
		case 1: h->flags = (uint32_t)bad[i].v; break;
		case 2: h->size = bad[i].v; break;
		case 3: h->dest = bad[i].v; break;
		case 5: h->data_off = (uint32_t)bad[i].v; break;
		}
		const volatile struct uepl_header *r = uepl_check(base, off, IMG_SIZE, 0x66f00000, 0x4000000, &why);
		CHECK(!r && why && strstr(why, bad[i].want), "%s refused with \"%s\" (got %s)", bad[i].what, bad[i].want,
		      why ? why : "(accepted)");
	}
	make_image(off, size);
	CHECK(!uepl_check(base, off + 0x10, IMG_SIZE, 0x66f00000, 0x4000000, &why) && strstr(why, "4 KiB"), "unaligned header refused");
	CHECK(!uepl_check(base, IMG_SIZE, IMG_SIZE, 0x66f00000, 0x4000000, &why) && strstr(why, "outside"), "header past the image refused");
	CHECK(!uepl_check(base, off, off + 0x1000 + size - 512, 0x66f00000, 0x4000000, &why) && strstr(why, "past the end"),
	      "FAT cut by image_size refused");
	img[off + UEPL_DATA_OFF + 511] = 0;
	CHECK(!uepl_check(base, off, IMG_SIZE, 0x66f00000, 0x4000000, &why) && strstr(why, "boot sector"), "no 55 AA refused");
	make_image(off, size);
	memcpy(img + off + UEPL_DATA_OFF + 82, "FAT16   ", 8);
	CHECK(!uepl_check(base, off, IMG_SIZE, 0x66f00000, 0x4000000, &why) && strstr(why, "boot sector"), "FAT16 refused");
	make_image(off, size);
	uint32_t tot = (uint32_t)(size / 512 + 1);
	memcpy(img + off + UEPL_DATA_OFF + 32, &tot, 4);
	CHECK(!uepl_check(base, off, IMG_SIZE, 0x66f00000, 0x4000000, &why) && strstr(why, "larger than its size"),
	      "a volume larger than the payload refused");
}

static int patch_file(const char *in, const char *out, uint64_t start, uint64_t end)
{
	static uint8_t buf[0x400000] __attribute__((aligned(8)));
	FILE *f = fopen(in, "rb");
	struct fdt_initrd ri, now;
	const char *why;

	if (!f) {
		perror(in);
		return 1;
	}
	size_t n = fread(buf, 1, sizeof(buf), f);
	fclose(f);
	if (!fdt_initrd_find((uint64_t)(uintptr_t)buf, n, &ri, &why)) {
		fprintf(stderr, "%s: %s\n", in, why);
		return 1;
	}
	if (!fdt_initrd_set(&ri, start, end) || !fdt_initrd_find((uint64_t)(uintptr_t)buf, n, &now, &why) ||
	    now.start != start || now.end != end) {
		fprintf(stderr, "%s: could not set the cells\n", in);
		return 1;
	}
	printf("%s: /chosen initrd %#llx..%#llx (%u+%u bytes) -> %#llx..%#llx\n", out, (unsigned long long)ri.start,
	       (unsigned long long)ri.end, ri.start_len, ri.end_len, (unsigned long long)start, (unsigned long long)end);
	f = fopen(out, "wb");
	if (!f || fwrite(buf, 1, n, f) != n || fclose(f)) {
		perror(out);
		return 1;
	}
	return 0;
}

int main(int argc, char **argv)
{
	if (argc == 6 && !strcmp(argv[1], "patch")) {
		return patch_file(argv[2], argv[3], strtoull(argv[4], 0, 0), strtoull(argv[5], 0, 0));
	}
	test_fdt();
	test_uepl();
	printf(failed ? "uefipl_test: FAILED\n" : "uefipl_test: ok (UEPL container checks, /chosen initrd patch)\n");
	return failed;
}
