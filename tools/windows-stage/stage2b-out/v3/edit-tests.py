p = '/home/<user>/hakios/xnu-kernel-mtk-helio/tests/uefipl_test.c'
t = open(p).read()


def sub(o, n):
    global t
    assert t.count(o) == 1, o[:120]
    t = t.replace(o, n)


sub('''	h.crc32 = crc32_sw(fat, size);
	memcpy(img + off, &h, sizeof(h));
}''', '''	h.crc32 = crc32_sw(fat, size);
	h.csize = size;                               /* stored as is: the data is the FAT */
	h.ccrc32 = h.crc32;
	memcpy(img + off, &h, sizeof(h));
}

/* an LZMA payload's container: 13 header bytes (props, the size field) and then made-up data */
static void make_lzma(uint64_t off, uint64_t size, uint64_t csize, uint8_t props, uint64_t size_field)
{
	struct uepl_header h = { UEPL_MAGIC, UEPL_FLAG_CRC32 | UEPL_FLAG_LZMA, size, 0x66f00000, { 0 }, 0x12345678,
	                         UEPL_DATA_OFF, csize, 0, 0 };
	uint8_t *d = img + off + UEPL_DATA_OFF;

	memset(img, 0, sizeof(img));
	d[0] = props;
	d[1] = 0; d[2] = 0; d[3] = 0; d[4] = 0x04;    /* dictionary 64 MiB */
	memcpy(d + 5, &size_field, 8);
	for (uint64_t i = 13; i < csize; i++) {
		d[i] = (uint8_t)(i * 13 + 1);
	}
	h.ccrc32 = crc32_sw(d, (csize + 15) & ~15ull);
	memcpy(img + off, &h, sizeof(h));
}''')
sub('''		case 2: h->size = bad[i].v; break;''', '''		case 2: h->size = bad[i].v; h->csize = bad[i].v; break;''')
sub('''	CHECK(!uepl_locate(base, off, fd_end, exact - 512, IMG_SIZE, 0x66f00000, 0x4000000, &why) && strstr(why, "past the end"),
	      "a FAT cut by the exact length (still inside the rounded image_size) refused");
}''', '''	CHECK(!uepl_locate(base, off, fd_end, exact - 512, IMG_SIZE, 0x66f00000, 0x4000000, &why) && strstr(why, "past the end"),
	      "a FAT cut by the exact length (still inside the rounded image_size) refused");
	make_image(off, size);
	((struct uepl_header *)(img + off))->csize = size - 512;
	CHECK(!uepl_check(base, off, IMG_SIZE, 0x66f00000, 0x4000000, &why) && strstr(why, "stored as is"),
	      "a FAT stored as is with another csize refused");
	make_image(off, size);
	((struct uepl_header *)(img + off))->reserved = 1;
	CHECK(!uepl_check(base, off, IMG_SIZE, 0x66f00000, 0x4000000, &why), "a non-zero reserved word refused");

	/* the LZMA container (v3): the header's checks before anything is decoded */
	uint64_t fsize = 0x4000000, cs = 0x2345;                  /* a 64 MiB FAT in 9 KiB of "stream" */
	make_lzma(off, fsize, cs, 0x5d, ~0ull);
	CHECK(uepl_check(base, off, IMG_SIZE, 0x66f00000, 0x4000000, &why) != 0, "LZMA: lc3 lp0 pb2, size unknown, taken (%s)", why);
	CHECK(uepl_stored((const volatile struct uepl_header *)(img + off)) == ((cs + 15) & ~15ull), "LZMA: stored = csize in 16s");
	CHECK(uepl_locate(base, off, 0x2a10, off + UEPL_DATA_OFF + ((cs + 15) & ~15ull), IMG_SIZE, 0x66f00000, 0x4000000, &why) != 0,
	      "LZMA: located with the stream ending the blob (%s)", why);
	CHECK(!uepl_locate(base, off, 0x2a10, off + UEPL_DATA_OFF + cs, IMG_SIZE, 0x66f00000, 0x4000000, &why),
	      "LZMA: an exact length inside the padding refused");
	make_lzma(off, fsize, cs, 0x5d, fsize);
	CHECK(uepl_check(base, off, IMG_SIZE, 0x66f00000, 0x4000000, &why) != 0, "LZMA: the size field = the FAT's, taken");
	struct { const char *what; uint64_t csize; uint8_t props; uint64_t sf; const char *want; } lz[] = {
		{ "props >= 225", 0x2345, 225, ~0ull, "LZMA header" },
		{ "lc + lp = 5 (lc4 lp1 pb2)", 0x2345, 4 + 9 * 1 + 45 * 2, ~0ull, "LZMA header" },
		{ "another size field", 0x2345, 0x5d, 0x1000, "LZMA header" },
		{ "a stream of 17 bytes", 17, 0x5d, ~0ull, "impossible length" },
		{ "a stream longer than the window", 0x4000001, 0x5d, ~0ull, "impossible length" },
		{ "a stream past the image", IMG_SIZE, 0x5d, ~0ull, "past the end" },
	};
	for (unsigned i = 0; i < sizeof(lz) / sizeof(lz[0]); i++) {
		make_lzma(off, fsize, lz[i].csize < IMG_SIZE - off - UEPL_DATA_OFF ? lz[i].csize : 0x100, lz[i].props, lz[i].sf);
		((struct uepl_header *)(img + off))->csize = lz[i].csize;
		CHECK(!uepl_check(base, off, IMG_SIZE, 0x66f00000, 0x4000000, &why) && why && strstr(why, lz[i].want),
		      "LZMA: %s refused with \\"%s\\" (got %s)", lz[i].what, lz[i].want, why ? why : "(accepted)");
	}
	make_lzma(off, fsize, cs, 0x5d, ~0ull);
	img[off + UEPL_DATA_OFF + cs + 1] = 7;                    /* the padding after the stream */
	CHECK(!uepl_check(base, off, IMG_SIZE, 0x66f00000, 0x4000000, &why) && strstr(why, "padded"), "LZMA: non-zero padding refused");
	make_lzma(off, fsize, cs, 0x5d, ~0ull);
	CHECK(!uepl_fat_ok(img + off + UEPL_DATA_OFF, fsize, &why) && strstr(why, "boot sector"),
	      "LZMA: no FAT check on the stream itself (uepl_fat_ok on the decoded FAT, which here is not one)");
}

/* ---- the trimmed FD (v3): "UEFT" {magic, stored, base, full, fill, 0} + stored bytes ---- */
static void ueft_at(uint64_t off, uint32_t stored, uint32_t full, uint32_t fill, uint64_t reserved)
{
	uint32_t w[8] = { UEFT_MAGIC, stored, 0x40000000u, 0, full, fill, (uint32_t)reserved, (uint32_t)(reserved >> 32) };

	memcpy(uimg + off, w, sizeof(w));
}

static void test_ueft(void)
{
	uint64_t base = (uint64_t)(uintptr_t)uimg, isz = sizeof(uimg), max = 0x10000000;
	struct uefd_info fi;

	memset(uimg, 0, sizeof(uimg));
	ueft_at(0x1000, 0x2000, 0x800000, 0xff, 0);
	CHECK(uefd_find(base, isz, max, 0x1000, &fi) && fi.trimmed && fi.stored == 0x2000 && fi.full == 0x800000 &&
	      fi.fill == 0xff && fi.base == 0x40000000 && fi.data == 0x1020, "UEFT: a trimmed FD (stored, full, fill, data after 32 bytes)");
	CHECK(uefd_find(base, 0x1020 + 0x2000, max, 0x1000, &fi), "UEFT: its bytes ending exactly at image_size");
	CHECK(!uefd_find(base, 0x1020 + 0x2000 - 1, max, 0x1000, &fi), "UEFT: one byte past image_size refused");
	CHECK(!uefd_find(base, 0x1010, max, 0x1000, &fi), "UEFT: a 32-byte header cut by image_size refused");
	ueft_at(0x1000, 0x2000, 0x1000, 0xff, 0);
	CHECK(!uefd_find(base, isz, max, 0x1000, &fi), "UEFT: stored > full refused");
	ueft_at(0x1000, 0x2000, 0x800000, 0x1ff, 0);
	CHECK(!uefd_find(base, isz, max, 0x1000, &fi), "UEFT: a fill wider than a byte refused");
	ueft_at(0x1000, 0x2000, 0x800008, 0xff, 0);
	CHECK(!uefd_find(base, isz, max, 0x1000, &fi), "UEFT: a full size not in 16s refused");
	ueft_at(0x1000, 0x2000, 0x10000010, 0xff, 0);
	CHECK(!uefd_find(base, isz, max, 0x1000, &fi), "UEFT: a full size above 256 MiB refused");
	ueft_at(0x1000, 0x2000, 0x800000, 0xff, 1);
	CHECK(!uefd_find(base, isz, max, 0x1000, &fi), "UEFT: a non-zero reserved word refused");
	ueft_at(0x1000, 0xffffffffu, 0x800000, 0xff, 0);
	CHECK(!uefd_find(base, isz, max, 0x1000, &fi), "UEFT: stored 4 GiB - 1 refused (no wrap)");
	memset(uimg, 0, sizeof(uimg));
	uefd_at(0x1000, UEFD_MAGIC, 0x2000);
	CHECK(uefd_find(base, isz, max, 0x1000, &fi) && !fi.trimmed && fi.stored == 0x2000 && fi.full == 0x2000 && fi.data == 0x1010,
	      "UEFD: full = stored, data after 16 bytes, not trimmed");
}''')
sub('''	test_uefd();
	test_uepl();''', '''	test_uefd();
	test_ueft();
	test_uepl();''')
sub('''uefipl_test: ok (UEPL container checks, /chosen initrd patch)''', '''uefipl_test: ok (UEFD/UEFT, UEPL as is and LZMA, /chosen initrd patch)''')
open(p, 'w').write(t)
print('ok')
