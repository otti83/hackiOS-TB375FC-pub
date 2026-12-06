# v28 build record (GPU user-space test + PanVK ICD: menu `g`)

2026-12-01. After the v27 device result (`logs/stage2b-v27-run1`: `gpu-test: ALL OK`, 120 jobs, 0 failures; vk-test failed in dlopen because `/private/var/evb10/libvulkan_panfrost.dylib` was missing), the PanVK ICD was put into the kernel together with gpu-test. Not touched on the device (no adb, no partition writes). Not pushed. FD and loader unchanged.
**Do not try it on the device until the review (two independent reviewers) is finished.**

## 1. Artifacts

| Item | Value |
|---|---|
| Image (full) | `stage2b-out/loader-payload-boot_a-full-v28.bin`  sha256 **`7f7d245244bc4a9372319b93c0c4ab41a0c27deab2a82c6b0bebf6fbd429a290`** (not yet copied to artifacts/images; the run script copies it) |
| Image (img) | `stage2b-out/loader-payload-boot_a-v28.img`  sha256 `ded222dd02e237a97f344ade5b98eb9cac3adc12356a5dd36035a5d52ecbdace` |
| Kernel field (after unpacking) | **47,445,536 bytes** (limit 54,231,360; v27 was 43,417,376) |
| verify_candidate | **ALL PASSED (72 items, after updating the v3 limit to 54,231,360; §7)** (`stage2b-out/verify_candidate-v28.txt`) |
| payload | `stage2-out/payload-v28/payload.img`  sha256 `3f7dcf99584b96c043c54389ff477572a1cb4a58fd6226cb00456e67729f24a2` (kernel inside `1474b135…`, with the K-entry marker) |
| Kernel | `stage2-out/kernel-v28/kernel.macho`  sha256 `a3ffbc05a5b2a9749f576a62333b246edb2a1f71a083190a10970c70180fd4a4` (56,328,192 bytes (v27 was 52,232,192; +4,096,000)) |
| **owner trust bundle** | `/root/stage2/rootfs-out/gpu-owner-trust-v28.bundle`  sha256 **`e24bf9ce78f3f6fa2f7f1852fba58c522e8729605d8ce194eff0d73b3efe980d`** (the original 2 modules + owner. The owner has 3 cdhashes) |
| gpu-test | sha256 `a4a28aa2…`, cdhash `783a1eb8e29340cf9e6da93cb726f5394539ed64` (120,992 bytes; 27,983 with zlib) |
| libtiny.dylib | sha256 `998de868…`, cdhash `9f2bf2ec6a2f1cb9ee2553c3e5aa9f465c37a496` (33,328 bytes, unchanged) |
| **libvulkan_panfrost.dylib** | sha256 `7c39041d77c68a2f391c740f017fae1846f5d46098abf8c4fb8f268c7149fab0`, cdhash `f5287f1dcd591086143b977d093f213fd495de2e` (**18,853,456 bytes; 4,088,480 with zlib**). The output of build-mesa-ios.sh, byte for byte |
| gpu_files.inc | sha256 `dbaaf7c24a3273f1310ccbaacb6cc1d340f7a8c1f20fd00467957a14cd162132` (`/root/stage2/gpu-test-out/`, outside Git) |
| Loader, FD | Unchanged (loader `a9f7e4cd…`, FD v21) |
| Device repo commit | **`827260f`** in `/root/stage2/device-tb375fc-17` (on top of v27 `f87eec7`) |

The v27 gpu-test output was moved aside to `/root/stage2/gpu-test-out-v27/` (`/root/stage2/gpu-test-out` is overwritten by v28; the v27 bundle `rootfs-out/gpu-owner-trust.bundle` is untouched).
Logs: `/root/stage2/logs/139b-gpu-test-v28.log`, `139c-gpu-test-icdnone-check.log`, `139-kernel-v28.log`, `139d-payload-v28.log`, `stage2b-out/logs/87-candidate-v28.log`.

## 2. List of changes and their sources

