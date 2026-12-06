"""v13: a read-only UFS probe (boot-arg hakios-ufs=1), on top of v11w/v12 (see notes/storage/v13-ufs-probe.md).

One-shot thread call (THREAD_CALL_PRIORITY_KERNEL, below the 1 s pulse) 3 s after the pulse start:
  1. ml_io_map UFSHCI 0x112b0000 (0x3000), dump CAP/VER/HCS/HCE/IS/IE/AHIT/UTRL*/UTMRL*/MCQCAP/CONFIG to the ring.
  2. Read-only preconditions: HCE=1, HCS DP|UTRLRDY, UTRLRSR=1, UTRLDBR=0, UTMRLDBR=0, IE=0, AHIT=0, no fatal IS
     bits, MCQ not enabled (CONFIG bit 0 clear). Otherwise log and return. Never a reset, link startup, power-mode
     change, DME access or crypto change.
  3. Per command: save LK's UTRLBA, stop the list (RSR=0), point it at our one-slot list, start, ring slot 0, poll
     (2 s limit), then put LK's base back and restart the list. Buffers are 16 KiB-aligned kernel BSS, translated
     with ml_static_vtop, cleaned+invalidated to PoC around the transfer. UTRD CE (crypto) = 0, I (interrupt) = 0.
  4. TEST UNIT READY (retried on UNIT ATTENTION), READ CAPACITY(10), READ(10) of LBA 0, 1 and the first entry block,
     all on LUN 2. The GPT header and the first 8 entries go to the ring.
No SCSI write or UNMAP opcode exists in this code (tests/ufs_probe_static_test.py checks the generated patch).
Reference (BSD-2-Clause-Patent): billyham07/UniXNU-tb375fc package/Tb375fcDiag.c transfer_block (same list
save/restore idea); this is an independent read-only implementation.
"""
from pathlib import Path
src = Path('/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches/make-hakios-ramoops-console.py')
t = src.read_text()


def rep(a, b, n=1):
    global t
    assert t.count(a) == n, (t.count(a), a[:100])
    t = t.replace(a, b)


