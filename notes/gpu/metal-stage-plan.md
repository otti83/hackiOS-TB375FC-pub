# Plan for the Metal stage (putting backboardd / SpringBoard / QuartzCore on the GPU with MaliMetal's Metal plugin)

2026-12-01. The stage after v30 (`g`: the kernel API, PanVK compute, host pointers, a triangle and vk-bench all passed).
**The device was not touched.** This document collects (1) a survey of the mechanism that actually works on EVB10, (2) what differs when moving it to TB375FC, (3) the procedure (A build, B v31's `g`, C a `u`-type entry), and (4) risks and review items.
The record of the v31 build (artifacts, sha256, logs) is in §8. The device repo commit is `863df64` (not pushed).

**Conclusion first**: most of the kernel side of the EVB10 mechanism is **already in our kernel**.
- The registration of `AGXAccelerator` (a derivative of IOAcceleratorES) is in `publishAccelerator()` of Ken-u/Mali `7167b67`, and works with the boot arg `mali-metal=1` (package/Mali is the unmodified 7167b67).
- The mechanism of writing an add-on to Data and overlaying it on /System/Library/Extensions has already been applied to our kernel via `patches/xnu/zzy-native-gpu-addon-mount.patch` of UniXNU itself (boot arg `sheng-gpu-addon=1`). The loader (DarwinBoot of the v21 FD) passes `kernel.macho.gpuaddon` as `/chosen/memory-map/GpuAddon`, and the kernel's `native_ram_block_gpu_addon` (UniXNU RamBlock) reads it. All of these were confirmed in the symbol table of the current kernel.
- What is missing is (a) building the plugin (the Rust bridge + plugin + add-on), (b) the mmap permission so that dyld can map the bundle's files as executable (the same as EVB10; widen HakiOS's hakios-gpu-exec permission), (c) adding the plugin's cdhash to the gpu-test owner trust bundle, and (d) the boot args of `g`.
- The `u` type (backboardd draws on the GPU) additionally needs display-side synchronization (do not show on screen by CPU copy before the GPU finishes drawing) and backboardd settings (§5).

## 1. The EVB10 mechanism (facts found and sources)

```
backboardd -> IOServiceMatching("IOAcceleratorES") -> AGXAccelerator (Mali.cpp) -> MetalPluginName = NativeMaliMetal
  -> /System/Library/Extensions/NativeMaliMetal.bundle (Data's /private/var/ngpu/addons overlaid with bindfs)
  -> NSPrincipalClass NativeMaliMetalDevice -initWithAcceleratorPort: -> front end (from NativeMetal) -> Rust bridge (metal2vulkan)
  -> PanVK (libvulkan_panfrost.dylib inside the bundle) -> darwin-drm -> Mali user client -> Mali-G610 CSF
```
(MaliMetal `README.md:7-10`)

