# Rebase of the MaliMetal Mesa patch series onto Mesa 26.3 (2026-12-01)

MaliMetal's `mesa-patches/0001..0012` (ed4d549) were ported to the Mesa 26.3 series, which contains the G615 model definition (73210bf6).
No new GPU driver or compiler was written. The intent of the existing patches was simply carried over to the 26.3 code.
Nothing has been built (the toolchain is not finished). Neither compilation nor behavior on the device has been verified.

## 1. Base

| Item | Value |
|---|---|
| upstream | https://gitlab.freedesktop.org/mesa/mesa.git |
| tag | `mesa-26.3.1` (latest 26.3.x as of 2026-12-01; `mesa-26.3.0`, `-rc2`, `-rc3`, and `26.3.1` exist) |
| commit | `fec8830e9c94b1d67f3d8469467d5529fb2978cd` ("VERSION: bump to 26.3.1", 2026-11-18) |
| plain clone (shallow) | `/root/stage2/gpu-user/mesa-26.3` |
| **patched tree** | **`/root/stage2/gpu-user/mesa-src-patched`** (branch `malimetal-26.3`, 12 commits on top of `fec8830`) |
| format-patch output | `/root/stage2/gpu-user/mesa-patches-26.3/0001..0012-*.patch` |

Confirmed that the G615 entry exists (`src/panfrost/model/pan_model.c:116`).

```
VALHALL_MODEL(PAN_PROD_ID(11, 8, 3), 4,  "G615",   "G715", MODEL_ANISO(ALL),  MODEL_TB_SIZES(32768, 16384),
                                         MODEL_RATES_X(4, 8, 32,  64, 128, 16)),
```

As verification, `mesa-patches-26.3/*.patch` were applied in order to a clean 26.3.1 with `git apply`, and the resulting tree matches the HEAD of `mesa-src-patched` (tree `aff430f0…`).

## 2. Result per patch

The original patches are plain diffs without headers, so `git am -3` and `git apply -3` cannot be used. They were applied with `patch -p1 -F3`, and hunks that matched with only an offset were accepted as is. Hunks that applied with fuzz and hunks that failed were each inspected by eye and fixed.

| # | Patch | Result | Commit after rebase |
|---|---|---|---|
| 0001 | panvk-darwin-build | **conflict (1 hunk)** + fuzz (meson) | 9977641 |
| 0002 | os-mman-darwin | clean | 7ae836d |
| 0003 | panvk-apple-build-id | clean (offset only) | 13288a4 |
| 0004 | panvk-host-pointer-import | **semantic conflict** (kmod API change) + 1 misplaced hunk from fuzz | e93853e |
| 0005 | panvk-host-allocation-external-buffer | clean (offset only) | e091de3 |
| 0006 | panvk-rasterization-order-attachment-access | **already merged upstream -> empty commit** | cd158f9 |
| 0007 | panvk-no-host-copy-for-compressed | clean (offset only) | f7dba77 |
| 0008 | panvk-masked-rt-not-written | **conflict (2 hunks)** | e3f87db |
| 0009 | panvk-host-allocation-external-image | clean (offset only) | 94c3a05 |
| 0010 | panvk-drm-format-modifier-list2 | **already merged upstream -> empty commit** | 29ba5a2 |
| 0011 | panvk-fpk-unwritten-attachment | **conflict (1 hunk)** | 6867f11 |
| 0012 | panvk-bound-free-bo-pools | clean | ad497e0 |

Each commit subject is the original name plus "(rebased to 26.3)", and what was changed in the port is written in the "Port notes" in the body.
0006 and 0010 are kept as empty commits (`--allow-empty`) so the numbering stays 1:1 with MaliMetal. As a result 0006 and 0010 in the format-patch output contain no diff.
When applying with `git am`, add `--allow-empty` or skip these two. MaliMetal's `prepare-mesa-src.sh` (`patch -p1`) fails on an empty patch, so these two must be excluded if it is used for 26.3.

## 3. How the conflicts were resolved

### 0001 panvk-darwin-build
- `meson.build`: in 26.3 the libdrm `dependency()` has moved inside `if system_has_kms_drm`. The darwin `elif host_machine.system() == 'darwin' and with_panfrost_vk` branch was placed immediately before that `else` (confirmed that the position matched with fuzz 2 is correct).
- `create_kmod_dev()` in `panvk_physical_device.c`: in 26.3 `int fd = open(path, …)` became an inline declaration and the `drmVersionPtr` block is gone. `#ifdef __APPLE__ int fd = drm_darwin_open_render(); #else … #endif` was re-added so that it wraps this declaration.
- The `DETECT_OS_APPLE` additions in `get_drm_device_ids()` and `vk_image.c/.h` applied with only an offset shift. No other `LINUX || BSD` guards were added to `vk_image.*` in 26.3.

