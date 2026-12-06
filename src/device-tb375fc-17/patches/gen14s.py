#!/usr/bin/env python3
"""v14s (S1 of notes/storage/UFS-REUSE-PLAN.md): four READ-ONLY diagnostic checks in the hakios-ufs=2 probe, run after
the link is up and fDeviceInit has cleared, before the GPT reads. Applied after gen14.py to make-hakios-ramoops-console.py.

Diagnostics only, not driver code. Generic UFS/UniPro queries per JEDEC UFS 3.1 (JESD220E) and UniPro; the attribute
IDs and descriptor offsets were taken from Linux include/ufs/unipro.h and include/ufs/ufs.h as reference only (no
code copied).
  1. MCQCAP, CAP and AHIT after HCE=1.
  2. DME_GET and DME_PEER_GET (UIC 0x03) of PA_ACTIVETXDATALANES 0x1560, PA_CONNECTEDTXDATALANES 0x1561,
     PA_TXGEAR 0x1568, PA_HSSERIES 0x156a, PA_PWRMODE 0x1571, PA_ACTIVERXDATALANES 0x1580,
     PA_CONNECTEDRXDATALANES 0x1581, PA_RXGEAR 0x1583, PA_MAXRXHSGEAR 0x1587.
  3. QUERY READ DESCRIPTOR (function 0x01, opcode 0x01): device (IDN 0): bNumberLU @0x06, wSpecVersion @0x10,
     wManufacturerID @0x18; geometry (IDN 7): bMaxNumberLU @0x0c; unit LU2 (IDN 2, index 2): bLUEnable @0x03,
     bLUWriteProtect @0x05, bLogicalBlockSize @0x0a, qLogicalBlockCount @0x0b.
  4. AHIT (with item 1).
The block lives between HAKIOS-UFS-S1 BEGIN/END, outside HAKIOS-UFS-INIT; the INIT block only gains the call
`hki_s1();` before `hki_gpt();`. tests/ufs_init_static_test.py checks both blocks.
"""
from pathlib import Path
src = Path('/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/patches/make-hakios-ramoops-console.py')
t = src.read_text()


def rep(a, b, n=1):
    global t
    assert t.count(a) == n, (t.count(a), a[:100])
    t = t.replace(a, b)


