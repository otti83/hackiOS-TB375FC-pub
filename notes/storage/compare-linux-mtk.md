# UFS on MT6897: what is MediaTek glue and what is generic UFSHCI (comparison study, 2026-11-30)

Read-only desk study. No device and no adb were used.

**Tags**
- **[V]**: verified; the file:line or the URL is given.
- **[I]**: inferred.
- **[C]**: a third party's claim that we have not reproduced.

## Summary

- **Little of the work is specific to MT6897.** The only MediaTek-specific parts of the UFS bring-up are the following.
  - SiP SMC `0xC2000276`. The commands used are 2 (device reset), 8 (reference clock) and 0x200 (MTCMOS). Power control 0x80 and crypto 0x4 are optional.
  - Two vendor registers: bit 7 of `XOUFS_CTRL` (0x140), and `REFCLK_CTRL` (0x144).
  - Four UniPro vendor attributes: 0xD0A8, 0xD0A6, 0xD0A1, 0x155E.
  - Pre-processing when raising the speed: go through HS-G1B FASTAUTO once, and make the sync length at least 0x48.
  - Everything else (HCE, link startup, NOP, fDeviceInit, the transfer list, the PA_* attributes of the power mode change, error handling) is generic UFSHCI/UniPro/JEDEC.
- **Comparison with v14.** The flow and order of the vendor initialization are almost the same as v14. There are four differences from the vendor. None of them was needed for this read, but a practical driver should add them.
  1. **Host reset**: 0x48/0x4c of ufscfg_pdn, bits 0-2.
  2. **SiP notification for the reference clock**: v14 skipped the SiP call when REFCLK was already 3. The vendor sends PRE/POST every time.
  3. **LPM prohibition for VSx**: SiP 0x80, on=1.
  4. **MTCMOS**: the vendor toggles MTCMOS 0 to 1 at every initialization. v14 uses it only as a fallback on failure.
- **MCQ is not used.** LSDBS=0, so the legacy doorbell method (SDB) can be used. Mainline Linux (tb375fc-linux) also always runs with SDB, because there is only one interrupt. MCQ would need the following.
  - 8 SPIs for MCQ;
  - bit 0 of `REG_UFS_MEM_CFG` (0x300);
  - MTK's own queue-operation registers (from 0x2800);
  - and there is also the problem that MCQCAP=0.
- **Interrupt**: the legacy method is GIC SPI 168 (0xa8), that is INTID 200, level High. UniXNU receives it with `armcpu_spi_attach(200, ...)` (the same way as ShengUfs).
- **What the LK log shows.**
  - The device is **UFS 3.1** (wSpecVersion 0x0310).
  - LK raises the link as far as "HSG1 FASTAUTO then HS-G4 Rate B".
  - PA_TACTIVATE=6 and PA_HIBERN8TIME=10 match the settings for Samsung.
  - On the lane count, LK says "1 lane" and billyham07 says "2/2", so they disagree. We need to read 0x1561/0x1581 on the device to confirm.
- **The UFS node of tb375fc-linux** has only compatible, reg and one IRQ. It has no clocks, vcc/vccq or resets. It rides directly on the clocks and power LK left behind (`clk_ignore_unused`). There is no board-specific UFS fix.

---

## 0. Sources (cloned into `third_party/ufs-compare/`, read as data)

| Short name | Path | Revision | Note |
| --- | --- | --- | --- |
| **UPS** | `tb375fc-linux/drivers/ufs/host/ufs-mediatek.{c,h}`, `-sip.h` | u0n0u/tb375fc-linux `a887fcc34` (2026-09-23), shallow | The tree is Linux **7.2.0** mainline plus the MT6895-Mainline branch. The README's commit table lists their own 12 commits, and none of them touches `drivers/ufs` [V `README-tb375fc.md`]. These files are therefore taken as **upstream**. |
| **CORE** | `tb375fc-linux/drivers/ufs/core/ufshcd.c`, `ufs-mcq.c`, `ufshcd-crypto.c`, `include/ufs/*.h` | same | Generic ufshcd. |
| **VND** | `mtk-vendor/drivers/ufs/ufs-mediatek.{c,h}`, `ufs-mediatek-sip.h`, `mtk-vendor/drivers/phy/mediatek/phy-mtk-ufs.c` | mt6897-devs/android_kernel_device_modules_6.1 `12b6f0b` (2026-11-19), sparse | This is the MT6897 vendor glue. Its ufshcd **core** is GKI 6.1 and is not in this repo; `vendor/xiaomi/ufshcd.c` is a Xiaomi copy that MT6897 does not use [I]. |
| **TLX DT** | `tb375fc-linux/arch/arm64/boot/dts/mediatek/mt6897.dtsi:288-306`, `mt6897-lenovo-tb375fc.dts:366-372` | same | |
| **DTS** | `third_party/mt6897/decoded/TB375FC_dtb.dts` (vendor DTB) | — | |
| **LKLOG** | `[UFS]` strings in `logs/stage2b-v14-run1/expdb-0-1M.bin` | — | These are LK's own UFS log lines, repeated across boots. |
| **V14** | `stage2-out/device-tb375fc-17/patches/gen14.py`, `notes/storage/v14-ufs-init.md`, `logs/stage2b-v14-run1/` | — | |

`ufs-compare/` was **not empty** when this study started. `Hackios-mt6833-port`, `ShengUfs` and `UniXNU-tb375fc` were already there, created in the same minute, probably by another agent. They were left untouched. `ShengUfs` (`02a67a7`) and `UniXNU-tb375fc` (`cc4da0e`) are quoted below where they help.

### Facts about our unit used throughout

| Fact | Value | Source |
| --- | --- | --- |
| IP version | `REG_UFS_MTK_IP_VER` (0x2240) = `0x01440000`; normalized to **`0x10440000` = `IP_VER_MT6897`** | [V] v14 log `MTK IP_VER/UECPA a=0x1440000`; VND `ufs-mediatek.c:1232-1245`, `.h:354`; UPS `:907, :911-927`, `.h:216` |
| CAP = `0x55c7051f` | NUTRS 32, NUTMRS 8, NORTT 6, EHSLUTRD 1, AutoH8 1, 64AS 1, UICDMETMS 1, **CS (crypto) 1, LSDBS 0 (legacy doorbell supported), MCQS 1** | [V] bit masks `include/ufs/ufshci.h:70-83`; meaning of LSDBS: CORE `ufshcd.c:2525-2531` |
| VER | 0x400, so UFSHCI 4.0 | given |
| Device | **UFS 3.10**, LUN 0 and 1 = 1024 × 4 KiB, LUN 2 = 31,240,192 × 4 KiB | [V] LKLOG `UFS version 3.10`, `get lu size: lun=…` |
| LK link | `Power mode change to HSG1 FASTAUTO: ret=0`, then `HS-G4-2, 1 lane`, `TX/RX HS-G4, setting is 5` | [V] LKLOG. "1 lane" conflicts with billyham07's "pwrmode 0x11 gear 4 lanes 2/2" [C `UniXNU-tb375fc/package/Tb375fcDiag.c:272-274`]. **Read PA_CONNECTEDTX/RXDATALANES (0x1561/0x1581) on the device.** |
| LK UniPro | `unipro info: local=6` (PA_LOCALVERINFO 6 = UniPro 1.8); `pa_tactivate=0x6`, `pa_h8time=0xa`, `granularity=0x6`; peer TACTIVATE 0x7, H8TIME 0x2 | [V] LKLOG. 6 and 10 are exactly the values of the vendor **Samsung** quirk (VND `:2967-2969`), so the device is probably Samsung [I]. |
| LK end state | `notify power-off success`; the controller is found with HCE=0 | [V] LKLOG; v13/v14 |

