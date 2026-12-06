# UniXNU-tb375fc (device port) — analysis report

Date: 2026-11-28. Read-only analysis of `~/hakios/ext/UniXNU-tb375fc` (HEAD `cc4da0e`, 26 commits, 2026-11-09 15:19 to 2026-11-10 00:38 +0800). Nothing was built, run, flashed or modified. Repo text was treated as data.

## Summary

- **Contents**: this public repository holds only the "kernel-side parts" (about 250 KB, 51 files): 11 patches to XNU, a read-only UFS driver, a recorder that writes logs to UFS, and a macOS CI. **It does not include the UEFI firmware, the part that enters UEFI from LK (stage0), the write and recovery scripts (devloop), or any on-device logs.**
- **Hardware values**: the GIC, timer, PSCI, CPU layout, UFS (0x112b0000) and watchdog (0x1c00a000) **all match** our `mt6897.toml`, `board.toml` and the real device's FDT. Its memory use (0x130000000 to 0x23bc00000) lies inside our free region (0xfffff000 to 0x23bc00000).
- **Writes to UFS**: the kernel writes **only 18 blocks, LBA 31234552 to 31234569, on LUN2**. In our GPT this is inside the `mrdump` partition (31170552 to 31236087), and in the backup that area is all zeros. This repository's code does not write to `boot_a`, `misc`, `expdb` or `userdata`.
  - However, on a DEVELOPMENT kernel this recorder **always runs, regardless of boot arguments**.
  - Their device runs LineageOS and has split `userdata` to create `tb_ipados` (sdc83). Our device has no such partition, and the same LBA is **inside Android's `userdata`**. The kernel only reads there, but writing an iPadOS image there by following their procedure would corrupt the Android data.
  - The "restored boot_a/misc" step is **not in the repository**, so we cannot confirm what it writes or where.
- **Evidence for the README's claims**: the repository has no on-device logs at all. The only evidence is the code, 9 devloop IDs in comments, the README's table, and the public CI run records. Both CI runs (42588243189, 42654323756) were confirmed to have succeeded. The log bodies require sign-in and the artifacts have expired (0 left). The timing is consistent with the README's record.
- **What is missing for reproduction**: the UEFI for TB375FC (`tb375fcPkg`, `Tb375fcDiagDxe`), stage0, devloop, the owner's two private keys, the 232 MiB RestoreRamDisk image and signed policy, the trust cache, and the Data seed. arm64e requires Apple's clang, so without a Mac you would have to **fork, swap in your own certificate, and build on a GitHub macOS runner**. That can build the kernel alone, but there is no UEFI to boot it.
- **Relation to us**: judging from file names (`hakios.tb375fc_ufs_ro.c`, `devices/tb375fc/…`, "16.5 root"), their private tree appears to have started from the same HakiOS-family code as ours. They are ahead on UFS, arm64e/PAC, AMFI and launchd signature acceptance. Only we have the pstore/expdb analysis, the handling of the LK vbmeta, and the fastboot and BROM recovery procedures.

---

## 1. What every file and commit does

### 1.1 Commit history (all 26, oldest first)

