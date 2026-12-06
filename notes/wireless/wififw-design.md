# MT6897 Wi-Fi stage B: start the LK-loaded firmware, polled (`hwf=<mask>`, draft)

Status: draft for review (reviewer first). Not built, not run. Code: `Mt6897WifiFw.cpp` (same folder).
Precondition: `Mt6897ConnsysProbe` reached WF ROM idle in the same boot (device run v107f: CI 02050400, WF 02040200,
MONFLG 0x1d1e after 307 ms, `cpus=1`, no hang, Android Wi-Fi fine afterwards).
Goal: rings up, ROM commands (time sync, PHY action, firmware start), firmware ready, one firmware command answered (NIC
capability). Polled; WFDMA host interrupts stay masked; no mac80211, no data frames, no scan.

Sources (`B` = buntOS-TB375FC `kernel/tb375fc/patches`, patch-file line numbers; `L` = mainline mt76 in
`third_party/ufs-compare/tb375fc-linux/drivers/net/wireless/mediatek/mt76`):
B 0060 (soc.c :137-1515, soc.h :1517-1590, soc_dma.c :1591-1890, soc_mcu.c :1891-2387), B 0059, 0061, 0065, 0066;
L dma.c, dma.h, mt792x_dma.c, mt792x_core.c, mt792x_regs.h, mt76_connac_mcu.c/.h, mt76_connac2_mac.h, mt7921/mcu.c, mt7921/mac.c.
Device facts: buntOS `docs/hw/lenovo-tb375fc.md:339-341` and `docs/tb375fc/bringup-checklist.md:977, 1051-1073` (firmware running,
legacy commands, `unified command probe: -110`, CE 0x8a answers).

## 1. Hook in Mt6897ConnsysProbe.cpp (to change; not done here)

- Add `extern "C" bool mt6897_wifi_fw_start(void);` and a new `hcs` bit **0x1000 FW** (not a chain step).
- In `cs_thread`, after the chain loop: if the chain ended with `mt6897_cs_stats[0] == 0x800`, `mt6897_cs_stats[1] == 0`
  (ROM idle) and `gMask & 0x1000`, then **after** the existing `INFRA_WAKEUP_WF release` call `mt6897_wifi_fw_start()` and log
  its result. Same thread, so the WF power state and `gWfOk` guarantees of the connsys probe hold; buntOS also releases the wake
  bit after the ROM (B 0060:561) and sets/clears it again in `force_host_csr_irq` (0060:678-698).
- Never call it in DRY mode of `hcs` (0x8000) or if any connsys step failed.
- Build: add `Mt6897WifiFw.cpp` next to `Mt6897ConnsysProbe.cpp` in `scripts/build-tb375fc-legacy-display.py`, and the NVRAM
  object (§6).

## 2. Boot-arg `hwf=<mask>`

| Bit | Step | What | Kind / risk |
|---|---|---|---|
| 0x001 | OWN | FW own (info only), PCCIF reset, host CSR IRQ enable via conninfra wake, **driver own** (CLR_OWN, OWN_SYNC → 0) | CONN writes; low |
| 0x002 | RING | WFDMA disable + logic/DMASHDL reset, 6 rings in the DMA window, RX buffers, prefetch, **DMA on** | first DMA; **high** (§8) |
| 0x004 | TS | DMASHDL bypass clear (0066), ROM command **INIT 0x09** time sync → first ROM answer on RX ring 2 | medium |
| 0x008 | PHY | ROM command **INIT 0x08** PHY action (force calibration, NVRAM tags 7/8/21/9, FEM none, LAA none), 10 s | needs NVRAM; medium (RF calibration) |
| 0x010 | START | manifest read (EMI), ROM command **INIT 0x42** firmware start, poll N9_RDY, DMASHDL init (0061) | medium |
| 0x020 | CAP | firmware command **CE 0x8a** NIC capability → proof of the firmware command path | low |
| 0x040 | NVR | CE 0x48 calibration data in 1500-byte pieces (`set_eeprom`), no answer awaited | low |
| 0x080 | DOWN | at the end (also after a failure, if RING ran): WFDMA TX/RX DMA off, wait idle, dump rings | low |
| 0x100 | EXP | allow PHY action with an empty NVRAM tag (no calibration data) — experiment only | unknown RF effect |
| 0x8000 | DRY | log every write/command, write nothing (reads still happen) | none |