---

## 1. The MediaTek host flow, hook by hook

### 1.0 Order of calls in a Linux probe

Generic ufshcd calls the MediaTek hooks in this order (CORE `ufshcd.c:11059-11290`):

1. `ufshcd_hba_init`: vregs → clocks → `vops->init` (= `ufs_mtk_init`).
2. Read CAP and MCQCAP, then allocate memory. **IE=0, IS cleared.**
3. `vops->device_reset`.
4. `ufshcd_hba_enable`: `hce_enable_notify` PRE → HCE=1 → wait → `hce_enable_notify` POST.
5. Default AHIT.
6. `ufshcd_add_scsi_host`, where MCQ is tried.
7. `ufshcd_link_startup`: `link_startup_notify` PRE → DME_LINKSTARTUP → POST → make operational.
8. MCQ configuration.
9. NOP → fDeviceInit → device params (descriptors) → `apply_dev_quirks` / `fixup_dev_quirks` → `pwr_change_notify` PRE → PA_PWRMODE → POST.
10. ICC level, WriteBooster, EE control, AHIT.

Source lines for these steps: [V] `:11202-11207`, `:11219`, `:11224`, `:11237`, `:11241`, `:11261`, `:11266`; `ufshcd_device_params_init` `:9104`, `ufshcd_post_device_init` `:9298-9337`, `ufshcd_probe_hba` `:9403-9445`.

### 1.1 SiP interface

One SMC function carries every UFS SiP call.
- **Function ID:** `MTK_SIP_UFS_CONTROL = MTK_SIP_SMC_CMD(0x276)` = **`0xC2000276`** (SMC64, fast call).
- **Arguments:** x1 = command, x2.. = arguments.
- **Return:** a0 is the status (0 = OK); a1 is the value for the GET commands.

Source: [V] VND `ufs-mediatek-sip.h:14-24, 57-62, 68-96`; UPS `ufs-mediatek-sip.h:14-23`; `mtk_sip_svc.h:16-22`.

| x1 | Name | Arguments | Called from | Needed on MT6897 | v14 |
| --- | --- | --- | --- | --- | --- |
| 0x1 | VA09_PWR_CTRL | on | `mphy_power_on`, only with `mediatek,ufs-support-va09` | **No** (DT has no such flag) [V DTS] | — |
| **0x2** | DEVICE_RESET | 0 = RST_n low, 1 = high | `device_reset` | **Yes** | **Done** (0, 15 µs, 1, 15 ms) |
| 0x4 | CRYPTO_CTRL | 1 | `hce_enable_notify` PRE, when `UFSHCD_CAP_CRYPTO` | Only if inline crypto (UTRD CE=1) is used [I] | Not done (CE=0) |
| **0x8** | REF_CLK_NOTIFICATION | on, stage (0 = PRE, 1 = POST) | `setup_ref_clk` | **Yes** | **Partly**: skipped when REFCLK already read 3 (this happened on the device: `refclk already on`) |
| 0x20 | SRAM_PWR_CTRL | on | `suspend` / `resume` only | Only for suspend | — |
| 0x40 | GET_VCC_NUM | → a1 | `vreg_fix_vcc`, only with `mediatek,ufs-vcc-by-num` | No [V DTS] | — |
| **0x80** | DEVICE_PWR_CTRL ("VSx" LPM) | on, wspecversion | `probe` end (`dev_vreg_set_lpm(false)`), `resume`, `suspend` | **Recommended** (see 1.8) [I] | **Missing** |
| 0x100 | MPHY_CTRL | 0 = BACKUP, 1 = RESTORE | only if an `mphy_rst` reset exists | No: VND comments `mphy_rst` out; the DT has no `mphy_rst` [V VND `:421-424`, DTS reset-names] | — |
| **0x200** | MTCMOS_CTRL | 0 = restore/off, 1 = on | `init`, when `mediatek,ufs-rtff-mtcmos` (our DT has it) | **Yes, per vendor** | **Fallback only** |
| 0x400 | GET_MCQ_EN | → a1 = MCQ allowed | VND `init_host_caps` only; not in upstream | Only for MCQ | — |

### 1.2 Registers used by the MediaTek glue (UFSHCI base 0x112b0000)

Sources: [V] VND `ufs-mediatek.h:31-66, 85-95`; UPS `ufs-mediatek.h:17-50`.

| Offset | Name | Use |
| --- | --- | --- |
| 0x140 | XOUFS_CTRL | bit7 "CLK_CG early, bypass abnormal ERR_CHK" (hce PRE). bit8 = wait for UniPro resetCnf (cleared before the UniPro LPM). Our boot value is 0x102; 0x182 after v14 set bit7 [V log]. |
| 0x144 | REFCLK_CTRL | bit0 REQ, bit1 ACK. Wait until ACK == REQ (3 ms timeout), then wait 32 µs. |
| 0x14C | MMIO_OTSD_CTRL | upstream only, unused here |
| 0x160 | MMIO_OPT_CTRL_0 | bit0 EHS_EN, bit1 PFM_IMPV, **bit2 MCQ_MULTI_INTR_EN, bit3 MCQ_CMB_INTR_EN, bit4 MCQ_AH8**, bit5 MON_EN, bit25 MRTT_EN (≥ MT6991), bit28 RDN_PFM_IMPV_DIS. DDR_EN field `0x7FFF<<8` = 0x453000 only for IP ≥ MT6989. Our value is **0x40** (bits 2/3 = 0, so no MCQ interrupt routing) [V log; I meaning of bit 6]. |
| 0x2100 | EXTREG | debug dump only |
| 0x2200 | MPHYCTRL | dump only; ours = 0x7 |
| 0x2240 | MTK_IP_VER | see the facts table |
| 0x22C0/0x22C8, 0x22D0-DC | DEBUG_SEL / PROBE / DEBUG_SEL_B0-3 | Link state probe. For IP ≥ 0x36: write 0x820820, 0, 0x55555555, 0xaaaaaaaa, 0xffffffff to SEL/B0-B3, then **PROBE[31:28]** = link state (0 disabled, 1 down, **2 up, 3 hibern8**, 4 lost, 5 cfg) and **PROBE[4:0]** = HCE/HIB state machine. Used to wait for hibern8 entry or exit. [V VND `:589-668`, `.h:100-128`] |
| 0x22AC-0x2304 | REJECT_MON, AH8E/AH8X_MON, SQ_DBR_DBG, ACT_STS | dump only |
| 0x2800 / 0x2814 / 0x281C / 0x2824, stride 0x30 | MTK SQD / SQIS / CQD / CQIS | **MCQ** operation and runtime registers (`op_runtime_config`) |
| 0x300 | MEM_CFG (UFSHCI 4.0) | bit0 MCQ_MODE_SELECT, bit1 ESI_ENABLE |
| 0x380 | MCQ_CFG | MAC field [16:8] |