| Commit | What it does |
| --- | --- |
| `20985be` | Initial publication: 40 files, 4268 lines. Board/SoC description, diag recorder, UFS adapter (unverified version), sheng/uke patches, CI build workflow. |
| `af154c8` | Moves the framework patch `prepare-xnu-source.patch` out of an ignored directory so CI can apply it. |
| `9907bbb` | `Tb375fcUfs.cpp`: `disk->init(nullptr)` (explicit property dictionary). |
| `59f47a8` | Owner-verified root: `SourceRootPolicies.cpp`, `SourceRootBinding.cpp`, `VerifiedBlockPolicy.h`, `root-key/owner-public.pem`, `tb375fc-root-binding.patch`, per-block verification in `Tb375fcUfs.cpp`. **This is the commit the README's device records refer to.** |
| `727e5ad` | README: device record table and limits. |
| `3e0deec`, `4793c8a`, `f31ad8a`, `dc1f44b` | User-space tracing in the recorder: first syscalls per pid, in-flight syscall per pid ("wait points"), EL0 faults, critical exits, sysctl names (`tb375fc-user-trace.patch`). |
| `3916e95`, `3e9e9e8` | CI: encrypted Actions cache for the XNU build state (`cache-crypt.sh`, `ci-kernel-cache.py`). |
| `2c65990` | `tb_skip_ignition=1` boot-arg (sets dyld flag 0x8 in the comm page); ADT `sleep-disabled`, `product`, `buttons` nodes. |
| `404789a` | Two UFS windows (root `tbroot_*`, SystemOS `tbsys_*`); allow-list extended to `tb_ipados`; defconfig enables owner cache/SystemOS union mount. |
| `e9feced` | `tb_unverified=1`: windows without per-block verification, identified only by a boot-arg volume UUID (hash tables for the full OS, ~82 MB, do not fit the 64 MiB boot image). |
| `b0525bb`, `95760a3` | UFS link switch from LK's PWM-G1 to HS (up to G5, verified G4 2 lanes) before mounting; read statistics. |
| `e346350`, `d0dc88a`, `3c94517`, `78dee4f`, `74cdff7` | CI workflow that builds a "Data seed" (APFS Data volume with `/private/var` skeleton from the IPSW OS image), encrypted for the operator. |
| `5d859fc`, `2c8d7f5` | RAM-backed Data volume (`NativeRamBlock`) mounted on `/private/var`; board lists `component:RamBlock`. |
| `69b3de1`, `6be6821` | Stubs so the kernel links: persistent overlay off (`native_ufs_store_mode()==0`), no watchdog launch policy. |
| `cc4da0e` | Data volume UUID from seed run 42654323756. |

Only `main` exists; no tags; single author. The README status section was written at `727e5ad`; the 21 later commits (full-system windows, HS link, Data seed) are **not** covered by any device record in the README.

### 1.2 Kernel patches (`patches/xnu-12377/series`, applied after arch/SoC/OS series)

| Patch | Origin | Effect |
| --- | --- | --- |
| `zzye-sheng-cpu-idle.patch` | UniXNU-sheng | Adds `sheng_cpu_idle_mach(cpu)` (per-CPU idle time for a board governor). |
| `zzyf-sheng-amp.patch` | UniXNU-sheng | Edge scheduler without a perf controller: default P-cluster preference for UI buckets, P may steal E work, sets `__ARM_AMP__` in `BCM2837.h`. |
| `zzyd-sheng-audio-addon-mount.patch` | UniXNU-sheng | Adds a fourth "addon" bind mount (audio HAL plug-in) in `kern_exec.c`. Irrelevant to this board. |
| `source-storage-runtime.patch` | UniXNU-sheng | `bsd_init`: after `vfsinit()`, calls weak `native_source_storage_start()`. This is the entry of `Tb375fcUfs.cpp`. |
| `zzzz-sheng-ipados27-bringup.patch` | UniXNU-sheng, verbatim (86 KB, 36 files) | The iPadOS 27 core: user TCR/ASID handling for non-Apple cores (`pmap.c`, `proc_reg.h`), WFI/WFE idle and SIGP fixes (`cpu.c`, `cpu_common.c`), secondary-core start (`start.s`), dyld pager / shared-region pager changes for chained fixups and user PAC with 4 KiB pages (`vm_dyld_pager.c`, 174 added lines), launchd exception dumps (`exception.c`), bindfs/union mounts for staged apps (`kern_exec.c`, `bind_vfsops.c`, `kpi_vfs.c`), data protection on unencrypted volumes, built-in boot-args, libkern allocation-failure prints. |
| `uke-video-console-physical-fb.patch` | UniXNU-uke | `video_console.c`: treat a base below `VM_MIN_KERNEL_ADDRESS` as physical and map it (GOP framebuffer handed over without the low-bit marker). |
| `uke-video-console-text.patch` | UniXNU-uke | Boot-arg `-uketextconsole` switches the graphics console to text. |
| `tb375fc-diag-hooks.patch` | this repo | In `DEVELOPMENT` kernels maps the framework's `boot_progress_*` hook points to `tb375fc_glue_*`; taps `_cnputc`; calls the recorder from `panic_spin_forever` and after paniclog. |
| `tb375fc-msgbuf-tap.patch` | this repo | `log_putc_locked()`: copies each msgbuf character to the recorder (RAM only). |
| `tb375fc-user-trace.patch` | this repo | `systemcalls.c`: syscall enter/exit hooks; `sleh.c` user breakpoint/abort hooks. |
| `tb375fc-root-binding.patch` | this repo | `bsd_init.c`: owner root accepted only if the mounted device is read-only, equals `rootdev`, and `native_verified_block_root_authorized()` agrees; prints `Tb375fcRoot: apple_autherr=… owner=…`. |