| File | Contents | Source |
|---|---|---|
| `scripts/build-gpu-test.sh` | With `ICD=panvk` (or `ICD=/path`), puts libvulkan_panfrost.dylib as the 3rd file into gpu_files.inc and the owner module. `ICD=none` still works as before (confirmed: `/root/stage2/gpu-test-out-icdnone-check`, 2 cdhashes). The compiler is changed to **clang-20 / ld64.lld 20** (`mesa-build/prefix/bin`, same as MaliMetal). glslangValidator is in the same place (16.4.0, same version as v27). The overlay is used only if the SDK stub still has `arm64e.x1` or with clang-18 | MaliMetal `ed4d549` `usertest/build.sh` (ICD handling is the same) |
| `scripts/patch_vk_test_v11.py` (new) | **gpu-test patch 2**: in the copy of `vk_test.c`, add `setenv("PAN_I_WANT_A_BROKEN_VULKAN_DRIVER", "1", 1)` before `setenv("PANVK_DEBUG", …)`. Mesa 26.3's `panvk_physical_device_init` returns `VK_ERROR_INCOMPATIBLE_DRIVER` for arch 6/7/11/14 without this variable. There is no environment variable at init. Applied only when there is an ICD | Own (1 line) |
| `patches/tools/hakios-gpu-exec.c.inc` -> `patches/xnu/hakios-gpu-exec.patch` (regenerated with `make-hakios-gpu-exec.py`) | (1) **`hakios_gpu_write_inflated`**: writes a zlib file while inflating it with a single 1 MiB buffer (`vn_rdwr` in pieces of at most 1 MiB, O_TRUNC, attributes and fsync as in `write_bytes`). EINVAL if the inflated size differs from `raw` or the stream ends midway (Z_BUF_ERROR) etc. The v27 approach "kalloc_data of the inflated size + `hakios_gpu_inflate`" is gone (`hakios_gpu_inflate` was deleted because it has no callers). (2) **reviewer recommendation 7**: on the 2nd call of `hakios_gpu_init_override` (after `used` is set; gpu-test's exec failed and moved on to the next candidate) set `hakios_gpu_exec_ready = 0`, log `hakios-gpu: exec: … was not run: mmap grant closed, init is …` | Own (glue). The rest is the evb10 port as is |
| `board.toml` | 2nd `trust_cache_sha256`: `670f671b…` -> `e24bf9ce…` | — |
| `scripts/v28-menu.sh` (new) | Same as v27-menu.sh. Only the title of `g` is v28. The args of the 8 entries are byte-identical to v27 (confirmed by mk-v28.sh). Default `g`, stall 150 | v27-menu.sh |
| `patches/mesa/0013-…patch` (new, for reference) | HakiOS patch 0013 for Mesa (pan/kmod: only panthor on Darwin). sha256 `a4d51064…`. Not applied in the device build | Own (`notes/gpu/mesa-26.3-rebase.md` §6) |

Outside the device repo: `/root/stage2/v28-kbuild.sh` (`-j 2`), `stage2-out/payload-v28/mk-v28.sh` (same checks as v27 + "the 8 entries are identical to v27" + display of the 3 files of gpu_files.inc), `stage2b-out/fd/sources/87-candidate-v28.sh`, `docs/DRIVER_PROVENANCE.md` (3 lines), `artifacts/images/MANIFEST.md` (v28 row, review pending), `notes/gpu/mesa-26.3-rebase.md` (§6).
Mali.cpp, `patch_mali_mt6897.py`, `gpu-test-files-inc.py`, `gpu-test-trust-bundle.py` and `build-tb375fc-legacy-display.py` are unchanged.

## 3. Kernel memory (check for task 1)

- **File table**: `HAKIOS_GPU_EXEC_FILES` is 8, `kTestFileCount` is 3. The path is `/private/var/evb10/libvulkan_panfrost.dylib` (43 characters, fits in `path[96]`).
- **With the v27 design unchanged**: a single `kalloc_data(18,853,456, Z_WAITOK)`. In XNU large kalloc sizes are taken from kmem (the data range), and on failure it just returns NULL without a panic (no Z_NOFAIL). However it would request 18 MB of contiguous virtual space and the physical pages to fill it all at once before init, and if it fails the whole test is aborted. We have seen a `kmem_alloc failed 3` panic with a large `ml_io_map` allocation in the past (v23x). So it was **made streaming**.
- **v28**: what is always allocated is only one 1 MiB output buffer and zlib's internal state (the `inflateInit` state of about 7 KB and a 32 KB window, kalloc_data via `hakios_gpu_zalloc`). The input (4,088,480 bytes) reads the constant in the kernel image itself (no copy). `avail_in` is a uInt, so a stream over 4 GiB is refused with EFBIG.
- **mmap grant**: `hakios_gpu_mmap_grant` allows everything whose `vn_getpath` begins with `/private/var/evb10/`, so the ICD is covered too (when dyld maps the ICD's __TEXT with PROT_EXEC, `mmap granted for /private/var/evb10/libvulkan_panfrost.dylib` should appear).
- **Kernel size**: the ICD in gpu_files.inc adds 4,088,480 bytes to Mali's __const. The kernel field after unpacking is 47,445,536 bytes (6,785,824 bytes left to the limit).

## 4. What was verified on the host

- **gpu-test build** (clang 20.1.8, ld64.lld 20, link sysroot is the rewritten SDK itself): rc=0, no warnings (-Werror). gpu-test depends on IOKit, CoreFoundation, libSystem. LC_BUILD_VERSION is iOS, minos 17.0, sdk 27.2. The string `PAN_I_WANT_A_BROKEN_VULKAN_DRIVER` is in gpu-test.
- **cdhash**: all 3 are CodeDirectory 0x20400, 4 KiB pages, SHA-256, flags 0x20002. The ICD's cdhash was regenerated by `fix-weak-imports.py` after build-mesa-ios.sh (those bytes are carried as is).
- **ICD dependencies**: `@rpath/libvulkan_panfrost.dylib` (id), IOKit, libSystem.B, libz.1, libc++.1 (all in the iOS 17 shared cache). The ICD's json is not needed (vk_test.c dlopens the ICD directly and uses `vk_icdGetInstanceProcAddr`).
- **trust bundle**: the original 2 modules are identical, and the 3 cdhashes of the owner module match (PASS of `gpu-test-trust-bundle.py`).
- **Patch**: the new `hakios-gpu-exec.patch` applies with `git apply --check` to an X tree with the v27 patch reverse-applied. Kernel build: rc=0 (still -Werror, no warnings in kern_exec.o). With llvm-nm confirmed `_hakios_gpu_init_override`, `_hakios_gpu_mmap_grant`, `_hakios_gpu_exec_prepare`, the zalloc site of `hakios_gpu_write_inflated`, and `kTestFileData2` (the ICD). There is no `hakios_gpu_inflate`. The kernel strings contain `… was not run: mmap grant closed, init is …`. gpu_files.inc in build-report.json is `dbaaf7c2…`.
- **ICD=none**: rc=0 with a different output directory (2 cdhashes, vk_test.c not patched).
- **payload/candidate**: mk-v28.sh rc=0. fsck passed, 8.6 MB free in 64 MiB (v27 had 12.1 MiB). The payload's `kernel.macho.trustcache` is byte-identical to the v28 owner bundle. The args of the 8 entries are identical to v27, default `g`, g is 971 characters. The ADT's darwinboot-memory-size is 0x130000000. The candidate: verify_candidate ALL PASSED, loader `a9f7e4cd…` (unchanged), FD v21 `ebc1608f…` (unchanged), boot image 25,952,256 bytes (fits in 64 MiB).

## 5. What to expect on the run (`g`, once only, after review)

If the following appears in pmsg, the ICD placement has passed:
- `hakios-gpu: exec: /private/var/evb10/gpu-test written (120992 bytes, inflated): 0`
- `hakios-gpu: exec: /private/var/evb10/libtiny.dylib written (33328 bytes): 0`
- `hakios-gpu: exec: /private/var/evb10/libvulkan_panfrost.dylib written (18853456 bytes, inflated): 0`
- `hakios-gpu: exec: the init program is /private/var/evb10/gpu-test (instead of /usr/appleinternal/sbin/launchd.development)`
- `gpu-test: DEV_QUERY 0: gpu id 0xb8a31030 …`、`gpu-test: ALL OK`
- `hakios-gpu: exec: mmap granted for /private/var/evb10/libtiny.dylib`、`vk-test: dlopen(libtiny) ok, tiny_answer(1) = 42`
- **New**: `vk-test: dlopen(/private/var/evb10/libvulkan_panfrost.dylib)`, `hakios-gpu: exec: mmap granted for /private/var/evb10/libvulkan_panfrost.dylib`, `vk-test: loaded`, `vk-test: ICD interface version …`, `vk-test: vkCreateInstance ok`
- If it goes well, then `vk-test: 1 physical device(s)`, `vk-test: Mali-G615 …` (PanVK's name), the lines for memory types and queue families, the compute shader result.
- After that, an idle line every 10 seconds. It ends with the 600 s STOP and the PSCI reset.

Lines to look for on failure:
- `inflate failed (zlib N)` or `written (…): N` (N != 0) -> failure in inflating or writing the ICD. In this case gpu-test does not run either and launchd starts (the same "all or nothing" as v27).
- `vk-test: … physical device(s)` is 0, or `vkEnumeratePhysicalDevices -> -9` (INCOMPATIBLE_DRIVER) -> the environment variable, or the CORE_FEATURES check below.
- dlopen failure with `code signature` or `not valid for use in process` -> trust cache / mmap grant.
- The startup logs of PanVK and darwin-drm (`PANVK_DEBUG=startup`, `DRM_DARWIN_TRACE=1`) go to stderr. If init has no fd 2 they cannot be seen [estimate].

## 6. Risks to look at in the review

1. **The new kernel-side code** (`hakios_gpu_write_inflated`) runs in the context of process 1 before init's exec. It has no panic path (allocation failure is ENOMEM, zlib failure is EINVAL), but please look at how the loop ends (with Z_OK and 0 output the input still advances so it cannot loop forever; it exits on Z_BUF_ERROR).
2. **Write time and the Data store**: 19 MB is rewritten with O_TRUNC and fsync'd every time (at every boot of `g`). There should be ample room in the persistent store (16 GiB) [estimate], but the write takes longer than v27 (expected to finish within stall 150).
3. **Change to init_override** (recommendation 7): sets ready to 0 on the 2nd and later calls. If gpu-test's exec succeeds there is no 2nd call, so the mmap grant stays open (same as v27).
4. **CORE_FEATURES variant**: Mesa's `pan_get_model()` requires `core_features & 0xff == 4` for G615. The value on the real device is unconfirmed (`mesa-26.3-rebase.md` §4 item 1). If different, creating the physical device fails (not a panic).
5. **Mesa regards PanVK v11 as "not well-tested"**. It is forced through with PAN_I_WANT_A_BROKEN_VULKAN_DRIVER. GPU faults and job timeouts are expected to be recovered on the Ken-u/Mali side, but this is the first time PanVK jobs are run on v11.
6. **Compiler change**: gpu-test and libtiny were rebuilt with clang-20 / ld64.lld 20 (v27 used clang-18). The cdhash changed, so the pinned values in the bundle and board.toml changed too.
7. **SCTLR UCT and the owner bundle apply to every entry**: same as v27 (only the contents of the bundle changed).
8. **When gpu-test is rebuilt**: redo cdhash -> bundle -> board.toml -> kernel -> payload (mk-v28.sh checks this). v27's mk-v27.sh no longer passes because `/root/stage2/gpu-test-out` now holds v28's (the v27 output is in `gpu-test-out-v27`).

## 7. Deviations from the instructions

- **Changed the v3 limit in verify_candidate.py** (`stage2b-out/verify_candidate.py`; before the change `verify_candidate.py.pre-v28`). Up to v27 the check was "kernel field after unpacking <= 43,805,200 B (the size LK unpacked in stage 1d)", and v28's 47,445,536 B FAILed. The limit was set to 54,231,360 to match the instructions and the table in `notes/reviewer-review-2b-v3/stage2b-report.md` (the largest LK unpacked on the real device is 54,231,360 B, XNU image `b5d3a86b`, 968 ms). **Please check this change in the review too** (there is no way to make the ICD smaller without changing the signed bytes).
- The images were not copied to `artifacts/images/` (as instructed). A review-pending row was added to MANIFEST.
- Because the HakiOS folder is not a Git repository, Mesa patch 0013 was committed to `patches/mesa/` in the device repo and is referenced from this note and from `mesa-26.3-rebase.md` §6.
