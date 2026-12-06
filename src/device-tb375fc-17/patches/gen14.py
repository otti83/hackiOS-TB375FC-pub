"""v14: on top of v13, a UFS controller bring-up for the probe (boot-arg hakios-ufs=2), still READ-ONLY toward the media.

The v13 device run (logs/stage2b-v13-run1) found HCE=0, HCS=0 and all list bases 0: LK de-inits UFS before the hand-off.
hakios-ufs=1 keeps the v13 behaviour (reuse LK's controller, stops at the precondition check). hakios-ufs=2 runs the
HAKIOS-UFS-INIT block below, one shot, 3 s after the pulse start, on a THREAD_CALL_PRIORITY_KERNEL thread (below the 1 s pulse):

  S1  read-only snapshot: UFSHCI core + MTK vendor registers (XOUFS 0x140, REFCLK 0x144, MMIO_OPT 0x160, MPHYCTRL 0x2200,
      IP_VER 0x2240), ufscfg_ao 0x112b8000 and ufscfg_pdn 0x112bb000 (DT syscons) words 0x00..0x1c, 0x48, 0x4c.
  S2  ref clock: SiP UFS_CONTROL(REF_CLK_NOTIFICATION, on, PRE), REFCLK_CTRL = REQUEST, wait ACK == REQ (3 ms),
      SiP (.., on, POST)                                    [vendor/u-boot ufs_mtk_setup_ref_clk]
  S3  device reset: SiP DEVICE_RESET(0), 15 us, SiP DEVICE_RESET(1), 15 ms      [u-boot/vendor ufs_mtk_device_reset]
  S4  HCE enable: HCE=0 if set; XOUFS_CTRL |= 0x80; (DDR_EN only for IP >= MT6989: not MT6897); HCE=1; 1 ms; poll
      HCE == 1 (50 ms)                                      [u-boot/vendor ufs_mtk_hce_enable_notify + ufshcd_hba_enable]
  S5  link startup, up to 3 tries, re-running S4 between tries [ufshcd_link_startup]:
      pre-link DME_SET VS_UNIPROPOWERDOWNCONTROL(0xD0A8)=0, PA_LOCAL_TX_LCC_ENABLE(0x155E)=0,
      VS_SAVEPOWERCONTROL(0xD0A6) &= ~bit6                  [vendor ufs_mtk_pre_link, MT6897 path]
      UIC DME_LINKSTARTUP (0x16); poll IS.UCCS; HCS.DP must be 1
      post-link: VS_SAVEPOWERCONTROL |= bits 0,2,3; VS_DEBUGCLOCKENABLE(0xD0A1) &= ~bit5   [ufs_mtk_cfg_unipro_cg]
      If all 3 tries fail: once, SiP MTCMOS_CTRL(0) then (1) [vendor ufs_mtk_init, DT ufs-rtff-mtcmos], S3, then S4/S5.
  S6  operational: UTRIACR=0, our UTRL/UTMRL bases, HCS UTRLRDY|UTMRLRDY|UCRDY, UTMRLRSR=1, UTRLRSR=1. IE stays 0
      (polling only; XNU has no UFS interrupt handler).
  S7  NOP OUT -> NOP IN (5 tries, 100 ms each)               [ufshcd_verify_dev_init]
  S8  QUERY SET_FLAG fDeviceInit (IDN 1), then READ_FLAG until 0 (1.5 s) [ufshcd_complete_dev_init]. The only
      device-side write of this code: it is required by the UFS init protocol and changes no media data.
  S9  LUN 2: TEST UNIT READY (3 tries), READ CAPACITY(10), READ(10) of LBA 0, 1 and the first entries block; GPT log.
      Default gear (PWM-G1, after link startup): no power-mode change.
  S10 leave the controller as found: UTRLRSR=0, UTMRLRSR=0, HCE=0 (LK expects HCE=0 on the next boot).
No PHY register writes: the DT has mphy-ver = <1>, for which the vendor phy driver's power_on returns at once. No
host_reset (ufscfg_pdn reset bits): u-boot does not do it either, and the DT's ti,syscon-reset flags are ambiguous.
Every wait has a CNTPCT deadline; on any failure the step is logged and the probe returns. tests/ufs_init_static_test.py
checks the block: no SCSI write/unmap/format/sync opcode, R-or-none flags, DD 0/2, no CE/I bits, DME_SET only on the four
listed attributes, no DME_PEER_SET, no PA_PWRMODE, the only write-class query is SET_FLAG fDeviceInit.
"""
from pathlib import Path
src = Path('/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches/make-hakios-ramoops-console.py')
t = src.read_text()