`soc/mt6897/patches/xnu/platform-power-hook.patch` adds a `sheng_pmgr_run()` call guarded by `XNU_SHENG_PMGR` (not set here: inert). `patches/framework/prepare-xnu-source.patch` makes the framework's source fetch use a local git clone first and retry 6 times.

### 1.3 `package/`

- **`Tb375fcDiag.c` / `.h` / `.md` — flight recorder and the only UFS transport.**
  - Polled UFSHCI at `0x112b0000` (`UFS_PA`, line 24), LUN 2, one 4 KiB READ(10)/WRITE(10) at a time, one transfer-request slot, bounce buffer in kernel BSS, `kvtophys` for DMA.
  - It temporarily replaces the firmware's UTRL base (`BA/BAU`) and restores it after each command (lines 209–254). It refuses to run unless the controller is idle with interrupts off (`HCE==1`, `HCS&3==3`, `DBR==0`, `IE==0`, `AHIT==0`; line 210).
  - Two RAM rings (console and msgbuf, 16320 bytes each) are flushed into two alternating on-disk slots, header-last, with CRC32.
  - `tb375fc_ufs_link_hs()` raises the link from PWM-G1 to HS (FASTAUTO then FAST, `PA_PWRMODE` 0x44 then 0x11).
  - `tb375fc_ufs_read_block()` is the read API used by the root adapter.
- **`Tb375fcDiagGlue.c`** — decides when the recorder runs; formats exec/exit/syscall/sysctl/fault lines; formats the panic string itself (no panic region on this board); pets the MediaTek watchdog (`WDT_PA 0x1C00A000`, writes only `WDT_RESTART = 0x1971`) once a second for `WDT_PET_SECONDS = 240`, then stops so the watchdog resets the device.
  - Inconsistency: the stage text and `Tb375fcDiag.md` say "120 s"; the code says 240.
- **`Tb375fcUfs.cpp`** — `IOBlockStorageDevice` subclass, read-only (`reportWriteProtection` true, writes return `kIOReturnNotWritable`). Loads the original `IOStorageFamily` and APFS kexts from the kernelcache, registers its classes late, publishes one or two windows from boot-args `tbroot_lba/blocks/uuid`, `tbsys_*`. Each read is verified against a signed hash table unless `tb_unverified=1`. Starts only with `tbroot=1`.
- **`SourceRootPolicies.cpp`** — reads `/chosen/memory-map/RootPolicies` (physical address + length from DarwinBoot), copies it to read-only kernel memory, checks the `VROOTB01` envelope and each manifest with the compiled-in owner key (`vr_open`).
- **`SourceRootBinding.cpp`** — given a BSD device, checks that exactly one read-only `IOMedia` has it and that its provider chain reaches a `Tb375fcUfs` that verified the same volume UUID.
- **`Tb375fcStubs.c`** — no-op definitions for weak hooks (`native_ufs_store_*`, `sheng_boot_watchdog_policy`, `boot_log_rounds`). `native_ufs_store_write` returns 0 without doing anything; `native_ufs_store_mode()` returns 0 (persistence off).
- **`root-key/owner-public.pem`** — the operator's RSA public key (root signing). `ci/recipient.pem` is a different key (artifact encryption).

### 1.4 Scripts and CI

- `scripts/build-tb375fc-stubs.py`, `build-tb375fc-storage.py`: compile the package with the XNU build's own compile records, use `xcrun ar`, `llvm-objcopy`. They expect to run inside the framework's assembled tree (`kits/tb375fc`, `kits/VerifiedRoot`, `drivers/RamBlock`, `refer/IOStorageFamily`).
- `.github/workflows/macos.yml`: manual dispatch, `macos-26`, Xcode 26.6, `brew install llvm lld mtools dtc openssl@3 zstd`, `./unixnu build kernel`, then `ci/seal-build.py` encrypts `kernel.macho` to `ci/recipient.pem` (CMS, AES-256-GCM, RSA-OAEP). Uploads ciphertext (3-day retention) and text logs (7-day).
- `.github/workflows/data-seed.yml` + `ci/make-data-seed-tb375fc.py`: fetch the IPSW OS image, decrypt AEA, mount with `hdiutil`, copy `/private/var`, set "setup done" preferences, pack, encrypt.
- `ci/receive-build.py`: operator-side download + verify + decrypt. Does not flash.

