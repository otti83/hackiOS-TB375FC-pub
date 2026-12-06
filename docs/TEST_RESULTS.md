# TEST_RESULTS — verification actually performed, and the results

Date: 2026-11-27. **No** device operation (adb / fastboot / USB / flashing / reboot) was performed.
The repository scripts were read beforehand and confirmed to contain no device operations or network writes, and were then run on
**copies in a scratch area** (the original clones were left unchanged).

## 1. Constraints of the execution environment

- There is no clang / cc / make / zig / qemu, so **verification that needs C compilation (loader build, driver unit tests, XNU build, QEMU boot) could not be done**.
- `python3` is a Store stub, so a shim to Python 3.13 was placed in the scratch area and run with `PYTHONUTF8=1`.
- Pure-Python packages were installed only in a throwaway venv (`fdt`, `extract-dtb`, `pyelftools`, `macholib`).

## 2. xnu-kernel-mtk-helio (`fa0e15f`)

| # | Command | Result | Interpretation |
|---|---|---|---|
| 1 | `python3 tools/components.py check` | **OK** `components: 13 pinned, each as its script fetches it` | Pinning of external inputs is consistent |
| 2 | `python3 tools/boards.py check` | **OK** `boards: 0 board(s) and 1 SoC file(s), all consistent` | The main branch contains no device package (it is on the `devices` branch) |
| 3 | `python3 tests/tools_test.py` | **OK** `Ran 10 tests ... OK` | TOML loading, board check, header generation |
| 4 | `python3 tools/boards.py --alone --devices tests/devices --soc-dir tests/soc gen --out <tmp>` | **OK** `hakios_board_table.h`, `phone-a/hakios_platform.h` generated | Checked the constants in the generated headers (`HAKIOS_SOC_*`, `HAKIOS_LOADER_*`, `HAKIOS_RAMOOPS_*`, `HAKIOS_DISPLAY_*`) |
| 5 | `python3 tests/bootargs_test.py` | **FAIL** (1 failure, 1 error) | `tools/bootargs.py:82` keys on a backslash path (Windows-specific). Re-checking with paths normalized to `/` gives `docs/boot-args.md matches render(): True` → **the repository itself is fine** |
| 6 | `bash tools/lint.sh` | **FAIL** `home path: fw-wifi` / `old name: fw-wifi` | The tracked symlink `fw-wifi` → `/Users/wryzzew/darwin-redwood/fw-wifi` became text on Windows. **The author's home path being committed is a genuine upstream problem** |
| 7 | C part of `make check` (loader `-fsyntax-only`, 9 driver tests) | **Not run** | No compiler |
| 8 | `bash kernel/verify.sh` (fetching xnu-8796.121.2 at depth 1) | First run **FAIL** (3751 files treated as "changed") → second run with `GIT_CONFIG_NOSYSTEM=1` **PASS (35 s)** `verify.sh: ok: xnu-8796.121.2 + 104 overlay files + 7 patches assemble and export back unchanged` | **The kernel source is reproducible byte for byte from the pinned commit**. The first failure was caused by `core.autocrlf=true` in Git for Windows |
| 9 | `python3 -I tools/apfs/test_sparse.py` | **OK** `9 cases, 0 failed` | |
| 10 | `mkapfs.py -z` twice with the same output name | **OK**, SHA-256 identical | Deterministic. However the container UUID is generated from the output file name (`mkapfs.py:923`), so a different name gives a 72-byte difference |
| 11 | `apfs.py census` | **FAIL** | `os.pread` (POSIX only, `apfs.py:184`). Windows-specific |

## 3. hakios-xnu-kernel (`62e09f85`)

| # | Command | Result | Interpretation |
|---|---|---|---|
| 12 | `python3 tools/boards.py check` | **OK** `1 boards, 1 SoCs: ok` | |
| 13 | `python3 tools/components.py check` | **FAIL** `mu-silicium: pinned-in 'arch/arm64/boot/uefi/BASE' is not a file of the repository` | **A genuine inconsistency in the repository** (presumed leftover from the move to hakios-uefi) |
| 14 | `bash kernel/verify.sh` (xnu-12377.121.6) | **FAIL** | `kernel/lib.sh:141` passes an MSYS path to native git (Windows-specific). CI passes on Linux |
| 15 | `python3 workbench/boards_test.py` | **FAIL** 54 failures, 1 error | All are path separators / `WinError 193` (Windows-specific) |
| 16 | `python3 workbench/bootargs_test.py` | **FAIL** 1 | Same as above |