UniPro vendor attributes:

| Attribute | Name | Value |
| --- | --- | --- |
| 0xD0A1 | VS_DEBUGCLOCKENABLE | bit5 TX_SYMBOL_CLK_REQ_FORCE |
| 0xD0A6 | VS_SAVEPOWERCONTROL | bit0 RX_SYM_CG_EN, bit2 SYS_CG_EN, bit3 TX_CG_EN, bit6 "deep stall" |
| 0xD0A8 | VS_UNIPROPOWERDOWNCONTROL | 1 = UniPro LPM |
| 0xD09E | VS_DEBUGOMC | used only for IP == MT6989 (bit4) and ≥ MT6899 (bit8), so **not for MT6897** |

Source: [V] VND `.h:94-145`; UPS `:1582-1605`; `unipro.h:234`.

Syscons (from the DT; the CG offsets are [I]):

- **ufscfg_pdn 0x112bb000.** A `ti,syscon-reset` with flags `0x1c` = STATUS_NONE | ASSERT_SET | DEASSERT_SET.
  - **Assert** by writing 1 to **0x112bb048**, **deassert** by writing 1 to **0x112bb04c**.
  - Bit 0 = `unipro_rst`, bit 1 = `crypto_rst`, bit 2 = `hci_rst`.
  - Source: [V] DTS reset-controller under `syscon@112bb000`; `include/dt-bindings/reset/ti-syscon.h`.
- **ufscfg_ao 0x112b8000.** One reset at 0x48/0x4c bit 8 (phandle 0x1fb). No ufshci reference uses it; it is probably an M-PHY reset [I].
- **Clock gates.**
  - ufscfg_ao clocks 0-3 = `unipro_tx_sym`, `unipro_rx_sym0`, `unipro_rx_sym1`, `unipro_sysclk`.
  - ufscfg_pdn clocks 0-1 = `ufshci_ufs`, `ufshci_aes` [V DTS clock-names].
  - The MT6897 clock driver is not public. The mainline **MT8196** `ufs_ao` analog has its CG at set 0x8 / clr 0xc / sta 0x4, bits 0-3 for the UniPro clocks, and the ufshci_ufs/aes gates in a separate bank at 0x108/0x10c/0x104 bits 0/1 [V `drivers/clk/mediatek/clk-mt8196-ufs_ao.c:19-62`].
  - On our unit, words 0x00-0x1c of both syscons read **0** [V v14 log]. That is consistent with "status 0 = not gated" [I].

### 1.3 `init` (`ufs_mtk_init`)

Sources: [V] VND `:1885-2024`; UPS `:1216-1318`.

1. **Parse DT caps** (VND `:868-926`; UPS `:690-723`). Our flags give:
   - `PMC_VIA_FASTAUTO`, `TX_SKEW_FIX`, `RTFF_MTCMOS`, `MCQ_BROKEN_RTC`;
   - `qos` (VND only);
   - `mphy-debug` (VND debug builds only).

   The two trees then differ:
   - **VND** also issues SiP `GET_MCQ_EN` (0x400). If a1 == 0, it sets `DISABLE_MCQ`.
   - **Upstream** has no SiP query, and it sets `UFSHCD_QUIRK_BROKEN_LSDBS_CAP` when MCQ is disabled (UPS `:1286-1287`).
2. **`init_mcq_irq`** (VND `:1581-1613`; UPS `:1172-1204`): the platform IRQ indices 1..8 become the MCQ IRQs. With only one IRQ (the tb375fc-linux DT), `mcq_nr_intr` = 0, and MCQ later fails.
3. **`bind_mphy`.** For the PHY at 0x112a0000 with `mphy-ver = 1`, `phy_power_on/off` returns at once; the PHY registers (0x8C, 0xA09C, 0xA0AC, 0xB044) are written only for version 0 [V VND `phy-mtk-ufs.c:152-178, 255-260`]. **No M-PHY access is needed on MT6897.** v14 agrees.
4. **`init_reset`** looks up `hci_rst`, `unipro_rst` and `crypto_rst`; upstream also looks up `mphy_rst`, which our DT does not have.
5. **Capability flags:**
   - caps |= RPM_AUTOSUSPEND, CLK_GATING, **CRYPTO**, WB_EN, CLK_SCALING;
   - quirks |= `SKIP_MANUAL_WB_FLUSH_CTRL`, **`MCQ_BROKEN_INTR`**, `MCQ_BROKEN_RTC`.
6. Read IP_VER, then `init_clocks`: `ufs_sel` / `ufs_fde` with min/max parents for scaling; `dvfsrc-vcore` ≥ `clk-scale-up-vcore-min` (0x9eb10 = 650 mV).
7. **`mphy_power_on(true)`**: a no-op here (va09 absent, PHY version 1).
8. **`rtff-mtcmos`: SiP MTCMOS_CTRL(0), then MTCMOS_CTRL(1).** This is unconditional at every init (VND `:1977-1983`; UPS `:1300-1306`). **v14 only does it as a fallback after 3 failed link startups.**
9. **`setup_clocks(true, POST)`** turns the reference clock on (1.4).

### 1.4 `setup_clocks`

Sources: [V] VND `:975-1029`, `:517-572`; UPS `:794-842`, `:340-395`, `:730-745`.

**On, POST_CHANGE:**
1. `phy_power_on` (no-op).
2. **`setup_ref_clk(on)`**:
   - SiP(0x8, 1, PRE);
   - write `REFCLK_CTRL` = 1;
   - poll until `(v & 2) >> 1 == (v & 1)`, for 3 ms;
   - wait 32 µs (`REFCLK_DEFAULT_WAIT_US`);
   - SiP(0x8, 1, POST).