Chain OWN → RING → TS → PHY → START → CAP → NVR, each needs the previous bit set and successful.
Suggested runs (`hcs=0x1fff cpus=1`, plus): `hwf=0x8001f` (dry), `hwf=0x81` (own only), `hwf=0x83` (rings, teardown),
`hwf=0x87` (first ROM answer), `hwf=0x8f`, `hwf=0x9f`, `hwf=0xbf` (first firmware answer), `hwf=0xff`.

## 3. Address translation (AP view)

The WF/conninfra registers live in one 7 MiB AXI window at **0x18000000-0x186fffff** (B 0060:166-168, dtsi `wifi@18000000`).
mt76 code uses PCIe-style offsets and chip addresses; B 0060:342-383 (`mt7921_soc_reg_addr`) maps them:

| Address used by mt76 code | Rule | AP physical |
|---|---|---|
| `< 0x100000`, in WFDMA0 0x24000-0x24fff | as is | 0x18000000 + addr |
| `0xf0000..0xfffff` (PCIe CONN_INFRA) | − 0xf0000 | 0x18000000 + (addr − 0xf0000) |
| `0xe0000..` (PCIe HOST_CSR) | − 0xe0000 + 0x60000 | 0x18060000 + … |
| `0xd0000..` (PCIe WFDMA) | − 0xd0000 + 0x20000 | 0x18020000 + … (so MT_WFDMA0_BASE 0xd4000 → **0x18024000**) |
| PCIE_MAC 0x10000-range | none | refused |
| other `< 0x100000` | + 0x400000 (WF side) | 0x18400000 + addr |
| 0x18000000..0x186fffff | as is | same |
| chip addresses (fixed map, B 0060:285-338) | `maps + (addr − phys)` | 0x18000000 + maps + … |

Fixed map entries used by this stage: `0x7c000000 → 0x000000` (CONN_INFRA: 0x7c060010 LPCTL → **0x18060010**, 0x7c0600f0
MISC → **0x180600f0**, 0x7c026000 DMASHDL → **0x18026000**), `0x54000000 → 0x402000` (WFDMA MCU DMA0: 0x54000120 DUMMY_CR →
**0x18402120**). Others in the table (0x830c0000→0x400000, 0x55..0x59000000→0x403000-0x407000, 0x820c0000→0x408000, …,
0x81020000→0x4c0000, 0x88000000→0x4f0000, 0x7c500000→0x500000) are not needed here. The only dynamic remap in use is
**AP2WF_REMAP_1 (0x18400120) = 0x810f0000** set by the ROM step for DEBUG_CTRL_AO at 0x18500000; this stage does not change it.
WF-side rule (B 0060:386-397): WFDMA (0x18020000-0x1802ffff) and everything ≥ 0x18400000 only while the WF part is on —
guaranteed by calling only after ROM idle.

Register addresses (all from L `mt792x_regs.h` through the rules above):
WFDMA0 0x18024000: RST +0x100 (bit 4 LOGIC, bit 5 DMASHDL_ALL), MCU2HOST_SW_INT_ENA +0x1f4, HOST_INT_STA +0x200,
HOST_INT_ENA +0x204, GLO_CFG +0x208, RST_DTX_PTR +0x20c, RST_DRX_PTR +0x280, INT_RX_PRI +0x298, GLO_CFG_EXT0 +0x2b0
(bit 6 DMASHDL enable), PRI_DLY_INT_CFG0 +0x2f0, TX ring n regs +0x300 + 0x10n, RX ring n regs +0x500 + 0x10n
(desc_base, ring_size, cpu_idx, dma_idx), TX EXT_CTRL +0x600 + 4n, RX EXT_CTRL +0x680 + 4n.
DMASHDL 0x18026000: SW_CONTROL +0x4 (bit 28 bypass), OPTIONAL +0x8, PAGE +0xc, REFILL +0x10, PKT_MAX_SIZE +0x1c,
GROUP_QUOTA(n) +0x20+4n, Q_MAP(n) +0x60+4n, SCHED_SET(n) +0x70+4n.
Infra: PCCIF reset 0x10001000 + 0xbf0 ← 0x70000 (B 0060:170-171, 728-732; reg 2 of `wifi@18000000`).