## 4. Verification of the upstream XNU tags

| # | Contents | Result |
|---|---|---|
| 17 | `git ls-tree` of `xnu-8796.121.2` and `xnu-12377.121.6` | Both tags resolve to the commits listed in `UPSTREAM`. **No** case-collisions, symlinks or NTFS-forbidden characters (4995 / 6113 files) |

## 5. Analysis of the Lenovo image and DT

| # | Contents | Result |
|---|---|---|
| 18 | Unpacked `prebuilts/dtb/dtb.img` with the self-made `fdt2dts.py` | Android DT-table (magic `d7b7ab1e`), 1 entry, FDT v17, 411,816 B → `decoded/TB375FC_dtb.dts`. Values match MTK's `mt6897.dts` line by line (Lenovo's base DTB is plain MTK standard) |
| 19 | Unpacked and diffed `dtbo_TB375FC.img` / `dtbo_TB373FU.img` | 69 fragments. The only difference is `product_region` (PRC / ROW) (plus the AVB salt, which is on the BoardConfig side) → **TB375FC and TB373FU hardware is identical** |
| 20 | Header and IKCONFIG extraction of the prebuilt `Image.gz` | 6.1.173-android14-11, text_offset 0, image_size 0x22b0000, flags 0xa. `CONFIG_PSTORE_RAM=y`, `SERIAL_8250=y`, `EARLYCON=y`, `GIC_V3_ITS=y`, 4K page, VA_BITS=39 |
| 21 | modinfo / strings of the stock .ko files | The stock kernel is 6.1.138-android14-11. `mali_kbase_mt6897_r44.ko` (CSF r44p1, requires `mali_csffw.bin`), `gpueb.ko` (no FW-load string), `mediatek-drm.ko` (`atag,videolfb`), panels `panel-nt36532-dsi-vdo-{boe,tianma,tianma-paper}.ko` |
| 22 | Full read of `TB375FC_LK_patch.py` | Not executed. Confirmed to be a patch that replaces the region-check function with `ret` (BOOTLOADER.md) |

## 6. Not done (with reasons)

| Item | Reason | Condition to do it |
|---|---|---|
| Loader build / syntax check | No compiler | WSL2 + clang/lld |
| 9 driver unit tests | Same | Same |
| Reproducing the XNU kernel build | Needs theos, the SDK and WSL (all require user approval) | BUILD_ENVIRONMENT.md §4 |
| QEMU boot test | No QEMU. mtk-helio has no QEMU harness; use the hakios-xnu-kernel side (`make qemu`) | WSL2 + qemu-system-arm |
| Analysis of real device boot / vendor_boot / init_boot images | Stock firmware not obtained (only the prebuilt dtb/Image were analyzed) | Read out from the device, or the official package |

## 7. Re-verification on WSL2 Ubuntu 24.04 (2026-11-28)

Environment: WSL 3.0.5 / kernel 6.18.58.1, Ubuntu 24.04 (on C:, user `<user>`), 12 GB memory, 4 cores. Installed with `scripts/wsl/setup-ubuntu.sh`.
Tools: clang 18.1.3 (default) + clang-20 20.1.2, LLD 18.1.3, QEMU 8.2.2, DTC 1.7.0, 7-Zip (apt `7zip`).
Clones (`~/hakios`, ext4): xnu-kernel-mtk-helio `fa0e15f`, hakios-xnu-kernel `62e09f85`, AOSP mkbootimg `d2bb0af`, AOSP avb `6a94cd7`.

