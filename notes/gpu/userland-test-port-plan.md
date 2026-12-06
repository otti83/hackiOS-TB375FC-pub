# Plan for porting MaliMetal gpu-test (vk_test / PanVK) to run on the TB375FC (iPadOS 17.7.11)

2026-12-01. Read-only investigation (no device, no commits, no builds). Evidence is given as "file:line".
[Confirmed] marks what was verified from files or a dry-run; [Presumed] marks what was not verified.

Abbreviations:
- `X` = `/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/tree/.cache/xnu-work` (WSL. The tree that built the current kernel, with the whole series applied)
- `E` = `third_party/gpu-compare/UniXNU-evb10`
- `R` = `third_party/gpu-compare/UniXNU-rk3588-common`
- `M` = `third_party/gpu-compare/MaliMetal/usertest`
- `U` = `/root/stage2/UniXNU`
- `D` = `/root/stage2/device-tb375fc-17` (mirror in `stage2-out/device-tb375fc-17`)

## 0. Conclusion (summary)

- **The sandbox grant (the MaliService user client) is already in.** `zzw-native-adreno-sandbox-grant.patch` and `zzwb-*` are on lines 50 and 51 of the arch series. `gpu-test` is in the default allow list in Mali.cpp.
- **Three things are missing.**
  1. An exec hook (the kernel writes the test files it holds out to Data and launches them as init)
  2. Permission for mmap(PROT_EXEC)
  3. UCT (making `mrs ctr_el0` readable from EL0)

  The WC flush is optional (second stage). For all of these, the evb10 and rk3588-common patches can be used as is or almost as is. `patch --dry-run` against our xnu-10063 tree succeeded for all of them.
- **The minimal way to launch is to create a test-only entry.** gpu-test runs as init (PID 1) and does not exit. The run ends with a 600 s STOP and a PSCI reset. launchd is not started, but the everyday entries are unaffected.
- **The trust bundle is built with UniXNU's `scripts/trust-append-module.py`.** The original 2 modules are left byte-identical and the owner module is appended as the 3rd. Its SHA is added to `board.toml [payload] trust_cache_sha256` to pin it.
- **gpu-test.c needs a fix in one place.** The GPU_ID CHECK is hard-coded to the G610 value. Without a fix it does not proceed to the Vulkan test.
- **The PanVK ICD has not been built yet.** So the first run uses `ICD=none` and exercises only the kernel API part.

## 1. What gpu-test needs from the XNU side, and the state of our kernel

