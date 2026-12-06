# v27 build record (GPU userland test: menu `g`)

2026-12-01. Implemented steps S1-S6 of `notes/gpu/userland-test-port-plan.md`. The real device was not touched (no adb). Nothing was pushed. FD and the loader are unchanged.
**Do not try this on the device until the review (two independent reviewers) is finished.**

## 1. Artifacts

| Item | Value |
|---|---|
| Image (full) | `artifacts/images/loader-payload-boot_a-full-v27.bin` sha256 **`71991361bfabb7387ee630e545f962c895ce444a026baaabbcbd29649b83ac2a`** |
| Image (img) | `artifacts/images/loader-payload-boot_a-v27.img` sha256 `0c2479c8562a7847d098bfe78cbb920baae5d4ce5d7cbc179ac1825ef8e15510` |
| payload | `stage2-out/payload-v27/payload.img` sha256 `eeaa33bc380f04d9dd7a204f77af50989e8cd151e556d2ed756164a25b8a7b19` (kernel inside `db7f2b36…`, with the K-entry marker) |
| kernel | `stage2-out/kernel-v27/kernel.macho` sha256 `a689cdb5bde0da7195f1d7e1d188c09267da807ca604dcca32abff7fcbfdc140` |
| **owner trust bundle** | `/root/stage2/rootfs-out/gpu-owner-trust.bundle` sha256 **`670f671b8c8177944b4e138a4f98a4507d63f96316125c2741ea91e890b69346`** (3 modules: the original 2 plus owner) |
| gpu-test | sha256 `4cf6d486…`, cdhash `66a6c70d0ca29771b1b11870e224e0f655489d24` (121168 bytes; 28067 bytes zlib-compressed in the kernel) |
| libtiny.dylib | sha256 `f01610cb…`, cdhash `6a6adc60adfcd71f889912c3f4fc9e1361a5ae9a` (33280 bytes, as is) |
| gpu_files.inc | sha256 `9b8388ee50730bf0359f06cb45b7be5fe73b591db55fff029c94690ca57dde2c` (in `/root/stage2/gpu-test-out/`, outside Git) |
| Loader / FD | unchanged (loader `a9f7e4cd…`, FD v21 `ebc1608f…`) |
| Device repository commit | **`b482021`** in `/root/stage2/device-tb375fc-17` (on top of v26 `db749f7`) |

Logs: `/root/stage2/logs/138a-glslang.log`, `138b-gpu-test.log`, `138-kernel-v27.log`, `138c-payload-v27.log`, `stage2b-out/logs/86-candidate-v27.log`, `stage2b-out/verify_candidate-v27.txt`.

## 2. List of changes and sources

