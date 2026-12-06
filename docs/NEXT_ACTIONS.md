# NEXT_ACTIONS — Concrete development work for next time

## Progress (as of 2026-11-28)

| Item | Status |
|---|---|
| A1 WSL2 setup | **Done** (Ubuntu 24.04, user `<user>`. Password not set: it can be set with `wsl -d Ubuntu-24.04 -u root passwd <user>`) |
| A2 Decision on using the Apple SDK | **Done** (the user agreed to its use. Private use. Not redistributed) |
| C1-C3 `make check` / `verify.sh` / reproducing the XNU build | **Done** (TEST_RESULTS.md §7-8) |
| B1 `soc/mt6897.toml` | **Done** (`port/soc/`, patch 0001) |
| B2 MT6897 support in `devicetree.py` | **Done** (0006. Values generated automatically from the stock DTB match the hand-written ones) |
| B3 v4 support in `chainboot.py` | **Done** (0004, cross-checked against the AOSP tools) |
| B4 Removing the hard-coded kernel UART | **Done** (0003, `mtkuart=`, disabled by default on MT6897) |
| B5 Moving the loader's hard-coded values to TOML | **Done** (0002. Only the displayed value of clock-frequency 1.8 GHz is left in place, with no effect on operation) |
| B6 Isolating the MSDC family | **Done** (0001. Fails safely with "no eMMC" instead of `#if`) |
| B7 Position independence and EL2 hand-off | **Done** (0002. Relocation verified with 2 link bases. The EL2 path is unverified on the device) |
| B8 MT6897 version of fbdiag | **Done** (0005) |
| C4 QEMU boot of hakios-xnu-kernel | **Done** (POST 34 tests, 1480 checks passed, SMP 4 CPUs. TEST_RESULTS.md §10) |
| B11 Alternative font for the loader | **Done** (0008, generated from Lat15-Fixed16) |
| B9 Survey of the format of MTK's own log region | **Done** (MT6897_HARDWARE.md §4. `/chosen/ram_console`, `atag,boot`) |
| Analysis of the full device backup | **Done** (DEVICE_BACKUP.md. CN device + ROW system, locked, lk/dtbo/spmfw of slot B are empty, ramoops 0x48090000, FB 0xfc16f000 portrait, DRAM 8 GB, GZ present, kernel LZ4 → updated board.toml with real values, made chainboot LZ4-capable = patch 0009) |
| A5 Rescue path (DA_BR.bin + mtkclient) | **Reading has been demonstrated** (writing is unverified) |
| BLU | Done by the user (see the notes in DEVICE_BACKUP.md §6) |
| Remaining device checks | ftrace/record size of ramoops, DRAM retention after a warm reset, entry EL, OVL registers, whether `fastboot boot` is available |
| B9-B13 | Not started (below) |

**The next step is on the device side (A4: the Phase 0 read-only checks).** Filling the TODOs of `port/devices/tb375fc/board.toml` with those results lets us proceed to device tests in the order fbdiag → loader (chaining Android only) → XNU.

In priority order. Each item is marked with "device needed" and "user approval needed".

## A. What the user decides and does (items needing approval)

