# BOOTLOADER — Survey of BLU and the boot chain

**Nothing was applied to a real device this time.** Notation: **confirmed** (with a source) / **unconfirmed** / **inferred**.

Do not confuse the following 4 layers:

| Layer | What it blocks | What it is on this device |
|---|---|---|
| ① Region lock | The CN device's LK rejects a global-family ROM ("Red State") | A region check function inside LK |
| ② Bootloader lock (the target of BLU) | Rejects `fastboot flash` | The lock state of seccfg. `fastboot flashing unlock_critical` |
| ③ AVB / vbmeta | Verification failure for modified images, dm-verity | Hashes of vbmeta / vbmeta_system / vbmeta_vendor / dtbo, rollback index |
| ④ SoC Secure Boot | Unsigned preloader / LK / DA | BROM's SBC / SLA / DAA |

## 1. TB375FC and TB373FU

- **The hardware is identical** (confirmed): the base DTB is the same. The dtbo differs only in `product_region` ("PRC" / "ROW") and the AVB salt (diff of `decoded/TB37{5FC,3FU}_dtbo.dts`, TB373FU `BoardConfig.mk`). The Moto Pad 60 Pro (XT2571-1) is also the same hardware (TB373FU README).
- No modem (dtbo `mddriver` = `md_disable`). RAM is 8 / 12 GB (the DT has a provisional 1 GiB, rewritten by LK at run time).
- The differences are only on the firmware side: **LK differs per SKU.** The CN LK forces the CN region, and combining the LK/dtbo of another SKU gives "Incompatible hardware" (confirmed: via the LosSantosPro release notes).

### Effect of putting a global ROM on a CN device

- Global-family system with the stock CN LK → **Red State** (boot failure, reboot loop) (confirmed: `TB375FC-LK-patch/README.md`).
- AVB key rotation: the AVB root key was changed to RSA-4096 in the `17.5.10.084` (ROW) / `1.5.10.103` (PRC) generation. Older global builds (`17.0.04.266`, `17.5.10.020/.043/.057`) use the old key and do not boot behind a new LK (confirmed: same README).
- **The user's ROM `17.0.04.021` is of the old-key generation.** Which LK the current device carries (CN or ROW, old or new) is **unconfirmed**. If it boots normally with the global ROM, the LK has most likely also been replaced with a ROW one (region changed) (**inferred**).

## 2. `ifg/TB375FC-LK-patch` is not a BLU tool

We read `third_party/boot/TB375FC-LK-patch/TB375FC_LK_patch.py` (v1.1.0, MIT, standard library only) in full (confirmed):

- It checks the **whole-file MD5** of the input `lk.img` against the `KNOWN` table. Only 2 builds are supported:
  - `ZUX 1.5.10.103` (TB375FC, CN)
  - `ZUI 17.5.10.084` (TB373FU, global)
- Edit 1: replace the function prologue `ff 03 01 d1` (`sub sp, sp, #0x40`) at offset `0x1065C` with `c0 03 5f d6` (`ret`) → **make the region check function return immediately**.
- Edit 2: replace the per-SKU data block (an ASN.1-like key/certificate structure) at `0x103BC0`, extending the region from 1008 to 1088 bytes. Edit 3: write the logical size 1085 at `0x1039C0+4`.
- It writes nothing unless the input MD5, the prologue match, and the **output MD5 match** all hold (a safe design).
- The README itself states "BLU is not needed" and "it only skips the region check" (`README.md:48,123`).
- **The user's `17.0.04.021` is not a target**, and it cannot be applied as is.

## 3. The actual BLU procedure (community method)

The procedure that the LosSantosPro release notes (fetched successfully) quote from the XDA thread (**the XDA thread itself returns HTTP 403 on automatic fetch. The primary source has not been read**):

```
adb reboot bootloader
fastboot flash lk <patched LK for unlocking>     # SKU-specific. Distributed in the XDA thread
fastboot reboot bootloader
fastboot flashing unlock_critical              # confirm on the device screen
fastboot flash lk lk_stock-<SKU>.img           # return to the stock LK (the one dumped from your own device)
fastboot flash vendor_boot vendor_boot-<SKU>.img
fastboot reboot recovery
```