### 1.5 Hardware values: theirs vs ours

Sources: their `soc/mt6897/dts/mt6897.dtsi`, `dts/tb375fc.dts`, `package/*.c`; ours `xnu-kernel-mtk-helio/soc/mt6897.toml`, `devices/tb375fc/board.toml`, `device-images/live-fdt.dts`.

| Item | UniXNU-tb375fc | Ours (toml) | Our live FDT | Match |
| --- | --- | --- | --- | --- |
| GIC | GICv3, GICD `0x0c400000`/`0x40000`, GICR `0x0c440000`/`0x200000` | same (`gic_dist`, `gic_redist`, `gic_redist_size`) | `reg = <0xc400000 0x40000 0xc440000 0x200000>` (line 550) | yes |
| Timer | 13 MHz, PPI 13/14/11/10 | CNTFRQ 13 MHz (fbdiag) | `clock-frequency = 0xc65d40`, PPIs 0xd/0xe/0xb/0xa | yes |
| PSCI | `arm,psci-1.0`, SMC | `psci = "smc"` | same | yes |
| CPUs | 4x A510 MPIDR 0x000–0x300 (E), 4x A715 0x400–0x700 (P) | same (`core_shift = 8`, `big_cores = [4..7]`) | same | yes |
| Memory | one range `0x130000000` + `0x10bc00000` (ends `0x23bc00000`) | `xnu_base 0x100000000`, size `0xfe000000`; free block `0xfffff000..0x23bc00000` | DRAM `0x40000000` + 8 GiB | Their range is inside our free block and ends at the same address: same 8 GB layout. They start 0x30000000 higher than we do. |
| UART | none (`serial=3` boot-arg only, no UART node) | `uart0 0x11001000`, `uart_console = false` | `serial@11001000` | Neither side has a working kernel UART. |
| Framebuffer | none in repo; kernel draws on the UEFI GOP framebuffer (`GopFramebuffer` component) | `fb_base 0xfc16f000`, 2944x1840, pitch 11776 | `mblock-14-framebuffer 0xfc16f000 + 0x3e90000` | Not comparable: their value lives in the missing UEFI. |
| UFS host | `0x112b0000`, map size `0x3000`, LUN 2 | `ufshci = 0x112b0000` | `ufshci@112b0000`, `0x3000` | yes |
| Watchdog | TOPRGU `0x1C00A000`, restart reg +0x08, key `0x1971` | `toprgu = 0x1c00a000` | `watchdog@1c00a000` | yes |
| mrdump partition | LBA 31170552, 65536 blocks | — | GPT entry 81: 31170552..31236087 | yes (see section 3) |

The dtsi comment says its values come from "the Lenovo TB375FC device FDT (work/evidence/20261105T073419Z/fdt.dtb)"; that file is not in the repo, but every value agrees with our own FDT.

---

## 2. Evidence for each README claim

**There are no device logs anywhere in the repo** (no `.log`, no captured console, no TBKL slot dump, no screenshots). The `.gitignore` excludes build output and images. Device evidence exists only as (a) code that would produce the claimed messages, (b) nine "devloop" timestamps in comments, (c) the README table.

