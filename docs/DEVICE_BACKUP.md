# DEVICE_BACKUP — Analysis of the full on-device backup (2026-11-28)

Target: `X:\<share>\lenovo xiaoxin pad pro\fullbackup after flashing the global ROM` (read out with mtkclient after the global ROM was installed).
The working copy for analysis is in WSL at `~/hakios/device-backup/full` (85 files excluding super.bin, 1.96 GB). **All files match the `SHA256SUMS.txt` bundled with the backup** (super.bin was not checked).
All analysis was read-only. **Device-specific identifiers (MEID, SoC ID, serial number, contents of proinfo/nvram) are not included in this document.**

## 1. How the backup was taken (from the logs)

- Tool: **mtkclient**, Lenovo's signed DA `lenovo-da/DA_BR.bin`, **Preloader mode** (not BROM). The XML DA loaded successfully for both stage 1 and stage 2.
- BROM configuration: hwcode `0x1203` (MT6897), **SBC enabled, DAA enabled, SLA disabled**, SWJTAG disabled, no authentication for memory reads/writes.
- **Reading all partitions in Preloader mode with the signed DA actually succeeded** → the rescue path (writing back through the DA) will very likely work (writing itself is untested).
- Read targets: all partitions in the GPT (except userdata). The preloader is not included (it lives in the UFS boot LU).

## 2. What the device is