| File (device repository) | Content | Source |
|---|---|---|
| `patches/tools/hakios-gpu-exec.c.inc` | Writes the test files to `/private/var/evb10` on Data and makes the first file the init. Allows mmap(PROT_EXEC) of `/private/var/evb10/`. Active only with the boot argument `hakios-gpu-exec=1` | The evb10-exec part of **Ken-u/UniXNU-evb10 `8ae5c74`** `patches/tools/evb10-userland-mounts.c.inc` (BSD-2-Clause-Patent): zalloc/zfree/inflate (1696-1746), setattrs/mkdir/ensure_dir (229-275), write_bytes (521-550), exec_prepare (2092-2144), the exec part of mmap_grant (2146-2183), init_override (2185-2197). Only renamed to `hakios_gpu_`. **Changes**: the Data check is `native_owner_data_status == 0`; only the 3 items that use `struct evb10_copy`; runs only once (same as evb10_userland_prepare) |
| `patches/make-hakios-gpu-exec.py` → `patches/xnu/hakios-gpu-exec.patch` | Inserts a hook after `assert(path);` in `load_init_program_at_path` in kern_exec.c, and inserts the .inc before `load_return_to_errno`. Inserts the grant after `mac_file_check_mmap` in kern_mman.c | Same construction and anchors as evb10's `patches/tools/make-patches.py` (hunk 1 of evb10-userland-mounts.patch, evb10-mmap-grant.patch) |
| `patches/xnu/hakios-sctlr-uct.patch` | Changes `SCTLR_EXTRA` to `SCTLR_UCT_ENABLED` (CTR_EL0 can be read from EL0) | **Ken-u/UniXNU-rk3588-common `10df4ce`** `rk3588-sctlr-uct.patch`. Only the comment was rewritten |
| `patches/xnu/series` | Adds the two above after `hakios-ramoops-console.patch` | — |
| `scripts/build-gpu-test.sh` | Builds gpu-test and libtiny, and creates the cdhash, gpu_files.inc, and the owner bundle (ICD=none only) | The procedure of **Ken-u/MaliMetal `ed4d549`** `usertest/build.sh`. Sources are copied unmodified (only gpu_test.c gets patch 1 below) |
| `scripts/patch_gpu_test_g615.py` | **gpu-test patch 1**: in the GPU_ID check at `gpu_test.c:129`, also accepts `0xb8a31030` (the value on the real device; same in `logs/stage2b-v24-run1`, v25, v26). The original G610 value `0xa8670005` is kept. Applied only to the generated copy | Original (1 line; same approach as `patch_mali_mt6897.py`) |
| `scripts/gpu-test-files-inc.py` | Creates gpu_files.inc | The Python inside MaliMetal `usertest/build.sh`, moved over unmodified |
| `scripts/gpu-test-trust-bundle.py` | Runs UniXNU's `scripts/trust-append-module.py`, and verifies the same structure check as the loader, that the original 2 modules are identical, and that the cdhash of the owner module matches | `valid_like_the_loader` was copied from UniXNU `make-owner-trust-bundle.py`. The other checks are original |
| `scripts/gpu-test-sdk-overlay.py` | Copies of link-only stubs (.tbd). Removes `arm64e.x1-ios`, and adds `arm64-ios` to a list that has only `arm64e-ios` | Original (build glue). Reason in §4 |
| `scripts/build-tb375fc-legacy-display.py` | If `/root/stage2/gpu-test-out/gpu_files.inc` exists, copies it to `OUT/mali/` (picked up by `__has_include` in Mali.cpp); if not, removes it. Adds the sha256 to the source list in build-report (checked at link time) | Original (a few lines) |
| `board.toml` `[payload] trust_cache_sha256` | `["7416ca4f…" (IPSW), "670f671b…" (owner)]` | Same pinning as evb10's board.toml |
| `scripts/v27-menu.sh` | Adds `g` to v26-menu.sh. `g` = the arguments of `o` + `mali=7 hakios-gpu-exec=1` (no touch arguments, STOP 600). **The default of this payload is `g`**. u/t/o/p/i2/r/w are the same as v26 (`DEFAULT=u` gives the same default as v26) | v26-menu.sh |

Outside the device repository: `/root/stage2/v27-kbuild.sh` (`-j 2`), `stage2-out/payload-v27/mk-v27.sh`, `stage2b-out/fd/sources/86-candidate-v27.sh`, `docs/DRIVER_PROVENANCE.md` (3 lines added), `artifacts/images/MANIFEST.md` (v27 row).
Mali.cpp (Ken-u/Mali `7167b67`) and `patch_mali_mt6897.py` are unchanged (`kTestFiles`/`mali_test_file` already existed).

## 3. What was verified on the host

- **Patch application**: both apply to kern_exec.c / kern_mman.c / proc_reg.h of the X tree with `git apply --check`. In the kernel build too, `== kernel: patch hakios-gpu-exec.patch` and `hakios-sctlr-uct.patch` passed.
- **Kernel build**: rc=0. No warnings in kern_exec.o and kern_mman.o (still -Werror). Confirmed with llvm-nm that the symbols `_hakios_gpu_exec_prepare`, `_hakios_gpu_init_override`, `_hakios_gpu_mmap_grant`, `_mali_test_file`, and `kTestFiles` exist.
- **SCTLR**: the value of `msr SCTLR_EL1` in start.o is `0x3454d93d` (bit 15 = UCT is set).
- **Inclusion of gpu_files.inc**: `build/native-legacy-display/mali/gpu_files.inc` exists, and build-report.json lists sha256 `9b8388ee…`. mk-v27.sh checks that it is the same gpu_files.inc as the one from the run that created the bundle.
- **trust bundle**: the original 2 modules are byte-identical, the same structure check as ValidTrustCaches passes, and the 2 cdhashes of the owner module match the cdhashes of gpu-test and libtiny. The payload's `kernel.macho.trustcache` is byte-identical to the owner bundle (the v26 payload's one is identical to the IPSW bundle).
- **cdhash**: both have CodeDirectory version 0x20400, 4 KiB pages (shift 12), SHA-256, flags 0x20002 (ad hoc + linker-signed). Same lld `-adhoc_codesign` as MaliMetal.
- **Menu**: the default is `g`. The args of u/t/o/p/i2/r/w match v26's unixnu.toml exactly. `g` = `o` + ` mali=7 hakios-gpu-exec=1` (970 characters, under 1000).
- **payload**: fsck passes, fits in 64 MiB (12.1 MiB free). The ADT darwinboot-memory-size is 0x130000000.
- **Candidate image**: verify_candidate **ALL PASSED**. The kernel field expands to 43,417,376 bytes (limit 54,231,360) → OK.