S1 = r'''
/* ==== HAKIOS-UFS-S1 BEGIN (v14s: read-only diagnostics; see gen14s.py) ==== */
#define HKS_PEER_GET   0x03u     /* UIC DME_PEER_GET */
#define HKS_DESC_FN    0x01u     /* QUERY function: standard read request */
#define HKS_DESC_OP    0x01u     /* QUERY opcode: READ DESCRIPTOR */
#define HKS_IDN_DEVICE 0x00u
#define HKS_IDN_UNIT   0x02u
#define HKS_IDN_GEOM   0x07u

static void
hks_line2(const char *what, uint32_t a, uint32_t b, uint32_t c, uint32_t d)
{
	char line[HK_COLS + 1];
	line[0] = 0;
	hk_cat(line, HK_COLS, "K-ufs-s1: ");
	hk_cat(line, HK_COLS, what);
	hk_cat(line, HK_COLS, " ");
	hk_cat_hex(line, HK_COLS, a);
	hk_cat(line, HK_COLS, " ");
	hk_cat_hex(line, HK_COLS, b);
	hk_cat(line, HK_COLS, " ");
	hk_cat_hex(line, HK_COLS, c);
	hk_cat(line, HK_COLS, " ");
	hk_cat_hex(line, HK_COLS, d);
	hku_log(line);
}

static uint32_t
hks_peer_get(uint32_t attr, uint32_t *val)
{
	return hki_uic(HKS_PEER_GET, attr << 16, 0, 0, val, 100);
}

/* QUERY READ DESCRIPTOR idn/index; on success the descriptor starts at hku_ucd + HKU_RESP + 32, length in *len. */
static uint32_t
hks_desc(uint32_t idn, uint32_t index, uint32_t *len)
{
	uint32_t ocs = 0xff, rc;
	const uint8_t *q = hku_ucd + HKU_RESP;

	hku_zero(hku_ucd, sizeof(hku_ucd));
	hku_ucd[0] = 0x16;                                        /* QUERY REQUEST */
	hku_ucd[5] = HKS_DESC_FN;
	hku_ucd[12] = HKS_DESC_OP;
	hku_ucd[13] = (uint8_t)idn;
	hku_ucd[14] = (uint8_t)index;
	hku_ucd[18] = 0;
	hku_ucd[19] = 0xff;                                       /* LENGTH: up to 255 bytes */
	rc = hki_xfer(0, 0, 200, &ocs);
	if (rc == 0 && (q[0] != 0x36 || q[6] != 0)) {
		rc = 0x50 | ((uint32_t)q[6] << 8);
	}
	*len = (uint32_t)q[10] << 8 | q[11];                      /* data segment length */
	if (rc == 0 && (*len < 2 || *len > 255)) {
		rc = 0x51;
	}
	return rc;
}

static void
hki_s1(void)
{
	static const uint16_t attrs[] = { 0x1560, 0x1561, 0x1568, 0x156a, 0x1571, 0x1580, 0x1581, 0x1583, 0x1587 };
	const uint8_t *d = hku_ucd + HKU_RESP + 32;
	uint32_t rc, len, lv, pv, lr, pr;

	/* 1 + 4: capability, MCQ capability and auto-hibernate after HCE=1 */
	hks_line2("regs after HCE: CAP MCQCAP AHIT HCS", hku_rd(HKU_CAP), hku_rd(HKU_MCQCAP), hku_rd(HKU_AHIT), hku_rd(HKU_HCS));
	/* 2: local and peer PA attributes (rc in the high bits of the first pair word) */
	for (uint32_t i = 0; i < sizeof(attrs) / sizeof(attrs[0]); i++) {
		lv = pv = 0xffffffffu;
		lr = hki_dme_get(attrs[i], &lv);
		pr = hks_peer_get(attrs[i], &pv);
		hks_line2("attr local(rc,val) peer(rc,val)", (uint32_t)attrs[i] << 16 | lr, lv, pr, pv);
	}
	/* 3: descriptors */
	len = 0;
	rc = hks_desc(HKS_IDN_DEVICE, 0, &len);
	if (rc == 0 && len >= 26) {
		hks_line2("device desc: len bNumberLU wSpecVersion wManufacturerID", len, d[6],
		    (uint32_t)d[16] << 8 | d[17], (uint32_t)d[24] << 8 | d[25]);
	} else {
		hks_line2("device desc FAILED rc len", rc, len, 0, 0);
	}
	len = 0;
	rc = hks_desc(HKS_IDN_GEOM, 0, &len);
	if (rc == 0 && len >= 25) {
		hks_line2("geometry desc: len bMaxNumberLU bAllocationUnitSize bMinAddrBlockSize", len, d[12], d[23], d[24]);
	} else {
		hks_line2("geometry desc FAILED rc len", rc, len, 0, 0);
	}
	len = 0;
	rc = hks_desc(HKS_IDN_UNIT, 2, &len);
	if (rc == 0 && len >= 19) {
		uint64_t cnt = 0;
		for (uint32_t i = 0; i < 8; i++) {
			cnt = cnt << 8 | d[11 + i];
		}
		hks_line2("unit desc LU2: len LUEnable<<8|WriteProtect bLogicalBlockSize(log2) count_lo", len,
		    (uint32_t)d[3] << 8 | d[5], d[10], (uint32_t)cnt);
		hks_line2("unit desc LU2: count_hi unit-index", (uint32_t)(cnt >> 32), d[2], 0, 0);
	} else {
		hks_line2("unit desc LU2 FAILED rc len", rc, len, 0, 0);
	}
	hku_log("K-ufs-s1: done");
}
/* ==== HAKIOS-UFS-S1 END ==== */
'''

# Call site: after fDeviceInit has cleared, before the GPT reads (inside the INIT block).
rep('''	/* S9 */
	hki_gpt();''', '''	/* S9 (v14s: S1 diagnostics first) */
	hki_s1();
	hki_gpt();''')
# Forward declaration ahead of hki_probe, and the S1 block right after the INIT block.
rep('''/* ==== HAKIOS-UFS-INIT BEGIN (v14: controller bring-up, read-only toward the media; see gen14.py) ==== */
''', '''/* ==== HAKIOS-UFS-INIT BEGIN (v14: controller bring-up, read-only toward the media; see gen14.py) ==== */
static void hki_s1(void);   /* v14s: HAKIOS-UFS-S1 block, defined after this block */
''')
rep('''/* ==== HAKIOS-UFS-INIT END ==== */
''', '''/* ==== HAKIOS-UFS-INIT END ==== */
''' + S1)
rep('#define HK_VER "v14"', '#define HK_VER "v14s"')
src.write_text(t)
print('gen14s: ok')