| Item | Value | Evidence |
|---|---|---|
| Hardware | **China-region TB375FC** | String embedded in `lk_a`: `TB375FC_CN_OPEN_USER_M21.814_V_ZUXOS_1.1.04.016_ST_250501`; `product_region` = `PRC` in `dtbo_a`; LK log `androidboot.countrycode=CNXX` |
| Boot chain (lk / dtbo) | **CN ZUXOS 1.1.04.016** (an older generation than 1.5.10.103 in the LK-patch tool's compatibility table) | Same as above. `lk_a` md5 `8720077b…` is not in the LK-patch table |
| System | **TB373FU ROW `ZUI_17.0.04.021_250420`**, Android 15 | vbmeta property `Lenovo/TB373FU/TB373FU:15/AP3A.240905.015/ZUI_17.0.04.021_250420_ROW` |
| Kernel | **GKI 6.1.78-android14-11** (`ab12075023`), **LZ4 (legacy) compression**, Image text_offset 0, image_size 0x2230000, flags 0xa | Unpacked `boot_a` |
| DRAM | **8 GB** (`Total DRAM = 0x200000000`, starting at 0x40000000) | LK log |
| Panel | **`nt36532_dsi_vdo_144hz_boe_lcm_drv` (BOE, video mode)** | LK log |
| Bootloader | **Locked** (seccfg v4: `lock_state 1`, `critical_lock_state 0`) | `seccfg.bin` |
| AVB | Stock state. vbmeta Flags 0 (verification enabled), rollback index 0, `boot` is a chained partition with its own key (location 3), vbmeta_system/vendor are also chained | avbtool |
| init_boot | Stock (no trace of Magisk) | ramdisk contents |

→ As expected ("global ROM on a China-region device"). **LK and dtbo are still CN; only the system side is ROW.** Because this is an older-generation CN LK, the ROW 17.0.04.021 with the old key generation boots on it (consistent with the key-rotation description in BOOTLOADER.md §1).

## 3. State of slot B (important)

| Partition | A vs B |
|---|---|
| boot, vendor_boot, init_boot, vbmeta*, tee, gz, scp, sspm, mcupm, gpueb, … | Identical |
| **lk_b** | **All zeros** |
| **dtbo_b** | **All zeros** |
| **spmfw_b** | **All zeros** |
| logo, tee | Same contents (only the logo partition length differs) |

**Slot B cannot boot** (a real example of the Lineage README's "`_b` is broken from the factory").
- Do not run `fastboot set_active b` or any operation that involves switching slots.
- **Do not take OTA (system updates).** An A/B OTA writes to B and then switches, so if the OTA does not include lk/dtbo/spmfw the device may become unbootable.
- HakiOS's `xnu-cycle.sh` is designed to work only on slot A, which is consistent with this.

## 4. Contents of LK (bootloader)

`lk_a` has an MTK partition header (magic `0x58881688`) and contains `lk`, `bl2_ext`, `aee`, **`lk_main_dtb`, `lk_dtbo`** (the DT that LK itself carries), each signed with `cert1/cert2`.

**fastboot commands** (from the string table): `getvar:`, `download:`, `flash:`, `erase:`, `continue`, `reboot`, `set_active:`, `flashing unlock`, `flashing lock`, `flashing get_unlock_ability`, `oem unlock`, `oem unlock-region`, `oem unlock-flash`, `oem lock-flash`, `oem token`, `oem get_key`, `oem get_socid`, `oem p2u`, `oem off-mode-charge`, `oem dump_pllk_log`, and others.
- A standalone string `boot` exists, but the strings alone cannot tell whether it is part of the command table → **whether `fastboot boot` works is undetermined** (to be tried with a stock image after unlocking).
- No `flashing unlock_critical` string is found (the `unlock_critical` in community procedures is probably used on the patched LK side).

**Unlock mechanism** (as far as the strings show):
- Official "unlock image" method: the header and signature of the image received via `flash:unlock` are verified and **checked against `Bootloader_SN`** ("ERROR: bootloader unlock sn check fail", "unlock image signature check fail").
- Token method: `oem token` / "please continue to input token" / "all token received, okay to do unlock".
- `is_flashunlock_allowed`, `unlock_allowed_flag_offset` (0xffffc in the log, `is_flashunlock_allowed = 0x1000000`).
- **The region is stored in the UFS RPMB** ("region info write to rpmb"); `oem unlock-region`; `/product_region` is obtained from dtbo and compared ("region mismatch").

**Traces of past operations** (LK log in expdb): `getvar:partition-size:unlock` → `download:0000150a` (5,386 bytes) → `flash:unlock` → **"Invalid unlock image header" / "unlock image head check fail"** → `reboot`.
→ Some unlock image was tried and **rejected for an invalid header**. The device was not changed (seccfg is still locked).

## 5. Memory layout at boot (LK log = expdb mblock table)

| Region | Physical address | Size | Purpose |
|---|---|---|---|
| mb_kernel | **0x40000000** | 0x7c80000 | Kernel (matches the kernel load address in vendor_boot) |
| mb_dtb | **0x47c80000** | 0x400000 | DTB |
| aee_debug_kinfo | 0x48080000 | 0x10000 | MTK `mboot_params` (RAM_CONSOLE dram) |
| **pstore** | **0x48090000** | **0xE0000** | **ramoops** (console 0x40000, pmsg 0x80000) |
| minirdump | 0x48170000 | 0x10000 | |
| pl-drambuf / pl-boottag | 0x48500000 / 0x48600000 | 1 MB each | preloader |
| BL31-reserved | 0x48800000 | 0x200000 | ATF |
| BL33-reserved | 0x50700000 | 0x12000000 | LK itself |
| mb_ramdisk | 0x66f00000 | 0x4000000 | ramdisk |
| tee-reserved / tee-secmem | 0x70000000 / 0x7f400000 | 0x5000000 / 0x900000 | TEE |
| aee_lk | 0x7e000000 | 0x800000 | |
| MCUPM / SSPM | 0x7fd00000 / 0x9fd7f000 | | Coprocessors |
| atf-log | 0xbfe00000 | 0x200000 | |
| smmu protpgd | 0xf9e00000 | 0x2200000 | |
| **framebuffer** | **0xfc16f000** | **0x3e90000** | LK's screen (= 3 × 7424 × 2944 + 32 KB → portrait scan, pitch 7424) |
| gz / gz-log / mkp | 0x23e400000 / 0x23de00000 / 0x23e200000 | | **GenieZone** ("[GZ_INIT] init success; gz will boot!!") |
| log_store | 0x23ffbe000 | 0x40000 | MTK log_store |
| **Free (largest)** | **0xfffff000 – 0x23bc00000** | about 5 GB | → XNU can be placed at 0x1_0000_0000 |

**Open questions resolved by this result** (part of barriers 2 and 3 in FEASIBILITY.md):
1. **ramoops exists** (LK reserves it at 0x48090000) → HakiOS's log path and the pmsg flag can be used as they are. pmsg is at 0x480F0000 (the last 0x80000). The console position depends on the size of the ftrace zone (0x480AF000 if it is 0x1000) and needs to be confirmed on the device.
2. The **framebuffer** is at 0xfc16f000, **portrait (1840 wide, pitch 7424)**. The orientation dispute is settled.
3. **GenieZone owns EL2** → the kernel (loader) can be assumed to be entered at EL1 (final confirmation with fbdiag).
4. **The kernel load address is 0x40000000** (matches the loader's kernel_load; position independence is kept as insurance).
5. **The stock kernel is LZ4** → `chainboot.py` was made LZ4-aware (patch 0009).

`port/devices/tb375fc/board.toml` was updated with these values (`boards.py check` passes, loader build succeeds).

## 6. Notes for BLU (performed by the user)

1. **The device is currently locked.** BLU involves wiping `/data`, so back up any data you need first.
2. The community procedure's patched LK must be **one that supports this device's LK (CN ZUXOS 1.1.04.016)**. ifg's LK-patch (region-check bypass) is for 1.5.10.103 / 17.5.10.084, so it is **not applicable**.
3. The "stock LK" to restore at the end of the procedure is **`lk_a.bin` from this backup (md5 `8720077b1ebe84057281825a6720e28c`)**. Likewise `dtbo_a.bin` and `vendor_boot_a.bin` can be restored from this backup (all verified with SHA256SUMS).
4. **lk_b / dtbo_b / spmfw_b are empty** → do not enable slot B, including during the unlock procedure. Do not take OTA.
5. Rescue: a Preloader-mode connection with mtkclient + `DA_BR.bin` has a track record. Since SBC is enabled, the images written back must be stock signed ones (from this backup) only. Do not write preloader or seccfg.
6. The `flash:unlock` image tried in the past was rejected for an invalid header. The official method needs a signed image tied to the device's SN, so someone else's image cannot be used.