### 0004 panvk-host-pointer-import
- In 26.3 the argument of `pan_kmod_ops.bo_import` changed to a dma-buf fd (`(dev, int fd)`). The code that builds a BO from a GEM handle (`panthor_kmod_bo_import_handle()`) became a static function inside the panthor backend, and management of the handle->BO table also moved into the backend. For this reason `dev->ops->bo_import(dev, handle, size)`, which the original `pan_kmod_bo_import_host()` called, no longer compiles.
- As a fix, an optional op `bo_import_handle(dev, handle, size)`, limited to `__APPLE__`, was added to `pan_kmod_ops`, and the panthor backend registers `panthor_kmod_bo_import_handle` there. The locking, slot allocation, and `drmCloseBufferHandle` on failure in `pan_kmod_bo_import_host()` were left as they were, and only the callee was switched to this op (it returns NULL if the op is NULL).
- `panthor_kmod_bo_import_handle()` calls `BO_QUERY_INFO` only when the driver version is 1.7 or later. The darwin-drm shim returns 1.4, so this path is not taken.
- The `.minImportedHostPointerAlignment = 4096` hunk had landed at a wrong position inside the `pointSizeRange` if block with fuzz 3 (this would be a compile error as is). It was moved next to `.minMemoryMapAlignment`.

### 0006 panvk-rasterization-order-attachment-access (already merged)
26.3 already exposes `VK_EXT_rasterization_order_attachment_access` and the ARM version for `PAN_ARCH >= 10` (color, depth, and stencil are all true). The implementation in `csf/panvk_vX_cmd_draw.c` is also there: FPK is disabled for ROA color, and ZS tilebuf read is set to NO_OPT for ROA zs.
Layering the MaliMetal version (only color is true) on top would duplicate the designated initializer, so no code change was made.

### 0008 panvk-masked-rt-not-written
- In 26.3 the DCD flag computation moved from `prepare_dcd()` to a new `build_dcd_flags()`, and the mask is stored in `out->rt_written` of `struct panvk_dcd_flags`.
- `CB_WRITE_MASKS` and `CB_COLOR_WRITE_ENABLES` were added to `dcd2_dirty`. `dcd0_dirty` ORs in `dcd2_dirty`, so this takes effect there as well. The `dcd1_dirty` hunk landed in the correct position with fuzz 1.
- Replaced with `out->rt_written = color_attachment_effective_written_mask(fs, dyns);`. As in the original patch, this value is used for `render_target_mask` in DCD1, `write_mask` in DCD2, and the FPK condition, and for v13 and later also for `hsr_can_cull`.
- The helper in `panvk_cmd_draw.h` and `PANVK_PRELOAD_ALWAYS` in frame_shaders applied with only an offset shift.

### 0010 panvk-drm-format-modifier-list2 (already merged)
`panvk_GetPhysicalDeviceFormatProperties2()` in 26.3 already fills in `VkDrmFormatModifierPropertiesList2EXT`. It covers all modifiers filtered by `panvk_get_mod_format_caps()`, and correctly reports storage bits above bit 31 as well.
Adding the MaliMetal version would enumerate modifiers twice, so no code change was made.

### 0011 panvk-fpk-unwritten-attachment
- The expression for `allow_forward_pixel_to_kill` has moved to `build_dcd_flags()`, and upstream has also added a `!roa_color` term.
- As in the original patch, only the `!(rt_mask & ~out->rt_written)` term was made conditional on `render.fpk_needs_all_rts` (`PANVK_FPK=bound`). Upstream's `!roa_color` is left as is.
- The hunks in `panvk_cmd_draw.h`, `panvk_vX_cmd_draw.c`, and `cmd_inherit_render_state` applied with only an offset shift.

### 0012 panvk-bound-free-bo-pools
Applied cleanly. In 26.3 as well, `free_bos` is touched only inside `panvk_mempool.c`, so the counter consistency is preserved.

## 4. Hard-coded G610 / v10 assumptions and cautions for v11 (G615)

The patches themselves contain no product id (such as `0xa867`), no `arch == 10` check, and no change to the model table. `PAN_ARCH` appears only in context lines (`>= 10` in 0006, `>= 13` in 0008).
G610 is mentioned only in comments and measurement records, and is not used in any branch condition. So far no need has been found to change the patch code for v11.
However, the following points depend on Mesa-side behavior or on values on the real device. No new hardware handling was written, so they are only reported.