PROBE = r'''
/* ==== HAKIOS-UFS-PROBE BEGIN (v13: read-only; no SCSI write/unmap opcode may appear in this block) ==== */
#define HKU_PA        0x112b0000ULL
#define HKU_CAP       0x00u
#define HKU_VER       0x08u
#define HKU_AHIT      0x18u
#define HKU_MCQCAP    0x1cu
#define HKU_IS        0x20u
#define HKU_IE        0x24u
#define HKU_HCS       0x30u
#define HKU_HCE       0x34u
#define HKU_BA        0x50u
#define HKU_BAU       0x54u
#define HKU_DBR       0x58u
#define HKU_CLR       0x5cu
#define HKU_RSR       0x60u
#define HKU_CNR       0x64u
#define HKU_TMBA      0x70u
#define HKU_TMBAU     0x74u
#define HKU_TMDBR     0x78u
#define HKU_TMRSR     0x80u
#define HKU_CONFIG    0x300u
#define HKU_FATAL     ((1u << 11) | (1u << 12) | (1u << 16) | (1u << 17))
#define HKU_LUN       2u
#define HKU_RESP      512u      /* response UPIU offset in the UCD */
#define HKU_PRDT      1024u     /* PRDT offset in the UCD */
#define HKU_BLK       4096u

static uint32_t hku_list[256] __attribute__((aligned(16384)));
static uint8_t hku_ucd[2048] __attribute__((aligned(16384)));
static uint8_t hku_buf[HKU_BLK] __attribute__((aligned(16384)));
static volatile uint8_t *hku_base;
static uint64_t hku_list_pa, hku_ucd_pa, hku_buf_pa;
static thread_call_t hku_call;
static uint32_t hku_arg;

static uint32_t
hku_rd(uint32_t r)
{
	return *(volatile uint32_t *)(hku_base + r);
}

static void
hku_wr(uint32_t r, uint32_t v)
{
	*(volatile uint32_t *)(hku_base + r) = v;
	__builtin_arm_dsb(0xf);
}

static void
hku_civac(const void *p, uint32_t n)
{
	uint64_t ctr, step, a, end = (uint64_t)p + n;
	__asm__ volatile ("mrs %0, ctr_el0" : "=r"(ctr));
	step = 4ULL << ((ctr >> 16) & 15);
	for (a = (uint64_t)p & ~(step - 1); a < end; a += step) {
		__asm__ volatile ("dc civac, %0" : : "r"(a) : "memory");
	}
	__builtin_arm_dsb(0xf);
}

static int
hku_wait(uint32_t r, uint32_t mask, uint32_t want, uint64_t deadline)
{
	do {
		if ((hku_rd(r) & mask) == want) {
			return 1;
		}
	} while (hk_now() < deadline);
	return 0;
}

static void
hku_zero(void *p, uint32_t n)
{
	uint8_t *b = p;
	while (n--) {
		*b++ = 0;
	}
}

static uint32_t
hku_be32(const uint8_t *p)
{
	return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3];
}

static uint32_t
hku_le32(const uint8_t *p)
{
	return (uint32_t)p[3] << 24 | (uint32_t)p[2] << 16 | (uint32_t)p[1] << 8 | p[0];
}

static uint64_t
hku_le64(const uint8_t *p)
{
	return (uint64_t)hku_le32(p + 4) << 32 | hku_le32(p);
}

static void
hku_log(const char *line)
{
	hakios_prz_puts("[HAKIOS-XNU] ");
	hakios_prz_puts(line);
	hakios_prz_putc('\n');
}

static void
hku_fail(const char *step, uint32_t v)
{
	char line[HK_COLS + 1];
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs: FAILED ");
	hk_cat(line, HK_COLS, step);
	hk_cat(line, HK_COLS, " ");
	hk_cat_hex(line, HK_COLS, v);
	hku_log(line);
	hk_prog_add(line, HK_RED, NULL);
}

/* One SCSI command on LUN 2, read direction or none. cdb is 10 bytes or less. dlen: expected data bytes (0 = none).
 * Returns 0, or a nonzero step code; *status gets OCS << 32 | SCSI status << 24 | key << 16 | ASC << 8 | ASCQ. */
static uint32_t
hku_cmd(const uint8_t *cdb, uint32_t cdblen, uint32_t dlen, uint64_t *status)
{
	uint32_t lo, hi, cnr, is0, rc = 0, ocs = 0xff, st = 0xff, sk = 0;
	uint64_t hz = hk_hz(), deadline = hk_now() + 2 * hz, cleanup;
	const uint8_t *q;

	*status = ~0ULL;
	if (cdblen > 16 || dlen > HKU_BLK || (dlen & 3)) {
		return 0x10;
	}
	lo = hku_rd(HKU_BA);
	hi = hku_rd(HKU_BAU);
	cnr = hku_rd(HKU_CNR);
	is0 = hku_rd(HKU_IS);
	if (hku_rd(HKU_HCE) != 1 || (hku_rd(HKU_HCS) & 3u) != 3u || hku_rd(HKU_RSR) != 1 || hku_rd(HKU_DBR) != 0 ||
	    hku_rd(HKU_TMDBR) != 0 || hku_rd(HKU_IE) != 0 || (is0 & HKU_FATAL)) {
		return 0x11;
	}
	hku_zero(hku_list, sizeof(hku_list));
	hku_zero(hku_ucd, sizeof(hku_ucd));
	hku_ucd[0] = 0x01;                              /* COMMAND UPIU */
	hku_ucd[1] = dlen ? 0x40 : 0x00;                /* R flag only */
	hku_ucd[2] = HKU_LUN;
	hku_ucd[3] = 0;                                 /* task tag */
	hku_ucd[12] = (uint8_t)(dlen >> 24);
	hku_ucd[13] = (uint8_t)(dlen >> 16);
	hku_ucd[14] = (uint8_t)(dlen >> 8);
	hku_ucd[15] = (uint8_t)dlen;
	for (uint32_t i = 0; i < cdblen; i++) {
		hku_ucd[16 + i] = cdb[i];
	}
	if (dlen) {
		uint32_t *prdt = (uint32_t *)(void *)(hku_ucd + HKU_PRDT);
		prdt[0] = (uint32_t)hku_buf_pa;
		prdt[1] = (uint32_t)(hku_buf_pa >> 32);
		prdt[3] = dlen - 1;
	}
	/* UTRD: CT=1 (UFS storage), DD=2 (device to memory) or 0, I=0 (no interrupt), CE=0 (no inline crypto) */
	hku_list[0] = (1u << 28) | ((dlen ? 2u : 0u) << 25);
	hku_list[2] = 0xf;                              /* OCS: invalid until the controller writes it */
	hku_list[4] = (uint32_t)hku_ucd_pa;
	hku_list[5] = (uint32_t)(hku_ucd_pa >> 32);
	hku_list[6] = (HKU_RESP / 4u) << 16 | (HKU_RESP / 4u);
	hku_list[7] = (HKU_PRDT / 4u) << 16 | (dlen ? 1u : 0u);
	for (uint32_t i = 0; i < HKU_BLK; i++) {
		hku_buf[i] = 0xa5;
	}
	hku_civac(hku_list, sizeof(hku_list));
	hku_civac(hku_ucd, sizeof(hku_ucd));
	hku_civac(hku_buf, sizeof(hku_buf));

	hku_wr(HKU_RSR, 0);
	if (!hku_wait(HKU_RSR, 1, 0, deadline) || hku_rd(HKU_DBR) != 0) {
		rc = 0x20;
	} else {
		hku_wr(HKU_BA, (uint32_t)hku_list_pa);
		hku_wr(HKU_BAU, (uint32_t)(hku_list_pa >> 32));
		hku_wr(HKU_RSR, 1);
		if (!hku_wait(HKU_RSR, 1, 1, deadline)) {
			rc = 0x21;
		} else {
			hku_wr(HKU_DBR, 1);
			if (!hku_wait(HKU_DBR, 1, 0, deadline)) {
				rc = 0x22;              /* timeout: the slot is cleared below */
			}
		}
	}
	/* put LK's list back, whatever happened */
	cleanup = hk_now() + hz / 5;
	if ((hku_rd(HKU_DBR) & 1u) && hku_rd(HKU_BA) == (uint32_t)hku_list_pa) {
		hku_wr(HKU_CLR, ~1u);                   /* UTRLCLR: writing 0 to bit 0 clears slot 0 */
		(void)hku_wait(HKU_DBR, 1, 0, cleanup);
	}
	hku_wr(HKU_RSR, 0);
	if (!hku_wait(HKU_RSR, 1, 0, cleanup) || hku_rd(HKU_DBR) != 0) {
		rc = rc ? rc : 0x30;
	}
	hku_wr(HKU_CNR, (hku_rd(HKU_CNR) & ~cnr) & 1u);
	hku_wr(HKU_IS, (hku_rd(HKU_IS) & ~is0) & 1u);  /* only UTRCS, if we raised it */
	hku_wr(HKU_BA, lo);
	hku_wr(HKU_BAU, hi);
	hku_wr(HKU_RSR, 1);
	if (!hku_wait(HKU_RSR, 1, 1, cleanup) || hku_rd(HKU_BA) != lo || hku_rd(HKU_BAU) != hi) {
		rc = rc ? rc : 0x31;
	}
	hku_civac(hku_list, sizeof(hku_list));
	hku_civac(hku_ucd, sizeof(hku_ucd));
	hku_civac(hku_buf, sizeof(hku_buf));
	ocs = hku_list[2] & 0xff;
	q = hku_ucd + HKU_RESP;
	if (q[0] == 0x21) {                             /* RESPONSE UPIU */
		st = q[7];
		if (st == 0x02 && ((uint32_t)q[32] << 8 | q[33]) >= 3) {
			sk = (uint32_t)(q[34 + 2] & 0x0f) << 16 | (uint32_t)q[34 + 12] << 8 | q[34 + 13];   /* key, ASC, ASCQ */
		}
	}
	*status = (uint64_t)ocs << 32 | (uint64_t)st << 24 | sk;   /* OCS, SCSI status, sense key, ASC, ASCQ */
	if (rc == 0 && (ocs != 0 || q[0] != 0x21 || q[6] != 0 || st != 0)) {
		rc = 0x40;
	}
	return rc;
}

static void
hku_status_line(const char *what, uint32_t rc, uint64_t status)
{
	char line[HK_COLS + 1];
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs: ");
	hk_cat(line, HK_COLS, what);
	hk_cat(line, HK_COLS, rc ? " ERR rc=" : " ok rc=");
	hk_cat_hex(line, HK_COLS, rc);
	hk_cat(line, HK_COLS, " ocs/st/sense=");
	hk_cat_hex(line, HK_COLS, status);
	hku_log(line);
}

static uint32_t
hku_read_block(uint32_t lba, uint64_t *status)
{
	uint8_t cdb[10] = { 0x28, 0, (uint8_t)(lba >> 24), (uint8_t)(lba >> 16), (uint8_t)(lba >> 8), (uint8_t)lba,
		            0, 0, 1, 0 };   /* READ(10), one block */
	return hku_cmd(cdb, 10, HKU_BLK, status);
}

static void
hku_regs(void)
{
	static const struct { uint32_t off; const char *name; } r[] = {
		{ HKU_CAP, "CAP" }, { HKU_VER, "VER" }, { HKU_AHIT, "AHIT" }, { HKU_MCQCAP, "MCQCAP" },
		{ HKU_IS, "IS" }, { HKU_IE, "IE" }, { HKU_HCS, "HCS" }, { HKU_HCE, "HCE" },
		{ HKU_BA, "UTRLBA" }, { HKU_BAU, "UTRLBAU" }, { HKU_DBR, "UTRLDBR" }, { HKU_RSR, "UTRLRSR" },
		{ HKU_CNR, "UTRLCNR" }, { HKU_TMBA, "UTMRLBA" }, { HKU_TMBAU, "UTMRLBAU" }, { HKU_TMDBR, "UTMRLDBR" },
		{ HKU_TMRSR, "UTMRLRSR" }, { HKU_CONFIG, "CONFIG" },
	};
	char line[HK_COLS + 1];
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs: regs");
	for (uint32_t i = 0; i < sizeof(r) / sizeof(r[0]); i++) {
		if (hk_len(line) > HK_COLS - 24) {
			hku_log(line);
			line[0] = 0;
			hk_cat(line, HK_COLS, "K-ufs: regs");
		}
		hk_cat(line, HK_COLS, " ");
		hk_cat(line, HK_COLS, r[i].name);
		hk_cat(line, HK_COLS, "=");
		hk_cat_hex(line, HK_COLS, hku_rd(r[i].off));
	}
	hku_log(line);
}

static void
hku_probe(thread_call_param_t p0 __unused, thread_call_param_t p1 __unused)
{
	char line[HK_COLS + 1];
	uint64_t status;
	uint32_t rc, blocks = 0, bsize = 0, ent_lba = 0, ent_n = 0, ent_sz = 0;
	static const uint8_t tur[6] = { 0x00, 0, 0, 0, 0, 0 };          /* TEST UNIT READY */
	static const uint8_t rcap[10] = { 0x25, 0, 0, 0, 0, 0, 0, 0, 0, 0 };   /* READ CAPACITY(10) */

	hk_prog_add("K-ufs: read-only UFS probe (hakios-ufs=1): LUN 2, TUR, READ CAPACITY, READ(10) of the GPT", HK_CYAN, NULL);
	hku_base = (volatile uint8_t *)ml_io_map(HKU_PA, 0x3000);
	if (hku_base == NULL) {
		hku_fail("map", 0);
		return;
	}
	hku_regs();
	if (hku_rd(HKU_HCE) != 1 || (hku_rd(HKU_HCS) & 3u) != 3u || hku_rd(HKU_RSR) != 1 || hku_rd(HKU_DBR) != 0 ||
	    hku_rd(HKU_TMDBR) != 0 || (hku_rd(HKU_IS) & HKU_FATAL)) {
		hku_fail("precondition (HCE/HCS/RSR/DBR/TMDBR/IS)", hku_rd(HKU_HCS));
		return;
	}
	if (hku_rd(HKU_CONFIG) & 1u) {
		hku_fail("MCQ enabled (CONFIG bit 0): legacy doorbell unusable", hku_rd(HKU_CONFIG));
		return;
	}
	if (hku_rd(HKU_IE) != 0 || hku_rd(HKU_AHIT) != 0) {
		hku_fail("IE or AHIT not zero (interrupts / auto-hibernate active)", hku_rd(HKU_IE) << 16 | (hku_rd(HKU_AHIT) & 0xffff));
		return;
	}
	hku_list_pa = ml_static_vtop((vm_offset_t)hku_list);
	hku_ucd_pa = ml_static_vtop((vm_offset_t)hku_ucd);
	hku_buf_pa = ml_static_vtop((vm_offset_t)hku_buf);
	if (!hku_list_pa || !hku_ucd_pa || !hku_buf_pa || (hku_buf_pa & (HKU_BLK - 1)) ||
	    (!(hku_rd(HKU_CAP) & (1u << 24)) && ((hku_list_pa | hku_ucd_pa | hku_buf_pa) >> 32))) {
		hku_fail("DMA addresses", (uint32_t)hku_buf_pa);
		return;
	}
	for (int i = 0; i < 3; i++) {
		rc = hku_cmd(tur, 6, 0, &status);
		hku_status_line("TEST UNIT READY", rc, status);
		if (rc == 0 || rc != 0x40) {
			break;
		}
	}
	rc = hku_cmd(rcap, 10, 8, &status);
	hku_status_line("READ CAPACITY(10)", rc, status);
	if (rc) {
		hku_fail("READ CAPACITY", rc);
		return;
	}
	blocks = hku_be32(hku_buf) + 1;
	bsize = hku_be32(hku_buf + 4);
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs: LUN 2 capacity ");
	hk_cat_dec(line, HK_COLS, blocks);
	hk_cat(line, HK_COLS, " blocks of ");
	hk_cat_dec(line, HK_COLS, bsize);
	hk_cat(line, HK_COLS, " B = ");
	hk_cat_dec(line, HK_COLS, (uint64_t)blocks * bsize >> 20);
	hk_cat(line, HK_COLS, " MiB");
	hku_log(line);
	hk_prog_add(line, HK_GREEN, NULL);
	if (bsize != HKU_BLK) {
		hku_fail("block size is not 4096", bsize);
		return;
	}
	rc = hku_read_block(0, &status);
	hku_status_line("READ(10) LBA 0", rc, status);
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs: LBA0 protective MBR sig ");
	hk_cat_hex(line, HK_COLS, (uint32_t)hku_buf[510] << 8 | hku_buf[511]);
	hk_cat(line, HK_COLS, " type ");
	hk_cat_hex(line, HK_COLS, hku_buf[450]);
	hku_log(line);
	rc = hku_read_block(1, &status);
	hku_status_line("READ(10) LBA 1", rc, status);
	if (rc) {
		hku_fail("READ(10) LBA 1", rc);
		return;
	}
	if (!(hku_buf[0] == 'E' && hku_buf[1] == 'F' && hku_buf[2] == 'I' && hku_buf[3] == ' ' &&
	    hku_buf[4] == 'P' && hku_buf[5] == 'A' && hku_buf[6] == 'R' && hku_buf[7] == 'T')) {
		hku_fail("no EFI PART at LBA 1", hku_le32(hku_buf));
		return;
	}
	ent_lba = (uint32_t)hku_le64(hku_buf + 72);
	ent_n = hku_le32(hku_buf + 80);
	ent_sz = hku_le32(hku_buf + 84);
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs: GPT 'EFI PART' rev ");
	hk_cat_hex(line, HK_COLS, hku_le32(hku_buf + 8));
	hk_cat(line, HK_COLS, " my ");
	hk_cat_dec(line, HK_COLS, hku_le64(hku_buf + 24));
	hk_cat(line, HK_COLS, " alt ");
	hk_cat_dec(line, HK_COLS, hku_le64(hku_buf + 32));
	hk_cat(line, HK_COLS, " usable ");
	hk_cat_dec(line, HK_COLS, hku_le64(hku_buf + 40));
	hk_cat(line, HK_COLS, "..");
	hk_cat_dec(line, HK_COLS, hku_le64(hku_buf + 48));
	hk_cat(line, HK_COLS, " entries@");
	hk_cat_dec(line, HK_COLS, ent_lba);
	hk_cat(line, HK_COLS, " n=");
	hk_cat_dec(line, HK_COLS, ent_n);
	hk_cat(line, HK_COLS, " size=");
	hk_cat_dec(line, HK_COLS, ent_sz);
	hk_cat(line, HK_COLS, " crc=");
	hk_cat_hex(line, HK_COLS, hku_le32(hku_buf + 88));
	hku_log(line);
	hk_prog_add(line, HK_GREEN, NULL);
	if (ent_sz < 128 || ent_sz > 512 || ent_lba < 2 || ent_lba >= blocks) {
		hku_fail("GPT entry geometry", ent_sz);
		return;
	}
	rc = hku_read_block(ent_lba, &status);
	hku_status_line("READ(10) entries", rc, status);
	if (rc) {
		hku_fail("READ(10) entries", rc);
		return;
	}
	for (uint32_t i = 0; i < 8 && (i + 1) * ent_sz <= HKU_BLK; i++) {
		const uint8_t *e = hku_buf + i * ent_sz;
		char name[40];
		uint32_t k;
		for (k = 0; k < 36 && e[56 + 2 * k]; k++) {
			uint8_t c = e[56 + 2 * k];
			name[k] = (c >= 0x20 && c < 0x7f && e[57 + 2 * k] == 0) ? (char)c : '?';
		}
		name[k] = 0;
		line[0] = 0;
		hk_cat(line, HK_COLS, "K-ufs: part ");
		hk_cat_dec(line, HK_COLS, i + 1);
		hk_cat(line, HK_COLS, " ");
		hk_cat(line, HK_COLS, name);
		hk_cat(line, HK_COLS, " lba ");
		hk_cat_dec(line, HK_COLS, hku_le64(e + 32));
		hk_cat(line, HK_COLS, "..");
		hk_cat_dec(line, HK_COLS, hku_le64(e + 40));
		hk_cat(line, HK_COLS, " type ");
		hk_cat_hex(line, HK_COLS, hku_le32(e));
		hk_cat(line, HK_COLS, "-");
		hk_cat_hex(line, HK_COLS, hku_le32(e + 4));
		hku_log(line);
	}
	hku_regs();
	hku_log("K-ufs: done (read-only; LK's transfer list restored)");
	hk_prog_add("K-ufs: done (GPT read from UFS, read-only)", HK_GREEN, NULL);
}

static void
hku_start(void)
{
	uint64_t deadline;
	(void)PE_parse_boot_argn("hakios-ufs", &hku_arg, sizeof(hku_arg));
	if (hku_arg != 1) {
		return;
	}
	hku_call = thread_call_allocate_with_options(hku_probe, NULL, THREAD_CALL_PRIORITY_KERNEL, THREAD_CALL_OPTIONS_ONCE);
	if (hku_call == NULL) {
		hakios_prz_puts("[HAKIOS-XNU] K-ufs: thread_call_allocate failed\n");
		return;
	}
	clock_interval_to_deadline(3, NSEC_PER_SEC, &deadline);
	thread_call_enter_delayed(hku_call, deadline);
	hakios_prz_puts("[HAKIOS-XNU] K-ufs: probe scheduled 3 s after the pulse start (hakios-ufs=1)\n");
}
/* ==== HAKIOS-UFS-PROBE END ==== */

void
hakios_pulse_start(void)
{'''

rep('''
void
hakios_pulse_start(void)
{''', PROBE)
rep('''	hakios_prz_puts("[HAKIOS-XNU] pulse armed (1 s): deadlines first (stall, stop-after), then the watchdog kick; markers no longer kick\\n");
}''', '''	hakios_prz_puts("[HAKIOS-XNU] pulse armed (1 s): deadlines first (stall, stop-after), then the watchdog kick; markers no longer kick\\n");
	hku_start();   /* v13: the read-only UFS probe (hakios-ufs=1 only) */
}''')
rep('#define HK_VER "v11w"', '#define HK_VER "v13"')
src.write_text(t)
print('gen13: ok')