3. On timeout it sends SiP(0x8, 0, POST), "assume clock off".
4. Then boost crypt (not configured here), pm_qos, and enabling the MCQ IRQs.

**Off, PRE_CHANGE:** this happens only when the link is off or in hibern8, after polling the PROBE register for link state 3 for 15 ms. It reverses the steps:
1. wait the vendor gating time (Samsung 1 µs, Hynix 30, Toshiba 100, otherwise 32);
2. `REFCLK_CTRL` = 0;
3. ACK;
4. SiP(0x8, 0, POST).

**v14 versus the vendor.** v14 writes REQ and sends SiP PRE/POST only when REFCLK != 3. On our unit REFCLK was already 3 (LK's request), so **no SiP notification was sent**. The vendor tracks `ref_clk_enabled` per driver instance, which starts false, so a fresh vendor driver **always sends PRE/POST once** [V VND `:524-527`]. The ATF side of the notify "releases the resource" on failure (comment at VND `:551-556`). This suggests the notify also holds an SPM or 26 MHz resource vote [I]. **Recommendation: always do the full PRE → REQ → ACK → POST sequence once, even if REFCLK reads 3.**

### 1.5 `hce_enable_notify`

Sources: [V] VND `:427-477`; UPS `:251-300`. The generic side is CORE `ufshcd_hba_execute_hce` `:5067-5113`.

PRE_CHANGE does the following, in order:
1. If UniPro is not in LPM: `hba_enable_delay_us` = 600 and **`ufs_mtk_host_reset`** (VND `:377-397`):
   - assert `hci_rst`, `crypto_rst`, `unipro_rst` (0x112bb048 bits 2, 1, 0);
   - wait 100-110 µs;
   - deassert `unipro_rst`, `crypto_rst`, `hci_rst` (0x112bb04c bits 0, 1, 2).

   If UniPro is in LPM, the delay is 0 and there is no reset.
2. If CAP_CRYPTO: **SiP CRYPTO_CTRL(0x4, 1)**. If it fails, crypto is dropped.
3. If `DISABLE_AH8` (not our DT): AHIT = 0.
4. **`XOUFS_CTRL` |= 0x80.**
5. If IP ≥ MT6989: DDR_EN. Upstream also has MRTT/RDN for ≥ MT6991. **MT6897 needs none of these.**

Generic HCE then runs:
1. HCE=1 (plus `CRYPTO_GENERAL_ENABLE` bit1 when crypto is on; CORE `:1000-1006`);
2. wait 600 µs;
3. poll HCE==1 every 1 ms, up to 50 tries;
4. up to 3 retries, each preceded by `hba_stop`;
5. then IE |= `UFSHCD_UIC_MASK`.

POST_CHANGE has no MediaTek code.

**v14 versus the vendor:**
- **Same:** HCE=0 if set, XOUFS bit7, HCE=1, 1 ms (vendor 600 µs), poll.
- **Missing:** the host reset (ufscfg_pdn).

v14 worked without the host reset because LK leaves the blocks out of reset. The reset matters for re-initialization after errors or after our own HCE=0, so the full driver should do it [I].

### 1.6 `link_startup_notify`

Sources: [V] VND `:2235-2304`; UPS `:1552-1629`. The generic side is CORE `ufshcd_link_startup` `:5244-5327`.

**PRE_CHANGE (`pre_link`):**
1. `get_controller_version`: DME_GET PA_LOCALVERINFO (0x15A9). If ≥ UniPro 1.8 (our value is 6 [V LKLOG]), `hw_ver.major` = 3, and the HCI version is forced to ≥ 3.0.
2. DME_SET 0xD0A8 = 0 (UniPro not LPM).
3. DME_SET **PA_LOCAL_TX_LCC_ENABLE** (0x155E) = 0 (`ufshcd_disable_host_tx_lcc`).
4. 0xD0A6 &= ~bit6 (disable deep stall).
5. For MT6989 only: 0xD09E |= 0x10.

**Generic part:** DME_LINKSTARTUP (UIC 0x16), up to 3 retries, re-HCE between tries; HCS.DP must be 1. At probe the device is marked active first (`:11254`), so the "second link startup" path (`:5254-5256`) is **not** taken.

**POST_CHANGE (`post_link`):**
1. For IP ≥ MT6899 only: 0xD09E |= 0x100.
2. **`cfg_unipro_cg(true)`:** 0xD0A6 |= bits 0, 2, 3, and 0xD0A1 &= ~bit5.

Generic then:
1. reads **UECPA (0x38) once to clear the LINERESET** seen during link startup (`:5320-5321`);
2. runs `make_hba_operational` (`:4998-5035`):
   - IE = `UFSHCD_ENABLE_INTRS` (UTRCS | UTMRCS | UE | fatal);
   - interrupt aggregation;
   - UTRLBA/BAU and UTMRLBA/BAU;
   - check HCS UTRLRDY|UTMRLRDY|UCRDY;
   - UTMRLRSR=1, then UTRLRSR=1.

**v14:** identical, including the UECPA read. v14 logs UECPA after post-link, and it read `0x80000010` = the PA generic error (LINERESET) bit, which ufshcd expects and discards [V v14 log; CORE `:5320`]. v14 does not program the u-boot PA_SCRAMBLING; MediaTek Linux does not either. v14 keeps IE=0 and UTRIACR=0 (polled).

### 1.7 `pwr_change_notify` (with `negotiate_pwr_mode` upstream)

Sources: [V] VND `:2026-2210`; UPS `:1320-1530`. Generic: CORE `:4696-4766`, `:4787-4935`.

**Negotiation.** The host cap is HS-G5 for RX and TX. If the device max is SLOW, the mode is PWM. Generic `ufshcd_get_max_pwr_mode`:
- lanes from PA_CONNECTEDRX/TXDATALANES (0x1581/0x1561), which must be equal and non-zero;
- gear from local PA_MAXRXHSGEAR (0x1587) and **peer** PA_MAXRXHSGEAR;
- mode FAST (not FASTAUTO, since the quirk is not set);
- `hs_rate` = **Rate B**.

A UFS 3.1 device reports a maximum of G4, so the result is **HS-G4B FAST, n lanes** [I from LKLOG].

**PRE_CHANGE:**
1. **Upstream only:** if auto-hibern8 is supported, save AHIT, write AHIT=0, wait for the PROBE state machine to leave H8 (5 ms) and the link state to be UP (100 ms). On failure it forces error recovery (`:1478-1503, 1514-1517`).
2. **`pmc_via_fastauto`.** This step runs only if `ufs-pmc-via-fastauto` is set, `hs_rate` changes (PWM→HS does), and neither side requests SLOW with gear < 4:
   1. **Sync length:** for PA_TXHSG1..G5SYNCLENGTH (0x1552, 0x1554, 0x1556, 0x15D0, 0x15D6), if the local value is < 0x48, DME_SET it to 0x48; if the **peer** value is < 0x48, **DME_PEER_SET** it to 0x48.
   2. DME_SET PA_TXTERMINATION (0x1569) = 1, PA_TXGEAR (0x1568) = 1, PA_RXTERMINATION (0x1584) = 1, PA_RXGEAR (0x1583) = 1.
   3. PA_ACTIVETX/RXDATALANES (0x1560/0x1580) = lanes, PA_HSSERIES (0x156A) = rate (B = 2), PA_TXHSADAPTTYPE (0x15D4) = 3 (NO_ADAPT).
   4. PA_PWRMODEUSERDATA0..5 (0x15B0..0x15B5) = 8191, 65535, 32767, 8191, 65535, 32767; DME_Local FC0/TC0/AFC0 (0xD041..0xD043) = 8191, 65535, 32767.
   5. **PA_PWRMODE (0x1571) = 0x44** (FASTAUTO RX and TX), using `ufshcd_uic_change_pwr_mode`: wait for IS.UPMS, then HCS.UPMCRS == 1 (PWR_LOCAL). This step is the "HSG1B FASTAUTO" of LK's log.
3. **Adapt:** if the target mode is FAST or FASTAUTO and `hw_ver.major` ≥ 3, PA_TXHSADAPTTYPE = **PA_INITIAL_ADAPT (1)** for G ≥ 4; otherwise NO_ADAPT (3) (`ufshcd_dme_configure_adapt`, CORE `:4172-4184`).

**Generic change (`ufshcd_dme_change_power_mode`):**
1. PA_RXGEAR=4, ACTIVERX=n, RXTERM=1;
2. PA_TXGEAR=4, ACTIVETX=n, TXTERM=1;
3. PA_HSSERIES=2;
4. user data and timeouts as above;
5. **PA_PWRMODE = 0x11** (FAST/FAST).

Kernel 7.2's TX equalization (`ufs-txeq.c`) applies only to HS-G6 [V `ufs-txeq.c:34, 1288-1292`] and is irrelevant here.

**POST_CHANGE:** upstream restores AHIT; VND does nothing.

**v14:** stays in PWM-G1 by design. billyham07's `power_mode_hs` already implements this exact sequence [V `UniXNU-tb375fc/package/Tb375fcDiag.c:304-327`], so it is a ready reference.

### 1.8 `device_reset`, `apply_dev_quirks`, `fixup_dev_quirks`, and the vreg LPM

**`device_reset`** [V VND `:2306-2337`; UPS `:1631-1657`]:
1. SiP(0x2, 0);
2. **`ufshcd_hba_stop`** (HCE=0, wait);
3. 10-15 µs;
4. SiP(0x2, 1);
5. 10-15 ms.

v14 does the same; HCE is already 0 on entry.

**`apply_dev_quirks`** runs from `ufshcd_tune_unipro_params` after the descriptors are read, before the gear change [V CORE `:8976-8991`; VND `:2950-2997`; UPS `:1915-1958`]:
- **Samsung:** DME_SET PA_TACTIVATE (0x15A8) = 6, PA_HIBERN8TIME (0x15A7) = 10.
- **Micron**, only with `tx-skew-fix` and listed models: PA_TACTIVATE = 8.
- The ref-clock gating wait per vendor.
- Under MCQ: `mcq_config_cqid`.

Our LK log shows 6 and 10, so LK applies the same values [V LKLOG].

**`fixup_dev_quirks`** [V VND `:2999-3031`; UPS `:1960-1988`]:
- The generic fixups add `DELAY_BEFORE/AFTER_LPM` for every device.
- `broken-vcc` handling (not our DT).
- `vreg_fix_vcc`: only for vcc-by-num/ver, so not ours.
- **`vreg_fix_vccqx`:** for wspecversion ≥ 3.0, VCCQ is always on and VCCQ2 is released.
- **`fix_ahit`:** AHIT = Samsung 3.5 ms, Micron 2 ms, otherwise 1 ms. In register terms, Samsung 3500 µs is timer 350, scale 1, so **AHIT = 0x0000055E** [I arithmetic].
- **`fix_clock_scaling`:** for a device older than 4.0 (**ours is 3.1**), clock scaling is turned off and `ufs_sel` is parked on its **min** parent.

**VSx LPM.** At the end of probe, and on resume, the vendor calls `ufs_mtk_dev_vreg_set_lpm(false)`, which sends **SiP DEVICE_PWR_CTRL(0x80, on=1, wspecversion)**. The comment reads: "the default power setting of VSx (the upper layer of VCCQ/VCCQ2) is HWLP, we need to prevent VCCQ/VCCQ2 from entering LPM" [V VND `:2721-2763, 3561-3566`; UPS `:2426-2432`]. **v14 does not do this.** It did not matter for an 84 ms run, but VCCQ in hardware low-power mode during a deeper SoC idle state is a plausible source of later link errors [I]. Add it to the full driver.

### 1.9 `setup_xfer_req`, `hibern8_notify`, `event_notify`

- **`setup_xfer_req`:** not implemented by either MediaTek driver [V vops tables VND `:3441-3470`, UPS `:2323-2348`]. Nothing to do per command.
- **`hibern8_notify`:** VND only, and only in `CONFIG_MTK_UFS_DEBUG_BUILD` (M-PHY trace) [V VND `:3423-3427`]. Upstream has none. Not needed.
- **`event_notify`** [V VND `:3033-3102`; UPS `:1990-2016`]: logging and register dumps. Two vendor additions matter for a driver:
  1. A **PA error whose code bits == 0x3** (lanes 0 and 1) gives "force reset", disables the error interrupts, and runs the error handler after 1 s.
  2. A **controller or bus fatal error** disables the error interrupts until error handling.

  For our driver this means **any UECPA lane error or fatal IS bit → full reset and restore** [I].

### 1.10 Suspend and resume, for completeness

Not needed for a first driver.

- **Hibern8 entry:** `link_set_lpm` clears XOUFS bit8 and sets 0xD0A8=1. Then the M-PHY is powered off, the device is reset low if the link is off, and SiP SRAM_PWR_CTRL(0) is sent.
- **Resume:** SiP SRAM(1); then `link_set_hpm`, which re-runs HCE, sets 0xD0A8=0, sends DME_HIBERN8_EXIT, waits for PROBE link state UP, and makes the controller operational (or reconfigures MCQ).
- **On failure:** `ufshcd_link_recovery`.

Source: [V] VND `:2635-2873`; UPS `:1659-1900`.

### 1.11 MCQ configuration (MediaTek side)

Sources: [V] VND `:3295-3420`; UPS `:2186-2306`; generic CORE `:9219-9272, 10983-11006`; MCQ `ufs-mcq.c:96-104, 168-222, 373-507`.

- **`get_hba_mac`:** −EPERM if `DISABLE_MCQ`, otherwise 64.
- **`op_runtime_config`:** operation and runtime registers at **fixed MediaTek offsets** SQD 0x2800, SQIS 0x2814, CQD 0x281C, CQIS 0x2824, stride 0x30.
- **`mcq_config_resource`:** −EINVAL when there are no MCQ IRQs. Otherwise the queue configuration base = `mmio + MCQCAP.QCFGPTR × 0x200`.
- **`config_esi`** = `config_mcq(irq)`:
  1. clear MMIO_OPT bits 2/3;
  2. request the 8 SPI handlers, which read and clear CQIS and poll the CQ;
  3. set MMIO_OPT **MCQ_AH8** (bit4) and **MCQ_MULTI_INTR_EN** (bit2).
- **Generic:**
  1. MEM_CFG bit0 = 1;
  2. per queue: SQ/CQ base, DAO/ISAO, CQIE, CQATTR/SQATTR enable|size|CQID;
  3. MCQ_CFG MAC = nutrs−1.

  Two quirks change this. `MCQ_BROKEN_INTR` keeps the CQ event out of the legacy IE. `MCQ_BROKEN_RTC` stops the per-SQ RTC stop/start, so aborts cannot clean up an SQ (`ufs-mcq.c:515, 534, 565, 647`).

### 1.12 Crypto (ufshci_aes)

Sources: [V] VND `:326-336, 441-442`; CORE `ufshcd-crypto.c:104-170`; `ufshci.h:59, 236`.

- **CAP.CS = 1.** Generic code reads CCAP (0x100) and the CFGPTR keyslot array, then programs keyslots.
- **HCE write:** `CRYPTO_GENERAL_ENABLE` (bit1 of 0x34) goes into the same write as HCE.
- **MediaTek adds only** SiP CRYPTO_CTRL(1) before HCE, plus the `crypto_rst` reset and the `ufshci_aes` gate. Boost-crypt (vcore and clock) is not configured in our DT.
- **With UTRD CE=0** (v14, billyham07, ShengUfs) no crypto setup is needed. Data is returned as stored [I, UFSHCI spec].

---

## 2. What generic ufshcd does that a minimal XNU driver needs

| Area | Generic behaviour (CORE) | Needed for us? |
| --- | --- | --- |
| **Power mode HS-G4** | §1.7. UIC DME_SET of the PA_* list, then PA_PWRMODE; wait IS.UPMS (bit4) and HCS.UPMCRS[10:8]==1. On failure, the error handler restores the power mode or resets (`:7020-7032`). | **Yes**, for speed (PWM-G1 is ~0.45 MB/s [C]). Use the two-step FASTAUTO 0x44 → FAST 0x11 sequence with sync length 0x48, INITIAL_ADAPT and the Samsung TACTIVATE/H8TIME quirk. Do the quirk before the gear change. |
| **Auto-hibern8** | AHIT (0x18) is written after probe (`ufshcd_configure_auto_hibern8` `:4648-4654`). The default is 150 ms (`:11236-11238`); MediaTek uses 3.5/2/1 ms. The hardware enters H8 when idle and exits on doorbell. AH8 errors (IS bits 5/6 with UPMCRS) give "link broken", then a reset (`:7207-7215`). | **Optional.** Keep **AHIT=0** at first. Enable it later for power, with 0x55E and the UHES/UHXS error checks. Clear AHIT before any manual DME power change (upstream PRE step). |
| **Interrupt aggregation** | `UTRIACR` (0x4C) = EN \| PARAM_WRITE \| CNT = nutrs−1 \| TO = 2 (80 µs) (`:950-980, 5007-5010`). Reset on every completion IRQ (`:6028-6031`). Commands without aggregation set the UTRD I bit. | **No.** Polled, or one IRQ per command with the UTRD Interrupt bit and UTRIACR=0. ShengUfs uses IE bit0 only plus the UTRD I bit [V `ShengUfs/NativeUfs.cpp:1007-1011`]. |
| **Task management list** | UTMRL 8 slots, UTMRLDBR (0x78), clear 0x7C, run-stop 0x80. Used for ABORT TASK and LU RESET on SCSI timeouts (`:7429-7520`). | **The list must exist and be started**, because HCS readiness and RSR expect it; v14 does this with a zeroed list. Issuing TMs is optional: a timeout can go straight to a full reset. |
| **Doorbell and queue depth** | SDB: 32 slots (CAP[4:0]+1); 1 tag reserved for device commands (`UFSHCD_NUM_RESERVED`). Ring UTRLDBR (0x58) with 1<<slot. Completion = doorbell bit cleared, then check the UTRD OCS. Clear a slot with UTRLCLR (0x5C), writing 0 to that bit. | **Yes.** Begin with 1 slot (v14), then N slots with a per-slot UCD. The DMA is non-coherent: clean the UTRD/UCD/PRDT before ringing; invalidate the response and data after. |
| **UIC error handling** | IS.UE (bit2) → read UECPA/UECDL/UECN/UECT/UECDME (0x38-0x48). A PA generic error (LINERESET) during a DME_SET is ignored; otherwise only a power mode restore is needed. DL PA_INIT, NAC or TCx replay, a fatal IS (bits 11/12/16/17/18, link lost 7) or AH8 errors → **`ufshcd_reset_and_restore`**: device reset → hba_stop → HCE → link startup → NOP → fDeviceInit → power mode, up to 5 tries (`:6877-7058, 7084-7230, 8121-8200`). MediaTek's `event_notify` forces the reset for PA lane errors (§1.9). | **Yes, simplified.** On any UE with non-generic codes, any fatal IS bit, or an OCS/timeout: run a full re-init. That needs the MediaTek pieces again: host reset, the refclk check, SiP device reset, HCE with XOUFS bit7, pre/post link DME, the gear sequence. v14 already holds most of this code. |
| **Device init** | NOP OUT/IN (10 tries, 50 ms); fDeviceInit set and poll (1.5 s); then geometry and device descriptors; bRefClkFreq (skipped, because the MediaTek DT has no `ref_clk` clock, so INVAL); bActiveICCLevel (a **write**); timestamp only for ≥ 4.0. | NOP + fDeviceInit: **yes** (v14 does both). Descriptors: read the device descriptor for `wManufacturerID` (quirks) and `wSpecVersion`. **Skip** the ICC write at first; LK set it [I]. |
| **WriteBooster, RPMB, BKOPS, EE, HPB** | `ufshcd_configure_wb`, `ufs_rpmb_probe`, the exception event handler. | **Skip.** LK already handles RPMB/SWP (`ufshcd_swp_conf_block_write_prepare` in LKLOG). The device has no RPMB key [V LKLOG `iSE RPMB key not programmed`]. |
| **Clock gating, scaling, DVFS** | gate ref clock and M-PHY when in H8; devfreq; vcore. | **Skip.** Leave LK's clocks. Never gate. |

### Legacy doorbell or MCQ?

**Run legacy single-doorbell (SDB) mode.** The reasons:

1. **CAP.LSDBS = 0**: legacy mode is supported. **MCQ is optional** [V CAP; CORE `:2525-2531, 11001-11006`].
2. **MCQCAP reads 0.** QCFGPTR=0 would place the queue configuration over the UFSHCI core registers, and MAXQ=0 means one queue. Either MCQ is gated by firmware (SiP GET_MCQ_EN) or MCQCAP is only valid in another state [I]. **Cheap check:** read MCQCAP (0x04) again after HCE=1.
3. **Mainline on this board never runs MCQ.** Its DT has one IRQ, so `mcq_config_resource` returns −EINVAL, and `ufshcd_add_scsi_host` falls back to SDB [V UPS `:2216-2228`; CORE `:10990-10999`; TLX DT `:302`].
4. **Every working XNU transport is SDB**: v14, billyham07, ShengUfs.
5. **MCQ would need all of the following:**
   - SiP GET_MCQ_EN == 1;
   - eight SPI handlers (SPI 0xb1-0xb8 = INTID 209-216) or polling;
   - MMIO_OPT bits 2 and 4;
   - MEM_CFG bit0;
   - the MediaTek fixed operation and runtime offsets at 0x2800;
   - a sane MCQCAP;
   - SQ/CQ rings;
   - MCQ_CFG.MAC;
   - and no SQ cleanup (`MCQ_BROKEN_RTC`).

   That is no gain for one boot disk.

**Android itself** passes `ufshcd_core.poll_queues=0` on the command line [V LKLOG cmdline string]. That is a GKI MCQ parameter, so Android probably runs MCQ [I]. It does not matter here: whatever MCQ state Android leaves is cleared by LK's power-off and by our HCE cycle. v14 checks MEM_CFG bit0 == 0 [V `gen14.py:557-558`].

---

## 3. Interrupts

- **Legacy and SDB path: the first `interrupts` entry, `<0 0xa8 4 0>`**: GIC **SPI 168, level-high**, which is **GIC INTID 200** [V DTS ufshci node; TLX DT `:302` "GIC_SPI 168 IRQ_TYPE_LEVEL_HIGH"].
  - MediaTek does nothing to it except set its affinity to CPU3 [V VND `:3553-3554`]. The upstream probe does not even do that.
  - Generic code uses it for UIC completion, UTRCS, UTMRCS, UE and fatal errors.
  - The MCQ entries (SPI 0xb1-0xb8) are unused in SDB mode; MMIO_OPT bits 2/3 are 0 on our unit [V log 0x40].
- **What XNU needs.** UniXNU's GIC is driven by the **ArmCpu** kext. ShengUfs attaches its UFS IRQ through `armcpu_spi_attach(intid = SPI + 32, level, handler, …)` (weak import) and leaves IE bit0 (UTRCS) on [V `ShengUfs/NativeUfs.cpp:1017-1019`]. For us that is `armcpu_spi_attach(200, …)`.
  - Our ADT source `soc/mt6897/dts/mt6897.dtsi` uses the standard 3-cell GIC binding, `#interrupt-cells = <3>` [V `device-tb375fc-17/soc/mt6897/dts/mt6897.dtsi:115-123`]. A UFS node there would read `interrupts = <0 168 4>`. No ADT interrupt property is needed when the driver calls ArmCpu directly [I].
  - Confirm that our xnu-10063 build exports `armcpu_spi_attach` [I, not checked].
- **Recommendation.** Stay polled until block I/O works, as v14 does. Then add IE = UTRCS (and UE plus fatal for errors) on INTID 200, with a polling fallback for bring-up and panic.

---

## 4. tb375fc-linux specifics (what this board needed in mainline)

Source: [V] TLX DT `mt6897.dtsi:288-306`, `mt6897-lenovo-tb375fc.dts:23-33, 366-372`; `README-tb375fc.md`; `arch/arm64/configs/defconfig:1299-1305`.

- **The UFS node is minimal:** `mediatek,mt8183-ufshci` at 0x112b0000/0x3000, **one IRQ (SPI 168)**, `phys = <&ufsphy>`. The PHY node is `mediatek,mt8183-ufsphy` **without `mphy-ver`**. The node has:
  - **no clocks**;
  - **no vcc/vccq supplies**;
  - **no resets**;
  - **no flags** (no fastauto, rtff-mtcmos or broken-rtc).
- **The authors' own comment:** the vendor already uses mainline compatibles, so `ufs-mediatek.c` "is already the right driver"; only clocks and power domains would need to be added. They never added them.
- **What follows from that** [I, from the code paths]:
  - No resets: `host_reset` does nothing (NULL reset controls).
  - No clock list: nothing is gated (`clk_ignore_unused` is in bootargs).
  - No supplies: ufshcd "assumes enabled".
  - The refclk SiP, device reset SiP and VSx SiP still run.
  - **No MCQ** (one IRQ).
  - **No FASTAUTO pre-step.** Mainline therefore goes PWM → HS-G4 FAST directly. They do not report failures [I].
  - **No MTCMOS SiP.**
  - **PHY version 0 path:** with `mphy-ver` missing, the mainline PHY driver treats it as version 0. It would try the M-PHY `clk_bulk` ("unipro", "mp") and the register writes. Whether the mainline `phy-mtk-ufs.c` fails to probe without clocks, or `ufshcd` ignores the PHY, is not shown in this shallow clone [I]. This is a pitfall. **Our DTB says `mphy-ver = <1>`: do not touch the PHY.**
- **The board relies entirely on LK** having powered VCC and VCCQ and left the clocks on. Linux boots from LK like Android, so this holds [I].
  - Their initramfs mounts **nvdata from UFS** for the Wi-Fi calibration [V README build section].
  - The hardware table says "eMMC / 存储 ✅", but this board has no eMMC. They mean the UFS storage [I].
- **No board-specific UFS fix** exists in their commits. All their work is in the clocks for other blocks, power domains, touch, Wi-Fi and charging [V README table].
- **Regulators, from our vendor DTB** [V DTS phandles 0x10f/0x110]:
  - **vcc-supply** = MT6363 **VEMC** LDO (`mt6363_vemc`, 1.2-3.5 V range);
  - **vccq-supply** = MT6319 slave-8 **vbuck3** (`8_vbuck3`, 0.3-1.19 V; VCCQ 1.2 V class);
  - no vccq2.

  The vendor driver only enables them through the regulator framework and keeps VCCQ always-on for ≥ 3.0 devices. **Never switch them in XNU**: an SPMI PMIC write could kill the link until reboot [I]. Keep them as LK leaves them.
- **Other vendor DT data:**
  - `freq-table-hz` for `ufs_sel` = 273 MHz / 458.3 MHz (0x1045a640 / 0x1b519c81);
  - `dvfsrc-vcore-supply` with `clk-scale-up-vcore-min` 650 mV;
  - `bootmode` = phandle 0x22 (atag boot type).

  None of these is needed for a reader driver.

---

## 5. Layer table

### 5a. Generic UFSHCI / UniPro / JEDEC (portable; from v14, billyham07 or ShengUfs)

| Item | Registers or values |
| --- | --- |
| Controller enable | HCE (0x34) 1 → poll 1; HCS (0x30) DP/UTRLRDY/UTMRLRDY/UCRDY |
| UIC commands | UICCMD 0x90, ARG1-3 0x94-0x9C, IS.UCCS (bit10); DME_GET 0x01, SET 0x02, PEER_GET 0x03, PEER_SET 0x04, LINKSTARTUP 0x16, HIBERN8 ENTER/EXIT 0x17/0x18 |
| Link up | DME_LINKSTARTUP with retries, then HCS.DP; read UECPA once afterwards |
| Lists | UTRLBA/BAU 0x50/0x54, UTRLDBR 0x58, UTRLCLR 0x5C, UTRLRSR 0x60, UTRIACR 0x4C; UTMRL 0x70-0x80 |
| UPIU / UTRD / PRDT | NOP OUT/IN, QUERY (flags, attributes, descriptors), COMMAND (SCSI); OCS; sense data |
| Device init | NOP, fDeviceInit set and poll; descriptors (device, geometry, unit) |
| SCSI | TEST UNIT READY (UNIT ATTENTION 29/00 first), READ CAPACITY, READ(10)/(16), WRITE(10), SYNC CACHE |
| Power mode | the PA_* list and PA_PWRMODE (§1.7), UPMS/UPMCRS, PA_MAXRXHSGEAR, CONNECTED lanes |
| Generic quirks | PA_TACTIVATE / PA_HIBERN8TIME by manufacturer ID (from the device descriptor) |
| Errors | UECPA/DL/N/T/DME decoding; fatal IS bits; the reset-and-restore loop |
| AHIT, interrupt aggregation, TM, crypto | optional, standard |

### 5b. MT6897 platform glue (ours): the minimal set

| # | When | Action | Where | v14 |
| --- | --- | --- | --- | --- |
| G1 | init | **SiP MTCMOS_CTRL(0x200, 0), then (0x200, 1)** (`rtff-mtcmos`) | SMC 0xC2000276 | fallback only. **Decision needed:** keep as a fallback (it is proven to work without it) or match the vendor. A power-domain cycle under a live, LK-initialized device is riskier than leaving it [I]. |
| G2 | init and after any re-init | **Reference clock on:** SiP(0x8, 1, 0) → REFCLK_CTRL(0x144)=1 → wait (v&2)>>1 == (v&1), 3 ms → 32 µs → SiP(0x8, 1, 1) | SMC + 0x144 | done, except the SiP when already on. **Always send PRE/POST once.** |
| G3 | init, error re-init | **Device reset:** SiP(0x2, 0); HCE=0; ≥ 10 µs; SiP(0x2, 1); 10-15 ms | SMC | done |
| G4 | before every HCE=1 | **Host reset:** write bits 2,1,0 to 0x112bb048; wait 100 µs; write bits 0,1,2 to 0x112bb04c | ufscfg_pdn | **missing**. Add it for re-init. |
| G5 | before every HCE=1 | **XOUFS_CTRL (0x140) \|= 0x80**; HCE enable delay ≥ 600 µs | MMIO | done (1 ms) |
| G6 | pre-link | DME_SET 0xD0A8=0; 0x155E=0; 0xD0A6 &= ~0x40 | UIC | done |
| G7 | post-link | 0xD0A6 \|= 0x0D; 0xD0A1 &= ~0x20 | UIC | done |
| G8 | before HS | `pmc-via-fastauto`: sync length ≥ 0x48 on both sides; HS-G1 FASTAUTO (0x44) with NO_ADAPT; then the target gear FAST (0x11) with **INITIAL_ADAPT** (PA_LOCALVERINFO ≥ UniPro 1.8) | UIC | not done (PWM). Reference: billyham07 `power_mode_hs`. |
| G9 | after device desc | Samsung: PA_TACTIVATE=6, PA_HIBERN8TIME=10. Micron and tx-skew-fix models: PA_TACTIVATE=8. | UIC | not done (not needed in PWM) |
| G10 | after probe | **SiP DEVICE_PWR_CTRL(0x80, 1, wSpecVersion=0x0310)**: keep VSx/VCCQ out of hardware LPM | SMC | **missing** |
| G11 | optional | SiP CRYPTO_CTRL(0x4, 1) before HCE, only if CE=1 is used | SMC | not needed |
| G12 | optional | AHIT 0x55E (Samsung) after the gear change; clear AHIT before a manual power mode change | MMIO | not needed |
| G13 | debug | Link-state probe: DEBUG_SEL 0x22C0=0x820820, 0x22D0=0, 0x22D4=0x55555555, 0x22D8=0xaaaaaaaa, 0x22DC=0xffffffff; read 0x22C8 (bits 31:28 link state, 4:0 HCE/H8 state machine) | MMIO | not done. Useful in error logs. |
| — | never | M-PHY registers (`mphy-ver = 1`), MPHY SiP, VA09, DDR_EN/MRTT (IP ≥ MT6989), VS_DEBUGOMC, clock or regulator changes, MCQ registers | — | correctly not done |

**What MediaTek needs beyond generic code, in one line:**
- **SiP 0x2, 0x8, 0x200** (and **0x80**);
- the **ufscfg_pdn** reset;
- **XOUFS bit7** plus a 600 µs HCE delay;
- **four UniPro vendor attributes** around link startup;
- the **FASTAUTO HS-G1B pre-step with sync length 0x48 and INITIAL_ADAPT**;
- **Samsung TACTIVATE/H8TIME**.

Everything else is generic.

## 6. Suggested next device checks (read-only, cheap)

1. After HCE=1 and link up, read MCQCAP (0x04) and MEM_CFG (0x300) again, to settle the MCQCAP=0 question.
2. DME_GET 0x1561, 0x1581, 0x1587 and the peer 0x1587, to settle the lane count (LK says "1 lane", billyham07 says 2/2) and the maximum gear.
3. Read the device descriptor (QUERY READ_DESC IDN 0): `wManufacturerID` (expect Samsung 0x01CE [I]) and `wSpecVersion` (expect 0x0310).
4. Read AHIT (0x18) as LK leaves it, and after our HCE.