## 4. DMA window layout

The connsys bus master reaches only the 20 MiB no-map window **0x8d900000-0x8ed00000** that LK reserves and opens in the EMI
MPU (B 0060 commit text and soc_dma.c :1591-1612; survey §3.1: live FDT `mblock-38`, UEFI `MemoryMapLib.c:152-153` marks it
Reserved). buntOS bounces all DMA through it, mapped write-combined; descriptors carry window physical addresses. Here the
first 5 MiB are mapped with `ml_io_map_wcomb` (Normal non-cacheable; `osfmk/arm/machine_routines.h:732`) and accessed only
with 32-bit loads/stores, `dsb st` before every doorbell, `dsb ld` after seeing DMA_DONE.

| Offset | What | Size |
|---|---|---|
| 0x000000 | TX ring 0 (data) descriptors, 1024 × 16 B (allocated, unused) | 16 KiB |
| 0x004000 | TX ring 15 (MCU commands, `MT_SOC_TXQ_MCU_WM`), 256 × 16 B | 4 KiB |
| 0x005000 | TX ring 16 (FWDL), 128 × 16 B (allocated, unused) | 2 KiB |
| 0x006000 | RX ring 0 (data), 1024 × 16 B | 16 KiB |
| 0x00a000 | RX ring 2 (events, `MT_SOC_RXQ_EVENT`), 512 × 16 B | 8 KiB |
| 0x00c000 | RX ring 3 (TX free), 128 × 16 B | 2 KiB |
| 0x010000 | 16 command buffers, 4 KiB each (slot = ring index % 16) | 64 KiB |
| 0x100000 | RX ring 2 buffers, 512 × 2048 | 1 MiB |
| 0x200000 | RX ring 0 buffers, 1024 × 2048 | 2 MiB |
| 0x400000 | RX ring 3 buffers, 128 × 2048 | 256 KiB |

Ring sizes and numbers are buntOS's (B 0060:255-266, 807-846). Every address written into a descriptor or a ring base is
checked to lie inside the mapped part of the window.

## 5. Sequence

### 5.1 OWN (B 0060:735-760, 678-698; L mt792x_core.c:905-975)
1. FW own, for the state only: LPCTL 0x18060010 ← BIT0 (SET_OWN), poll BIT2 (OWN_SYNC) = 1, 50 ms, ≤10 tries; failure is logged only.
2. PCCIF reset: 0x10001bf0 ← 0x70000.
3. Conninfra wake: 0x180601a4 |= 1, 1.2 ms; poll 0x18011000 == 0x02050400 (≤11 ms); poll 0x18001210 bit 16; then
   HOST_CSR_IRQ_EN 0x18001600 ← 0x3ff; release 0x180601a4 bit 0.
4. Driver own: LPCTL ← BIT1 (CLR_OWN), poll OWN_SYNC = 0, 50 ms, ≤10 tries; failure stops.

### 5.2 RING (L mt792x_dma.c:90-130 alloc_queues, :369-404 dma_disable(force), :242-311 dma_enable; B 0060:784-805 prefetch)
1. Log all RX 0-7 and TX 0/1/2/15/16 ring registers (state left by LK/Android).
2. HOST_INT_ENA ← 0 (B 0060:1384; never enabled by this probe).
3. Disable: GLO_CFG clear TX_EN, RX_EN, bits 15, 21, 27, 28; poll TX/RX_BUSY = 0 (100 ms); GLO_CFG_EXT0 clear bit 6;
   DMASHDL SW_CONTROL set bit 28 (bypass); WFDMA0_RST clear then set bits 4|5.
4. Zero the command buffers. For each of the 6 rings: all descriptors {0, DMA_DONE, 0, 0}; then cpu_idx ← 0, dma_idx ← 0,
   ring_size ← n, desc_base ← window address (L dma.c:205-232 order).