- The stock CN LK rejects `unlock_critical` with **"SN auth error"**. The patched LK removes this gate (confirmed: via the release notes).
- The "OEM unlocking" toggle in settings is described as "optional, irrelevant" → **no official BLU was found** (**unconfirmed**: evidence of absence).
- Since writing LK before patching goes through `fastboot flash lk`, it is **possible that writing lk is allowed even in the locked state, or that LK is not individually signature-verified in preloader**. This mechanism is **unconfirmed** and is the most important unknown of the BLU route.
- **Data wipe**: could not be confirmed from the sources, so **unconfirmed**. By Android convention `/data` is assumed to be wiped, so take a complete backup beforehand.
- Whether a stock LK or a patched LK for `17.0.04.021` (M21.814) exists is **unconfirmed**.

## 4. Structure of the boot chain

| Item | Value | Basis |
|---|---|---|
| Boot image header | **v4** (boot / init_boot / vendor_boot are all v4), GKI | `TB375FC/BoardConfig.mk:50-52,81` |
| `boot` | GKI kernel only (`Image.gz`). No ramdisk or dtb. 64 MiB | same |
| `init_boot` | Generic ramdisk (first stage init). 8 MiB. **Magisk root is patched in here** | same, `GAPPS.md` |
| `vendor_boot` | **DTB** (about 411 KB) + vendor ramdisk + recovery ramdisk fragment (there is no recovery partition). 64 MiB | `BoardConfig.mk:272-278` |
| `dtbo` | Overlay. 8 MiB. **LK verifies the AVB hash even with verity disabled** (a fixed per-SKU salt) | `BoardConfig.mk:213-270` |
| mkbootimg arguments | base 0x40000000, kernel_offset 0, ramdisk_offset 0x26f00000, dtb_offset 0x07c80000, pagesize 4096 | BoardConfig |
| A/B | **Virtual A/B (compressed, snapuserd)**. boot / vendor_boot / init_boot / dtbo / vbmeta* / lk / tee and others are slotted | `BoardConfig.mk:88-90,143-160`, twrp.flags |
| Known problem | **The `_b` slot of the Lenovo factory state is broken.** On first use the A→B copy with `copy-partitions-lenovo-mt6897-signed.zip` is needed | LosSantosPro release notes |
| super | system / system_ext / product / vendor / odm / *_dlkm (EROFS). `/data` and `/metadata` are F2FS | `BoardConfig.mk:189-205` |
| Storage | **UFS** (not eMMC) | fstab, the DT's ufshci |

### AVB behavior (this MTK LK is stricter than the normal libavb)

From the **maintainer's comments** in `BoardConfig.mk:213-270` (rules of thumb, not code. Strong circumstantial evidence but not a primary confirmation. Also, :245-249 attributes it to preloader's behavior rather than LK's):

1. The top-level `vbmeta` may use `--flags 3` (verity and verification both disabled), but **the chained `vbmeta_system` / `vbmeta_vendor` are also read and enforced directly by LK**, so they too need `--flags 3`.
2. It **enforces the rollback index even with verification disabled**, and rejects anything other than 0 → `BOARD_AVB_ROLLBACK_INDEX := 0` is required.
3. It **verifies the AVB hash of dtbo**, and a salt mismatch gives "incompatible hardware".
4. After unlocking, the state is **ORANGE** (Play Integrity gives only BASIC). `ro.oem_unlock_supported=1`.

**Implications for HakiOS**: HakiOS rewrites only `boot_a` and does not touch dtbo → it is compatible with the dtbo salt constraint.
LineageOS boots on an unlocked device with its own built kernel (6.1.173) in `boot`, and all three vbmetas flashed with `--flags 3` and rollback index 0 → **it has been demonstrated that "an unlocked LK accepts a modified boot if vbmeta has verification disabled"**.
On the other hand, **whether a modified boot can be started in the orange state with the stock vbmeta** is **unconfirmed**. The demonstrated recipe is the Lineage method (the 3 vbmetas with flags 3 / rollback 0, and the stock dtbo).

### Fastboot and fastbootd

