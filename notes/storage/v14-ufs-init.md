# v14: UFS controller bring-up in XNU (read-only toward the media; payload only)

## Summary
- **What v13 showed**: when XNU starts running, the UFS controller is stopped (HCE=0, HCS=0, list bases 0 too). LK cleans up UFS before it boots Android, so LK's setup cannot simply be borrowed.
- **What v14 adds**: only with the boot argument `hakios-ufs=2`, it brings the controller up by itself. Then it reads the GPT from LUN 2.
  1. Record the state (read only): UFSHCI, the MTK-specific registers, ufscfg_ao and ufscfg_pdn.
  2. Request the reference clock (SiP notification and registers).
  3. Reset the device (SiP, RST_n).
  4. Set HCE=1.
  5. Start the link (DME_LINKSTARTUP). Up to 3 tries. If that fails, re-enter the power domain (MTCMOS) through SiP and try once more.
  6. Register our own transfer lists and start operation.
  7. Send NOP OUT and confirm that NOP IN comes back.
  8. Set fDeviceInit and wait until the device clears it.
  9. Do TUR, READ CAPACITY and the GPT READ.
  10. Finally set HCE=0 again, leaving the same state as found.
- **About writes**: nothing is written to the medium (data). The only thing written to the device is the fDeviceInit flag, which is mandatory in the UFS initialization procedure.
- **Speed**: the power mode is not changed. It reads in the initial low-speed mode (PWM-G1).
- **Procedure sources**: u-boot (ufs-mediatek.c, ufs-uclass.c, phy-mtk-ufs.c) and the MT6897 vendor Linux (ufs-mediatek.c, phy-mtk-ufs.c). billyham07's driver was kept to reference only. It assumes LK hands over with HCE=1 and does no initialization.
- **Static check**: `tests/ufs_init_static_test.py` was added. All pass.

## Sequence and sources (pexpert/arm/pe_init.c, HAKIOS-UFS-INIT block; generator `patches/gen14.py`)