5. TX_RING0_EXT_CTRL ← 4 (alloc_queues).
6. RX fill (rings 0, 2, 3): descriptors 0..n−2 get buf0 = own buffer, ctrl = SD_LEN0(2048), then cpu_idx ← n−1.
7. Prefetch: RX0-7 EXT_CTRL, TX0, TX1, TX2, TX15, TX16 EXT_CTRL, WFDMA0+0x620/0x624/0x628/0x638 ← (i·0x40) << 16 | 4 for
   i = 0..16 in this order; INT_RX_PRI |= 0xf0; RST_DRX_PTR ← ~0.
8. RST_DTX_PTR ← ~0. **Deviation:** the rings the host does not use (RX 1, 4-7; TX 1, 2) get cpu_idx ← 0 so that whatever
   LK/Android left there is empty (§8 risk 2). buntOS/mt76 leave them alone.
9. PRI_DLY_INT_CFG0 ← 0; GLO_CFG |= TX_WB_DDONE(6) | DMA_SIZE=3 | FIFO_DIS_CHECK(11) | LITTLE_ENDIAN(12) | RX_WB_DDONE(13) |
   BASE_PTR_CHAIN(15) | OMIT_RX_INFO_PFET2(21) | OMIT_TX_INFO(28) | CLK_GAT_DIS(30); then |= TX_DMA_EN | RX_DMA_EN.
10. DUMMY_CR 0x18402120 |= BIT1 (NEED_REINIT); MCU2HOST_SW_INT_ENA |= BIT0. Interrupt enables of mt76_connac_irq_enable are
    **not** written (polling). Log GLO_CFG and the rings again.

### 5.3 MCU command format (L mt76_connac_mcu.c:3227-3300; mt76_connac_mcu.h:47-64, 117-135)
64-byte header then payload:
- dword 0 `TX_BYTES[15:0]` = 64 + payload, `PKT_FMT[24:23]` = 2 (CMD), `Q_IDX[31:25]` = 0x20 (MCU_PORT_RX_Q0);
  dword 1 = BIT31 (LONG_FORMAT) | 1 << 16 (HDR_FORMAT CMD); dwords 2-7 = 0.
- +32 `len` (le16) = total − 32; +34 `pq_id` = 0x8000 (MCU_PQ_ID(1, 0x20)); +36 `cid`; +37 `pkt_type` = 0xa0; +38
  `set_query` = 3 (NA) for ROM INIT commands, 1 (SET) for CE commands, 0 for CE queries; +39 `seq` (1..15, never 0);
  +40 `uc_d2b0_rev`, +41 `ext_cid`, +42 `s2d_index` (0 = H2N), +43 `ext_cid_ack` = 0; +44..63 reserved 0.
TX: write into the slot buffer, descriptor {buf0 = buffer, ctrl = SD_LEN0(total) | LAST_SEC0, 0, 0}, `dsb st`, cpu_idx ← head+1;
then wait ≤100 ms for dma_idx = cpu_idx (ring 15 has no TX-done interrupt, B 0060:861-864).
Answers arrive on RX ring 2: descriptor DMA_DONE, length SD_LEN0; RXD 36-byte header (`rxd[6]`, len, pkt_type_id, eid at +28,
seq at +29, option, rsv, ext_eid +32, rsv1, s2d). ROM answers have their data at +32 ("8 bytes after the RXD, not 12",
B 0060:872-890), firmware events at +36 (L mt7921/mcu.c default parse). Matching is by seq; anything else is logged as
unsolicited and recycled. Recycle: the empty slot at cpu_idx gets its buffer back with SD_LEN0(2048), cpu_idx advances.

### 5.4 TS (B 0066 :63-70; B 0060:2196-2209)
DMASHDL SW_CONTROL clear bit 28 (bypass) before the ROM commands (0066: otherwise the scheduler ends without free pages);
log DMASHDL +0x100. Payload `struct mt76_connac_config` (328 B): data = "SyncTime <sec> <usec>", data_size = its length.
INIT 0x09, wait 3 s. buntOS only warns if it fails; here a missing answer stops (it is the first proof of the RX path).