1. **Matching the G615 model requires the low 8 bits of CORE_FEATURES = 4**
   `pan_get_model()` looks at `gpu_variant = core_features & 0xff`, and the G615 entry requires variant 4.
   GPU_ID 0xb8a31030 matches `PAN_PROD_ID(11,8,3)`. However, there is no record at hand of the actual value of `core_features` (`gpu(kCoreFeatures)`) that the Ken-u/Mali kernel returns through the shim. If it is not 4, creating the physical device fails with "Unknown gpu_id … or variant". **The CORE_FEATURES value must be checked on the real device.**
2. **PanVK in 26.3 treats v11 as "not well-tested"**
   In `panvk_physical_device_init()`, archs 6, 7, 11, and 14 require the environment variable `PAN_I_WANT_A_BROKEN_VULKAN_DRIVER`; without it the result is `VK_ERROR_INCOMPATIBLE_DRIVER`. v10, 12, and 13 do not need it.
   This variable has to be set on the iOS side (in the metal-plugin or the process environment). No patch was applied to Mesa for this. In addition, a non-conformant warning is printed when `arch != 10`.
3. **The FPK relaxation in 0011 is based on measurements on G610**
   The assumption that "a killer is killed only when its write set is a superset of the victim's write set" has been verified only on the G610 of the RK3588. It is unverified on G615 (v11).
   The code is common to CSF and affects v10-v14. If a problem appears, `PANVK_FPK=bound` restores the original rule. The handling of render_target_mask and write_mask in 0008 was likewise measured on v10.
4. **The exclusion of compressed formats in 0007 is also based on a symptom seen on G610**
   The reason is that an ASTC host copy caused a SIGSEGV on G610. There is nothing specific to v11, and since it only removes the format from host copy regardless of arch, it errs on the harmless side.
5. **The darwin-drm shim and the 26.3 panthor uAPI**
   The shim returns 1.4 from `drmGetVersion`. For this reason none of the following branches added in 26.3 are taken: MMU_INFO (1.9 or later), SET_USER_MMIO_OFFSET (1.5 or later), BO_QUERY_INFO and WB_MMAP (1.7 or later), timestamp_device_coherent (1.6 or later), sparse (1.9 or later).
   The shim takes `drm-uapi/panthor_drm.h` from the Mesa tree, so struct sizes match the 26.3 definitions. The shim does not fill in the new field `gpu_features` of `drm_panthor_gpu_info`, so it is 0. The G615 entry has no `required_gpu_features`, so this has no effect.
6. **Build not verified**
   Because it was not built, it is not known whether 26.3 PanVK has newly gained any Linux-only code that does not work on Darwin.

## 5. Next steps (proposal)
- Read the value of CORE_FEATURES (and `core_features & 0xff`) on the real device and check whether it matches the G615 entry.
- Once the toolchain is ready, build `mesa-src-patched` with MaliMetal's `build-mesa-ios.sh`. Either point `MESA_SRC_ORIG` at this tree, or use it directly without going through the prepare script.

## 6. Addendum (v28, 2026-12-01): HakiOS patch 0013 and build result

- **0013** `pan/kmod: build only the panthor backend on Darwin (HakiOS)`: commit `93645ee` in `mesa-src-patched` (on top of the 12 commits, tree `9adf5d1a…`).
  File: `/root/stage2/gpu-user/mesa-patches-26.3/0013-pan-kmod-build-only-the-panthor-backend-on-Darwin-Ha.patch` (sha256 `a4d51064486e6f442c0b504a4fdeebd0fd372a8a3c67518346e2af1ec108a6e9`).
  The same file was also placed in the device repository: `patches/mesa/0013-pan-kmod-build-only-the-panthor-backend-on-Darwin-Ha.patch` (for reference; it is not applied in the device build).
  Content: on Darwin, `src/panfrost/lib/kmod/panfrost_kmod.c` (for JM; it uses Linux-only eventfd / timerfd / sched_setscheduler) is not built, and it is also removed from the backend table in `pan_kmod.c`. G615 is CSF, so only panthor is used. This is build glue and does not change driver behavior.
- Build: `build-mesa-ios.sh` succeeded (`MESA-IOS-EXIT=0`) with LLVM 20.1.8 (`/root/stage2/gpu-user/mesa-build/prefix/bin`) and an SDK whose target list was rewritten for lld.
  `libvulkan_panfrost.dylib` 18,853,456 bytes, sha256 `7c39041d77c68a2f391c740f017fae1846f5d46098abf8c4fb8f268c7149fab0`, cdhash `f5287f1dcd591086143b977d093f213fd495de2e`.
- Item 2 of §4 (`PAN_I_WANT_A_BROKEN_VULKAN_DRIVER`) was handled in v28 by adding one setenv line to the copy of gpu-test's vk_test.c (`scripts/patch_vk_test_v11.py`, `notes/gpu/v28-build.md`). Item 1 of §4 (CORE_FEATURES variant = 4) remains unverified.
