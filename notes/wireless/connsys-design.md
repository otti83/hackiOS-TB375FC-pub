# MT6897 CONNSYS stage A + WF power-on probe (`hcs=<mask>`, draft)

Status: draft for review (reviewer first). Not built, not run. Code: `Mt6897ConnsysProbe.cpp` (same folder).
Goal: from XNU (Android not running), power conninfra and the Wi-Fi subsystem far enough to read the conninfra IP version,
the WF IP version and the WF ROM-done flag, then stop. No RAM firmware start (no INIT 0x42), no DMA, no IRQ, no teardown.
The run ends by itself (the kernel's 300 s reboot to Android; TOPRGU watchdog as the backstop for a bus hang).

Abbreviations for sources:
- `0057` = buntOS `kernel/tb375fc/patches/0057-soc-mediatek-add-the-MT6897-connectivity-subsystem-power-driver.patch` (line numbers are patch-file lines)
- `0054` = `...0054-pmdomain-mediatek-add-MT6897-power-domains.patch`; `0060` = `...0060-wifi-mt76-mt7921-add-the-MT6897-SoC-bus-variant.patch`;
  `0006` = MT6897 pinctrl driver; `0024` = MT6368 regulator
- `pmd.c` = `Desktop\HakiOS\third_party\ufs-compare\tb375fc-linux\drivers\pmdomain\mediatek\mtk-pm-domains.c`
- `6363.c/.h` = same tree `drivers/regulator/mt6363-regulator.c`, `include/linux/regulator/mt6363-regulator.h`; `6368.h` = `include/linux/regulator/mt6368-regulator.h`
- `dtsi` = buntOS `dts/mediatek/mt6897.dtsi`; `dts` = `mt6897-lenovo-tb375fc.dts`; `chk` = buntOS `docs/tb375fc/bringup-checklist.md`

## 1. Facts this rests on

| Fact | Source |
|---|---|
| buntOS runs exactly this sequence on this tablet under Linux 7.2; Wi-Fi reached ROM idle, firmware, WPA2, 138 Mbit/s (2026-11-04) | chk:977, chk:1051-1073 |
| SIP = `0xC2000534` (`MTK_SIP_SMC_CMD(0x534)`), x1 = op, x2 = a2, x3 = a3, x4..x7 = 0; result a0 (int), a1 | 0057:119-136, 0057:192-207 |
| INIT_ATF_DATA once per boot ("what a second call does is unknown") | 0057:186-190, 0057:362-368 |
| Clock type = MT6685 (SPMI SID 9) reg 0x7f4 bit 0 (1 = 52 MHz co-clock) | 0057:145, 0057:209-226 |
| MT6368 is SID 5 (buntOS `pmic@5`, stock `second_pmic@5 reg=<0x5 0x0>`); MT6363 SID 4; MT6685 SID 9 | dts:1301-1303, stock `TB375FC_dtb.dts`:6087-6089 |
| CONN power domain: SPM 0x1c001000 + 0xe04 (ctl = sta), ACK bit 30, ACK_2ND bit 31, no SRAM bits, 4 IFR bus-prot entries, staged power-on | 0054:256-257, 0054:306-335, 0054:1004 |
| CONN PWR_CON reads 0x02000012 (off) at Linux boot | chk:341 |
| Bus protection block INFRA = ifr_bus 0x1002c000 | dtsi:1138-1141, dtsi:2233 |
| Touching WF/BGF/CONN while off or protected hangs the bus | 0060:386-397, 0060:503 |
| LK's firmware EMI is 0x8cc00000 (consys, 0xd00000) / wifi DMA 0x8d900000 (live FDT) | notes/wireless/survey.md §3.1 |
| board.toml default is `cpus=1`; TOPRGU (31 s, kicked by the pulse, `hakios-wdt=1` default) resets a hung system only if the pulse stops (recent runs use `cpus=8`, see §4) | board.toml:100-113, xnu patch hakios-ramoops-console.patch:1271 |

## 2. Boot-arg layout

`hcs=<mask>` (hex accepted by PE_parse_boot_argn), `hcs-delay=<s>` (default 30: start after the root mount noise).

| Bit | Name | What | Kind | Risk | Needs |
|---|---|---|---|---|---|
| 0x001 | R0 | survey (always runs when hcs != 0) | read-only (MMIO of SPM/IFR/GPIO/IOCFG, SPMI reads) | none | — |
| 0x002 | S0 | SIP INIT_ATF_DATA(0, clock) | secure-state write | low | R0 DCXO read |
| 0x004 | P1 | MT6363 VRFIO18 + VCN13 on | PMIC write | medium | S0 |
| 0x008 | P1v | with P1: rewrite core-rail voltages if they differ (else P1 stops) | PMIC write | medium | P1 |
| 0x010 | PAD | GPIO192..202 CONN functions, 4 mA, pull of 193/202 | GPIO/IOCFG write | low | P1 |
| 0x020 | PD | CONN SPM domain on + IFR bus protection release | SPM/IFR write | medium | PAD |
| 0x040 | S1 | SIP POLLING_CHIPID | SIP (TF-A reads CONN) | medium | PD acked + protection clear |
| 0x080 | S2 | rest of the SIP sequence (A-die version) | SIP | medium | S1 == 0 |
| 0x100 | P2 | MT6368 VCN33_1, VCN33_2, VANT18 on | PMIC write | medium | S2 |
| 0x200 | CI | conninfra wake + IP version + cfg ready | **first AP access to CONN** | HIGH | P2 |
| 0x400 | WF | PTA, WF CPU held, WF top on, protection polls, WF IP version | CONN/WF write | HIGH | CI |
| 0x800 | ROM | bus-hang/debug setup, mailbox monitor, WF CPU out of reset, ROM-done | WF write, starts the WF mask ROM | HIGH | WF |
| 0x8000 | DRY | all writes/SIPs of 0x002..0x100 only logged ("would ..."), CI/WF/ROM skipped | — | none | — |

Chain rule: a step runs only if its bit is set and every earlier chain step was set and returned ok (0x008 is a modifier, not a
chain link). The first unset or failed bit ends the run (`K-cs stop before ...` / `K-cs step ... FAILED`).

Suggested run order (one run per boot, each ends by itself):
`hcs=0x1` (survey) → `0x81f7` (DRY: logs the whole plan up to P2, writes nothing) → `0x3` → `0x7` (or `0xf` only if R0
showed other voltages and §7 Q1 is settled) → `0x17` → `0x37` → `0x77` → `0xf7` → `0x1f7` → `0x3f7` → `0x7f7` → `0xff7`.

## 3. Ordered sequence

Notation: `[R]` read, `[W]` write, `[RMW]` read-modify-write, `[SIP]`. SPMI addresses are absolute (see 3.3).

### 3.0 R0 survey (read-only)

| # | Access | Address / value | Log / check | Source |
|---|---|---|---|---|
| R0.1 | [R] | SPM POWERON_CONFIG 0x1c001000, CONN PWR_CON 0x1c001e04 | expect PWR_CON 0x02000012 (off); if bits 30+31 set, note "already acked" | chk:341 |
| R0.2 | [R] | IFR 0x1002c00c (INFRASYS0 STA), 0x1002c1cc (CONNSYS0 STA) | expect bits 25/26 and 0/1 set (protected) | 0054:147-178 |
| R0.3 | [R] | GPIO 0x10005480 / 0x490 (MODE), 0x060 DIR, 0x160 DO, 0x260 DI | pins 192..202 expected mode 0 | 0006:118-154 |
| R0.4 | [R] | IOCFG_RT 0x11b20030 DRV, 0x90/0xa0 IES, 0xd0 PUPD, 0x100 R0, 0x110 R1, 0x180 SMT | baseline | 0006:351-361, 586-596, 1051-1142, 1338-1348 |
| R0.5 | [R] SPMI | SID 4 0x00b, SID 5 0x00b | SID 4 must read 0x63 (v104); SID 5 assumed 0x68 → gates PMIC writes per SID | v104-results.md |
| R0.6 | [R] SPMI | SID 9 0x7f4 | bit 0 → clock type 0/1 | 0057:145, 209-226 |
| R0.7 | [R] SPMI | every rail: EN, SW_OP_EN byte, HW_LP (MT6363), VOSEL, VOCAL; decoded mV | baseline; EN bit 0 shows if a rail is already on | §3.3 |

### 3.1 S0 TF-A data (bit 0x002)

| # | Access | Value | Success check | Source |
|---|---|---|---|---|
| S0.1 | [SIP] | x0=0xC2000534, x1=0 (INIT_ATF_DATA), x2=0, x3=clock (DCXO bit 0) | **v5:** a0 = 0 or -1 continues; any other value stops (v2 stopped on every non-zero; buntOS only warns, 0057:203-204) | 0057:362-368 |

**v5: a0 = -1 from INIT_ATF_DATA (op 0) and AFE_SW_PATCH (op 14) is expected on this tablet.**
- Device: `hcs=0x3` (v107, S0 only) logged `SIP init_atf_data returned -1`, and S0 stopped under the v2 rule. After the run,
  Android rebooted and Wi-Fi connected normally. That is also the check §3.1 asked for after the first S0: a TF-A call from XNU
  did not break Android's own power-on in the next boot.
- buntOS documents exactly this on TB375FC: `docs/hw/lenovo-tb375fc.md:339` (connsys row: "SIP `init_atf_data`, `afe_sw_patch`
  return -1 and it continues like the vendor"; A-die 0x66378a01, 52 MHz co-clock), and `docs/tb375fc/bringup-checklist.md:1051`
  (`init_atf_data` row: "TF-A does not take this call; the SMC must return"). buntOS then reaches firmware and WPA2.
- Rule (code: `sip_tolerated()`): a0 == -1 continues, with a log line, for op 0 and op 14 only. Any other non-zero value from these
  two ops, and any non-zero a0 from every other op (10, 70, 11, 12, 13, 15, 16, 24, 17), still stops the chain.
- `gAtfSent` is unchanged: INIT_ATF_DATA is still called at most once per XNU boot, whatever it returns.

Guard: a static flag; the function is called at most once per XNU boot whatever it returns.

**TF-A state across reboots (what is known, v2).**
- Known: the stock driver and buntOS make INIT_ATF_DATA once per boot; "what a second one does in the secure firmware isn't known"
  (0057 commit message, patch lines 27-31; code 0057:186-190). buntOS keeps its module loaded after the call so a reload in the
  same boot cannot repeat it.
- Known from buntOS practice, not documented as a TF-A property: buntOS boots Linux, warm-reboots (`buntos.autoreboot`, chk:329)
  and switches between Linux and the Android slot repeatedly, and each Linux boot powers Wi-Fi with its own INIT
  (chk:977-1164). That is consistent with BL31 being reloaded and re-initialised by the preloader on every boot.
- Not known: no buntOS document or patch states that a PSCI SYSTEM_RESET (our 300 s path, or the TOPRGU reset) re-initialises
  BL31's connsys data, nor that Android's conninfra INIT succeeds after a boot in which XNU made the call. Inference only:
  MT6897's reset path goes through BROM → preloader → BL31 load, so BL31 data should not survive. **Unverified on this device;**
  the first S0 run must be followed by a normal Android boot with a Wi-Fi check (manual), before more S0 runs.

### 3.2 P1 core rails (bit 0x004, + 0x008)

Per rail, in this order: VRFIO18, then VCN13 (0057:257-285). For each:

| # | Access | Register (SID 4) | Value | Check | Source |
|---|---|---|---|---|---|
| P1.0 | [R] | VRFIO18 VOSEL 0x1f2c / VOCAL 0x1f2b | want VOSEL=0xb (1.7 V range), VOCAL=0 → 1700 mV | if different and 0x008 not set: stop | 0057:160, 261-266; 6363.c:768 (ranges3); 6363.h:290-293 |
| P1.0 | [R] | VCN13 VOSEL 0x1b3f / VOCAL 0x1f88 | want VOSEL=4 (1.3 V range), VOCAL=5 → 1350 mV | same | 0057:161, 268-273; 6363.c:751 (ranges1); 6363.h:127, 299 |
| P1.0v | [RMW] (0x008) | VOSEL[3:0] then VOCAL[3:0] | values above | **v4:** only while the rail is provably off, checked before each byte: EN bit 0 = 0, MON bit 0 (DA_EN) = 0, OP_EN bytes 0 and 1 = 0 (RC0-15), OP_EN byte 2 bits 0-6 = 0 (HW0-6); only SW_OP_EN (byte 2 bit 7) may be set (§9.1). **v2:** if VOSEL fails → restore VOSEL; if VOCAL fails or the final read-back is wrong → restore VOCAL, then VOSEL; stop | regulator_set_voltage_sel_pickable_regmap |
| P1.1 | [RMW] | VRFIO18 SW_OP_EN 0x1bd4 | set bit 7 | read-back | 0057:152-158, 241 |
| P1.2 | [RMW] | VRFIO18 EN 0x1bcd | set bit 0 | read-back; wait ≥180 µs (dts ramp) | 0057:244; 6363.h:167-168 |
| P1.3 | [R]/[RMW] | VRFIO18 HW_LP 0x1bd1 | if bit 2 set: clear EN bit 1 (LP), wait 200 µs | **v2:** a failed HW_LP read fails the step; end state EN bit 0 = 1 (and bit 1 = 0 if it was cleared) | 6363.c set_mode NORMAL |
| P1.4-6 | same | VCN13 SW_OP_EN 0x1d16, EN 0x1d07, HW_LP 0x1d0b | same | same | 6363.h:227-231 |
| P1.rb | rollback (v2) | if VCN13 fails: VCN13 then VRFIO18 EN and SW_OP_EN bytes restored to their pre-step values | | | 0057:280-282 |

### 3.3 SPMI address derivation (needs review)

`mt6363-regulator.c` uses a regmap with `reg_base` = the `regulators@30` node's `reg` (0x30) (6363.c:819-849), so the header values
are 0x30 below the bus address. Cross-checks that hold:
- 0057:152-158 writes SW_OP_EN at absolute 0x1bd4 / 0x1d16 = (OP_EN0 0x1ba2 / 0x1ce4) + 2 + 0x30 (bit 23 of the 24-bit OP_EN = `NORMAL_OP_EN` 0x800000, 6363.c:38).
- MT6368: 0024 has `VCN33_1_ADDR 0x1c90`, the vendor-style `6368.h:167` has `EN_ADDR 0x1cc0` = +0x30; VANT18 0x1bf3 / 0x1c23; VCN33_2 0x1c9e / 0x1cce; VOSEL 0x1d81 / 0x1db1.

| Rail | SID | EN | SW_OP_EN | HW_LP | VOSEL | VOCAL | ramp |
|---|---|---|---|---|---|---|---|
| VRFIO18 | 4 | 0x1bcd | 0x1bd4 | 0x1bd1 | 0x1f2c | 0x1f2b | 180 µs |
| VCN13 | 4 | 0x1d07 | 0x1d16 | 0x1d0b | 0x1b3f | 0x1f88 | 180 µs |
| VCN33_1 | 5 | 0x1cc0 | 0x1cc7 | — | 0x1db1 | 0x1db0 | 680 µs |
| VCN33_2 | 5 | 0x1cce | 0x1cd5 | — | 0x1db5 | 0x1db4 | 680 µs |
| VANT18 | 5 | 0x1c23 | 0x1c2a | — | 0x1e09 | 0x1e08 | 680 µs |

MT6368 rail voltages are not set by buntOS (PMIC default); the probe only logs them.

### 3.4 PAD (bit 0x010) — 0057:330-350, dts:946-985

| # | Access | Address | Value | Source |
|---|---|---|---|---|
| PAD.1 | [RMW] | GPIO MODE 0x10005480 | all 8 nibbles (GPIO192..199) = 1; **v4:** vendor mask, bit 3 of each nibble kept (clear 0x77777777, set 0x11111111) | 0006:118, pinfunc 0005:1242-1279 (func 1 = CONN_*); vendor mt6897_pos_gen.c:150-152 |
| PAD.2 | [RMW] | GPIO MODE 0x10005490 | nibbles 0..2 (GPIO200..202) = 1 (**v4:** clear 0x777, set 0x111), nibbles 3..7 kept | 0006:119; vendor :154-156 |
| PAD.3 | [RMW] | IOCFG_RT DRV 0x11b20030 | **v2:** only the pins-bus fields: bits [14:12] (192,193,200), [17:15] (201,202), [20:18] (195..199) = 1 (4 mA, rev1: mA/2−1). Bits [8:6] (GPIO194 CONN_HRST_B, pins-reset group, no drive-strength in the dts) and all other bits are preserved | 0006:1338-1348; 0027 (drive_set_rev1); dts:965-982 |

Every PAD write is read back (v2 `rmw()` checks the changed bits) and a mismatch stops the step.
| PAD.4 | [RMW] | IOCFG_RT PUPD 0x11b200d0 | clear bits 1 (GPIO202) and 3 (GPIO193) | 0057:164-165, 342-347; 0006:1051-1060 |

### 3.5 PD CONN domain (bit 0x020) — pmd.c:616-670 (scpsys_power_on), pmd.c:473-490 + 0054:480-507 (staged), pmd.c:213-235 / 278-300 (bus protect)

| # | Access | Address | Value | Success check / timeout |
|---|---|---|---|---|
| PD.0 | [R] | 0x1c001e04 | log; **v3:** if ON, ON_2ND, ACK and ACK_2ND are all set (the device's state at XNU time, §8), PD.1-PD.3 are skipped; PD.4-PD.9 run always | pmd.c:890-900 |
| PD.0b | [RMW] (v4) | 0x1c001000 POWERON_CONFIG_EN | [31:16] = 0x0b16 key, bit 0 = 1 (0x0b160001 under mask 0xffff0001), only on a real power-on (skipped when already on); no read-back check (key reads 0) | vendor mt6897_pos_gen.c:250-251 |
| PD.1 | [RMW] | 0x1c001e04 | set bit 2 PWR_ON | poll bit 30 set, 10 µs × 100000 (1 s, `MTK_POLL_TIMEOUT`; vendor 10 × 0.5 ms) |
| PD.2 | delay | | 50 µs (`staged_pwr_on`) | |
| PD.3 | [RMW] | 0x1c001e04 | set bit 3 PWR_ON_2ND | poll bits 30 and 31 set, 1 s |
| PD.4 | [RMW] ×3 | 0x1c001e04 | clear bit 4 CLK_DIS, clear bit 1 ISO, set bit 0 RST_B (this order) | **v2:** each read back; then PWR_CON must show RST_B, PWR_ON, PWR_ON_2ND, ACK, ACK_2ND = 1 and ISO, CLK_DIS = 0, else stop before any bus-protection write |
| PD.4d | delay (v4) | | 1 µs after CLK_DIS = 0, 500 µs after RST_B = 1 | vendor mt6897_pos_gen.c:298, 308 |
| PD.5 | [W] | 0x1002c1c8 (CONNSYS0 CLR) | 0x00000001 (bit 0) → **v4:** poll 0x1002c1cc bit 0 = 0, 102 × 0.5 ms | vendor :315-320 (write :315) |
| PD.6 | [W] | 0x1002c008 (INFRASYS0 CLR) | 0x02000000 (bit 25) → **v4:** poll 0x1002c00c bit 25 = 0, 102 × 0.5 ms | vendor :322-327 |
| PD.7 | [W] | 0x1002c008 | 0x04000000 (bit 26), no poll | vendor :329 |
| PD.8 | [W] | 0x1002c1c8 | 0x00000002 (bit 1), no poll; then 5 ms | vendor :330, :392 |
| PD.9 | [R] | 0x1002c00c, 0x1002c1cc, 0x1c001e04 | **v4:** INFRASYS0 bits 25/26 = 0 and CONNSYS0 bit 0 = 0 required; CONNSYS0 bit 1 logged only (reads 1 with the whole word 0xfffffffe on the device; vendor never polls it); PWR_CON as before | v4 order = vendor (was 0054's bp_cfg reverse order: bit0, bit26, bit1, bit25) |

On an ack timeout the probe stops (no CONN access happens; the SPM register poll itself cannot hang).

### 3.6 S1 / S2 SIP sequence (bits 0x040, 0x080) — 0057:385-417, next = BIT(WIFI=3) = 8

| # | op | x2, x3 | Check |
|---|---|---|---|
| S1 | 10 POLLING_CHIPID | 0, 0 | a0 must be 0 (D-die answers) → enables CONN MMIO in the probe |
| S2.1 | 70 EMI_SET_REMAPPING_REG | 0, 0 | logged |
| S2.2 | 11 D_DIE_CFG | 0, 0 | logged |
| S2.3 | 12 SPI_MASTER_CFG | 0, 8 | logged |
| S2.4 | 13 A_DIE_CFG | 0, 8 | a0 must be 0; a1 = A-die version (Android prop: 0x6637, wifi-soc7_0.md:79; buntOS on this tablet: 0x66378a01, docs/hw/lenovo-tb375fc.md:339) |
| S2.5 | 14 AFE_SW_PATCH | 0, 0 | **v5:** a0 = 0 or -1 continues (-1 is buntOS's documented result here); anything else stops |
| S2.6 | 15 AFE_WBG_CAL | 0, 0 | logged |
| S2.7 | 16 SUBSYS_PLL_INITIAL | 0, 0 | logged |
| S2.8 | 24 SUBSYS_STATUS_UPDATE | 1, 3 | logged |
| S2.9 | 17 LOW_POWER_SETTING | 0, 8 | logged |

**v2:** every S2 op must return a0 = 0; the first non-zero stops S2 (and so the chain before P2). This is stricter than buntOS,
which continues after a non-zero a0 except for POLLING_CHIPID and A_DIE_CFG.
**v5 exception:** a0 = -1 (`SIP_SVC_E_NOT_SUPPORTED`) from op 14 AFE_SW_PATCH is logged and tolerated, see §3.1.

### 3.7 P2 RF rails (bit 0x100) — 0057:293-319, 419

VCN33_1, VCN33_2, VANT18 (SID 5): SW_OP_EN bit 7, EN bit 0, read-back, ≥680 µs each (§3.3 table).

v2:
- NORMAL mode (0057:250-252 `regulator_set_mode(NORMAL)`): MT6368's `get_mode` reads LP bit 1 of the EN register itself
  (0024:385-411, `lp_mode_reg = MT6368_RG_LDO_##ldo##_ADDR`, `MT6368_RG_LDO_LP_BIT 1`, 0024:219-220, 845); `set_mode(NORMAL)`
  clears it and waits 100-200 µs (0024:446-464). The probe does the same: if EN bit 1 is set, clear it, wait 200 µs. A failed EN
  read fails the step; end state must be EN bit 0 = 1 and bit 1 = 0.
- Rollback: when a rail fails, every rail turned on in this step (the failing one included) gets its EN and SW_OP_EN bytes
  restored to the pre-step values, last first. Core rails stay on (0057:326-327 wants them up ≥1 ms after the RF rails go off;
  they are not touched).

### 3.8 CI conninfra (bit 0x200) — 0060:447-466

| # | Access | Address | Value | Check / timeout |
|---|---|---|---|---|
| CI.1 | [RMW] ×≤10 | 0x180601a4 INFRA_WAKEUP_WF | set bit 0, 1 ms, re-read bit 0 | up to 10 tries; **v2: if bit 0 never reads 1, stop (no CI.2)**; 0060:449-454 would read on |
| CI.2 | [R] poll | 0x18011000 CONN_INFRA IP version | == 0x02050400 | 11 reads, 1 ms apart |
| CI.3 | [R] poll | 0x18001210 INFRA_CFG_PWRCTRL1 | bit 16 (ready) | 11 reads, 500 µs |

### 3.9 WF power on (bit 0x400) — 0060:480-527, 468-477

| # | Access | Address | Value | Check / timeout |
|---|---|---|---|---|
| WF.1 | [W] | 0x18012064 COEX_0_SET | 0x01010101 | **v4:** write-only register (CODA conn_clkgen_top.h:815 "(WO)"): never read. Verified in the RW base CKGEN_COEX_0 **0x18012060**: bits 0, 8, 16, 24 must be set, else stop |
| WF.2 | [W] | 0x18012074 COEX_1_SET | 0x00000101 | **v4:** same; verified in CKGEN_COEX_1 **0x18012070** bits 0, 8 (conn_clkgen_top.h:1213-1260, :1317) |
| WF.3 | [RMW] | 0x18000120 WFSYS_CPU_SW_RST_B | clear bit 0 (CPU held) | **v2:** read-back bit 0 = 0, else stop |
| WF.4 | [RMW] | 0x18001440 WF_SLP_CTRL | clear bit 0 (PROT_SW_EN) | **v2:** read-back bit 0 = 0, else stop |
| WF.5 | [RMW] | 0x18000010 WFSYS_ON_TOP_PWR_CTL | [31:16] = 0x5746 (key), bit 7 = 1 | — |
| WF.6 | [R] poll | 0x18060a10 PWR_STATES | bit 30 (WF_HRST_B) = 1 | 11 × 500 µs |
| WF.7 | [R] poll | 0x18001444 WF_SLP_STATUS | bits 31 (WF2CONN_RDY) and 29 (CONN2WF_RDY) = 0 | 101 × 500 µs; **only after this may the WF side (≥0x18400000) be read** |
| WF.8 | [R] poll | 0x184c300c SLPPROT_STATUS | bit 23 = 0, then bit 21 = 0 | 101 × 500 µs each |
| WF.9 | [R] poll | 0x184b0010 WF_TOP IP version | == 0x02040200 | 11 × 500 µs |

### 3.10 ROM (bit 0x800) — 0060:530-562

| # | Access | Address | Value |
|---|---|---|---|
| ROM.1 | [RMW] | 0x184f0440 BUSHANGCR | [7:0] = 3, then set bits 31, 28 |
| ROM.2 | [W] | 0x18400120 AP2WF_REMAP_1 | 0x810f0000 |
| ROM.3 | [RMW] ×6 | 0x18500000 / 0x1850000c DEBUG_CTRL_AO | CTRL0 \|= bit 3; \|= bit 9; &= ~bit 9; [31:16] = 0x04f5; CTRL3 \|= bit 8; CTRL0 \|= bits 2,3,4 |
| ROM.4 | [RMW] | 0x18060b00 MONFLG_EN | set bit 0 |
| ROM.5 | [RMW] | 0x18060b04 MONFLG_SEL | [4:0] = 0xc (mailbox) |
| ROM.6 | [RMW] | 0x18000120 WFSYS_CPU_SW_RST_B | set bit 0 → WF MCU runs its mask ROM (no RAM firmware) |
| ROM.7 | [R] poll | 0x18060b10 MONFLG_OUT | == 0x1d1e, 1001 × 1 ms; read 0x184c1604 ROM code index **only on success** (v2: on timeout the WF side is closed — `gWfOk` cleared — and the step stops; 0060:556 reads the index there, the probe does not) |

All ROM.1-ROM.6 read-modify-writes are read back (v2), except setting TIMEOUT_CLR (bit 9), which may self-clear; its clear is read back.
| END | [RMW] | 0x180601a4 | clear bit 0 (release the wake request), whenever CI set it |

No power-off: the rails, pads, domain and WF stay on until the reboot (TF-A, LK and Android re-initialise them; Android's
conninfra powers everything from its own state). See open question 6.

## 4. Bus-hang analysis and guards

| Hazard | Where | Guard in the probe |
|---|---|---|
| AP load/store to 0x18000000..0x186fffff while CONN is off / bus-protected → AXI never answers, CPU stalls | CI, WF, ROM | `reg()` refuses any CONN address until `gConnOk` (set only after PD acked both bits, both IFR STA words clear, and POLLING_CHIPID returned 0); refusal is logged, no access |
| WF side (≥0x18400000) while CONN↔WF sleep protection is up | WF.8 onward | separate `gWfOk`, set only after WF.6 and WF.7 pass (0060:503 comment) |
| conninfra asleep | CI.2 | wake bit (CI.1) and its read-back first, as buntOS |
| TF-A touching CONN in S1/S2 with the domain half on | S1 | S1 only after PD.9 checks pass |
| PMIC write to a wrong register (another rail) | P1, P2 | SID chip id verified in R0 (SID 4 = 0x63, SID 5 = 0x68), byte RMW with read-back, exported write function refuses anything outside an allowlist (§6) |
| Endless software wait | all polls | every poll has a fixed try count (longest: PD 1 s busy, ROM ~1 s with IOSleep) |
| SPMI collision with the button thread (hbd bit 64 polls SWINF2 every 20 ms) | P1, P2, R0 | the exported helpers take one lock around each transaction (§6) |
| A hang that does happen | CI/WF/ROM, S1/S2 | `K-cs mark about to ...` + 10 ms sleep precede each first access so pmsg shows the last step. Recovery: see below |

What cannot be guarded in software: a hang inside an SMC (TF-A) or a stalled load; no poll deadline can abort them.

**Automatic recovery is not guaranteed (v2, reviewer).** With `cpus=1` (board.toml default) a stalled load stops the pulse and the
31 s TOPRGU watchdog resets (→ expdb; clear its head afterwards). Recent runs (v106w) use `cpus=8`: then another core keeps the
pulse alive and kicks the watchdog, so only the 300 s STOP → PSCI SYSTEM_RESET path remains, and whether PSCI completes while an
AXI transaction to CONN is outstanding, and whether Android's Wi-Fi comes back afterwards, has never been observed. Before the
first CI/WF/ROM run: decide `cpus=1` for these runs (so the watchdog path applies) and have the manual recovery (long press /
BROM restore) ready.

## 5. What to log (all `K-cs`)

- `K-cs probe mask=` / `start mask= dry= t=`; one `K-cs step <name> t=` and `... ok|FAILED` per step; `stop before ...`.
- Every MMIO write: address, value, read-back (`K-cs w`), or `would write` in DRY. Every PMIC change: SID, address, old → new, read-back.
- Every poll: register, final value, tries and ms, `ok` or `TIMEOUT` with want/mask.
- Every SIP: name, args, a0, a1, duration.
- R0: SPM/IFR/GPIO/IOCFG words, PMIC ids, DCXO, each rail (EN, SW_OP, HW_LP, VOSEL, VOCAL, mV, ON).
- Final `K-cs result last= failed= pwr_con= chipid= adie= ci_ver= wf_ver= monflg= romidx= clk= atf= pmicw= mmiow= timeouts=`
  and `mt6897_cs_stats[16]` for a post-mortem dump.

Expected good values: PWR_CON after ≈ 0xC200000D; chipid 0; A-die 0x6637; conninfra 0x02050400; WF 0x02040200; MONFLG 0x1d1e.

## 6. Required exports from `Tb375fcBasicsDiag.cpp`

```cpp
extern "C" bool tb375fc_spmi_ready(void);                                   // pmif_map() if needed; returns pr(0x000) != 0
extern "C" int  tb375fc_spmi_read(unsigned sid, unsigned addr);              // locked spmi_read(); byte or -1
extern "C" bool tb375fc_spmi_write(unsigned sid, unsigned addr, uint8_t v);  // locked spmi_write(); allowlist below
```

Changes needed in `Tb375fcBasicsDiag.cpp` (safety-relevant, review):
1. **One lock** for SWINF2: a lazily allocated `IOLock` (allocate with an atomic compare-exchange of the pointer, since
   `tb375fc_basics_probe` returns early without `hbd`), taken by `spmi_read`/`spmi_write` themselves so the button loop, the RTC
   reads and the new exports are serialised. `gPending` / `gErrLogs` are then only touched under it.
2. `pmif_map()` callable without `hbd` (only the log line prefix changes); `tb375fc_spmi_ready()` wraps it.
3. `spmi_write` allowlist extended from {SID 4: 0x90f, 0x91b} to also:
   - SID 4: 0x1bcd, 0x1bd4 (VRFIO18 EN, SW_OP_EN), 0x1f2b, 0x1f2c (VRFIO18 VOCAL, VOSEL), 0x1d07, 0x1d16 (VCN13 EN, SW_OP_EN), 0x1f88, 0x1b3f (VCN13 VOCAL, VOSEL)
   - SID 5: 0x1cc0, 0x1cc7 (VCN33_1), 0x1cce, 0x1cd5 (VCN33_2), 0x1c23, 0x1c2a (VANT18)
4. `spmi_write` returns after issuing; the probe reads back. (Optionally wait for FSM idle after the write before returning.)

Status in working-directory `Tb375fcBasicsDiag.cpp` (v107, read 2026-12-05, not edited here): items 1 and 3 are in
(`spmi_lock()` :140-149 around `spmi_read`/`spmi_write` :151-165; allowlist `write_allowed()` :115-121; exports :435-437).
Remaining changes reviewer noted (v107 review), for whoever edits that file:
- **`pmif_map()` (:69-78) runs outside the lock**, from `basics_thread` (:363, :365) and from the export `tb375fc_spmi_ready()`
  (:435). Two threads can both see `gPmif == nullptr`, map twice and read the PMIF status words concurrently with a transaction.
  Fix: take `spmi_lock()` inside `pmif_map()` (re-check `gPmif` under it), or publish the mapping with a compare-and-swap; and have
  `tb375fc_spmi_ready()` read INIT_DONE under the lock.
- **`gErrLogs++` outside the lock** at :365 and :366 (the "spmi skipped" lines in `basics_thread`), while the raw helpers update
  it under the lock (:91, :98, :132). Fix: take the lock there, or make every `gErrLogs` update `__atomic_fetch_add`.
- Optional (item 4): in `spmi_write_raw` (:123-136) wait, still under the lock, until the FSM is idle again (and report the
  STA error bit 18 as failure) so a write that the PMIF rejects is not reported as success.

Integration (not done): add `extern "C" void mt6897_connsys_probe(void);` and a call after `tb375fc_basics_probe();` in
`package/LegacyDisplayProbe.cpp:1545`; add `connsys_src = KIT / 'Mt6897ConnsysProbe.cpp'` + `compile_object` + link in
`scripts/build-tb375fc-legacy-display.py` (next to `basics_src`, :212).

SMC pattern reused: `package/LegacyDisplayProbe.cpp:409-415` (DVFSRC INIT: x0..x7 in/out, x8..x17 clobbered); `Mt6897Ufs/Mt6897UfsPlatform.h:27-35` is the same.

## 7. Open questions / unknowns

1. **MT6363 VCN13 VOSEL at 0x1b3f** (header 0x1b0f + 0x30) is far from its VOCAL (0x1f88). v2: reviewer reports it matches the
   vendor header too (v107 review). P1v stays on hold per the review; R0 decodes it, P1 refuses unless it decodes to 1350 mV.
1a. (v2) **PTA SET read-back semantics**: WF.1/WF.2 assume reading `COEX_x_SET` returns the underlying register (MTK SET/CLR
   style). Not verified; if WF stops at "PTA not set" with otherwise sane values, check the base registers 0x18012060/0x18012070
   (guess) before relaxing — review first.
1b. (v2) **TF-A state after reset and Android re-INIT**: see §3.1; unverified.
2. **MT6368 chip id**: assumed reg 0x00b = 0x68 (by analogy with MT6363 0x00b = 0x63). If R0 reads something else, correct the constant.
3. **Does our boot path (LK → UEFI → DarwinBoot → XNU) give TF-A the EMI/firmware data** (EMI_SET_REMAPPING_REG uses what LK passed)?
   A0 (hbd 32) found plausible pointers; the manifest read (hbd 128) has not been run yet. ROM-done does not need the firmware,
   but the next step does. Run hbd 128 in the same boot as hcs to tie them.
4. Whether TF-A's INIT_ATF_DATA / A-die calls behave the same with the AP at our state (UEFI ran in between; SPM/DVFSRC states
   differ from Android/Linux). Logged a0 values tell.
5. IFR STA after a `WR_IGN` clear: Linux never reads it. If the STA words do not read 0 although the domain is fine, PD.9
   stops falsely; then relax to warn-only (only after review).
6. No teardown: is it acceptable to reboot to Android with the rails/domain/WF ROM on? Android's conninfra re-runs its own
   power-on. If not acceptable, add the 0060:622-672 + domain-off sequence as a later bit.
7. The INFRA-side `0x10001000 + 0xbf0` PCCIF reset (0060:170, 730) and `fw_pmctrl` are deliberately left out (after ROM).
8. SPM `POWERON_CONFIG_EN` (0x1c001000) key: Linux never writes it (LK leaves it unlocked). R0 logs it; if PD.1 does not take,
   this is the first suspect.
9. Watchdog behaviour on a CONN bus hang specifically (a wedged interconnect vs a stalled core) is unverified (survey §8 risk 3).

## 8. R0 on the device (v107-run1, `hcs=0x81f7`, log `logs/stage2b-v107-run1/pmsg.bin`) and what it means (v3)

| Read | Value | Interpretation |
|---|---|---|
| SPM 0x1c001000 | 0x00000001 | bit 0 (BCLK_CG_EN) set, as LK leaves it for Linux too. The project key in [31:16] is write-only on other MTK SoCs, so this read cannot prove the PWR_CON writes will take; PD.1 is skipped anyway while the domain is on (§8.1), PD.4's read-back will show it (§7 Q8 stays open) |
| CONN PWR_CON 0x1c001e04 | 0xc200000d | **domain fully on**: ACK (30) and ACK_2ND (31), PWR_ON (2), PWR_ON_2ND (3), RST_B (0) = 1; ISO (1) = 0, CLK_DIS (4) = 0; bit 25 as in the off value 0x02000012 (chk:341). buntOS saw it off at Linux boot; here something left it on before XNU — LK on our path, or the previous Android boot surviving a warm reset (SPM not reset). Unknown which; R0 after a cold power-on vs after an Android reboot will tell |
| IFR INFRASYS0 STA 0x1002c00c | 0x01002898 | bits 3, 4, 7, 11, 13, 24 set. **CONN (25) and CONN_2ND (26) are clear → AP-side CONN protection released.** Bit 11 (MD) set fits the modem being off |
| IFR CONNSYS0 STA 0x1002c1cc | 0xfffffffe | 0054 uses only bits 0 (CONN_2ND) and 1 (CONN) of this word. Bit 0 clear, **bit 1 (CONN) set**. All other 30 bits read 1 too, so either the unused bits read as 1 (protection "enabled" for masters that do not exist) or bit 1 really is still protecting. A completed scpsys power-on clears CONNSYS0 bit 1 before INFRASYS0 bit 25 (reverse bp_cfg order), so "infra released, connsys0 bit 1 set" is not the end state of a Linux power-on; the vendor (TF-A or conninfra) may handle CONNSYS0 bit 1 itself as a sleep protection. No vendor scpsys table is available locally to settle it |
| GPIO MODE 0x480 / 0x490 | 0x00000000 / 0x11111000 | GPIO192..199 all mode 0; GPIO200, 201, 202 = 0 (nibbles 0..2 of 0x490). **None of the CONN pads is in function 1.** Nibbles 3..7 = 1 are GPIO203..207 (another function); PAD.2's mask 0x00000fff leaves them alone |
| IOCFG_RT DRV 0x30 | 0x00008009 | 194 [8:6] = 0, 192/193/200 [14:12] = 0, 201/202 [17:15] = 1 (already 4 mA), 195..199 [20:18] = 0; bits [5:0] = 0b001001 belong to other pins and are preserved |
| IOCFG_RT PUPD 0xd0 | 0x000003ff | bits 1 (202) and 3 (193) set = pull-down, the "radio off" pad state of 0057:163-165 |
| PMIC ids | SID 4 0x63, SID 5 0x68 | both as assumed (§7 Q2 settled: MT6368 0x00b = 0x68) |
| MT6685 DCXO 0x7f4 | 0x07 | bit 0 = 1 → 52 MHz co-clock → INIT_ATF_DATA(0, 1) |
| VCN13 | en 00, swop 80, VOSEL 04 / VOCAL 05 → 1350 mV | off; already at buntOS/stock 1.35 V. This also confirms the VCN13 VOSEL address 0x1b3f (§7 Q1 settled) |
| VRFIO18 | en 00, swop 80, VOSEL 0c / VOCAL 02 → 1820 mV | off; **not** the 1.7 V that 0057:160 and buntOS set ("at 1.7 V as the stock driver does", dts:1211). P1 stopped here as designed |
| VCN33_1/2, VANT18 | en 00, swop 80, 3300 / 1800 mV | off; SW_OP_EN bit 7 already set on all five rails. `hwlp=ff` was a log artefact: MT6368 rails have no HW_LP register in this design (hwLp = 0, never read; -1 printed as ff). MT6368's LP state is EN bit 1 (0024:219-220, 385-411), which reads 0 here. Fixed in v3 (prints `--`, adds an `LP` flag from EN bit 1) |

### 8.1 PD when the domain is already on (v3)

Linux (pmd.c:890-900): a `MTK_SCPD_KEEP_DEFAULT_OFF` domain found on only gets the warning "A default off power domain has been
ON"; genpd registers it as off (pmd.c:915-916), and the first runtime resume runs the complete `scpsys_power_on()` over it: the
switch writes and ACK polls are then no-ops, CLK_DIS/ISO/RST_B are rewritten, and the four bus-protection CLR writes go out. No
off/on cycle. v3 does the same, except that it skips the two switch writes outright: PD.4 (with read-back and the combined
check) and PD.5-PD.9 run always. With today's values that means: CLK_DIS/ISO/RST_B already correct (writes of the same values),
CLR writes for CONNSYS0 bit 0/1 and INFRASYS0 bit 25/26, then PD.9 requires CONNSYS0 bit 1 to read 0. If it still reads 1 after
its CLR (the "unused bits read 1" case), PD stops before S1 — safe, and the log then shows that this STA bit does not follow CLR.
An off/on cycle to start from a clean state is deliberately not done (needs protection SET with ack waits; more writes than
Linux makes). Whatever LK/Android left inside conninfra stays; S0/S1 are the first things to show whether that matters.

### 8.2 VRFIO18 at 1.82 V (recommendation)

- Stock DT gives VRFIO18 only the PMIC's full range (min 0x927c0 = 600 mV, max 0x200b20 = 2.1 V, stock `TB375FC_dtb.dts`:5885-5895),
  so the 1.7 V comes from the stock conninfra driver, mirrored by buntOS (0057:160, :261-266; dts:1211-1218). 1.82 V (range
  1.8 V + 2 cal steps) is most likely the PMIC/LK default for a rail that is off; VCN13 by contrast already reads its 1.35 V.
- Recommendation: **use 0x008** rather than a tolerance. The rail is off (EN 00), so P1v's rail-off guard passes and the two byte
  writes land on an unloaded LDO; the voltage then matches the one under which buntOS ran the A-die/AFE calibration (S2). A
  1.7-1.82 V tolerance would run the RF chip's 1.8 V I/O and the WBG calibration at a voltage no known-good run used. The v2
  rollback (restore VOCAL, then VOSEL, on any failure or wrong read-back) stays as it is.
- Next masks: `0x3` (S0 only, then check Android Wi-Fi after reboot, §3.1) → `0xf` (P1 + P1v) → `0x1f` → `0x3f` …

### 8.3 New open points from R0

- Who leaves the CONN domain on (LK on our path vs Android surviving a warm reset) — compare R0 after a cold start.
- CONNSYS0 STA bit 1: real protection or "unused bits read 1"? PD.9 will show whether it follows the CLR write.
- If conninfra is in a state left by Android (domain on, rails off), whether S0/S1 behave as on a cold domain is unknown.

## 9. Cross-check against the vendor-derived MT6897 conninfra (v4, reviewer v107b)

Source: `Desktop\HakiOS\third_party\ufs-compare\tb375fc-linux\drivers\misc\mediatek\connectivity\` (abbreviated `V/`):
`conninfra/platform/consys_hw.c`, `conninfra/platform/mt6897/{mt6897_pmic.c, include/mt6897_pmic.h, mt6897_pos.c, mt6897_pos_gen.c,
include/mt6897_pos_gen.h, include/CODA/conn_clkgen_top.h}`, `wlan_drv_gen4m/chips/soc7_0/soc7_0.c`.

**Provenance caveat (important).** This is not pristine vendor source. Its README (`README-tb375fc.md`) and the last commit
say the tree is a downstream port off `MT6895-Mainline linux 7.2-mt6895-xiaomi-xaga`; the MT6897 conninfra/gen4m files carry
`★ MT6897` / `XAGA-*` edits written from a disassembly of the stock `conninfra.ko` / `wlan_drv_gen4m_6897.ko`, and Wi-Fi is
marked 🔧 (not working) there. Its own comments say its WF CPU never left reset (`soc7_0.c`:1479, "0x18060B10 constantly 0" (comment translated from Chinese)).
buntOS, by contrast, reached ROM idle, firmware and WPA2 on this exact tablet. So: the PMIC header and `mt6897_pmic.c` read
like vendor code (only NULL-guards added) and are taken as authoritative; the POS steps are vendor-derived and adopted where they
are more conservative; the WF MCU claims that contradict buntOS's device-proven values are listed but **not** adopted.
The tree is the non-ATF flavour: the steps TF-A does for us (SIP ops 10-17, 24, 70) are done there by MMIO; INIT_ATF_DATA has no
counterpart in it.

### 9.1 PMIC (V/mt6897_pmic.c, mt6897_pmic.h)

| Item | Vendor | Ours | Action (v4) |
|---|---|---|---|
| VRFIO18 voltage | `regulator_set_voltage(1700000)` before every first power-on (:169-170) | P1v sets 1.7 V | settles §8.2: 1.7 V is the vendor value → `0x008` is the vendor behaviour, 1.82 V is not used by anyone |
| VCN13 voltage | 1.35 V (:181-182); 1.05 V `VOSEL_SLEEP` (0x1d0d) only if sleep_mode 3 | 1.35 V already | none (sleep mode is 1 on this SoC, mt6897_pos.c:223-236) |
| Order core rails | set_voltage → set_mode(NORMAL) → enable, VRFIO18 then VCN13 (:168-195) | voltage → SW_OP_EN → EN → NORMAL | equivalent: with the rail off, MT6363's set_mode(NORMAL) is a no-op (MON bit 2 = 0); kept |
| Rail "on" state | MON register 0x1bd1 / 0x1d0b / 0x1cc4 / 0x1cd2 / 0x1c27 (`consys_pmic_debug_log`, :684-703) | we read 0x1bd1 / 0x1d0b as "HW_LP" | MON added for all five rails; bit 0 = DA_EN (real output), bit 2 = HW LP (MT6359 analogy) |
| HW request enables | RC6-9 (VRFIO18 / VCN13), RC7-8 (VCN33_1), RC8 (VCN33_2), RC6+RC10 (VANT18) or HW0 (SRCCLKENA0) — in OP_EN = MON+1..+3 (header :12-73) | not read before v4 | R0 logs all three OP_EN bytes; P1v requires all request enables 0 and DA_EN 0 (reviewer v107b BLOCK 1). No new write addresses |
| Low-power hand-over | after `low_power_setting`, `pmic_mng_common_power_low_power_mode(1)`: RC mode (SRCLKEN_RC CENTRAL_CFG1 0x1c00d004 bit 0) → VRFIO18/VCN13 RC6-9 HW_OP_EN=1, VRFIO18 set to IDLE (sleep mode 1), VCN13 IDLE; legacy → HW0 op mode; then VANT18 enabled (:252-358) | not done (buntOS: rails stay SW-on in NORMAL, 0057 commit message) | not adopted (buntOS proven, and it avoids PMIC request-routing writes); R0 now logs RC mode |
| RF rails | legacy mode: VCN33_1/2 HW0 op mode + SW enable per radio (:360-377, 438-511); RC mode: VCN33_x only via RC7/8 requests, SW_EN only in sleep mode 3 (:397-436, 513-550); VANT18 SW-enabled only in legacy mode (:569-592) | SW_EN on in NORMAL for all three (buntOS 0057:293-319) | not adopted; noted. If R0 shows RC mode = 1, the vendor never SW-enables VCN33/VANT18 — buntOS does and works |
| VCN33 off → core | 1 ms between VCN33/VANT18 off and VCN13/VRFIO18 off (:206-207) | rollback order RF then core | consistent |

### 9.2 Pads (V/mt6897_pos_gen.c:132-190)

Same registers and values as ours: MODE 0x480/0x490 → function 1, DRV 0x11b20030 [20:12] = 0x49 (= our three pins-bus fields
= 1, GPIO194 untouched — confirms v2), PUPD 0x11b200d0 &= ~0xa. Difference: the vendor keeps bit 3 of every mode nibble
(`& 0x88888888`); **adopted** in v4. The vendor does pads after the PMIC rails and before the domain (consys_hw.c:322-343), as we do.

### 9.3 CONN domain and bus protection (V/mt6897_pos_gen.c:233-392)

| Item | Vendor | Ours before v4 | Action |
|---|---|---|---|
| SPM key | `POWERON_CONFIG_EN = 0x0b160001` (mask 0xffff0001) first | not written (Linux/0054 never write it) | **adopted** on a real power-on only |
| ACK polls | 10 × 0.5 ms each | 1 s each, 50 µs between (0054) | kept (longer is harmless) |
| CLK_DIS → ISO | `udelay(1)` between | none | **adopted** |
| after RST_B | `udelay(500)` | none | **adopted** |
| Protection order | CONNSYS0 bit 0 (poll STA bit 0) → INFRASYS0 bit 25 (poll STA bit 25) → INFRASYS0 bit 26 → CONNSYS0 bit 1 | 0054: bit 0, bit 26, bit 1, bit 25, no polls | **adopted** (order + both polls, 102 × 0.5 ms) |
| CONNSYS0 STA bit 1 | never polled; the port notes the STA word "reads 0xffffffff in practice" | required 0 | **logged only** now; matches R0's 0xfffffffe |
| settle | `mdelay(5)`, :392 (MT6895 INFRACFG_AO leftovers in between are no-ops on MT6897 per the port's own note, :310-313) | none | **adopted** (5 ms) |
| ap2conn hclk | `consys_update_ap2conn_hclk`: TOPCKGEN 0x10000158 = 0xf (CLR), 0x10000154 = 0x1 (SET), 0x1000000c = 0x40000 (update) | not done (buntOS neither; Linux clock driver/LK state) | **not written**; R0 logs CLK_CFG_20 (0x10000150, assumed base of the SET/CLR pair) [3:0], vendor value 1. Write only if it reads otherwise and a later step fails — separate review |

### 9.4 conninfra wake and IP version (V/mt6897_pos_gen.c:545-583, 2360-2394; soc7_0.c:1123-1170)

Vendor conninfra wakes through **0x180601a0** (WAKEPU_TOP, plain write 1); the WF driver (gen4m, buntOS) through **0x180601a4**
(WAKEPU_WF, RMW bit 0). Both: `udelay(200)`, IP version 0x18011000 == 0x02050400 (11 × 1 ms), PWRCTRL1 0x18001210 bit 16
(10-11 × 0.5 ms). Neither reads the wake bit back; our CI does (reviewer v107), with ≥1 ms per try, so it may stop where the vendor
would not — safe, kept. IP version constant 0x02050400 confirmed (`CONSYS_GEN_CONN_HW_VER`, pos_gen.h:162).

### 9.5 WF MCU (V/soc7_0.c:1201-1560) — listed, not adopted

Same as buntOS: PTA values, CPU reset hold, SLP_CTRL, ON_TOP key 0x5746 / bit 7, HRST_B poll (10 × 0.5 ms), 0x18001444 bits
29/31 (100 × 0.5 ms), 0x184c300c bits 23/21, WFSYS version (gen4m accepts 0x02040100 or **0x02040200 = MT6897**, soc7_0.h:53-54),
BUSHANGCR, debug-ctrl writes, MONFLG mailbox, CPU release, 0x18060b10 == 0x1d1e (1000 × 1 ms).
Port-only claims that contradict buntOS (device-proven), therefore not adopted:
- AP2WF_REMAP_1 = 0x810A0000 then 0x81050000 instead of 0x810F0000 (:1404-1424, from disassembly).
- an extra write 0x185000F4 low byte = 0x80 (:1466-1491).
- ROM-done judged by 0x18060A10 bit 30 instead of 0xB10 == 0x1d1e (:1538-1546) — buntOS saw 0x1d1e on this tablet.
- `soc7_0_McuInit` "has no callers" in the vendor module (:1203-1209), i.e. the vendor may never run this sequence from the host.
These are recorded as fallbacks if ROM does not reach 0x1d1e on XNU.

### 9.6 Order (V/consys_hw.c:313-393 vs ours)

Vendor first power-on: PMIC core rails (+clock buffer, a no-op) → pads → CONN domain + protection (+ap2conn hclk) → poll chip id
→ EMI remap → D-die → SPI master → A-die (abort on fail) → AFE patch → WBG cal → PLL → status update → raise voltage (no-op) →
low power setting → PMIC low-power hand-over (§9.1) → then per radio `consys_hw_wifi_power_ctl` (VCN33 in legacy mode).
Ours: same up to low power setting (S0 has no vendor counterpart in this non-ATF tree; buntOS places it before the rails), then
P2 = VCN33_1, VCN33_2, VANT18 SW-on (buntOS). Differences: the low-power hand-over and RC/HW0 request routing (not adopted), the
ap2conn hclk mux (logged only).