### 5.5 PHY (B 0060:2125-2194; constants :1921-1990)
Payload: {magic 0x556789aa, n_tag 4, version 1, len} then TLVs {tag le16, len le16}: CAL (1) {cmd 1 FORCE_CAL, save_result 1,
0, 0}; NVRAM (0) = the NVRAM TLVs with tag 7, 8, 21, 9 or bit 7, ≤1024 B, padded to 4; COM_FEM (2) 104 zero bytes
(TB375FC has no `mediatek,fem-parts`, B 0060:1105-1145 default); LAA (3) 40 zero bytes. INIT 0x08, wait 10 s. Answer at +32:
{hdr 8, tlv 4, event, status, rsv[2], emi_addr, emi_len, temperature}; magic must match; status is logged (vendor ignores it).

### 5.6 START (B 0060:1086-1103, 2211-2249, 2293-2321; 0061)
Manifest: EMI 0x8cc00000 + (word at +0xb00024 & 0xffffff), 63 printable bytes (K-bd read the pointer earlier: 0x3ae234).
INIT 0x42 payload {override 0, addr 0}; answer at +32 {status, cid, rsv[2]}, status must be 0. Poll MISC 0x180600f0 [1:0] = 3
(`MT_TOP_MISC2_FW_N9_RDY`) ≤2.5 s → "firmware running". Then DMASHDL init with the vendor values (0061 :40-94):
PKT_MAX PLE 1 / PSE 0x18; REFILL[31:16] = 0xfff0; quota 0-2 = 0x10/0x200, 3 = 0x10/0x1ff, 15 = 0x30/0x30, others 0; Q_MAP0/1 =
0x21112000, Q_MAP2/3 = 0x11111000; SCHED_SET0/1 = 0x76543210 / 0xfedcba98; PAGE clear bit 16; OPTIONAL = 0x00048007;
GLO_CFG_EXT0 |= bit 6. (0061: with the scheduler on before the firmware runs, the ROM does not read the commands.)

### 5.7 CAP (L mt7921/mcu.c:554-620)
CE 0x8a, no payload, set_query SET; answer at +36 {n_element le16, rsv[2]} then TLVs {type le32, len le32, data}. Logged:
element count, each type and length. **Data is not logged** (one element is the MAC address). buntOS: this answers on the
device once the unified-command probe is gone (checklist :977, patch 0065).

### 5.8 NVR (B 0060:2330-2377)
CE 0x48 (set), 1500-byte pieces: first piece = bytes 0 .. end of the first TLV at 256 (fixed part with the MAC + control TLV),
then one TLV per piece, zero-padded; no answers awaited; ends at a {tag 0, len 0} TLV. Not needed for the first answer; it is
what the Linux driver sends next (`set_eeprom`).

## 6. NVRAM (calibration data) to XNU

What: nvdata `/APCFG/APRDEB/WIFI`, 6146 B, per-device; contains the MAC at offset 4 and the RF calibration TLVs from 256
(B 0060:1916-1923). Needed for PHY action (§5.5); buntOS refuses to power anything without it.

Proposal (reuses an existing pattern): **linked into the locally built kernel from a file outside Git**, like the Mali
firmware (`build-tb375fc-legacy-display.py`: `gen-mali-firmware.py`, "the device's /vendor/firmware/mali_csffw.bin,
sha256-pinned, outside Git, never committed"). A generator turns `<private dir>/wifi-nvram.bin` (path given by the user, e.g.
on the NAS private share) into an object defining `hakios_wifi_nvram[]` and `hakios_wifi_nvram_len`, pinned by SHA-256. The
code declares them weak, so a build without the file has no NVRAM (PHY then stops unless bit 0x100).
- Never logged beyond size, list length, tag numbers/lengths and "MAC present"; never committed; the built kernel image that
  contains it must not be published.
- Alternatives considered: (a) file on the Data volume read with `vnode_open`/`vn_rdwr` after mount (no loader change, but
  needs a way to place the file onto the iPadOS Data volume, and Data may not be mounted when this runs); (b) file on the
  payload FAT passed by the loader as an ADT property (loader change). Both keep the kernel image clean; both are more work.