| Part | Source (revision) | License | Role |
|---|---|---|---|
| AGXAccelerator | Ken-u/Mali `7167b67` `Mali.cpp:2824-2900` (`publishAccelerator()`, reads `mali-metal` in `serviceRegister()`) | BSD-2-Clause-Patent | Loads IOGPUFamily with `OSKextLoadKextWithIdentifier`, creates at run time a metaclass "AGXAccelerator" whose parent is the original IOAcceleratorES (136 bytes), and registers it with `MetalPluginName` = NativeMaliMetal, `MetalPluginClassName` = NativeMaliMetalDevice, and `NativeSandboxGrantProcess` (backboardd, SpringBoard, the wallpaper extension and so on). Can be overridden with `mali-plugin` and `mali-plugin-grant` |
| Sandbox grant | UniXNU `patches/xnu/zzw-native-adreno-sandbox-grant.patch`, `zzwb-native-sandbox-grant-set-properties.patch` (`native_sandbox_grant` in IOUserClient.cpp) | UniXNU | A process whose name is in `NativeSandboxGrantProcess` can open the service in place of the sandbox decision. **It is in our kernel** (`__ZL20native_sandbox_grantP9IOService`) |
| Add-on format | MaliMetal `ed4d549` `metal-plugin/make-addon.py` (NGPUADD2 of UniXNU `scripts/make-gpu-addon.py`) | BSD-2-Clause-Patent | Packs `addons/NativeMaliMetal.bundle/*` with zlib |
| Loader → kernel | UniXNU `drivers/DarwinBoot/.../DarwinBoot.c` (`kernel.macho.gpuaddon` → `/chosen/memory-map/GpuAddon`), `scripts/unixnu/payload.py` (`--gpu-addon`), `drivers/RamBlock/NativeRamBlock.cpp:435-450` (`native_ram_block_gpu_addon`) | UniXNU | **It is in the v21 FD's DarwinBoot (`/root/stage2b/work-v21db/tree`)** (DarwinBoot.c:345, 738). `native_ram_block_gpu_addon` is also in our kernel |
| Writing to Data and overlaying | EVB10: UniXNU-evb10 `8ae5c74` `patches/tools/evb10-userland-mounts.c.inc:1748-2090` (`evb10-gpu-addon=1`, reads `mali_gpu_addon()`). **The UniXNU-main version with the same design**: `patches/xnu/zzy-native-gpu-addon-mount.patch` (`sheng-gpu-addon=1`, reads `native_ram_block_gpu_addon()`, runs while the owner Data is being mounted) | BSD-2-Clause-Patent / UniXNU | Writes only files whose content or mode differs to /private/var/ngpu/<name>, and overlays /private/var/ngpu/addons on /System/Library/Extensions as a read-only bindfs union (BINDM_FORCE_ROOT makes them look root-owned). The sealed system volume is not touched |
| mmap permission | UniXNU-evb10 `evb10-userland-mounts.c.inc:2146-2183` (`evb10_mmap_grant`, `EVB10_ADDON_BUNDLE`) + `evb10-mmap-grant.patch` | BSD-2-Clause-Patent | The MAC policy refuses PROT_EXEC mmaps of files on Data (EVB10's gpu6, and the `mmap granted for /private/var/evb10/...` lines in our v28 to v30 are this). If the add-on overlay is at stage 3 or above, the bundle's directory is also permitted |
| Metal plugin | MaliMetal `ed4d549` `metal-plugin/NativeMaliMetalPlugin.mm` (2073 lines), `frontend/` (from NativeMetal, MIT), `bridge/` (Rust from NativeMetal, MIT) | BSD-2-Clause-Patent / MIT | Returns an MTLDevice only to backboardd and client processes. `nmm_selftest()` is for testing (compute, render pass, host-page import) |
| Translation layer | steelbrain/metal2vulkan `720ef1ce` + UniXNU AdrenoMetal `d6ca655` `bridge/patches/0001-0037` + MaliMetal `m2v-patches/0100, 0101` + an 8 MiB pool (`apply.sh`) | metal2vulkan's license | AIR → SPIR-V, Metal's run-time behavior |
| PanVK | Mesa 26.3.1 (what we have used since v28, with MaliMetal's Mesa patches ported over, HakiOS 0013) | MIT | The ICD is placed inside the bundle (the same way as Adreno) |
| Test | MaliMetal `usertest/gpu_test.c:305-361` | BSD-2-Clause-Patent | Runs as init, prints the IOAcceleratorES properties, dlopens the plugin and calls `nmm_selftest(0)` |

Boot args related to Metal among EVB10's (`UniXNU-evb10/board.toml:102-155`): `mali=8 mali-metal=1 mali-pll=1 mali-div=1 mali-ycbcr-filter=device mali-aflush=1 mali-epri=50 evb10-gpu-addon=1`, the display side `evb10-vop-direct=1 evb10-vop-fence=1`, and the scheduler `cpumask=31 sched-slowcpus=240`. `evb10-gpu-prefs` (on by default) writes `CAEnableDeepFramebuffer=false` and `CAEnableFramebufferCompression=false` to backboardd.plist (inc:1974-2058).

## 2. What differs when moving to TB375FC (only the differences between MT6897 and our kernel)

| Point | EVB10 (RK3588) | TB375FC | Handling |
|---|---|---|---|
| Writing and overlaying the add-on | Own evb10-userland-mounts (`evb10-gpu-addon=1`) | **UniXNU's zzy patch (`sheng-gpu-addon=1`) is already in** | Do not port it. Only boot args. The stage-5 check in zzy looks for `NativeAdrenoMetal.bundle/Info.plist`, so ending at stage 4 / status 2 is normal for us |
| Receiving the add-on | `mali_gpu_addon()` (Mali.cpp) | `native_ram_block_gpu_addon()` (UniXNU RamBlock, same shape) | No change |
| mmap permission | evb10_mmap_grant also permits the bundle | hakios_gpu_mmap_grant permits only /private/var/evb10 | **Kernel-side change (v31, subject to review)**: permit the bundle only when stage is 3 or above and failures are 0 |
| GPU | G610 MC4 (arch 10) | G615 MC5/6 (arch 11, PanVK treats v11 as "broken") | PanVK's v11 graphics passed in v30's `g`. The plugin exposes all of Metal's features to PanVK, so it may hit paths not yet verified on v11 (IDVS, AFBC, blending, texture formats) |
| GPU clock | Fixed 750 MHz | GPUEB OPP unset (stays at 18 MHz, the v30 record) | Enough for `g`'s self-test. Drawing in `u` should be too slow. The GPUEB OPP comes first (§5) |
| Display | Own Evb10Display (VOP direct, waits for the GPU fence with `mali_fence_take`) | Uses UniXNU's GopFramebuffer through LegacyDisplayProbe (CPU copy) | The `u` type needs synchronization with the GPU fence (§5) |
| SDK | iPhoneOS 16.5 | A private iOS 27.2 SDK | §3 |
| Toolchain | AOSP clang-r547379 (LLVM 20) + clang-r596125 (llvm-as 21+), cargo 1.98.0 | mesa-build's LLVM 20.1.8 (clang-20 / ld64.lld), rustup's 1.98.0 (llvm-as from llvm-tools is LLVM 22.1.8) | §3 |
| Payload free space | — | Fixed 64 MiB (LK's Boot Ramdisk reservation), 8.57 MB free in v30 | Take the ICD out of the kernel's gpu_files.inc and put it only in the add-on (v31) |
| Boot arg length | 884 bytes (default) | `g` is 994 bytes in v30 (limit 1000) | Remove `sheng-disable-jobs=...` from `g` (meaningless in `g`, where launchd does not run) and add `mali-metal=1 sheng-gpu-addon=1` |
| Boot level | `mali=8` (no m3, service registration) | `g` is `mali=7` (registers after m3 and m3b) | As is. `serviceRegister()` reads `mali-metal` at 7 too |

## 3. Procedure A: build the bridge (Rust), plugin and add-on with our toolchain

`scripts/build-metal-plugin.sh` (device repo, new in v31). It calls MaliMetal's 4 scripts **unmodified** from a copied working directory (`/root/stage2/metal-plugin-out/src`).
1. metal2vulkan: duplicate `/root/stage2/gpu-user/metal2vulkan` (a clone of GitHub steelbrain/metal2vulkan) with `--shared` and set it to `720ef1ce`, then MaliMetal's `m2v-patches/apply.sh` (`UP=/root/stage2/UniXNU/drivers/AdrenoMetal REV=d6ca655`).
2. `build-bridge.sh`: `cargo +1.98.0` (rustup was installed in WSL. Only the official sh.rustup.rs and static.rust-lang.org). In place of `LLVM_BIN_NEW`, a link directory (llvm-as = rustup's llvm-tools, clang and llvm-ar = LLVM 20.1.8). The release settings are the same fat LTO as MaliMetal (upstream).
3. `build-plugin.sh`: clang-20, `-target arm64-apple-ios17.0`, ld64.lld, ad hoc signing. The ICD is mesa-build's `libvulkan_panfrost.dylib` (the same bytes as v28 to v30, cdhash `f5287f1d…`).
4. `make-addon.py`: NGPUADD2.

**Size (handled with glue)**: with MaliMetal's settings as they are (fat LTO, default opt-level = 3), the plugin is 19,458,336 B and the add-on 12,540,528 B, which fit neither the 64 MiB payload (UniXNU `payload.py` refuses when the contents exceed 95 %) nor the post-inflation kernel field of 54,231,360 B proven with LK. `opt-level = "z"` was added to `PROFILE_EXTRA` in `build-bridge.sh`, and the plugin was linked with `-Wl,-x` (do not emit local symbols):

| Setting | Plugin | Add-on | Result |
|---|---|---|---|
| MaliMetal as is (O3) | 19,458,336 B | 12,540,528 B | Does not fit (saved in `first-o3/`) |
| `opt-level = "s"` + `-x` | 13,868,160 B | 10,630,360 B | Exceeds 95 % of the payload by about 260 thousand B (`second-s/`) |
| **`opt-level = "z"` + `-x` (v31)** | **9,823,264 B** | **9,898,784 B** | Payload 63,284,048 B (2.77 MB free), post-inflation kernel field 53,277,568 B (953,792 B remaining) |

The cost: the speed of the bridge (the translation layer's run time). It is irrelevant to `g`'s self-test, but in the `u` type the encoding thread (a 4 ms-per-frame replay on EVB10) may become slower. The GPU clock matters far more (§5 item 1). When there is room (a proven larger inflation with LK, splitting the payload and so on), go back to MaliMetal's settings with `SIZE_GLUE=0`.

**Effect of the SDK being 27.2 rather than 16.5**
- The front end (`NativeBridgeMetalFrontend.mm:45-46`) defines `MTLBindingAccess` and `MTLLanguageVersion3_1`, which 16.5 lacks, by itself. 27.2 has both, which causes a redefinition error. Only in the copy, they were wrapped in `#ifndef __IPHONE_17_0` (our own 2 lines. Unchanged as before on 16.5).
- Linking is done against the 27.2 TBDs. If a symbol that 17.7 lacks is referenced, dyld refuses to load. Because of `-target ...ios17.0`, symbols with availability annotations become weak references, but new symbols without annotations may link yet crash on the device. After the build we looked at the undefined symbols (391): the dependencies are only libobjc, libc++, Foundation, CoreFoundation, Metal, IOSurface, ImageIO, CoreGraphics and libSystem. For Metal only old classes such as MTLRenderPassDescriptor are used, and libc++ does not use new symbols (such as `__hash_memory`) thanks to libc++'s availability macros (deployment target 17.0). We have not cross-checked against the iOS 17.7 shared cache [unconfirmed].
- The Metal protocols have more required methods in 27.2. Missing methods give only warnings (no problem if they are not called at run time; if called, it crashes with unrecognized selector). What iOS 17.7's QuartzCore calls should already be present as of 16.5 [inferred].
- Because of how `API_AVAILABLE` in headers is handled, only declarations of types and methods that did not exist in 16.5 become visible, and the generated code does not change [inferred].

## 4. Procedure B: v31's `g` (run the Metal test inside gpu-test)

MaliMetal's usertest does only the following 2 things for Metal (`gpu_test.c:305-361`).
1. AGXAccelerator is found with `IOServiceMatching("IOAcceleratorES")`, and `MetalPluginName` / `MetalPluginClassName` / `NativeSandboxGrantProcess` are printed.
2. If `/System/Library/Extensions/NativeMaliMetal.bundle/NativeMaliMetal` exists, it is dlopened in a child process and `nmm_selftest(0)` is called (the bridge's own self-test: compute, render pass, host-page import. It does not translate QuartzCore's metallib, which is 0). The result goes out through MALI_LOG as `mali: user: selftest: …`.

Changes in v31 (all before review, not yet run on the device):
| What | Where | Kind |
|---|---|---|
| Building the plugin + add-on | `scripts/build-metal-plugin.sh` | Glue (uses MaliMetal's scripts unmodified) |
| Put the plugin's cdhash into the owner module, take the ICD out of the kernel | `scripts/build-gpu-test.sh` (`PLUGIN_EXE`, `ICD_IN_KERNEL=0`), `scripts/patch_vk_test_v31.py` (put vk_test's `ICD_PATH` inside the bundle) | Glue |
| mmap permission for the bundle too | `patches/tools/hakios-gpu-exec.c.inc` → `patches/xnu/hakios-gpu-exec.patch` | **Kernel side (subject to review)**. A port of EVB10's evb10_mmap_grant |
| Boot args | `scripts/v31-menu.sh`: `g` = v30's `g` − `sheng-disable-jobs=…` + `mali-metal=1 sheng-gpu-addon=1`. The other 7 entries are byte-identical to v30 | Settings |
| Payload | `stage2-out/payload-v31/mk-v31.sh`: `unixnu build payload --gpu-addon` | Settings |

Expected log (`g`, once, after review):
- `mali: metal: AGXAccelerator (an IOAcceleratorES) registered, plugin NativeMaliMetal class NativeMaliMetalDevice, sandbox grant …`
- `hakios-gpu: addon: 3 files (written 3, unchanged 0, failed 0, last error 0), /System/Library/Extensions union stage 4 status 2: mmap grant for /System/Library/Extensions/NativeMaliMetal.bundle open` (from the second boot, unchanged 3)
- The same `gpu-test: ALL OK` as v30, `vk-test: dlopen(/System/Library/Extensions/NativeMaliMetal.bundle/libvulkan_panfrost.dylib)`, `hakios-gpu: addon: mmap granted for …libvulkan_panfrost.dylib` (not shown if no permission is needed), compute / host pointer / triangle / bench
- `gpu-test: IOAcceleratorES found, class AGXAccelerator` and the 3 properties
- `gpu-test: /System/Library/Extensions/NativeMaliMetal.bundle/NativeMaliMetal is there` → `gpu-test: the plugin is loaded, running its self-test` → `mali: user: selftest: step …` → `selftest: result 0 …` → `gpu-test: the plugin's self-test returned 0`

How to tell failures apart:
| What is seen | Meaning |
|---|---|
| `mali: metal: IOGPUFamily did not load (…)` / `no IOAcceleratorES` / `is N bytes, not the 136` | IOGPUFamily (which is in the prelinked roots) cannot be loaded, or the size of the 17.7.11 base class differs |
| `hakios-gpu: addon: -1 files` | The loader is not passing the add-on (no GpuAddon in the ADT, no kernel.macho.gpuaddon in the payload) |
| `failed N … last error 12` | The kernel's kalloc_data (the file size. The plugin is tens of MB) failed (ENOMEM). §6 item 2 |
| `stage 1 status 2` | /private/var/ngpu/addons was not created (write failed) |
| status is not 0 at `stage 2/3` | The bindfs mount was refused |
| `dlopen(plugin) failed: … code signature …` | Trust cache (whether the owner module has the plugin's cdhash), mmap permission |
| `dlopen(plugin) failed: … Symbol not found …` | A new symbol linked with the 27.2 SDK (§3) |
| `selftest: result 0x…` is not 0 | The stage value shows how far it got (the bridge's self-test) |

## 5. Procedure C (later): put backboardd / SpringBoard on the GPU with a `u`-type entry

Premise: the self-test returns 0 in v31's `g`. Then, in order (**none of them built yet**):
1. **GPU clock**: the GPUEB OPP (it stays at 18 MHz in the v30 record). EVB10's heavy pass is 22.5 ms at 750 MHz. At 18 MHz one frame would take close to 1 second, which would hit RunningBoard's check-in timeout (about 5 seconds, the "client process" section in MaliMetal notes) and the watchdog. Mandatory before moving on to `u`.
2. **Display synchronization**: EVB10 uses `mali_fence_take()` / `mali_fence_done()` (Mali.cpp:2956-) in its own display driver, and scans out after the GPU work finishes. Our LegacyDisplayProbe + GopFramebuffer does a CPU copy, so it may copy a surface that is not finished. Options: (a) without changing the kernel, start with the plugin's `mali-sched-wait=2` (`NATIVE_METAL_SCHED_WAIT=2`: backboardd itself also delays "scheduled" until GPU completion. The Orange Pi 5 section of the MaliMetal notes), (b) a thin glue before GopFramebuffer's CPU copy that waits for `mali_fence_take/done` (MT6897 glue. After reading the corresponding part of evb10's Evb10Display. It is kernel side, so review). The GPU hand-off (`sheng-fb-gpu=1`, MALI_GOP, NativeGOPPresenter) can be reused if it is on the GopFramebuffer side [unconfirmed].
3. **backboardd settings**: turn off the deep framebuffer ('b3a8') and compression (a backboardd.plist with the same values as evb10's evb10-gpu-prefs). The plugin sets `CA_DISABLE_FRAMEBUFFER_COMPRESSION=1` itself. Where to put it: (a) put it in the Data seed (the same idea as UniXNU `scripts/add-gpu-plugin-data.py`), (b) port evb10's `evb10_gpu_prefs` (kernel side). In order of reuse, (a) first.
4. **Boot args**: add `mali-metal=1 sheng-gpu-addon=1` to `u`'s arguments, and change `mali=2` to `mali=8` (register the service skipping m3). `u` is around 905 bytes in v30, so 31 bytes fit [to be counted].
5. **Names for the permission**: names are needed both in Mali.cpp's default `mali-grant` / `mali-plugin-grant` and in the plugin's `clientProcess()` (MaliMetal notes). With the defaults, backboardd, SpringBoard, the wallpaper extension, iconservicesagent and Preferences are included.
6. **Not hanging when it breaks**: in the MaliMetal notes the display backend panicked 5 seconds after backboardd died (EVB10). Our `u` returns to Android with STOP (600 s) and PSCI, but the panic path also needs checking.
7. Known issues in the MaliMetal notes, such as old snapshot (SplashBoard) images and wallpaper HEIC (no hardware decoder), are postponed.

## 6. Risks and what the review (reviewer) should look at

1. **Kernel-side change: widening the mmap permission** (`hakios-gpu-exec.c.inc`). The condition is "with `sheng-gpu-addon=1`, the zzy mount is at stage 3 or above, the number of add-on files > 0, and failures 0". What is permitted is `/System/Library/Extensions/NativeMaliMetal.bundle/` and, to be safe, the lower-layer `/private/var/ngpu/addons/NativeMaliMetal.bundle/` (in case vn_getpath returns the lower-layer path. Our own addition). Unlike the exec directory permission, it does not close when init returns to launchd (because in the `u` type backboardd, a child of launchd, uses it). This permission only revokes the mac_file_check_mmap refusal, and code-signature verification (the trust cache) is unchanged. However, /private/var/ngpu can be rewritten by root (files that differ from the add-on are rewritten at every boot).
2. **UniXNU's zzy install does a kalloc_data per file of the inflated size** (`native_gpu_addon_install`). The ICD is 18.8 MB, and the plugin is the size in §8. On failure it does not panic but only counts ENOMEM (in that case the mount happens but the permission does not open). The "large kalloc" we avoided in v28 occurs inside UniXNU's code.
3. **The loader places GpuAddon in memory for every entry** (`/chosen/memory-map/GpuAddon` in the ADT, `kernel.macho.gpuaddon` in the payload). In `u`, `o` and others too the add-on is placed in memory (unused). This is the existing path of the v21 FD's DarwinBoot, and the FD and loader are unchanged.
4. **Loading IOGPUFamily** (`mali-metal=1` is only in `g`). It is in the prelinked roots, but this is the first time to start it on our device.
5. **The location of gpu-test's ICD changes** (inside the bundle in v31). If the add-on does not get in, vk-test also fails at dlopen (so it cannot be compared with the v30 result). It can be told apart in the log.
6. **Linking with the 27.2 SDK** (§3).
7. /private/var/ngpu is created in the persistent Data (not visible to `u` / `o`. The overlay happens only with `sheng-gpu-addon=1`).
8. `sheng-disable-jobs` was removed from `g`. Only if gpu-test's exec fails and it returns to launchd does the wallpaper poster start (the same state as `p`).

## 7. Deviations from the request

- The add-on part of EVB10's evb10-userland-mounts was not ported. UniXNU's own zzy patch already does the same thing and is in our kernel (the principle of reuse).
- MaliMetal's scripts were not run inside the MaliMetal clone but from a copy (to avoid using .env and out/. The contents are unmodified).
- The ICD was taken out of the kernel's test files (because the ICD cannot be put in twice into the payload's 8.57 MB of free space).

## 8. Record of the v31 build (2026-12-01, host only. The device was not touched)

| Item | Value |
|---|---|
| Image (full) | `stage2b-out/loader-payload-boot_a-full-v31.bin` sha256 **`8705c8e835555a4d066457e22b13f9d629d4a6bf75d1779e32f4c6a129edd1a8`** |
| Image (img) | `stage2b-out/loader-payload-boot_a-v31.img` sha256 `5150216af881c92552e63154c95a149dff98550cfa17a01ebda7bd618bad053d` (31,784,960 B. v30 was 25,956,352) |
| verify_candidate | **ALL PASSED (72 items)** (`stage2b-out/verify_candidate-v31.txt`). Post-inflation kernel field **53,277,568 B** (limit 54,231,360) |
| payload | `stage2-out/payload-v31/payload.img` sha256 `a73af727ad1de154d065d4da5420d82cfde0a571412bdb9fc1f059bada6f457a` (kernel inside `eaf0919b…`, with the K-entry marker). Contents 63,284,048 B, free 2,771,456 B. `kernel.macho.gpuaddon` is byte-identical to the add-on, GpuAddon is in the ADT, darwinboot-memory-size 0x130000000, the trust cache is identical to v31's owner bundle. `g` is 817 B, and the other 7 entries are identical to v30 (confirmed with mk-v31.sh) |
| Kernel | `stage2-out/kernel-v31/kernel.macho` sha256 `8921a46c5a1d365ea54b35a6ba7c317687c2dedafc829d19a6e1431642eead71` (52,252,672 B. 4,096,000 B smaller than v30 because the ICD was removed). `hakios-gpu-exec.patch` sha256 `b55fa11e…`. The symbols `_hakios_gpu_addon_ready` and `_native_ram_block_gpu_addon` and the string `hakios-gpu: addon: mmap granted for %s` were confirmed |
| Add-on | `/root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.addon` sha256 `4932145b58f20fd57ba17fdfcded4fc262c16d73383de6c3edd51570e53070e1` (9,898,784 B, 3 files) |
| Plugin | NativeMaliMetal sha256 `89f94078…`, cdhash **`b8ab759b5d49733c5e00f73d5f1ae9441b33ca99`** (9,823,264 B). Info.plist `4eb136a0…`. The ICD is the one from v28 (`7c39041d…`, cdhash `f5287f1d…`) |
| Bridge | `libnative_metal_bridge.a` `169629ea…`. metal2vulkan `720ef1ce` + the 37 patches of AdrenoMetal `d6ca655` + MaliMetal 0100/0101 + 8 MiB (63 files changed, 1774+, 341−). rustc 1.98.0, llvm-as 22.1.8, clang 20.1.8, SDK 27.2 |
| owner trust bundle | `/root/stage2/rootfs-out/gpu-owner-trust-v31.bundle` sha256 **`14a06cb5377c84594a56cdcb2bf699f458251e05d9bdde1cb9b481a72871ee1f`** (4 cdhashes: gpu-test `49ec9d08…`, libtiny `9f2bf2ec…`, ICD `f5287f1d…`, plugin `b8ab759b…`). Pinned in board.toml |
| gpu-test | sha256 `1a2c772f…`, cdhash `49ec9d08…` (`ICD_PATH` is inside the bundle). gpu_files.inc `2dfc9007…` (only gpu-test and libtiny) |
| Loader / FD | unchanged (`a9f7e4cd…`, FD v21 `ebc1608f…`) |

Logs (UniXNU-Build): `/root/stage2/logs/142a-rust-m2v-fetch.log`, `142b-metal-plugin.log` (O3), `142c-metal-plugin-size.log` (s), `142d-metal-plugin-z.log` (z, adopted), `143b-gpu-test-v31.log`, `143c-gpu-test-v31-z.log`, `143-kernel-v31.log`, `143d-payload-v31.log`, `stage2b-out/logs/90-candidate-v31.log`.
Scripts: device repo `scripts/build-metal-plugin.sh`, `scripts/build-gpu-test.sh` (`PLUGIN_EXE`, `ICD_IN_KERNEL`), `scripts/patch_vk_test_v31.py`, `scripts/v31-menu.sh`, `patches/tools/hakios-gpu-exec.c.inc` / `patches/xnu/hakios-gpu-exec.patch`. Outside: `/root/stage2/v31-kbuild.sh`, `stage2-out/payload-v31/mk-v31.sh`, `stage2b-out/fd/sources/90-candidate-v31.sh`. The v30 gpu-test output is in `/root/stage2/gpu-test-out-v30/`.

**The expected log for the run (once with `g` after review) is in §4. Do not try it on the device until the review (two independent reviewers) is finished.**