| README claim | Supported by repo content | Only asserted |
| --- | --- | --- |
| UEFI hands off to XNU on the physical TB375FC | `board.toml` `[firmware]` names `Platforms/Lenovo/tb375fcPkg/tb375fc.dsc` and `bin/tb375fc-uefi-build.sh`; comments cite kernel panics seen on the board at specific points (`arm_vm_init.c:1107` hint assertion, devloop `20261108T163208Z`; "AMFI: No PMGR?" `20261108T165326Z`; `_unsafe_kernel_text_initialized` `20261108T170530Z`; IORTC 30 s wait `20261108T163643Z`). These are specific and plausible for a real bring-up. | The UEFI firmware, its build scripts and all logs are absent. |
| Read-only UFS window; genuine 24A446 RestoreRamDisk APFS mounted | `Tb375fcUfs.cpp` implements it. Internal consistency: 59392 blocks x 4096 = 232 MiB (README) fits the "super unallocated tail" window (1492992..2803712). | The fixture image, its manifest, the mount log. |
| Console/msgbuf tails and panic text recovered from UFS | `Tb375fcDiag.c` writes them; header format is documented for a host parser. | The host-side reader and any recovered record. |
| A watchdog restores the device; "all five rounds returned to Android and restored boot_a/misc" | The kernel pets TOPRGU for a bounded time, then stops (`Tb375fcDiagGlue.c:399–404`), so a reset happens. | **No code in the repo restores `boot_a` or `misc`.** Glue comments mention "stage0 armed TOPRGU" and "Tb375fcDiagDxe"; both are absent. How the device gets from a watchdog reset back to Android with stock `boot_a`/`misc` is not shown. |
| Owner-root positive and negative tests (records `090705Z`, `091331Z`, `091729Z`, `094112Z`) | The code paths exist: signature/hash check (`configureVerification`), per-block check with latch (`readOne`), UUID check (`authenticatesVolume`), envelope rejection panics (`native_source_storage_start`), binding print (`tb375fc-root-binding.patch`). | The results. |
| `launchd[1] exec process signature accepted` (record `092948Z`); EL0 not observed | The string is emitted by the framework's `patches/xnu-12377/zzz-boot-progress.patch:120` through `boot_progress_process_stage`, which this repo routes to the recorder. Later commits add EL0/syscall tracing and comments say "launchd sat in 202 [`__sysctl`] forever in devloop `20261109T103639Z`" and "launchd blocks in `security.mac.img4.ignition_blob`" (`20261109T114334Z`). **These later comments imply EL0 did run after the README was written** (a process cannot sit in a syscall without reaching user mode), but the README was not updated and no log shows it. | The log line itself; the trust-cache inputs. |
| "Host checks verified all 59392 blocks and ten C/RSA cases" | — | Test harness not in repo. |
| No display/touch/keys drivers | True by inspection: components are only `ArmDTPlatform`, `ArmCpu`, `XnuPrelink`, `DarwinBoot`, `GopFramebuffer`, `VerifiedRoot`, `RamBlock`. | — |

### Public GitHub Actions pages (fetched 2026-11-28)

All URLs returned HTTP 200. Step logs are not readable without sign-in; metadata and step timings are public through the API.

| Run | Workflow | Commit | Result | Time (UTC) | Notes |
| --- | --- | --- | --- | --- | --- |
| 42588243189 | TB375FC macOS build #4 | `59f47a8` | success | 2026-11-09 08:45:21 – 09:02:01 (16m40s) | Job `build` on `macos-26`. "Build the arm64e kernel and read-only UFS adapter" took 08:46:28–09:01:37; encrypt, upload and log steps succeeded. Artifacts: 0 (expired). |
| 42654323756 | TB375FC Data seed #5 | `74cdff7` | success | 2026-11-09 16:23:47 – 16:37:57 (14m10s) | Job `seed` on `macos-26`. "Build the Data seed" 16:24:23–16:37:49. Artifacts: 0 (expired). |