## 4. Differences in how it is built (vs. MaliMetal's build.sh)

- **Compiler**: Ubuntu's clang-18 and ld64.lld 18, not clang-20 (being built by `build-llvm-hakios.sh`).
- **SDK stubs**: the .tbd files of the iOS 27.2 SDK contain `arm64e.x1-ios`, which ld64.lld 18 cannot read ("unknown architecture"). In addition, the first document of libSystem has only arm64e. So only the 4 needed for linking (libSystem, libobjc.A, IOKit, CoreFoundation) were copied with the target list rewritten. The symbol lists are unchanged. The SDK's own headers are used for compilation. The copies are placed only in the build output and are not committed.
  - The lld of LLVM 20.1.8 may also be unable to read `arm64e.x1`. In that case the Mesa/PanVK build (pipeline) will hit the same problem [estimate].
- **glslang**: only glslangValidator was built, from the source of the pipeline's glslang 16.4.0, in a separate directory (`/root/stage2/gpu-test-build/glslang`, ENABLE_OPT=OFF). The pipeline's `build/glslang` was not touched.
- **Vulkan headers**: `/root/stage2/gpu-user/mesa-src-patched/include` (the same as `$MESA/src/mesa/include` of MaliMetal).
- **ICD=none**: vk_test's ICD dlopen fails (as expected). libtiny's dlopen serves as the check of the mmap grant.

## 5. What to expect when run (`g`, only once, after review)

It passes if the following appear in pmsg (S7 of plan §4):
- `hakios-gpu: exec: /private/var/evb10/gpu-test written (121168 bytes, inflated): 0`, `libtiny.dylib written (33280 bytes): 0`
- `hakios-gpu: exec: the init program is /private/var/evb10/gpu-test (instead of /usr/appleinternal/sbin/launchd.development)`
- `gpu-test: DEV_QUERY 0: gpu id 0xb8a31030 …`, `gpu-test: ALL OK`
- `hakios-gpu: exec: mmap granted for /private/var/evb10/libtiny.dylib`, `vk-test: dlopen(libtiny) ok`, ICD dlopen failure
- After that, an idle line every 10 seconds. It ends with the 600 second STOP and a PSCI reset.

## 6. Risks for the review to look at

1. **SCTLR_EL1.UCT affects all entries** (u/o too). It is the only change that alters a value in the boot flow. It should not affect programs that do not read CTR_EL0 at EL0 [estimate], but treat it as a boot chain change. It is unconfirmed whether the A510 and A715 cache lines are both 64 B (only the A510 with cpus=1).
2. **The owner trust bundle also affects all entries**. The original modules are identical, but loading the 3rd owner module as engineering relies on the evb10 precedent. The loader's structure check passes.
3. **Fallback of the init replacement**: what is overwritten is the first candidate `/usr/appleinternal/sbin/launchd.development` (DEVELOPMENT kernel). If the exec of gpu-test fails, the loop proceeds to `/sbin/launchd` (same as evb10). However, with a `launchdsuffix` argument it takes a different path (not used).
4. **gpu-test does not exit**. If it exits, init dies and a panic results (in that case it ends via the panic path, without waiting until STOP). By the design of gpu_test.c it does not exit (the end of `main` is an idle loop).
5. **The mmap grant overrides a MAC denial**. Only under `/private/var/evb10/`, and only for boots where the files could be written (`hakios_gpu_exec_ready`). The decision uses the `vn_getpath` path, so a hard link to another file on Data is not covered, but, as in evb10, the decision is made on the path after symbolic link resolution.
6. **Writing to the Data store**: because of `data-persist=2`, `/private/var/evb10/*` remains in the persistent store. It should not affect normal boots [estimate].
7. **ld64.lld 18 and the rewritten SDK stubs**: the link result should be readable by the iOS 17.7 dyld (arm64, minos 17.0, sdk 27.2), but it is a different thing from MaliMetal's official binary built with clang-20. The IOKit install name is `/System/Library/Frameworks/IOKit.framework/Versions/A/IOKit` (as in the SDK stub).
8. **600 seconds without launchd under mali=7** is a first. It assumes Mali starts via the display probe (UI arguments), and `g` keeps the UI arguments.
9. **If gpu-test is rebuilt**: cdhash → bundle → pinned value in board.toml → kernel → payload must all be redone (mk-v27.sh checks the bundle's sha256, board.toml, and gpu_files.inc in build-report).