| Requirement | Evidence (gpu-test side) | Our kernel | Source to port from, and whether it applies |
|---|---|---|---|
| **A. exec hook** (write the in-kernel test files to `/private/var/evb10` on Data and make it the first init candidate) | The comment at the top of `M/build.sh` (gpu_files.inc and evb10-exec=1). `M/gpu_test.c:6-7` (runs as init and does not exit) | **None.** A similar mechanism is `offline-owner-z-air-init.patch` (`X/bsd/kern/kern_exec.c:8219-8228`, which execs `/private/var/tmp/air-native` with `offline-air-init=1`). However the path is fixed, it panics on failure, and the build gate `XNU_NATIVE_AIR_INIT` defaults to 0 (`U/scripts/build-xnu-4k-baseline.sh:500-514`). It also has no feature to write files out | Use **only hunk #1 (the kern_exec.c hook)** of `E/patches/xnu/evb10-userland-mounts.patch`. In the dry-run it applied with offset 2 (`X/bsd/kern/kern_exec.c:8062`) [Confirmed]. The body (`E/patches/tools/evb10-userland-mounts.c.inc`) **cannot be used as is**. It assumes `native_emmc_*` (Rk3588Emmc), VOP/CRU MMIO, and a Data mount (same inc:139-147, 2219-2276). Only the necessary parts are extracted and moved over (S3 in §4) |
| The side where the kernel holds the files | `Mali.cpp:2903-2918` (`kTestFiles`, `__has_include("gpu_files.inc")`), `:2946-2953` (`mali_test_file`) | **Already there.** It uses Ken-u/Mali 7167b67 as is, and `patch_mali_mt6897.py` does not touch this part either. There is no `.inc`, so there are currently 0 entries | No change needed. `build-tb375fc-legacy-display.py:229-238` writes Mali.cpp to `OUT/mali/` and compiles it. Placing `gpu_files.inc` in the same directory lets `__has_include` pick it up [Presumed; `#include "…"` searches the file's own directory first, so confidence is high] |
| **B. Permission for mmap(PROT_EXEC)** | dyld maps dylibs on the Data volume as executable. On evb10 it was rejected with EPERM (`E/.../evb10-userland-mounts.c.inc:2146-2151`). Same 21H461 profile. The targets are vk_test's ICD and libtiny (`M/vk_test.c:39, 112`) | **None** (`X/bsd/kern/kern_mman.c:621-624` has no hook) [Confirmed] | `E/patches/xnu/evb10-mmap-grant.patch` **applies as is** (dry-run succeeded) [Confirmed]. Of the callee `evb10_mmap_grant()` (inc:2153-2183), only the part for the exec directory is kept and moved over |
| **C. UCT** (read CTR_EL0 from EL0) | `M/vk_test.c:29-32` (`mrs ctr_el0`). Mesa's `util/cache_ops_aarch64.c` does the same (comment in `R/patches/xnu/rk3588-sctlr-uct.patch`) | **None.** `X/osfmk/arm64/proc_reg.h:531` has `SCTLR_EXTRA (0)`. UCI (DC CIVAC) is enabled by default (`:644-649`) | `R/patches/xnu/rk3588-sctlr-uct.patch` **applies as is** (dry-run succeeded) [Confirmed]. The A510 and A715 of the MT6897 both have 64 B cache lines, so the value is the same whichever core reads it [Presumed] |
| **D. D-cache flush when switching to WC** | The problem of stale lines being written back to pages that turned WC, such as IOSurface (`R/patches/xnu/rk3588-wc-batch-flush.patch`). Not required for vk_test's compute test [Presumed] | **None** (`X/osfmk/arm/pmap/pmap.c:10751, 10878` are original) | `rk3588-wc-batch-flush.patch` **applies with offset 12 for all 3 hunks** [Confirmed]. It touches pmap, so it is deferred to the second stage and will be added after review |
| **E. Sandbox grant** (opening MaliService's UC) | `M/gpu_test.c:105-121` (IOServiceGetMatchingService and IOServiceOpen) | **Already there.** `zzw-native-adreno-sandbox-grant.patch` and `zzwb-native-sandbox-grant-set-properties.patch` (`U/profiles/arch/arm64/patches/xnu/series:50-51`, `X/iokit/Kernel/IOUserClient.cpp:4056`). `gpu-test` is in the default allow list of `serviceRegister()` in Mali.cpp (`Mali.cpp:2891`). In any case PID 1 runs outside the sandbox | No change needed |
| F. Keeping the output in the log | gpu-test writes to `/dev/console` (`M/gpu_test.c:100-103`) | **Already there.** km output goes from `console_write_char` to `console_write` (`X/bsd/dev/arm/km.c:257`, `X/osfmk/console/serial_console.c:637`). `hakios-ramoops-console.patch` sends it to pmsg and the on-screen log at the entry of console_write (`D/patches/xnu/hakios-ramoops-console.patch:934`) | No change needed [Confirmed: the path was verified by reading. Not verified on the device] |
| G. trust cache (cdhash of ad hoc signed Mach-O) | Stages 3-4 of `M/build.sh` | Only the original bundle is present (`7416ca4f…`, 2 modules, entries 2478 and 76) [Confirmed: read with python] | Covered in §3 |
| H. Launch constraints | — | `zzyc-owner-skip-launch-constraints.patch` and `sheng-no-lc=1` exist (o_args of v26-menu) | No change needed [Presumed] |

Note (fix to gpu-test itself for G615; not the kernel):
- The `CHECK(... info.gpu_id == 0xa8670005 ...)` at `M/gpu_test.c:129` is the G610 value. On G615 `failures` becomes 1 and it does not proceed to the Vulkan test at the `if (!failures)` on `:281`. The value must be matched to the measured value from the device's m3 log or from the DEV_QUERY line of gpu-test. 0xb8a31030 in `notes/gpu/mesa-26.3-rebase.md:93` is an unverified value. The fix should be done the same way as `patch_mali_mt6897.py` (do not change the original file; apply only to the generated copy).
- The hand-assembled job at `M/gpu_test.c:140-233` is believed to be the same instruction sequence as M3b. The kernel's m3b succeeds on G615, so it is expected to pass [Presumed].

## 2. How to launch (without breaking the everyday iPadOS boot)

- In evb10's mechanism, `evb10_init_override()` replaces the first init candidate (`inc:2185-2197`). gpu-test becomes PID 1 and **launchd is not started**. gpu-test does not exit (it prints an idle line every 10 s at `gpu_test.c:360-367`). This is because init dying would cause a panic.
- There is no existing way to "run the test and then continue to launchd". There are two candidates, and neither is recommended.
  - (a) Call `execv("/sbin/launchd")` at the end of gpu-test. The `init_envp` that `native_owner_cache_prepare()` builds (`X/bsd/kern/kern_exec.c:8187-8190`) would no longer be passed to launchd, and settings such as dyld's would be lost.
  - (b) Overlay `/private/var/ngpu/daemons` from UniXNU's `zzy` onto `/System/Library/LaunchDaemons` and launch it as a LaunchDaemon. adrenoprobed, which uses the same mechanism, is recorded as "never launched" (`U/docs/devices/alioth.md:475`). iPadOS's launchd probably does not read this directory.
- **Recommended: create a test-only entry `g`.**
  - Its arguments are v26-menu's `o_args` plus the following: `mali=7` + `hakios-gpu-exec=1` (a new boot-arg, same meaning as evb10-exec) + `hakios-stop-after=600`
  - The default entry stays `o` or `u` and is not changed.
  - The Data mount (`native_owner_data_prepare`, `kern_exec.c:8196`) completes before the init exec. So the hook can write to Data.
  - On failure (no Data, no file, exec refused), it falls back to the normal launchd, as in evb10 (comment at `inc:2085-2090`, `:2099-2105`).
  - The run ends naturally with a 600 s STOP and a PSCI reset. This matches the memory rule "runs must end by themselves".
  - It does not trip `hakios-stall=45`. gpu-test prints a log line every 10 s even while waiting for the service (`gpu_test.c:110-116`).
- **The only side effect on Data is writing `/private/var/evb10/*`.** The method of distributing files via UniXNU's `sheng-gpu-addon=1` is **not used** here. This is because after writing the files, `native_gpu_addon_prepare()` also runs the following 3 things (`X/bsd/kern/kern_exec.c:7671-7673`), which would touch the persistent Data store.
  - `native_cryptex_os_view`: union-mounts onto `/private/preboot`
  - `native_gestalt_cache_drop`: unlinks the MobileGestalt cache every time
  - `native_ls_store_drop`: deletes the LaunchServices DB once

## 3. How to build the owner trust bundle

- **The tool that evb10 uses is not at hand.** `uefi-evb10/tools/xnu-probe/make-owner-trust-bundle.py` (`TOOLS=...` in `M/build.sh`) is not included in third_party.
- **UniXNU has two tools with the same role.**
  - `U/scripts/make-owner-trust-bundle.py`: after confirming that the sha of the original bundle is `7416ca4f…` (`:12-14`), it places the owner module at the **front**. However its input is fixed to the Adreno path (`build/adreno-metal-plugin/trust.json`) (`:19-32`).
  - **`U/scripts/trust-append-module.py IN OUT CDHASH...`** (generic): copies the original modules byte for byte and appends a version-2 module with the cdhashes sorted in ascending order at the **end**. The hash type is 2.
- **Recommended: use `trust-append-module.py`.**
  - Module 0 (static) is left as the original. According to the description at `U/scripts/bundle-ipsw-trust.py:4`, the 2nd and later modules are loaded as engineering.
  - evb10 with the same 21H461 profile also boots with a bundle that has an owner module added (the 2nd entry of trust_cache_sha256 in `E/board.toml`).
  - After output, run the same structure check (DarwinBoot's ValidTrustCaches) as `make-owner-trust-bundle.py:44-61`.
  - In addition, confirm that the byte sequences of the original 2 modules are identical to `ipsw-trust.bundle`.

  Command example:
  ```
  python3 $U/scripts/trust-append-module.py /root/stage2/rootfs-out/ipsw-trust.bundle /root/stage2/rootfs-out/gpu-owner-trust.bundle <cdhash of gpu-test> <libtiny> [<libvulkan_panfrost>]
  ```
- **The input cdhashes are obtained with `M/cdhash.py`.** It is the first 20 bytes of the SHA-256 of the CodeDirectory. The signature is lld's `-adhoc_codesign`, and the CD page size is 4 KiB. Every time a file changes, redo: cdhash -> bundle -> kernel (the files are inside the kernel) -> payload.
- **Use in the payload**
  - `U/scripts/unixnu/payload.py:120-127`: `--trust-cache FILE` is rejected unless its sha256 is included in `trust_cache_sha256`. `--owner-trust-cache FILE` skips the allow list (`U/scripts/unixnu/cli.py:35`).
  - Currently the profile's value is used as is: `["7416ca4f…", "8900d6a9…"]` (`U/profiles/os/ipados-17.7.11-21H461/profile.toml:42`). Our board.toml has no `trust_cache_sha256`.
  - **Recommended: add `trust_cache_sha256 = ["7416ca4f…", "<owner bundle sha>"]` to `D/board.toml [payload]` to pin it.** This is the same method as evb10's build.sh, and the array replaces the inherited one (comment at board.toml:37). Then point the `TRUST=` and the sha256 check line in `mk-*.sh` at the new bundle.
  - The bundle is common to all entries of the payload. The original modules are identical, so the everyday `o` and `u` entries are presumably unaffected [Presumed].

## 4. Implementation steps (smallest first)

1. **S1 Build gpu-test (kernel unchanged)**
   - Content: using `M`'s build.sh as a reference, create a HakiOS build procedure (for example `stage2-out/gpu-user/build-gpu-test.sh`). Build with `ICD=none` and apply the GPU_ID CHECK fix only to the generated copy.
   - Output: `gpu-test`, `libtiny.dylib`, `gpu_files.inc`, cdhash.
   - Tools: WSL's `/usr/bin/clang` (llvm-18) + `ld64.lld` + `/root/stage2/gpu-user/sdk/iPhoneOS.sdk`. clang-20 is being built by `build-llvm-hakios.sh`. Whether `-adhoc_codesign` works with llvm-18's ld64.lld is [Presumed].
   - The board.toml rewriting step is not reused (it is evb10 specific).
2. **S2 Trust bundle**
   - Build `gpu-owner-trust.bundle` with `trust-append-module.py`.
   - Pass the structure check and the check that the original modules are identical.
   - Add the pinned value to `D/board.toml`.
3. **S3 New device kernel patch `D/patches/xnu/hakios-gpu-exec.patch`**
   - Place it **after** `hakios-ramoops-console.patch` in the series.
   - Generate it from the `.c.inc`, the same way as evb10's `make-patches.py`.
   - Contents:
     - (i) The same hook as hunk #1 of evb10-userland-mounts.patch. It does not call `evb10_userland_prepare`; it calls `hakios_gpu_exec_prepare` and `hakios_init_override`.
     - (ii) The hunk of `evb10-mmap-grant.patch`. Only the function name changes.
     - (iii) Things extracted from evb10's inc. All are wrapped in `#if DEVELOPMENT || DEBUG`.
       - zalloc and inflate (`inc:1696-1745`)
       - `evb10_copy`, `setattrs`, `mkdir`, `ensure_dir` (`inc:176-187, 229-275`)
       - `evb10_write_bytes` (`inc:522-549`)
       - `evb10_exec_prepare` (`inc:2092-2144`). The Data status check is replaced with `native_owner_data_status == 0` (`X/.../kern_exec.c:7194`)
       - The exec directory part of `evb10_mmap_grant` (`inc:2153-2183`)
       - `evb10_init_override` (`inc:2185-2197`)
       - The boot-arg is `hakios-gpu-exec=1`
   - About 250 lines of porting; no new logic is written.
4. **S4 UCT**
   - Copy `R/patches/xnu/rk3588-sctlr-uct.patch` into the device series and add it (rename it to something like `hakios-sctlr-uct.patch` and state the origin).
   - It is a one-line change, but it affects the boot chain (the default value of SCTLR_EL1).
5. **S5 Integration into the build**
   - In `D/scripts/build-tb375fc-legacy-display.py:229-238`, copy `gpu_files.inc` to `OUT/mali/` if present. Also add it to the dependency list (`:410`).
6. **S6 Menu and build script**
   - Add the v26 entries and `g` to `D/scripts/v27-menu.sh`.
   - Create `mk-v27.sh`. Set `TRUST=` to the owner bundle and replace the sha check line.
7. **S7 Review and device**
   - Follow the memory rules: "boot-chain changes: review first" and "No device test until reviewed fix". S3 and S4 get reviewed by reviewer and by reviewer, then run once with `g`.
   - The pass criteria are that the following lines appear in pmsg: `gpu-test: ALL OK`, the vk dlopen failure (expected since ICD=none), and `exec: mmap granted for /private/var/evb10/libtiny.dylib`.
8. **S8 PanVK**
   - Build the Mesa 26.3 tree (`/root/stage2/gpu-user/mesa-src-patched`) to produce the ICD (§5 of `notes/gpu/mesa-26.3-rebase.md`).
   - Put the ICD in and redo S1 -> S2 -> S5 -> S6.
   - Whether to include `rk3588-wc-batch-flush.patch` at the same time is decided in review.

## 5. Risks

- **The GPU_ID CHECK.** Unless it is fixed, vk_test does not run (note in §1). The DEV_QUERY line comes out first, so the measured value can be taken on the first run.
- **G615 is v11.** PanVK 26.3's v11 support is "not well-tested". Whether Mesa's `core_features` variant is 4 is unverified (`mesa-26.3-rebase.md:91-98`). vk_test runs in a child process, so init does not die even if the ICD crashes (`gpu_test.c:283-299`).
- **Payload size.** Putting the ICD into the kernel adds several MB even after zlib compression. The payload must fit within 64 MiB (`D/board.toml [payload] size_mib`). Currently it is under 40 MiB [Presumed].
- **The Data store.** `/private/var/evb10` stays in the persistent store. It does not affect everyday boots [Presumed].
- **The mmap grant overrides the MAC denial.** Limit it to below `/private/var/evb10/` and enable it only on boots where the files could be written (`exec_ready`). Same condition as evb10.
- **Swapping the trust bundle makes the everyday entries boot with the new bundle too.** Always pass the check that the original modules are identical and the ValidTrustCaches check. The behavior of loading the owner module as engineering relies on the evb10 precedent [Presumed].
- **Running 600 s with `mali=7` and without launchd is a first.** GPUEB IPI and power-related timeouts have been confirmed at the kernel's m3 stage. Submitting from a user task is being tried for the first time.

## 6. Main files referenced

- `M/build.sh`, `M/gpu_test.c`, `M/vk_test.c`, `M/cdhash.py`
- `Mali/Mali.cpp:2880-2953`
- `E/patches/xnu/{series,evb10-mmap-grant.patch,evb10-userland-mounts.patch}`, `E/patches/tools/{evb10-userland-mounts.c.inc,make-patches.py}`, `E/board.toml`
- `R/patches/xnu/{series,rk3588-sctlr-uct.patch,rk3588-wc-batch-flush.patch}`
- `U/profiles/arch/arm64/patches/xnu/series`, `U/patches/xnu/{zzw-*,zzwb-*,zzy-native-gpu-addon-mount,offline-owner-z-air-init,native-trust-cache-runtime}.patch`
- `U/scripts/{make-owner-trust-bundle.py,trust-append-module.py,bundle-ipsw-trust.py,unixnu/payload.py,unixnu/cli.py,build-xnu-4k-baseline.sh}`
- `D/{board.toml,configs/tb375fc_defconfig,patches/xnu/series,scripts/build-tb375fc-legacy-display.py,scripts/v26-menu.sh}`, `stage2-out/payload-v26/mk-v26.sh`
- dry-run: `patch -p1 --dry-run` was run against `X`. rk3588-sctlr-uct, rk3588-wc-batch-flush (offset 12), evb10-mmap-grant, evb10-userland-mounts (offset 2/10; however the body cannot be linked)