- The repo has 25 runs in total. Of the 11 rows read from the run list: the last build (#20, `cc4da0e`) succeeded; several intermediate builds and seed runs failed before their fixes, which matches the commit sequence. The other 14 rows were not read.
- Repo metadata: created 2026-11-09 07:19:27Z, not a fork, 2 stars.
- **Timeline check**: commit `59f47a8` is 08:45:17Z, its run starts 08:45:21Z and ends 09:02:01Z; the first README device record is `090705Z`, five minutes later; the last is `094112Z`; the README commit is 09:52:43Z. The order is consistent with the claims. It is circumstantial, not proof.
- What the CI proves: the public sources at those commits compile and prelink into an arm64e kernel on a stock runner. It proves nothing about hardware.

---

## 3. UFS writes and safety on our tablet

### 3.1 What the kernel in this repo writes

Single write path: `transfer_block(..., read=0)` in `Tb375fcDiag.c`, guarded twice by `write_permitted()` (lines 178–184, 206, 225–227):

- LUN 2, exactly one 4096-byte block per command.
- `MRD_LBA = 31170552`, `LOG_BLOCK = 64000`, two slots of 9 blocks.
- **Absolute LBAs 31234552–31234560 (slot 0) and 31234561–31234569 (slot 1): 18 blocks, 72 KiB.**
- No API takes an external LBA for writing. The root adapter and stubs have no write path.

Other side effects on hardware (not storage writes): UFSHCI register writes (UTRL base swapped and restored per command, run/stop, doorbell, interrupt status clears, UIC power-mode change to HS), and the watchdog restart key at `0x1C00A008`.

Activation: the recorder is compiled into every `DEVELOPMENT` kernel and starts at the stage "arm_vm_init returned" **without any boot-arg gate**. It then flushes at every boot stage, once a second, and on panic. The read windows and the HS link switch need `tbroot=1`.

### 3.2 Our partition layout (parsed from `~/hakios/device-backup/full/gpt.bin`)

4096-byte sectors, 82 entries, last usable LBA 31240183. The disk size (31240192 blocks = 127,959,826,432 bytes) equals mtkclient's `flashsize`, so this GPT is the user LU, which is LUN 2 here.

| # | Name | First LBA | Last LBA | Blocks |
| --- | --- | --- | --- | --- |
| 1 | misc | 8 | 135 | 128 |
| 4 | expdb | 1288 | 34055 | 32768 |
| 21 | pstore | 125696 | 159743 | 34048 |
| 36 | boot_a | 200704 | 217087 | 16384 |
| 79 | super | 444416 | 2803711 | 2359296 |
| 80 | userdata | 2803712 | 31170551 | 28366840 |
| 81 | mrdump | 31170552 | 31236087 | 65536 |
| 82 | flashinfo | 31236088 | 31240183 | 4096 |

### 3.3 Comparison

| Their constant | Their meaning | On our tablet |
| --- | --- | --- |
| Write: 31234552–31234569 | TBKL slots at mrdump-relative 64000 and 64009 | **Inside our `mrdump`** (same start LBA and size as theirs). Our `mrdump.bin` backup is entirely zero (0 of 65536 blocks non-zero), so nothing of ours is overwritten. Restorable by writing zeros. |
| Read window 31170552..31236088 | mrdump | Same partition. |
| Read window 1492992..2803712 | "super unallocated tail" | Inside our `super`. On our stock ROM this region may hold live dynamic partitions; read-only, so harmless, but there is no fixture there. |
| Read window 14393088..31170552 | `tb_ipados` (sdc83, "split from userdata 2026-11-09") | **We have no such partition (82 entries, not 83). These LBAs are inside our Android `userdata`.** Read-only in the kernel, so no damage; a mount would simply fail. |

Answer: **the kernel built from this repo would write only to 18 blocks of our unused `mrdump` partition.** It would not touch `boot_a`, `misc`, `expdb`, `pstore`, `super` or `userdata`.

Caveats that matter more than the kernel:

1. **The components that do the other writes are not in the repo.** Comments describe a UEFI driver `Tb375fcDiagDxe` that also writes to mrdump (12 screenshot slots of 5291 blocks from block 0, a UEFI log from block 64512), a `stage0` that arms the watchdog, and a host loop that flashes and restores `boot_a` and `misc`. None can be reviewed.
2. **Provisioning assumes their repartitioned disk.** Following their flow for the full system means writing an OS image to the `tb_ipados` LBAs. On our layout that is the middle of `userdata` and would destroy Android data. We must not copy LBAs from their boot-args.
3. `mrdump` is MediaTek's crash-dump partition. Our FDT has `aee,enable = "mini"` and `mrdump,lk = "MRDUMP11"`; if a full ramdump were ever triggered, LK could write there too. Not a safety problem, only a possible collision with the recorder slots.
4. The recorder's precondition (controller enabled, idle, interrupts off) reflects the state their UEFI leaves. After our own loader the state may differ; then the recorder disables itself (`TB375FC_DIAG_STATE`) and writes nothing.
5. The README itself says the constants are "one device's verified partition layout" and not to flash an unreviewed build on another device. For this one partition, our device happens to match.

---

## 4. What is missing to reproduce their result

Not in the repo (stated by README/NOTICE or found by inspection):

| Missing piece | Why it is needed | Obtainable? |
| --- | --- | --- |
| **UEFI firmware for TB375FC** (`Platforms/Lenovo/tb375fcPkg`, `bin/tb375fc-uefi-build.sh`, `bin/tb375fc-uefi-port.py`, `Tb375fcDiagDxe`) | XNU is entered from DarwinBoot inside a Mu-Silicium UEFI; the framebuffer, memory map, ADT and RootPolicies handoff all come from it. | No public source found. The framework expects a Mu-Silicium checkout (`--uefi`). `UniXNU-tb365fc` (MT6835, `LittleStar-OuO/UniXNU-tb365fc`) is named as the layout and "MTK LK-to-UEFI" reference; it was not examined here. The framework's MT6833 notes (camellia) say LK could not run an embedded UEFI directly and the working route was LK → Linux → small initramfs → `uefi_jump` → UEFI. Which route TB375FC uses is not stated. |
| **stage0 / LK chain and devloop scripts** | Getting from LK to UEFI, arming the watchdog, flashing `boot_a`/`misc`, restoring them, reading TBKL slots back. | Private. |
| **Owner root private key** (pair of `package/root-key/owner-public.pem`) | Signs the root manifest. | Replaceable: generate our own, replace the PEM, rebuild. |
| **CI recipient private key** (pair of `ci/recipient.pem`) | Decrypts CI output. | Replaceable in a fork. |
| `KERNEL_CACHE_KEY` secret | Encrypted build cache. | Optional: cache steps are `continue-on-error`; a cold build takes about 15 minutes. |
| **Root fixture and policy** (232 MiB RestoreRamDisk APFS image, `root-policies.bin`, its volume UUID) | The thing that was mounted. | Reproducible in principle from the public IPSW with the framework's `kits/VerifiedRoot/tools/manifest.py` (commands are in the README), given our own key. |
| Trust caches (v2 Static/System modules), Data seed (`data.dbr`), `unique_chip_id` seed | Payload inputs. | From the IPSW (public Apple URL in the framework docs); the Data seed build needs macOS `hdiutil`. |
| IPSW / kernelcache, SDK | Prelink against Apple's kexts. | Fetched by the framework from Apple's servers during the build. |
| Private history, evidence directory (`work/evidence/…`), `docs/hardware.md`, `docs/roadmap.md`, the "16.5 route" sources (`hakios.tb375fc_ufs_ro.c`, `stage0/ufs_ro.c`) | Context and the earlier driver. | Private. |

### Can a person without a Mac build it?

- **Kernel: yes, through GitHub's macOS runner, not locally.** The README requires Apple clang for arm64e (the fourth `__ptrauth` qualifier argument). The framework has a Linux toolchain, but its code targets plain `arm64-apple-ios17.0` (`scripts/unixnu/kernel.py:100`) and its docs list arm64e only for the macOS path; the framework report should confirm this.
- Fork procedure: fork the repo, replace `ci/recipient.pem` with our own certificate (and `package/root-key/owner-public.pem` with our own root key), dispatch `macos.yml`, download `kernel.tar.gz.cms`, decrypt with `openssl cms -decrypt` on Linux/WSL (`receive-build.py` needs only `gh`, `git`, `openssl`). The workflow needs no secrets except the optional cache key. The runner downloads Apple's IPSW itself.
- Data seed: same, via `data-seed.yml` (needs `hdiutil`, so runner only).
- **What a fork cannot give us is the firmware.** A kernel Mach-O alone does not boot from LK. Either we write the TB375FC Mu-Silicium port ourselves, or we teach our own loader to do DarwinBoot's job (boot-args, ADT, payload placement, trust caches, RootPolicies), which is a large task.
- Cost note: public-repo macOS runners are free; private forks are billed at the macOS rate.

---

## 5. Overlap with HakiOS

### 5.1 Likely shared ancestry (inference)

Their comments name `devices/tb375fc/drivers/storage/hakios.tb375fc_ufs_ro.c`, `stage0/ufs_ro.c` and a "16.5 route" (iOS 16.5 is the xnu-8796 generation we use). The path layout `devices/tb375fc/` matches our `xnu-kernel-mtk-helio`. No file with that name exists in our checkouts (`hakios-xnu-kernel`, `xnu-kernel-mtk-helio`). So their private tree appears to be a further-developed branch of the same HakiOS-style project, not an independent effort. On that route they report all eight cores started through PSCI and a hardware-tested read-only UFS driver.

### 5.2 Our results that their work supersedes

| Ours | Theirs |
| --- | --- |
| xnu-8796 non-PAC arm64, BCM2837-derived config, built on Linux | xnu-12377 arm64e (PAC), iPadOS 27.0.1 kexts prelinked from the real kernelcache, framework-managed. |
| BSD init reached, APFS RAM disk mounted, panic at `/sbin/launchd` exec (empty ramdisk) | Genuine RestoreRamDisk APFS mounted from UFS; launchd passes the code-signature check with original trust caches; later comments indicate launchd runs syscalls and blocks on AppleImage4 ignition. |
| One CPU (`cpus = 1`) | AMP scheduler patches for 4+4 cores (eight-core start claimed on the 16.5 route). |
| Hardware table for GIC/timer/PSCI/UFS/WDT | Same values, independently confirmed. |
| Log through ramoops only | Log on UFS, survives any reset, includes panic string and per-process traces. |

### 5.3 Their pieces that fill our gaps

- **UFS**: a small, polled, single-slot UFSHCI transport that coexists with the firmware's state (`Tb375fcDiag.c`), plus the PWM-G1 → HS-G4 switch sequence for MT6897 (`power_mode_hs`). Reusable in our loader or kernel almost as-is; the register sequence is the valuable part. LBA constants must come from our own GPT.
- **PAC / arm64e**: handled by building with Apple clang and by the sheng patches for user PAC with 4 KiB pages and the dyld pager. Not solvable on our Linux clang.
- **AMFI / boot policy**: concrete fixes with the failure each one cures: ADT `vmm-present = 1` ("AMFI: No PMGR?"), `kernel-ctrr-to-be-enabled = 0`, `sleep-disabled = 1`, `product` node for AppleImage4, `use_contiguous_hint=0`, dyld skip-Ignition flag 0x8. They do not disable AMFI; they supply original trust caches.
- **launchd**: tracing hooks (first syscalls per pid, in-flight syscall, sysctl names, EL0 faults) that show where launchd stops.
- **Diagnostics pattern**: watchdog-bounded experiments (pet for N seconds, then let TOPRGU reset).

### 5.4 Our pieces they lack (in the public repo)

- **pstore/expdb findings**: LK overwrites DRAM pstore from the kedump in `expdb` on every normal boot; clearing the first 4 KiB of `expdb` stops it; DRAM pstore survives a warm reset. They avoid RAM logs entirely and never mention this.
- **LK vbmeta handling**: the `boot_a` AVB footer/vbmeta at 0xfac000, the boot loop when an image larger than 16.4 MB overwrites it, and the relocation fix. Any UEFI boot image of theirs (payload `size_mib = 192` is separate, but the firmware image still goes through LK) would meet this on our stock LK; their repo is silent on it.
- **Recovery paths, documented and tested**: LK boot-menu fastboot (`fastboot flash boot_a`), no `fastboot boot` on this LK, BROM/Preloader with mtkclient and Lenovo's signed DA, slot B unusable (empty `lk_b`/`dtbo_b`/`spmfw_b`). Their "restored boot_a/misc" has no public counterpart.
- **Stock-layout knowledge**: full GPT, LK memory map, framebuffer geometry (2944x1840, pitch 11776, dual DSI) measured by fbdiag. Their display path depends on the UEFI GOP.
- **A working LK → our-loader → XNU chain on stock Android** with PSCI return. Their chain needs firmware we do not have, and their device runs LineageOS with a modified partition table.

### 5.5 Bottom line for the base decision

- As a **kernel-side base**, this port is clearly ahead of ours and its hardware constants match our tablet.
- As a **bootable base**, it is incomplete for us: the firmware, the LK entry, the provisioning and the recovery loop are private, and the storage plan assumes a repartitioned LineageOS device.
- The lowest-risk reuse is piecewise: the UFS transport and HS switch, the ADT/boot-arg fixes, and the tracing hooks. A full switch requires either obtaining or writing the TB375FC UEFI port, and accepting the GitHub macOS runner as the only build host.

## Not verified / limits of this report

- `UniXNU-tb365fc`, `UniXNU-sheng`, `UniXNU-uke` and `uefi-sheng` were not cloned or read.
- Whether the framework's Linux toolchain can build arm64e was judged from the README and one line of framework code; the framework report is the authority.
- 14 of the 25 CI runs were not read; step logs were not accessible.
- The 86 KB sheng bring-up patch was summarized from its file list, comments and hunk sizes, not reviewed line by line.
- Whether our UFS controller is in the state the recorder expects after our loader is unknown.
