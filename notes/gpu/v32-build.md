# v32 build record (allow PanVK v11 in the Metal plugin's self-test: menu `g`)

2026-12-01. Not touched on the device. Not pushed. The device repo commit is `bce8445` (on top of v31's `e0ec708`). **Do not try it on the device until the review (reviewer) is finished.**

## 1. v31 device result (`logs/stage2b-v31-run1/run-records.txt`, the coordinator's summary)

- The 3 add-on files were written, the union is at stage 4, the mmap grant is open.
- vk-test was ALL OK with the bundled ICD. IOAcceleratorES (AGXAccelerator, MetalPluginName NativeMaliMetal) was found. The plugin could be loaded inside gpu-test.
- **The plugin's self-test gave 0x6501 "device: NoDevice"**. `create.rs:577` of metal2vulkan turns VK_ERROR_INCOMPATIBLE_DRIVER into NoDevice. Mesa 26.3's PanVK rejects arch v11 without `PAN_I_WANT_A_BROKEN_VULKAN_DRIVER` (`panvk_physical_device.c:473`). Only vk_test's patch (`patch_vk_test_v11.py`) sets this variable, and it does not reach the child process of the plugin's self-test.

## 2. Changes in v32

| File | Contents | Kind |
|---|---|---|
| `scripts/build-metal-plugin.sh` | Adds one build-time patch (same method as the SDK's `#ifndef`, applied only to the copy). After `#include "mali_uapi.h"` in `NativeMaliMetalPlugin.mm`, inserts `#include <stdlib.h>` and `__attribute__((constructor)) static void hakios_panvk_v11(void) { setenv("PAN_I_WANT_A_BROKEN_VULKAN_DRIVER", "1", 0); }` (does not overwrite if a value already exists) | Own (4 lines) |
| `scripts/v32-menu.sh` (new) | Same as v31-menu.sh. Only the title of `g` is v32. The args of the 8 entries are byte-identical to v31 (confirmed by mk-v32.sh) | Config |
| `board.toml` | The pinned value of the owner trust bundle becomes the v32 one, including the plugin's new cdhash | — |

Outside the device repo: `stage2-out/payload-v32/mk-v32.sh` (reads TRUST_SHA from the pinned value in board.toml), `stage2b-out/fd/sources/91-candidate-v32.sh`.
**There is no kernel-side change**: gpu-test and libtiny are unchanged and gpu_files.inc is identical, so v31's kernel (`8921a46c…`) is used as is. Mali.cpp, hakios-gpu-exec, Mesa, the ICD, loader and FD are also unchanged.

### Check of the load order (the variable is set before the ICD)
- The plugin's constructor runs when the bundle is dlopen'd (gpu-test's child process; in a future backboardd, when Metal's discovery loads the bundle). The existing constructor `bundleLoaded()` (`NativeMaliMetalPlugin.mm:325`) only does logging, a fault handler and an exception handler, and does not open the ICD.
- The ICD is opened by metal2vulkan's runtime `open_loader()` (`metal2vulkan-runtime/src/device/create.rs:483-495`, `ash::Entry::load_from`), only when a device is created (`openDevice()`, `nmm_selftest()` -> `nmb_selftest()`). `gIcdHandle` is also taken in openDevice.
- PanVK reads the variable when creating the physical device (`os_get_option` in `panvk_physical_device_init`). There is no path that reads it before the ICD is opened.
- Exception: it would not take effect if a process had opened PanVK by another path before the plugin, but no Metal client other than the plugin loads PanVK.

## 3. Artifacts

| Item | Value |
|---|---|
| Image (full) | `stage2b-out/loader-payload-boot_a-full-v32.bin`  sha256 **`8e2b95f41c2a4b575b9a89fbee9466f2cbfaeee899281ab6e2243ced5c8c7714`** |
| Image (img) | `stage2b-out/loader-payload-boot_a-v32.img`  sha256 `4695dc01e951525501dbe7668f38adce0758f74b95549d08ba06875fbb7b5f55` (31,801,344 B) |
| verify_candidate | **ALL PASSED (72 items)**. Kernel field after unpacking **53,294,400 B** (limit 54,231,360, 936,960 B left) |
| payload | `stage2-out/payload-v32/payload.img`  sha256 `e81fcc64f7988a7e38c9caff376df802350d74ca318f3791a93b1dabf1ce1503`. Contents 63,276,440 B (files), **free 2,771,456 B**. The kernel inside is byte-identical to the kernel in v31's payload (`eaf0919b…`). The add-on and trust cache match byte for byte, GpuAddon in the ADT, darwinboot-memory-size 0x130000000. `g` is 817 B, the args of the 8 entries are identical to v31 |
| Add-on | sha256 `320bc067adc717bb23bbdaf8dc6281d51287bf1f1e1e25d83b611d7558c3981a` (9,898,992 B. 208 B larger than v31) |
| Plugin | NativeMaliMetal 9,823,264 B, cdhash **`6774a9965085ff3b666249c03438290c44f76f8c`**. `__init_offsets` went from 16 to 20 B (one more initializer function), references `_setenv` |
| owner trust bundle | `/root/stage2/rootfs-out/gpu-owner-trust-v32.bundle`  sha256 **`1fc13cddc8feb1ef0a7799d4074b69818167390cec86b30f372e97fccb60084a`** (gpu-test `49ec9d08…`, libtiny `9f2bf2ec…`, ICD `f5287f1d…`, plugin `6774a996…`). Pinned in board.toml |
| Kernel | Same as v31, `8921a46c5a1d365ea54b35a6ba7c317687c2dedafc829d19a6e1431642eead71` (gpu_files.inc `2dfc9007…` is identical) |
| Loader, FD | Unchanged (`a9f7e4cd…`, FD v21) |

Logs: `/root/stage2/logs/144a-metal-plugin-v32.log`, `144b-gpu-test-v32.log`, `144d-payload-v32.log`, `stage2b-out/logs/91-candidate-v32.log`. The v31 plugin output is in `/root/stage2/metal-plugin-out/v31/`, the gpu-test output in `/root/stage2/gpu-test-out-v31/`.

## 4. Expected log on the run (`g`, once only, after review)
- The same lines as v31 (add-on, mmap grant, vk-test ALL OK, IOAcceleratorES).
- `gpu-test: the plugin is loaded, running its self-test` -> `mali: user: selftest: …` goes past 0x6501, and `selftest: result 0 …` -> `gpu-test: the plugin's self-test returned 0`.
- If it fails anew, the value of stage tells where it is: compute / render pass / importing the host page (PanVK's v11 graphics passed in v30's vk_gfx).

## 5. What to look at in the review
1. The variable takes effect in every process that loaded the plugin (backboardd too in the future). PanVK's v11 is still a path Mesa calls "broken", the same premise as vk-test in v30 to v31.
2. `setenv` third argument 0: if another value exists at startup, it is respected.
