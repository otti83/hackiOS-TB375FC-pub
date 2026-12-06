# v31 run 1 results (2026-12-01 23:18 -> back to Android at 23:29)

- Image: `loader-payload-boot_a-full-v31.bin` (sha256 `594b619c…`, device repo `e0ec708`).
  - Entry `g` plus `mali-metal=1 sheng-gpu-addon=1`, stall 300 s.
  - reviewer SIGN-OFF。
- Ending: STOP at 600 s, back to Android via PSCI.

## What passed
- DarwinBoot opened `kernel.macho.gpuaddon`.
- `hakios-gpu: addon: 3 files (written 3, failed 0)`. The /System/Library/Extensions union is stage 4. The mmap permission for NativeMaliMetal.bundle was opened.
- vk-test: ALL OK with the ICD inside the bundle. compute, graphics and bench passed, same results as v30.
- **Found IOAcceleratorES**: class AGXAccelerator, MetalPluginName NativeMaliMetal, MetalPluginClassName NativeMaliMetalDevice.
- The plugin bundle could be loaded into gpu-test (pid 3).

## Where it stopped
- The plugin self-test stopped at `0x6501` (device): `device: NoDevice`.
- Cause: metal2vulkan's `create.rs:577` replaces VK_ERROR_INCOMPATIBLE_DRIVER with NoDevice. Mesa 26.3's PanVK rejects arch v11 unless `PAN_I_WANT_A_BROKEN_VULKAN_DRIVER=1` is set. This variable had been set only by a patch to vk_test.

## Next (v32)
Set this environment variable in the plugin constructor (build-time patch). It takes effect in every process that uses Metal, such as backboardd.