- **LK fastboot**: BLU and `fastboot flash` are done here (confirmed).
- **fastbootd** (user space, inside recovery): confirmed working in the OrangeFox feature list. Logical partitions inside super are written with this.
- **`fastboot boot` (temporary boot from RAM)**: **support on this device is unverified.** Our materials contain no statement either way (Agent C's "MTK LK does not support it" is hearsay without evidence, and Agent F denied it. Some recent MTK LKs implement `boot` when unlocked). What is certain is that HakiOS's loader side states "booting from RAM has never worked, `boot_a` is written every time" (`xnu-kernel-mtk-helio/docs/porting.md:64`). **After unlocking, it is highly worthwhile to try `fastboot boot` with the stock boot image** (if it succeeds, writing `boot_a` on every cycle can be avoided, and ease of recovery goes up greatly).

## 5. MT6897 Secure Boot

- mtkclient's `brom_config.py` has an entry for MT6897 (hwcode `0x1203`, "Dimensity 8300 Ultra", XML DA), but **the BROM exploit fields and payload are commented out** (confirmed: via upstream source).
- It is a V6 generation (BROM patched). mtkclient says this is a generation where "BROM cannot be used, and preloader mode + `--loader` is needed" (confirmed: mtkclient README).
- The pixelos-port's flashing procedure requires **`DA_BR.bin` and `da.auth`** (`tb375fc-pixelos-port/README.md:72-74`) → **DA authentication (SLA/DAA) is enabled** (confirmed).
- **Conclusion**: an unsigned preloader / LK cannot be installed via BROM (**strongly suggested, but not completely proven**). **HakiOS's realistic entry is only the kernel position of the `boot` partition**, which matches the mtk-helio method.
- Rescue from a brick is only "SP Flash Tool / mtkclient using a signed DA + auth". **Before the first write, we must confirm that this path can connect and read on our own device** (the rescue path is weaker than for the first MT6768 device).

## 6. Recovery to the stock ROM

| Method | Use | Notes |
|---|---|---|
| fastboot / fastbootd | Writing back boot / vendor_boot / init_boot / dtbo / super after unlocking | **The safest and everyday recovery method.** Writing back `boot_a` returns to the state before HakiOS |
| Lenovo Rescue and Smart Assistant (LMSA) | Obtaining and flashing the official full ROM of the TB373FU (ROW) | Whether the TB373FU is listed is **unconfirmed** |
| SP Flash Tool V6 | Full flash (Download Only) | Needs a decrypted scatter, `DA_BR.bin` and `da.auth`. Use `image/download_agent/flash.xml` (the `flash.xml` in the root is for a different chip). **Always exclude preloader.** The scatter of the global package is encrypted (`.t/.x`) |
| mtkclient | **Reading** in Preloader mode, and writing back `lk_a/lk_b` when fastboot cannot be used | MT6897 support is partial, and a signed loader/auth is required |

**Prohibited**: writing `preloader_a/b` (the CN and ROW preloaders are the same program, so there is no reason to write it), corrupting `seccfg`, `Rescue.cmd` / "Firmware Upgrade" mode on a CN device (it touches preloader and the partition table and makes the device unbootable, `TB375FC-LK-patch/README.md:111-113`), and writing `userdata` (full wipe).

### Backup beforehand (read only)

`boot_a/b`, `init_boot_a/b`, `vendor_boot_a/b`, `dtbo_a/b`, `vbmeta_a/b`, `vbmeta_system_a/b`, `vbmeta_vendor_a/b`,
**`lk_a`, `lk_b`** (SKU-specific, required for Red State/BLU recovery), **`seccfg`**, **`proinfo`**, **`nvram`**, **`nvdata`**, **`nvcfg`**,
**`protect1`/`protect2`**, **`persist`**, `misc`, `frp`, `expdb`, `para`, `pstore`, `logo`, `tee_a/b`, `preloader_a/b` (read for reference only).
An official package is no substitute for the data unique to your own device (proinfo, nvram, persist, seccfg) (README:179).
Methods: `dd if=/dev/block/by-name/<p> of=/sdcard/...` on a rooted Android, or mtkclient `r`, or an OrangeFox backup (all are reads).

## 7. Fit with the HakiOS-mtk method

| HakiOS premise | This device | Verdict |
|---|---|---|
| Unlock + `fastboot flash boot_a` | The procedure with a patched LK + `unlock_critical` exists | The procedure exists. Not carried out on the user's device |
| boot.img **v2** (`chainboot.py:30` has `assert hver == 2`) | **v4 GKI** | **Mismatch.** The approach itself of putting `loader ‖ Android Image ‖ payload` in the kernel field also works with v4, but `chainboot.py` needs a v4 path (there is no ramdisk/dtb inside boot) |
| Android root (writing flags to pmsg, reading logs) | Patch **init_boot** with Magisk | Possible. Read the "Magisk-patched boot_a" of the HakiOS procedure as init_boot |
| **ramoops** (a RAM pstore console/pmsg that survives a warm reset) | The GKI has `PSTORE_RAM/CONSOLE/PMSG=y`, no `PSTORE_BLK`, and no pstore_blk module (`init.pstore_blk.sh` is presumed to be a leftover of MTK's generic sepolicy). The static DT has no ramoops node, and **whether LK injects it at run time** is unconfirmed | **An unconfirmed, medium-risk Phase 0 gate.** There are alternative paths if it is not injected (MT6897_HARDWARE.md §4) |
| A way back that does not depend on the partitions we rewrite | fastboot if LK is alive. The last resort is BROM with DA authentication | Weaker than the first MT6768 device |
| System partition (`xnusys` of about 4 GiB carved out of userdata) | UFS. Involves rewriting the GPT | **Not needed** for the first-boot goal (getting logs). A RAM disk root is enough |
| Slot A is active (`xnu-cycle.sh` rejects anything but `current-slot == a`) | Factory state with a broken `_b` | No problem if it stays on A. Do not switch to B |

## 8. Phase 0 read-only checks

### On Android (adb shell, some need root)

| Command | What it tells us |
|---|---|
| `getprop ro.boot.verifiedbootstate` | green (locked) / orange (unlocked) / yellow / red |
| `getprop ro.boot.flash.locked` / `ro.boot.vbmeta.device_state` | Lock state |
| `getprop ro.product.device ro.product.model ro.build.fingerprint ro.build.display.id` | TB375FC or TB373FU, and the exact ROM |
| `getprop ro.boot.slot_suffix` | Current slot |
| `getprop \| grep -iE 'region\|hwc\|sku'` | Region identifiers |
| `ls -l /sys/fs/pstore/` | **Whether `console-ramoops-0` / `pmsg-ramoops-0` exist** |
| `ls /dev/pmsg0` | Whether the pmsg device exists |
| `cat /proc/cmdline` | ramoops / console / parameters from LK |
| `cat /sys/module/ramoops/parameters/*` (root) | **ramoops mem_address / mem_size / record, console and pmsg sizes / ecc** |
| `cat /proc/iomem` (root) | Physical address of Kernel code, ramoops, framebuffer, reserved regions |
| `cp /sys/firmware/fdt /sdcard/fdt.dtb` (root) | **The final FDT rewritten by LK at run time** (ramoops, framebuffer, ATF/TEE, memory banks) |
| `xxd /proc/device-tree/chosen/ram_console; xxd /proc/device-tree/chosen/atag,videolfb; ls /proc/device-tree/chosen/` (root) | MTK's own log region (an alternative if there is no ramoops, MT6897_HARDWARE.md §4) and LK's framebuffer |
| `ls -l /dev/block/by-name/` | Partition list and sizes |

### fastboot (read-only getvar)

`fastboot getvar all` (most important), `fastboot getvar unlocked`, `current-slot`, `secure`, `partition-size:boot_a`, `partition-size:lk_a`.

**In Phase 0, do not run `fastboot flashing unlock*`, `fastboot flash`, `fastboot erase`, or any write-type `fastboot oem`.**

### BROM / Preloader (optional)

Enter Preloader download mode and only check whether mtkclient / SP Flash Tool can **detect** it (do not write). To go further, a signed `DA_BR.bin` + `da.auth` is needed.

## 9. List of unconfirmed items

1. Why the patched LK passes boot (whether LK does signature verification).
2. Whether an official BLU exists.
3. Whether `unlock_critical` wipes data.
4. Whether a stock LK or patched LK matching `17.0.04.021` exists. Whether the device is in a Red State situation.
5. Whether RAM ramoops exists, and whether its contents are retained after a warm reset.
6. Exploitability of MT6897's BROM (no public exploit seen).
7. Whether this LK supports `fastboot boot` (needs to be tested after unlocking).
7b. The physical address at which LK places the kernel and the handling of `text_offset` (the loader is linked at a fixed address and declares `text_offset` 0x80000. If they mismatch, it crashes silently).
8. The device's lock state, whether it is a CN device, and which ROM.
9. The URL for obtaining the official firmware, and LMSA support status.
10. The primary information of the XDA thread (to be confirmed by viewing it in a browser).