| # | Command | Result |
|---|---|---|
| 23 | `make check` (xnu-kernel-mtk-helio) | **All passed**. `lint: ok`, `boards: ... all consistent`, tools_test 10 OK, bootargs_test 7 OK, **`tests: the loader compiles for the stand-in phone`** (the loader compile check that could not be done on Windows), all 9 driver unit tests (input_queue, station, apple80211, sparse_driver, guard, audio_device, battery_driver, keys_driver, example_pwrkey) ok (84 items), `tests: ok`. One warning: `-Wmaybe-uninitialized` at `hakios_apple80211.c:705` |
| 24 | `kernel/verify.sh` | **Passed** `xnu-8796.121.2 + 104 overlay files + 7 patches assemble and export back unchanged` (`GIT_CONFIG_NOSYSTEM` not needed) |
| 25 | hakios-xnu-kernel `scripts/setup-ubuntu.sh --check` | check / kernel / loader / qemu are all present. Only phone lacks `fastboot adb` (deliberately not installed; adb/fastboot are used on the Windows side) |

→ It is confirmed that the items that failed on Windows (§2 #5, #6, #7) were all Windows-specific problems.

## 8. Reproducing the XNU kernel build (Phase 1, 2026-11-28)

Script: `scripts/wsl/build-xnu.sh` (fetch theos, toolchain and SDK → `tools/device.py add x6826b` → `kernel/assemble.sh` → `kernel/deps/setup.sh` → `kernel/build.sh -j4 -k`).

| Input | Pinned value |
|---|---|
| theos | `8167f59de02fd32cf45b16bfcb1330dfa5c9974c` |
| theos Linux iOS toolchain (L1ghtmann/llvm-project latest, `iOSToolchain-x86_64.tar.xz`) | SHA-256 `a72a7a577e2fbe2838b6b5e9c72034fa7d114af96f0e1d4b016f18730ce4056e`, ld64-609 |
| theos/sdks (iPhoneOS16.5.sdk) | `0222fd5413cf4b9af096f37b4621afa2688572f7` |
| xnu-kernel-mtk-helio / devices (x6826b) | `fa0e15f` / `d27f546e2dca` |
| XNU | xnu-8796.121.2 (assemble: 181 files added or changed) |

| # | Result |
|---|---|
| 26 | First run: **failed** at stage 2 (exporthdrs) of `kernel/deps/setup.sh` — `hostinc/hostcompat.h:44: 'uuid/uuid.h' file not found`. **The `uuid-dev` package is missing from the repository's dependency list (`kernel/deps/setup.sh:12-14`)** (an undocumented dependency when reproducing on Linux; added to `scripts/wsl/setup-ubuntu.sh`; a candidate for an upstream report) |
| 27 | Second run (after adding `uuid-dev`): **succeeded**. `kernel/build.sh -j4 -k` took 281 s (N100, 4 cores). Artifact `mach.development.bcm2837`: Mach-O 64-bit arm64 executable (NOUNDEFS\|PIE), 14,620,288 B, SHA-256 `b1286b8d161feb62402e1ae74f5bb81b6aa6a47c26966f90c16108e964bf3fd2`. Only the known harmless errors of the lldbmacros stage |

→ **Confirmed that the Linux build path of mtk-helio (which the author had not re-verified) is reproducible on WSL2 Ubuntu 24.04**. macOS is not needed.
Reproducibility of the binary (identical hash) is not verified (the build time goes into the version string).
**Not done**: QEMU boot, building the system image (IPSW 20F66) and user space.

## 9. Implementation for MT6897 (branch `mt6897`, `port/patches/` 0001–0007)

| # | Verification | Result |
|---|---|---|
| 28 | `tools/boards.py check` with `soc/mt6897.toml` + draft `devices/tb375fc/board.toml` | `boards: 2 board(s) and 2 SoC file(s), all consistent` |
| 29 | Build the loader with the TB375FC draft (before the fix) | **Only 2 errors**: `HAKIOS_SOC_MSDC0` undefined in `msdc.h`, and `HAKIOS_SOC_DEBUG_CORE0` undefined (fewer than Agent A predicted). Build succeeded after the fix, 35,836 B. The reference x6826b still builds |
| 30 | Verifying the loader's position independence: link the same object at 0x40000000 and 0x42280000, apply the relocation table (107 entries, all `R_AARCH64_RELATIVE`) to the former with a delta of 0x2280000 → does it match the latter byte for byte? | First **mismatch**: lld writes 0 at the RELA relocation targets, which exposed a bug where the shortcut "skip relocation when running at the link address" ran with null pointers. Added `--apply-dynamic-relocs` and it **matches** (0 differences outside `.rela.dyn` and `.dynamic`). Also matches on x6826b (121 entries). Added as a permanent test in `tests/run.sh` |
| 31 | Rebuild the kernel (after the UART change) | Succeeded (incremental build 13 s). SHA-256 `c4f0c5b1…6535`. 0 occurrences of the string `0x11002000` and 2 of `mtkuart` in the binary |
| 32 | `tests/chainboot_test.py` (v2, v4, uncompressed, size limit, rejection of LZ4 / unknown versions) | 5 OK |
| 33 | Built a v4 image from the TB375FC's real GKI `Image.gz` (14,302,262 B) with AOSP `mkbootimg --header_version 4`, prepended the loader + payload with `chainboot.py`, then read it back with AOSP `unpack_bootimg` | **Match** (loader, Image 35,645,952 B at 0x40000, payload position, res2/res3) |
| 34 | End to end (host only): built XNU (14.6 MB) + 4 MB APFS root → XNUP payload 18.8 MB → v4 boot image with the TB375FC loader | **19.7 MB** (fits in the 64 MiB boot partition, about 44 MB left). Contains draft values, so **must not be flashed** |
| 35 | Built fbdiag (MT6897 probes added, position independent) for both boards and generated v4 / v2 images | Succeeded (tb375fc 47,116 B) |
| 36 | Applied `tools/devicetree.py` to the stock TB375FC DTB and compared with the hand-written `soc/mt6897.toml` | Before the fix: cannot read under `/soc`. After the fix: **every DT-determined item matches**. Found and fixed 2 mismatches along the way (with a 3-level CPU the top core cpu7 has a lower capacity-dmips-mhz, 0x400 < 0x438 → treat "larger than the minimum" as big; the display IOMMU bank `common-disp-iommu-bank1` was falsely detected → decide by an exact-match compatible string). Only `uart_console` and `mfgcfg`, which need a judgment, are hand-written |
| 37 | `make check` at each stage | All rc=0 |

## 10. QEMU boot test (hakios-xnu-kernel, 2026-11-28)

Target: `hakios-xnu-kernel` @ `62e09f85` (xnu-12377.121.6, **generic arm64 / Qualcomm-family tree**). Linked with LLVM 20's `ld64.lld` (no theos needed), `make qemu` (QEMU 8.2.2 virt, GICv3, PL011, edk2 UEFI, Cortex-A76, a root without Apple binaries).

| # | Contents | Result |
|---|---|---|
| 38 | `make kernel-check` (`XNU_CLANG_DIR=/usr/lib/llvm-20/bin`) | **Succeeded** (617 s) |
| 39 | `workbench/qemu_boot_test.sh`: UEFI → loader.efi → XNU → own launchd/shell, about 30 items including files, processes, signals, mmap, kqueue, IOKit, IOSurface drawing | **All items ok, no panic** |
| 40 | `workbench/qemu_post_test.sh` (XNU's own POST tests) | **34 tests, 1480 checks passed, 0 failures** |
| 41 | `workbench/qemu_smp_test.sh` (4 CPUs via PSCI, 1 CPU) | **All items ok** (4 CPUs running concurrently, locks, signals, 1-CPU configuration) |
| | `make qemu` as a whole | rc=0 (574 s) |

**Meaning and limits**: it was confirmed that on this Windows/WSL2 host XNU can be built, booted under QEMU and self-tested.
It also showed that the generic parts of GICv3, Generic Timer, PSCI SMP, VM, APFS and IOKit work in that environment.
However, this is the **UEFI path, not the MediaTek loader (mtkloader)**, and not the xnu-8796-based mtk-helio kernel. **It shows nothing about running on a real MT6897 device (LK, UART, the real GIC-600/700 layout, ramoops, display, UFS)**.

**Caution: nothing has booted on a real MT6897 device.** The device-related parts (load location, entry EL, log path, display) can only be confirmed by the device tests from Phase 0 onward. There is not a single result showing that "it runs on MT6897".

## 11. First XNU boot on the real MT6897 device (TB375FC) (2026-11-28 14:03)

| # | Contents | Result |
|---|---|---|
| 42 | Wrote `boot_a` with the loader (64 MiB with the footer to which vbmeta was moved) using `dd` as Android root, checked the sha256 of the whole, then rebooted | **Success**: LK accepted it and Android (6.1.78) booted from the loader (46 s) |
| 43 | After erasing the old kedump header in `expdb`, wrote `HAKIOS:BOOT-XNU` to pmsg and ran `adb reboot` | **XNU booted**: loader → XNU (xnu-8796, Darwin 22.5.0) → initialization of VM, zones, IOKit, MAC and BSD → mounted the APFS root on `md0` → reached `load_init_program` |
| 44 | Starting init | `panic: Process 1 exec of /sbin/launchd failed, errno 2` (as expected: the RAM disk holds only an empty `root.apfs` and no launchd). XNU returned to the loader, which saved XNU's log (30,502 bytes) to pstore and returned to Android by a PSCI reset (91 s) |

- Full log: [xnu-first-boot-tb375fc-2026-11-28.log](xnu-first-boot-tb375fc-2026-11-28.log) (taken from Android's `/sys/fs/pstore/console-ramoops-0`)
- The caution above ("nothing has booted on a real MT6897 device") is superseded at this point. **On a real MT6897 device, XNU ran as far as BSD initialization and starting init.**
- Background and cause analysis: [BOOTLOOP_ANALYSIS.md](BOOTLOOP_ANALYSIS.md) (vbmeta), [PSTORE_ANALYSIS.md](PSTORE_ANALYSIS.md) (LK overwriting pstore), [RECOVERY.md](RECOVERY.md) (recovery procedure)

## 12. UniXNU (iPadOS 17.7.11 kernel) booted to init on the real TB375FC (2026-11-29 14:35)

- **Boot chain**: LK → loader (`mt6897-uefi` 99f1bc4) → UEFI (`SILICIUM_UEFI-2b-alpha.fd`) → UniXNU menu → DarwinBoot → XNU (xnu-10063, 30 kexts prelinked) → root on the RAM disk (md0) → self-made `/sbin/launchd` (pid 1)
- **boot_a image**: `loader-payload-boot_a-full-v7.bin` (`3775e72f…`)
  - Written with `dd` as Android root, then the whole was read back and compared.
  - On a normal boot with no boot request, Android booted in 46 s.
- **Result shown on screen** (transcription of the photos: [../logs/stage2b-v7-uefi-xnu/SCREEN.md](../logs/stage2b-v7-uefi-xnu/SCREEN.md))
  - XNU progressed in this order.
    1. K1 to K13
    2. IOKit (AMFI, APFS)
    3. `bsd_init`
    4. Mounted md0 as the root
    5. `exec process signature accepted`
  - init printed its every-10-seconds message (heartbeat) 15 times.
  - After that, as designed, the screen was frozen at the 150 s observation limit.
- **Cause of the v5 and v6 failures** (black screen, green noise, the watchdog not working)
  - At first it was presumed to be WFI, but **correction**: with `cpus=1`, WFI is never executed (found while working on v8).
  - The leading hypothesis now is that after the watchdog or PSCI starts a reset, it stops partway.
  - To be checked in v8 (running the B, C and A confirmations).
  - Analysis: [../notes/unixnu-analysis/stage2-xnu-v7-run.md](../notes/unixnu-analysis/stage2-xnu-v7-run.md)
  - Plan: [../notes/unixnu-analysis/stage2-v8-plan.md](../notes/unixnu-analysis/stage2-v8-plan.md)
- **Notes**
  - On this device a forced power-off is **power + volume down for about 10 seconds**. The power button alone does not turn it off.
  - Powering off erases the DRAM log. From v7 onward, the text shown on the screen is used as the log.
