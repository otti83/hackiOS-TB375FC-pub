# v32 run 1 results (2026-12-01 23:44 -> back to Android at 23:55)

- Image: `loader-payload-boot_a-full-v32.bin` (sha256 `8e2b95f4…`, device repo `bce8445`).
  - Only one change from v31: set `PAN_I_WANT_A_BROKEN_VULKAN_DRIVER=1` in the plugin constructor. The kernel is the same as v31.
- Ending: STOP at 600 s, back to Android via PSCI.

## Result: **the Metal plugin self-test passed (result 0)**
- All of the following stages passed:
  - 0x6501 device: metal2vulkan created a Mali-G615 MC5 device on top of PanVK
  - 0x6502 fixture library (loaded from AIR)
  - 0x6503 compute: scale_and_offset
  - 0x6504 render
  - 0x6505 import
  - 0x650f done
- Errors: compute_bad 0, render_bad 0, import_bad 0.
- The QuartzCore library is 0 bytes because this is inside gpu-test (out of scope).
- vk-test was also ALL OK (same as v31).

## Meaning
From the iPadOS 17.7.11 Metal API, through metal2vulkan, PanVK and Ken-u/Mali, compute and rendering ran correctly on the Mali-G615.

## Next
A `u`-type entry: start launchd, and have backboardd and SpringBoard composite on the GPU via NativeMaliMetal.
- Prerequisites before that (metal-stage-plan.md):
  - GPU clock (GPUEB OPP; currently 18 MHz)
  - Display sync
  - backboardd configuration