## 7. Teardown

- With DOWN (0x080): WFDMA TX/RX DMA off and idle at the end. The WF MCU / firmware stays in its state.
- Leaving WF running until the 300 s reset is acceptable in my view, with DOWN set: the connsys run left the ROM running and
  Android's Wi-Fi was fine afterwards; Android powers WF off/on itself before use. Concern without DOWN: a running firmware with
  DMA on could keep writing events into the window across the warm reset (the CONN domain survived a reset before, §8 of the
  connsys design) while LK/Android re-use the window; the window is no-map for them, so other memory is not at risk, but their
  rings could be disturbed. A full WF power-off (B 0060:622-672) is a later step; not needed for this stage.

## 8. Risks

1. **Bus hang**: every register here is on the WF side or WFDMA; safe only with WF powered and sleep protection off. Mitigated by
   running only after ROM idle in the same thread; no access path exists from other code. Driver own (OWN) is done before the
   WFDMA is touched (mt76/buntOS order). Backstop: `cpus=1` watchdog (connsys design §4).
2. **DMA into wrong memory**: (a) a stale ring from LK/Android with cpu_idx ≠ dma_idx when DMA_EN is set — RX rings write to
   stale buffer addresses. Mitigated: DMA disabled + logic reset before anything, all our rings fully reprogrammed, unused rings
   emptied (deviation §5.2 step 8), descriptors checked to be in the window; (b) the window not being the one LK opened in the
   EMI MPU this boot — the address is fixed in our UEFI map and in the live FDT read once; not re-verified per boot (open
   question 1); an MPU violation drops the transfer (and may raise an EMI MPU interrupt XNU does not handle).
3. **Memory ordering**: Normal non-cacheable mapping; `dsb st` before doorbells, `dsb ld` after DMA_DONE; descriptors written
   with ctrl last.
4. **Wrong command layout**: firmware/ROM ignores it → bounded timeouts, logged; no hang expected.
5. **RF calibration with wrong/absent NVRAM**: PHY action runs a calibration with the RF chip; bad data could mean bad cal or
   RF misbehaviour; only with real NVRAM unless EXP (0x100).
6. **Firmware left running** into the next boot: §7.
7. **cpus=1 polling**: all waits ≤10 s with 1 ms sleeps; total worst case ≈ 25 s.
8. **Unsolicited events** filling ring 2 (512 slots): each poll recycles every slot it sees.

## 9. Open questions

1. Is the DMA window always 0x8d900000/0x1400000 and MPU-opened on our boot path? (Read LK's FDT `mblock-*wifi-reserve*` once
   per boot from the UEFI-provided FDT if available, or verify the UEFI map at runtime.)
2. Does the ROM answer INIT 0x09 on ring 2 at all on our path? buntOS logs show it does under Linux (checklist :1064-1073).
3. GLO_CFG bit choices are the PCIe mt7921 ones (mt792x_dma_enable); buntOS uses them unchanged on this SoC (proven).
4. Interrupt enables are skipped: does the firmware need MT_INT_MCU_CMD / host int enable to deliver events? (Not expected:
   delivery is DMA; the interrupt only notifies.) If no answer arrives, enabling the WFDMA host interrupt mask (with the GIC SPI
   889 left masked in XNU) is the first thing to try.
5. The PCCIF reset value (0x70000) and register are from buntOS only; the vendor-derived tree does the same? (not checked).
6. Unused-ring emptying (§5.2 step 8) is a deviation; check the "before" dump of the first RING run: if all unused rings show
   cpu_idx == dma_idx already, drop it.

## 10. What I need from you

1. **The NVRAM file**: a private copy of `/APCFG/APRDEB/WIFI` (6146 B) from the 2026-11-28 nvdata backup, at a local path
   outside Git (NAS private share), plus its SHA-256 for the pin — and your choice of §6 (linked-in, recommended) vs Data/FAT.
2. Confirmation that runs use `cpus=1` and `hcs=0x1fff` (connsys chain + FW hook), and the order of `hwf` masks in §2.
3. After the first RING run: the "before" ring dump (it tells whether LK/Android left rings armed).