| # | Task | Reason | Device |
|---|---|---|---|
| A1 | **Install WSL2 + Ubuntu 24.04** (in an administrator PowerShell, `wsl --install --no-distribution` → reboot → `wsl --install -d Ubuntu-24.04`; see BUILD_ENVIRONMENT.md §4 for `.wslconfig`) | C compilation, the XNU build and QEMU all wait on this | Not needed |
| A2 | Decide whether to obtain and use the Apple SDKs (iPhoneOS16.5 / MacOSX13.3) and IPSW 20F66 | Decisions about license terms belong to the user. This project does not redistribute | Not needed |
| A3 | Open the XDA thread (https://xdaforums.com/t/unofficial-unlocking-lenovo-xiaoxin-pad-pro-2025-tb375fc.4717695/) in a browser and check whether it applies to `17.0.04.021` / the CN device, data wipe, and recovery reports | Automatic fetching gets HTTP 403. BLU information is only second-hand | Not needed |
| A4 | **Phase 0 read-only checks** (BOOTLOADER.md §8). At minimum: `adb shell getprop ro.product.model ro.product.device ro.build.fingerprint ro.build.display.id ro.boot.verifiedbootstate ro.boot.flash.locked ro.boot.slot_suffix`, `adb shell ls -l /sys/fs/pstore`, `adb shell ls /dev/pmsg0`, `adb reboot bootloader` → `fastboot getvar all` | Determine the model, ROM, lock state and whether ramoops exists | **Needed (read only)** |
| A5 | Obtain the genuine full firmware for the user's own SKU, containing a signed `DA_BR.bin` + `da.auth` | Secure the BROM rescue path (required before the first write) | Not needed |

Saving the Phase 0 results in `devices/tb375fc/phase0/` (new) connects them directly to host-side analysis.

## B. Development items that can start right now without a device (host only)

| # | Task | Deliverable | Depends on |
|---|---|---|---|
| B1 | **Create `soc/mt6897.toml`** (values from MT6897_HARDWARE.md §2: io 0x0c000000+0x14000000, gic_dist 0x0c400000, gic_redist 0x0c440000, uart0 0x11001000, cores 8, core_shift 8, big_cores [4,5,6,7], psci "smc", toprgu 0x1c00a000, spm 0x1c001000, keypad 0x1c00e000, topckgen/infracfg_ao/apmixed/gpio, disp_ovl0 0x14402000, disp1_ovl0 0x14602000, mmsys 0x14000000, mali 0x13000000, gpueb 0x13c00000, ufshci 0x112b0000 and so on) | TOML + `boards.py check` passing | None (can be done with Windows Python) |
| B2 | **Make `tools/devicetree.py` support MT6897**, and generate B1 automatically from the Lenovo dtb (`third_party/lenovo/android_device_lenovo_TB375FC/prebuilts/dtb/dtb.img`) and cross-check | Patch + test | B1 |
| B3 | **Add a boot header v4 path to `chainboot.py`** (v3/v4 headers, page fixed at 4096, no ramdisk/dtb, 64 MiB limit, choice of compression format). Round-trip test with a dummy v4 image (generated with AOSP `mkbootimg`) | Patch + addition to `tests/` | AOSP mkbootimg (WSL, or since it is pure Python it also works on Windows if cloned) |
| B4 | **Remove the hard-coded kernel UART** (`GenericARMPE.cpp:47-103,271`, the `MT6768_*` constants of 0002). Obtain it from `/arm-io/uart0` and enable it with a boot-arg (disabled by default) | Patch (`kernel/export.sh`, following the style of `kernel/patches` / overlay) | Build check after A1 |
| B5 | **Move the loader's hard-coded values to TOML**: `psci-method` (:927), `core<<8` (:1002, :2010), GIC size (:1027), clock-frequency (:1006), pitch limit (:419), 64-bit `L0_ADDR` | Patch | Build check after A1 |
| B6 | **Isolate the loader's MSDC / SPI / touch / camera / pwrap code with `#if`**, and add a check of loader-required blocks to `boards.py` (currently the build fails even when check passes) | Patch + test | — |
| B7 | **Make `start.S` position independent (self-relocation)** and complete the EL2 path of `jump_to_kernel` (`CNTHCTL_EL2`, `CNTVOFF_EL2`, `CPTR_EL2`, `MDCR_EL2`, `HCR_EL2`, `SCTLR_EL1`) | Patch | Verify with QEMU `virt,virtualization=on` (after A1) |
| B8 | **MT6897 version of fbdiag**: CurrentEL, SCTLR, MPIDR, CNTFRQ, GICR_TYPER (VLPIS, Last scan), both OVL pipes (L0_ADDR / PITCH / SRC_SIZE / CON), IOMMU enablement, a warm-reset retention test with DRAM markers | A new set of probes | Build after A1 |
| B9 | Survey alternative log paths: additionally fetch the device_modules repository sparsely (`drivers/misc/mediatek/aee/mrdump/mboot_params.c`, `log_store/log_store.c`, `drivers/gpu/mediatek/gpufreq`, `drivers/misc/mediatek/gpueb`) and document the format (read only, because of GPL) | Survey notes | None |
| B10 | Design the procedure for adding our own `reserved-memory/ramoops` to the vendor_boot DTB (following Lineage's vendor_boot + vbmeta flags 3 approach. dtbo is not changed) | Design notes + scripts (not executed) | B9 |
| B11 | Generate an alternative font for the loader (a free 8×16 PSF → `font8x16[95][16]`) with Python, and remove the macOS dependency | Script | None |
| B12 | Fetch `mt6897-devs/android_vendor_mediatek_kernel_modules` and organize the information around connsys / GPU / panel (for later phases) | Survey notes | None |
| B13 | Analyze `panel-nt36532-dsi-vdo-*.ko`, `nt36532.ko` (the touch FW download procedure) and `gpueb.ko` with Ghidra (JDK 21) | Survey notes | Ghidra installation (approval) |

## C. Verifications to do right after WSL2 is installed

1. `cd ~/hakios/xnu-kernel-mtk-helio && make check` (confirm everything passes including the C parts. The loader `-fsyntax-only` and the 9 driver tests, which had not been run on Windows).
2. `kernel/verify.sh` (passed on Windows with `GIT_CONFIG_NOSYSTEM=1`. Reconfirm on Linux).
3. Install theos + the SDK, then `kernel/deps/setup.sh` → `kernel/build.sh -j4 -k` (x6826b). **The author has not recently rerun the Linux build of mtk-helio**, so this is where reproducibility on Linux is verified for the first time.
4. hakios-xnu-kernel: `scripts/setup-ubuntu.sh --check` → `make kernel-check` (LLVM 20, theos not needed) → `tools/qemu-root.sh` → `make qemu` (boot XNU in QEMU without Apple binaries).
5. Apply the patches B4 to B8 and build the MT6897 loader and kernel. Run regression of the generic parts on QEMU `virt`.

## D. First work on the real device (after BLU is found to be possible)

1. A read-out backup of all partitions. Confirm the connection of the BROM rescue path.
2. Root (patch init_boot with Magisk) → obtain `/sys/firmware/fdt`, `/proc/iomem` and `/sys/module/ramoops/parameters/*`, and complete `board.toml`.
3. Try whether `fastboot boot <stock boot>` can be used (if so, later iterations need no writes).
4. Confirm that Android boots normally with a boot_a that contains the "loader that chains Android only".
5. fbdiag → XNU (`cpus=1`, RAM disk, checkpoint bisection).

## E. What not to do (repeated)

- `fastboot flashing unlock*`, `fastboot flash` and `fastboot erase` without confirmation.
- Writing `preloader`, and `Rescue.cmd` / Firmware Upgrade on a CN device.
- Changing dtbo (the device becomes unbootable from the per-SKU salted AVB verification).
- Writing a vbmeta whose rollback index is not 0.
- Switching to slot B (`_b` is broken from the factory).
- Redistributing Apple SDKs, IPSWs, or images containing them.
- Copying code of Linux drivers (GPL-2.0) into XNU / HakiOS code.