| Step | Writes | Source |
| --- | --- | --- |
| S1 snapshot | none (reads UFSHCI 0x00..0x80, 0x300; MTK 0x140 XOUFS, 0x144 REFCLK, 0x160 MMIO_OPT, 0x2200 MPHYCTRL, 0x2240 IP_VER, 0x38 UECPA; ufscfg_ao 0x112b8000 and ufscfg_pdn 0x112bb000 words 0x00..0x1c, 0x48, 0x4c, from the DT syscon nodes) | — |
| S2 ref clock | SiP 0xC2000276 (cmd 8 REF_CLK_NOTIFICATION, on=1, PRE=0); REFCLK_CTRL=1; wait ACK==REQ, 3 ms; 32 µs; SiP (8, 1, POST=1). Skipped if REFCLK already reads 3. | vendor and u-boot `ufs_mtk_setup_ref_clk` |
| S3 device reset | SiP (2 DEVICE_RESET, 0); 15 µs; SiP (2, 1); 15 ms | vendor and u-boot `ufs_mtk_device_reset` |
| S4 HCE | HCE=0 if set; XOUFS_CTRL \|= 0x80; HCE=1; 1 ms; poll HCE==1 for 50 ms. DDR_EN only for IP ≥ MT6989 (0x10450000); MT6897 is 0x1044xxxx, so it is logged and skipped. | vendor/u-boot `ufs_mtk_hce_enable_notify`, u-boot `ufshcd_hba_enable` |
| S5 pre-link | DME_SET 0xD0A8=0, 0x155E=0; DME_GET 0xD0A6, clear bit 6, DME_SET | vendor `ufs_mtk_pre_link` (MT6897 path; u-boot's extra PA_SCRAMBLING write is not copied) |
| S5 link | UIC 0x16 DME_LINKSTARTUP; poll IS.UCCS for 500 ms; result code; HCS.DP=1. Up to 3 tries, S4 again between tries. | u-boot `ufshcd_link_startup` |
| S5 fallback | Once, if all 3 tries fail: SiP (0x200 MTCMOS_CTRL, 0) then (0x200, 1), S3, then S4/S5 again | vendor `ufs_mtk_init` (DT `mediatek,ufs-rtff-mtcmos`) |
| S5 post-link | DME 0xD0A6 \|= bits 0, 2, 3; 0xD0A1 &= ~bit 5 | vendor/u-boot `ufs_mtk_cfg_unipro_cg` |
| S6 operational | UTRIACR=0; UTRLBA/BAU, UTMRLBA/BAU (our 1 KiB lists in BSS); wait HCS UTRLRDY\|UTMRLRDY\|UCRDY (0xE); UTMRLRSR=1; UTRLRSR=1. IE stays 0 (polled). | u-boot `ufshcd_make_hba_operational` (without its IE write) |
| S7 NOP | NOP OUT (UPIU 0x00) → NOP IN (0x20); 5 tries of 100 ms | `ufshcd_verify_dev_init` |
| S8 fDeviceInit | QUERY fn 0x81, opcode 0x06 SET_FLAG, IDN 1; then fn 0x01, opcode 0x05 READ_FLAG until 0 (1.5 s) | `ufshcd_complete_dev_init` |
| S9 reads | LUN 2: TUR (3 tries), READ CAPACITY(10), READ(10) LBA 0, 1 and the entries block | v13 |
| S10 leave | UTRLRSR=0, UTMRLRSR=0, HCE=0 | — (keeps LK's start state) |

Deliberately not done:
- **No M-PHY register writes.** The DT `ufsphy@112a0000` has `mphy-ver = <1>`, and with a non-zero version the vendor `ufs_mtk_phy_power_on` returns at once. u-boot's `phy-mtk-ufs.c` writes are for version-0 PHYs.
- **No `ufs_mtk_host_reset`** (ufscfg_pdn reset bits). u-boot omits it, and the DT's `ti,syscon-reset` flags (0x1c) are ambiguous. If the link fails, the S1 snapshot of 0x48/0x4c shows whether a reset is asserted.
- **No crypto enable** (SiP CRYPTO_CTRL). UTRD CE=0.
- **No power-mode change**: the link stays in the default gear (PWM-G1).
- **No interrupts** (IE=0). AHIT is left as found.
- **No clock-gate writes in ufscfg_ao/pdn**: the MT6897 clock driver's CG offsets are not public in the vendor tree. The registers are logged only.

## Safety
- `tests/ufs_init_static_test.py` checks the generated patch and the kernel. Result: **ALL PASSED**.
  - **NOWRITE**: no SCSI write, verify, unmap, format or sync-cache opcode literal, and no write/unmap identifier.
  - **CDB**: the opcodes are only 0x00, 0x25 and 0x28.
  - **NOFLAGW**: the UPIU flags are only 0x40 or 0x00.
  - **DDREAD**: the transfer direction is only 0 or 2.
  - **NOCE**: no CE or interrupt bit is set.
  - **DMESET**: DME_SET is used only on the four listed attributes, with no peer access and no PA_PWRMODE.
  - **QUERY**: the only write-class query is SET_FLAG on fDeviceInit.
  - **NOPHY**, **GATE** (hakios-ufs == 2 only), **LUN 2**, **VER v14**, and **SYM**.
- The v13 block is unchanged. `ufs_probe_static_test.py` (HK_VER=v14) passes, and so do `wdt_exit_test` and `wdt_sequence_test`.
- Every wait has a CNTPCT deadline. The probe runs once as a THREAD_CALL_PRIORITY_KERNEL thread call, below the 1 s pulse, so a slow step never blocks the watchdog kick, STOP or PSCI. A wedged CPU (e.g. a bus stall on an unclocked block) is caught by the 0x7D watchdog (31 s), and the ring ends at the last `K-ufs2:` line.
- After the run the controller is left with HCE=0, as found, so LK's next boot sees the usual state. The UFS device itself is reset by LK's own init (and by PSCI/WDT resets).

## Reading the result (ring lines `[HAKIOS-XNU] K-ufs2: …`)
| Line | Meaning |
| --- | --- |
| `refclk on (ack)` / `refclk NO ACK` | Ref clock handshake; b = SiP return codes, PRE<<32 \| POST |
| `device reset … a/b` | SiP returns (0 = OK) |
| `HCE=1 a=HCS` | Controller enabled |
| `pre-link DME (rc nibbles …)` | Each UIC: 0 ok, 1 not ready, 2 no completion, 3 result code ≠ 0 |
| `DME_LINKSTARTUP rc/res, HCS` | a = rc<<32 \| UIC result; b = HCS (bit 0 DP) |
| `link up; post-link …` | Link established |
| `NOP OUT -> NOP IN` | Device answers UPIUs |
| `fDeviceInit cleared? (rc, flag)` | Device init done when 0, 0 |
| `LUN 2 capacity …`, `GPT …`, `part N …` | Compare with Android below |
| `FAILED <step>` | Where it stopped |

Android's GPT (`notes/storage/android-sdc-head.bin`, root dd of sdc LBA 0–7):
- Header: "EFI PART", rev 0x10000, my 1, alt 31240191, usable 8..31240183, entries@2, n=82, size=128, CRC 0x235f26df.
- LBA 0: protective MBR sig 0x55aa, type 0xee.
- Capacity: 31240192 blocks of 4096 B.
- First 8 entries, all type 0xebd0a0a2-0x4433b9e5:

| # | Name | LBA |
| --- | --- | --- |
| 1 | misc | 8..135 |
| 2 | vb | 136..1159 |
| 3 | para | 1160..1287 |
| 4 | expdb | 1288..34055 |
| 5 | frp | 34056..34311 |
| 6 | nvcfg | 34312..42503 |
| 7 | nvdata | 42504..62983 |
| 8 | md_sec | 62984..65031 |

## Build (2026-11-30)
| Item | Value |
| --- | --- |
| Generator | `patches/gen14.py`, applied by `stage2-out/v14-gen.sh` to `make-hakios-ramoops-console.v13.py.bak` |
| Kernel build | `stage2-out/v14-kbuild.sh` (log 113-kernel-v14) |
| kernel.macho | d8095e54… |
| Payload | `payload-v14/mk-v14.sh`: 2f0604dd…; payload kernel with the K-entry crumb 6627d79c… |
| Payload diff vs v13 | kernel.macho, ADT (per-build seed) and unixnu.toml |
| Menu (`scripts/v14-menu.sh`) | u (default) = `… hakios-idle=1 hakios-ufs=2 hakios-stop-after=60 hakios-hold=15`; w = v12's 10-minute run |
| **Image** | `stage2b-out/loader-payload-boot_a-full-v14.bin` **188d1801b8df1c0e9305acadfeef1087eb896ba7f04b9872c56239f006e0f6cc** |

- The loader a9f7e4cd… and FD 5a4e077a… are unchanged.
- verify_candidate: ALL PASSED. The inflated size is 42,540,032 B.
- The static test logs are in `stage2-out/logs/v14/`.

## QEMU (`stage2-out/qemu/run-v14.sh`; EL2 shim, PSCI over SMC, v10 QEMU FD; logs `stage2-out/qemu/v14-*.log`)
| Case | Result |
| --- | --- |
| u0 (`hakios-ufs=0`) | No probe; idle 92 %; STOP at 40 s; PSCI. **QEMU RESET at +59 s.** |
| u2 (`hakios-ufs=2`) | Scheduled. virt has no UFSHCI, so every register reads 0xffffffff, and the probe stops at its first gate: `FAILED MCQ enabled (CONFIG bit 0)`, before any write. The boot carries on (idle, STOP, PSCI). **QEMU RESET at +59 s.** |

- QEMU cannot test the init path itself (S2–S9); only the device can.
- If HCE never set (the planned graceful-timeout case), S4 would log `FAILED HCE did not set` after 50 ms, then return.
