# v30 run 1 results (2026-12-01 21:51 -> back to Android at 22:03)

- Image: `loader-payload-boot_a-full-v30.bin` (sha256 `17de74ac…`, device repository `9b8e0c2`).
  - Entry `g` with `mali-diag=1 mali-oom=1` added.
  - Reviewer findings 1, 4 and 5 fixed, then SIGN-OFF.
- Ending: returned to Android via 600 s STOP, then PSCI.

## Result: **vk-test ALL OK** (the Vulkan child process exited 0)
- With the default memattr 0x4c4c4c4c8c4c8f4c (panthor's value for non-coherent), AS0 (MCU) also came up. MCU booted; m3 and m3b passed.
- compute: **0/1024 errors on the first try**. The diagnostic procedure did not run (not needed).
- Host pointer import: 0 errors.
- **graphics: the 64x64 clear and triangle are correct**. Red 2016, blue 2016, 0 errors. The tiler and fragment jobs went through.
- vk-bench (1072x1904 BGRA8):
  - Lower bound per pass: 2.57 ms.
  - Blend is 0.448 ms per fill; the ALU-heavy shader is 0.147 ms.
  - FPK and the kill matrix are all 0 differ.
- A tiler OOM never occurred (the `mali-oom` response was not used).
- cpu-bench: core 0 only (cpus=1).

## Interpretation
- The graphics timeout in v29 seems to have been caused by rewriting memattr midway. With 0x8f set from the start, both compute and graphics are correct.
- The MCU also boots with 0x8f, so this default should be fine for the normal boot `u` (mali=2) as well.
- The GPU clock is still measured at 18 MHz. The per-pass lower bound of 2.57 ms is slow; the clock or power setup is a future improvement.

## Next
The MaliMetal Metal plug-in (NativeMaliMetal.bundle) and IOAcceleratorES. The goal is to render SpringBoard on the GPU.