def rep(a, b, n=1):
    global t
    assert t.count(a) == n, (t.count(a), a[:100])
    t = t.replace(a, b)


INIT = r'''
/* ==== HAKIOS-UFS-INIT BEGIN (v14: controller bring-up, read-only toward the media; see gen14.py) ==== */
#define HKI_UICCMD    0x90u
#define HKI_UICARG1   0x94u
#define HKI_UICARG2   0x98u
#define HKI_UICARG3   0x9cu
#define HKI_UECPA     0x38u
#define HKI_UTRIACR   0x4cu
#define HKI_XOUFS     0x140u
#define HKI_REFCLK    0x144u
#define HKI_MMIOOPT   0x160u
#define HKI_MPHYCTRL  0x2200u
#define HKI_IPVER     0x2240u
#define HKI_IS_UCCS   (1u << 10)
#define HKI_IS_UE     (1u << 2)
#define HKI_IS_UTRCS  (1u << 0)
#define HKI_SIP       0xc2000276ULL     /* MTK_SIP_UFS_CONTROL (SMC64, SiP 0x276) */
#define HKI_SIP_DEVRST 2ULL             /* UFS_MTK_SIP_DEVICE_RESET */
#define HKI_SIP_REFCLK 8ULL             /* UFS_MTK_SIP_REF_CLK_NOTIFICATION */
#define HKI_SIP_MTCMOS 0x200ULL         /* UFS_MTK_SIP_MTCMOS_CTRL */
#define HKI_DME_GET   0x01u
#define HKI_DME_SET   0x02u
#define HKI_LINKUP    0x16u
#define HKI_A_UNIPROPDC 0xd0a8u         /* VS_UNIPROPOWERDOWNCONTROL */
#define HKI_A_TXLCC   0x155eu           /* PA_LOCAL_TX_LCC_ENABLE */
#define HKI_A_SAVEPC  0xd0a6u           /* VS_SAVEPOWERCONTROL */
#define HKI_A_DBGCLK  0xd0a1u           /* VS_DEBUGCLOCKENABLE */

static uint32_t hki_tmlist[256] __attribute__((aligned(1024)));
static volatile uint8_t *hki_ao, *hki_pdn;
static uint64_t hki_t0;

static void
hki_delay_us(uint64_t us)
{
	uint64_t end = hk_now() + hk_hz() * us / 1000000ULL + 1;
	while (hk_now() < end) {
	}
}

static uint64_t
hki_ms(uint64_t ms)
{
	return hk_now() + hk_hz() * ms / 1000ULL + 1;
}

static uint64_t
hki_sip(uint64_t cmd, uint64_t a1, uint64_t a2)
{
	register uint64_t x0 __asm__("x0") = HKI_SIP;
	register uint64_t x1 __asm__("x1") = cmd;
	register uint64_t x2 __asm__("x2") = a1;
	register uint64_t x3 __asm__("x3") = a2;
	__asm__ volatile ("smc #0" : "+r"(x0), "+r"(x1), "+r"(x2), "+r"(x3) : :
	    "x4", "x5", "x6", "x7", "x8", "x9", "x10", "x11", "x12", "x13", "x14", "x15", "x16", "x17", "memory");
	return x0;
}

/* "K-ufs2: <what> t=<ms since start> a=<hex> b=<hex>" */
static void
hki_step(const char *what, uint64_t a, uint64_t b)
{
	char line[HK_COLS + 1];
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs2: ");
	hk_cat(line, HK_COLS, what);
	hk_cat(line, HK_COLS, " t=");
	hk_cat_dec(line, HK_COLS, (hk_now() - hki_t0) * 1000ULL / hk_hz());
	hk_cat(line, HK_COLS, "ms a=");
	hk_cat_hex(line, HK_COLS, a);
	hk_cat(line, HK_COLS, " b=");
	hk_cat_hex(line, HK_COLS, b);
	hku_log(line);
}

static void
hki_fail(const char *what, uint64_t a, uint64_t b)
{
	char line[HK_COLS + 1];
	hki_step(what, a, b);
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs2: FAILED ");
	hk_cat(line, HK_COLS, what);
	hk_cat(line, HK_COLS, " ");
	hk_cat_hex(line, HK_COLS, a);
	hku_log(line);
	hk_prog_add(line, HK_RED, NULL);
}

static void
hki_syscon(const char *name, volatile uint8_t *b)
{
	static const uint32_t off[] = { 0, 4, 8, 12, 16, 20, 24, 28, 72, 76 };   /* 0x00..0x1c, 0x48, 0x4c */
	char line[HK_COLS + 1];
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs2: ");
	hk_cat(line, HK_COLS, name);
	for (uint32_t i = 0; i < sizeof(off) / sizeof(off[0]); i++) {
		hk_cat(line, HK_COLS, " ");
		hk_cat_hex(line, HK_COLS, *(volatile uint32_t *)(b + off[i]));
	}
	hku_log(line);
}

/* One UIC command; returns 0, 1 (not ready), 2 (no completion), 3 (result code != 0, in *val). */
static uint32_t
hki_uic(uint32_t cmd, uint32_t a1, uint32_t a2, uint32_t a3, uint32_t *val, uint64_t ms)
{
	uint64_t deadline = hki_ms(ms);
	uint32_t res;

	if (!hku_wait(HKU_HCS, 1u << 3, 1u << 3, hki_ms(100))) {          /* HCS.UCRDY */
		return 1;
	}
	hku_wr(HKU_IS, HKI_IS_UCCS | HKI_IS_UE);
	hku_wr(HKI_UICARG1, a1);
	hku_wr(HKI_UICARG2, a2);
	hku_wr(HKI_UICARG3, a3);
	hku_wr(HKI_UICCMD, cmd);
	if (!hku_wait(HKU_IS, HKI_IS_UCCS, HKI_IS_UCCS, deadline)) {
		return 2;
	}
	res = hku_rd(HKI_UICARG2) & 0xffu;
	if (val) {
		*val = res ? res : hku_rd(HKI_UICARG3);
	}
	hku_wr(HKU_IS, HKI_IS_UCCS);
	return res ? 3 : 0;
}

static uint32_t
hki_dme_get(uint32_t attr, uint32_t *val)
{
	return hki_uic(HKI_DME_GET, attr << 16, 0, 0, val, 100);
}

static uint32_t
hki_dme_set(uint32_t attr, uint32_t v)
{
	uint32_t r;
	return hki_uic(HKI_DME_SET, attr << 16, 0, v, &r, 100);
}

static void
hki_refclk_on(void)
{
	uint32_t v = hku_rd(HKI_REFCLK);
	uint64_t s1, s2, deadline;

	if ((v & 3u) == 3u) {
		hki_step("refclk already on", v, 0);
		return;
	}
	s1 = hki_sip(HKI_SIP_REFCLK, 1, 0);                    /* on, PRE_CHANGE */
	hku_wr(HKI_REFCLK, 1u);                               /* REFCLK_REQUEST */
	deadline = hki_ms(3);
	do {
		v = hku_rd(HKI_REFCLK);
		if (((v & 2u) >> 1) == (v & 1u)) {
			break;
		}
	} while (hk_now() < deadline);
	hki_delay_us(32);
	s2 = hki_sip(HKI_SIP_REFCLK, 1, 1);                    /* on, POST_CHANGE */
	hki_step(((v & 3u) == 3u) ? "refclk on (ack)" : "refclk NO ACK", v, s1 << 32 | (s2 & 0xffffffffULL));
}

static void
hki_devreset(void)
{
	uint64_t s1, s2;
	s1 = hki_sip(HKI_SIP_DEVRST, 0, 0);
	hki_delay_us(15);
	s2 = hki_sip(HKI_SIP_DEVRST, 1, 0);
	hki_delay_us(15000);
	hki_step("device reset (SiP 0 then 1)", s1, s2);
}

static int
hki_hce(void)
{
	uint32_t ipver = hku_rd(HKI_IPVER);

	if (hku_rd(HKU_HCE) & 1u) {
		hku_wr(HKU_HCE, 0);
		if (!hku_wait(HKU_HCE, 1, 0, hki_ms(10))) {
			hki_fail("HCE did not clear", hku_rd(HKU_HCE), 0);
			return 0;
		}
	}
	hku_wr(HKI_XOUFS, hku_rd(HKI_XOUFS) | 0x80u);         /* CLK_CG early (ERR_CHK bypass) */
	if (ipver >= 0x10450000u) {
		hki_step("IP >= MT6989: DDR_EN not implemented, skipped", ipver, 0);
	}
	hku_wr(HKU_HCE, 1);
	hki_delay_us(1000);
	if (!hku_wait(HKU_HCE, 1, 1, hki_ms(50))) {
		hki_fail("HCE did not set", hku_rd(HKU_HCE), hku_rd(HKU_HCS));
		return 0;
	}
	hki_step("HCE=1", hku_rd(HKU_HCS), hku_rd(HKI_XOUFS));
	return 1;
}

static int
hki_link(void)
{
	uint32_t v = 0, r;

	r = hki_dme_set(HKI_A_UNIPROPDC, 0);
	r = r << 4 | hki_dme_set(HKI_A_TXLCC, 0);
	r = r << 4 | hki_dme_get(HKI_A_SAVEPC, &v);
	r = r << 4 | hki_dme_set(HKI_A_SAVEPC, v & ~(1u << 6));
	hki_step("pre-link DME (rc nibbles: unipropdc, txlcc, get savepc, set savepc)", r, v);
	if (r) {
		return 0;
	}
	r = hki_uic(HKI_LINKUP, 0, 0, 0, &v, 500);
	hki_step("DME_LINKSTARTUP rc/res, HCS", (uint64_t)r << 32 | v, hku_rd(HKU_HCS));
	if (r || !(hku_rd(HKU_HCS) & 1u)) {
		return 0;
	}
	return 1;
}

static uint32_t
hki_xfer(uint32_t dd, uint32_t dlen, uint64_t ms, uint32_t *ocs_out)
{
	uint32_t rc = 0;

	hku_list[0] = (1u << 28) | (dd << 25);
	hku_list[1] = 0;
	hku_list[2] = 0xf;
	hku_list[3] = 0;
	hku_list[4] = (uint32_t)hku_ucd_pa;
	hku_list[5] = (uint32_t)(hku_ucd_pa >> 32);
	hku_list[6] = (HKU_RESP / 4u) << 16 | (HKU_RESP / 4u);
	hku_list[7] = (HKU_PRDT / 4u) << 16 | (dlen ? 1u : 0u);
	if (dlen) {
		uint32_t *prdt = (uint32_t *)(void *)(hku_ucd + HKU_PRDT);
		prdt[0] = (uint32_t)hku_buf_pa;
		prdt[1] = (uint32_t)(hku_buf_pa >> 32);
		prdt[2] = 0;
		prdt[3] = dlen - 1;
	}
	hku_civac(hku_list, sizeof(hku_list));
	hku_civac(hku_ucd, sizeof(hku_ucd));
	hku_civac(hku_buf, sizeof(hku_buf));
	hku_wr(HKU_IS, HKI_IS_UTRCS);
	hku_wr(HKU_DBR, 1);
	if (!hku_wait(HKU_DBR, 1, 0, hki_ms(ms))) {
		hku_wr(HKU_CLR, ~1u);
		(void)hku_wait(HKU_DBR, 1, 0, hki_ms(20));
		rc = 0x22;
	}
	hku_wr(HKU_IS, HKI_IS_UTRCS);
	hku_wr(HKU_CNR, 1);
	hku_civac(hku_list, sizeof(hku_list));
	hku_civac(hku_ucd, sizeof(hku_ucd));
	hku_civac(hku_buf, sizeof(hku_buf));
	*ocs_out = hku_list[2] & 0xffu;
	if (rc == 0 && *ocs_out != 0) {
		rc = 0x43;
	}
	return rc;
}

static uint32_t
hki_nop(void)
{
	uint32_t ocs = 0xff, rc = 0;
	for (int i = 0; i < 5; i++) {
		hku_zero(hku_ucd, sizeof(hku_ucd));
		hku_ucd[0] = 0x00;                                    /* NOP OUT */
		rc = hki_xfer(0, 0, 100, &ocs);
		if (rc == 0 && hku_ucd[HKU_RESP] == 0x20 && hku_ucd[HKU_RESP + 6] == 0) {
			hki_step("NOP OUT -> NOP IN", i, ocs);
			return 0;
		}
	}
	hki_fail("NOP OUT", rc, (uint64_t)ocs << 8 | hku_ucd[HKU_RESP]);
	return 1;
}

/* QUERY flag fDeviceInit (IDN 1): fn 0x81 + opcode 0x06 SET_FLAG, or fn 0x01 + opcode 0x05 READ_FLAG. */
static uint32_t
hki_flag(int set, uint32_t *flag)
{
	uint32_t ocs = 0xff, rc;
	hku_zero(hku_ucd, sizeof(hku_ucd));
	hku_ucd[0] = 0x16;                                        /* QUERY REQUEST */
	hku_ucd[5] = set ? 0x81 : 0x01;
	hku_ucd[12] = set ? 0x06 : 0x05;
	hku_ucd[13] = 0x01;                                       /* fDeviceInit */
	rc = hki_xfer(0, 0, 200, &ocs);
	if (rc == 0 && (hku_ucd[HKU_RESP] != 0x36 || hku_ucd[HKU_RESP + 6] != 0)) {
		rc = 0x50;
	}
	if (flag) {
		*flag = hku_ucd[HKU_RESP + 31] & 1u;
	}
	return rc ? rc : 0;
}

static uint32_t
hki_scsi(const uint8_t *cdb, uint32_t cdblen, uint32_t dlen, uint64_t *status)
{
	uint32_t ocs = 0xff, rc, st = 0xff, sk = 0;
	const uint8_t *q = hku_ucd + HKU_RESP;

	hku_zero(hku_ucd, sizeof(hku_ucd));
	hku_ucd[0] = 0x01;                                        /* COMMAND UPIU */
	hku_ucd[1] = dlen ? 0x40 : 0x00;                          /* R flag only */
	hku_ucd[2] = HKU_LUN;
	hku_ucd[12] = (uint8_t)(dlen >> 24);
	hku_ucd[13] = (uint8_t)(dlen >> 16);
	hku_ucd[14] = (uint8_t)(dlen >> 8);
	hku_ucd[15] = (uint8_t)dlen;
	for (uint32_t i = 0; i < cdblen && i < 16; i++) {
		hku_ucd[16 + i] = cdb[i];
	}
	for (uint32_t i = 0; i < HKU_BLK; i++) {
		hku_buf[i] = 0xa5;
	}
	rc = hki_xfer(dlen ? 2u : 0u, dlen, 2000, &ocs);
	if (q[0] == 0x21) {
		st = q[7];
		if (st == 0x02 && ((uint32_t)q[32] << 8 | q[33]) >= 3) {
			sk = (uint32_t)(q[34 + 2] & 0x0f) << 16 | (uint32_t)q[34 + 12] << 8 | q[34 + 13];
		}
	}
	*status = (uint64_t)ocs << 32 | (uint64_t)st << 24 | sk;
	if (rc == 0 && (q[0] != 0x21 || q[6] != 0 || st != 0)) {
		rc = 0x40;
	}
	return rc;
}

static uint32_t
hki_read_block(uint32_t lba, uint64_t *status)
{
	uint8_t cdb[10] = { 0x28, 0, (uint8_t)(lba >> 24), (uint8_t)(lba >> 16), (uint8_t)(lba >> 8), (uint8_t)lba,
		            0, 0, 1, 0 };   /* READ(10), one block */
	return hki_scsi(cdb, 10, HKU_BLK, status);
}

static void
hki_gpt(void)
{
	char line[HK_COLS + 1];
	uint64_t status;
	uint32_t rc, blocks, bsize, ent_lba, ent_n, ent_sz;
	static const uint8_t tur[6] = { 0x00, 0, 0, 0, 0, 0 };
	static const uint8_t rcap[10] = { 0x25, 0, 0, 0, 0, 0, 0, 0, 0, 0 };

	for (int i = 0; i < 3; i++) {
		rc = hki_scsi(tur, 6, 0, &status);
		hku_status_line("TEST UNIT READY", rc, status);
		if (rc == 0) {
			break;
		}
	}
	rc = hki_scsi(rcap, 10, 8, &status);
	hku_status_line("READ CAPACITY(10)", rc, status);
	if (rc) {
		hki_fail("READ CAPACITY", rc, status);
		return;
	}
	blocks = hku_be32(hku_buf) + 1;
	bsize = hku_be32(hku_buf + 4);
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs2: LUN 2 capacity ");
	hk_cat_dec(line, HK_COLS, blocks);
	hk_cat(line, HK_COLS, " blocks of ");
	hk_cat_dec(line, HK_COLS, bsize);
	hk_cat(line, HK_COLS, " B = ");
	hk_cat_dec(line, HK_COLS, (uint64_t)blocks * bsize >> 20);
	hk_cat(line, HK_COLS, " MiB");
	hku_log(line);
	hk_prog_add(line, HK_GREEN, NULL);
	if (bsize != HKU_BLK) {
		hki_fail("block size is not 4096", bsize, 0);
		return;
	}
	rc = hki_read_block(0, &status);
	hku_status_line("READ(10) LBA 0", rc, status);
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs2: LBA0 protective MBR sig ");
	hk_cat_hex(line, HK_COLS, (uint32_t)hku_buf[510] << 8 | hku_buf[511]);
	hk_cat(line, HK_COLS, " type ");
	hk_cat_hex(line, HK_COLS, hku_buf[450]);
	hku_log(line);
	rc = hki_read_block(1, &status);
	hku_status_line("READ(10) LBA 1", rc, status);
	if (rc) {
		hki_fail("READ(10) LBA 1", rc, status);
		return;
	}
	if (!(hku_buf[0] == 'E' && hku_buf[1] == 'F' && hku_buf[2] == 'I' && hku_buf[3] == ' ' &&
	    hku_buf[4] == 'P' && hku_buf[5] == 'A' && hku_buf[6] == 'R' && hku_buf[7] == 'T')) {
		hki_fail("no EFI PART at LBA 1", hku_le32(hku_buf), 0);
		return;
	}
	ent_lba = (uint32_t)hku_le64(hku_buf + 72);
	ent_n = hku_le32(hku_buf + 80);
	ent_sz = hku_le32(hku_buf + 84);
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs2: GPT 'EFI PART' rev ");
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
		hki_fail("GPT entry geometry", ent_sz, ent_lba);
		return;
	}
	rc = hki_read_block(ent_lba, &status);
	hku_status_line("READ(10) entries", rc, status);
	if (rc) {
		hki_fail("READ(10) entries", rc, status);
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
		hk_cat(line, HK_COLS, "K-ufs2: part ");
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
	hku_log("K-ufs2: GPT read done");
	hk_prog_add("K-ufs2: GPT read from UFS after our own controller init (read-only)", HK_GREEN, NULL);
}

static void
hki_leave(void)
{
	hku_wr(HKU_RSR, 0);
	hku_wr(HKU_TMRSR, 0);
	hku_wr(HKU_HCE, 0);
	(void)hku_wait(HKU_HCE, 1, 0, hki_ms(10));
	hki_step("left as found: RSR=0 TMRSR=0 HCE=0", hku_rd(HKU_HCE), hku_rd(HKU_HCS));
}

static int
hki_bringup(void)
{
	for (int t = 0; t < 3; t++) {
		if (!hki_hce()) {
			return 0;
		}
		if (hki_link()) {
			return 1;
		}
		hki_step("link startup try failed", t, hku_rd(HKU_IS));
	}
	return 0;
}

static void
hki_probe(thread_call_param_t p0 __unused, thread_call_param_t p1 __unused)
{
	uint32_t v = 0, r, flag = 1;
	uint64_t deadline;

	hki_t0 = hk_now();
	hk_prog_add("K-ufs2: UFS controller bring-up (hakios-ufs=2), then read-only GPT reads on LUN 2", HK_CYAN, NULL);
	hku_base = (volatile uint8_t *)ml_io_map(HKU_PA, 0x3000);
	hki_ao = (volatile uint8_t *)ml_io_map(0x112b8000ULL, 0x1000);
	hki_pdn = (volatile uint8_t *)ml_io_map(0x112bb000ULL, 0x1000);
	if (hku_base == NULL || hki_ao == NULL || hki_pdn == NULL) {
		hki_fail("map", (uint64_t)(uintptr_t)hku_base, 0);
		return;
	}
	/* S1: read-only snapshot */
	hku_regs();
	hki_step("MTK XOUFS/REFCLK", hku_rd(HKI_XOUFS) , hku_rd(HKI_REFCLK));
	hki_step("MTK MMIO_OPT/MPHYCTRL", hku_rd(HKI_MMIOOPT), hku_rd(HKI_MPHYCTRL));
	hki_step("MTK IP_VER/UECPA", hku_rd(HKI_IPVER), hku_rd(HKI_UECPA));
	hki_syscon("ufscfg_ao 0x112b8000 [00..1c,48,4c]", hki_ao);
	hki_syscon("ufscfg_pdn 0x112bb000 [00..1c,48,4c]", hki_pdn);
	if (hku_rd(HKU_CONFIG) & 1u) {
		hki_fail("MCQ enabled (CONFIG bit 0)", hku_rd(HKU_CONFIG), 0);
		return;
	}
	hku_list_pa = ml_static_vtop((vm_offset_t)hku_list);
	hku_ucd_pa = ml_static_vtop((vm_offset_t)hku_ucd);
	hku_buf_pa = ml_static_vtop((vm_offset_t)hku_buf);
	{
		uint64_t tm_pa = ml_static_vtop((vm_offset_t)hki_tmlist);
		if (!hku_list_pa || !hku_ucd_pa || !hku_buf_pa || !tm_pa || (hku_buf_pa & (HKU_BLK - 1)) ||
		    (!(hku_rd(HKU_CAP) & (1u << 24)) && ((hku_list_pa | hku_ucd_pa | hku_buf_pa | tm_pa) >> 32))) {
			hki_fail("DMA addresses", hku_buf_pa, tm_pa);
			return;
		}
		hku_zero(hki_tmlist, sizeof(hki_tmlist));
		hku_civac(hki_tmlist, sizeof(hki_tmlist));
		/* S2..S5 */
		hku_wr(HKU_IE, 0);
		hku_wr(HKU_IS, hku_rd(HKU_IS));
		hki_refclk_on();
		hki_devreset();
		if (!hki_bringup()) {
			uint64_t m0 = hki_sip(HKI_SIP_MTCMOS, 0, 0);
			uint64_t m1 = hki_sip(HKI_SIP_MTCMOS, 1, 0);
			hki_step("fallback: SiP MTCMOS_CTRL 0 then 1", m0, m1);
			hki_devreset();
			if (!hki_bringup()) {
				hki_fail("link startup (3 tries + MTCMOS fallback)", hku_rd(HKU_HCS), hku_rd(HKU_IS));
				hki_leave();
				return;
			}
		}
		r = hki_dme_get(HKI_A_SAVEPC, &v);
		r = r << 4 | hki_dme_set(HKI_A_SAVEPC, v | (1u << 0) | (1u << 2) | (1u << 3));
		{
			uint32_t d = 0;
			r = r << 4 | hki_dme_get(HKI_A_DBGCLK, &d);
			r = r << 4 | hki_dme_set(HKI_A_DBGCLK, d & ~(1u << 5));
		}
		hki_step("link up; post-link unipro CG (rc nibbles)", r, hku_rd(HKI_UECPA));
		hk_prog_add("K-ufs2: link up (DME_LINKSTARTUP ok, device present)", HK_GREEN, NULL);
		/* S6: operational, polled */
		hku_wr(HKI_UTRIACR, 0);
		hku_wr(HKU_BA, (uint32_t)hku_list_pa);
		hku_wr(HKU_BAU, (uint32_t)(hku_list_pa >> 32));
		hku_wr(HKU_TMBA, (uint32_t)tm_pa);
		hku_wr(HKU_TMBAU, (uint32_t)(tm_pa >> 32));
		if (!hku_wait(HKU_HCS, 0xeu, 0xeu, hki_ms(100))) {
			hki_fail("lists not ready (HCS UTRLRDY|UTMRLRDY|UCRDY)", hku_rd(HKU_HCS), 0);
			hki_leave();
			return;
		}
		hku_wr(HKU_TMRSR, 1);
		hku_wr(HKU_RSR, 1);
		hki_step("operational: lists running", hku_rd(HKU_HCS), hku_rd(HKU_RSR));
	}
	/* S7, S8 */
	if (hki_nop()) {
		hki_leave();
		return;
	}
	r = hki_flag(1, NULL);
	hki_step("QUERY SET_FLAG fDeviceInit", r, hku_ucd[HKU_RESP + 6]);
	deadline = hki_ms(1500);
	while (r == 0 && flag && hk_now() < deadline) {
		r = hki_flag(0, &flag);
	}
	hki_step("fDeviceInit cleared? (rc, flag)", r, flag);
	if (r || flag) {
		hki_fail("fDeviceInit", r, flag);
		hki_leave();
		return;
	}
	/* S9 */
	hki_gpt();
	hku_regs();
	hki_leave();
	hku_log("K-ufs2: done");
}

static void
hki_start(void)
{
	uint64_t deadline;
	hku_call = thread_call_allocate_with_options(hki_probe, NULL, THREAD_CALL_PRIORITY_KERNEL, THREAD_CALL_OPTIONS_ONCE);
	if (hku_call == NULL) {
		hakios_prz_puts("[HAKIOS-XNU] K-ufs2: thread_call_allocate failed\n");
		return;
	}
	clock_interval_to_deadline(3, NSEC_PER_SEC, &deadline);
	thread_call_enter_delayed(hku_call, deadline);
	hakios_prz_puts("[HAKIOS-XNU] K-ufs2: controller bring-up probe scheduled 3 s after the pulse start (hakios-ufs=2)\n");
}
/* ==== HAKIOS-UFS-INIT END ==== */
'''

# hku_start: mode 2 dispatches to the init block (declared ahead); mode 1 unchanged.
rep('''	(void)PE_parse_boot_argn("hakios-ufs", &hku_arg, sizeof(hku_arg));
	if (hku_arg != 1) {
		return;
	}''', '''	(void)PE_parse_boot_argn("hakios-ufs", &hku_arg, sizeof(hku_arg));
	if (hku_arg == 2) {
		hki_start();   /* v14: own controller bring-up (HAKIOS-UFS-INIT block) */
		return;
	}
	if (hku_arg != 1) {
		return;
	}''')
rep('''static thread_call_t hku_call;
static uint32_t hku_arg;
''', '''static thread_call_t hku_call;
static uint32_t hku_arg;
static void hki_start(void);   /* v14: HAKIOS-UFS-INIT block */
''')
rep('''/* ==== HAKIOS-UFS-PROBE END ==== */
''', '''/* ==== HAKIOS-UFS-PROBE END ==== */
''' + INIT)
rep('#define HK_VER "v13"', '#define HK_VER "v14"')
src.write_text(t)
print('gen14: ok')
