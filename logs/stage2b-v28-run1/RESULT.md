# v28 run 1 results (2026-12-01 20:21 -> back to Android at 20:32)

- Image: `loader-payload-boot_a-full-v28.bin` (sha256 `7f7d2452…`). Entry `g`, reviewer SIGN-OFF.
- Ending: STOP at 600 s, back to Android via PSCI. Head of expdb still zero, adb and root intact.

## How far it got
- Wrote the ICD while inflating it as a stream: `libvulkan_panfrost.dylib written (18853456 bytes, inflated): 0`.
- The gpu-test kernel API tests were ALL OK as in v27 (120 jobs, 0 failures).
- **Vulkan (Mesa 26.3.1 PanVK)**:
  - dlopen of the ICD worked (the mmap permission took effect). ICD interface v5.
  - `vkCreateInstance ok`
  - 1 physical device: **Mali-G615 MC5**, API 1.4.363, vendor 0x13b5, device 0xb8a31030
  - 2 memory types (0x1, 0x7), 2 queue families (0xf x 2, 0x8 x 1). VK_EXT_external_memory_host is present.
  - `vkCreateDevice ok`: created the tiler heap and group.
  - Compute pipeline compilation passed (PanVK's v11 compiler).
  - After `vkQueueSubmit`, `vkWaitForFences -> 0`: the GPU advanced the fence.

## Where it failed
- **Compute result: 1008 of 1024 words were wrong**. d[0..7] stayed at the 0xdeadbeef written by the CPU.
- Only 16 words = 64 bytes were correct, exactly one cache line.
- Hypothesis: GPU writes stayed in the GPU L2 or similar and were not written back to memory, or are not visible from the CPU side. Only the one line that happened to be evicted was visible.
  - The Ken-u/Mali user mapping is uncached (all 259 pages in the v27 log).
  - coherency features is 0x1 (ACE-Lite).
  - So suspect the coherency setup or cache flushing (the MT6897 configuration, or Ken-u/Mali's assumptions for the RK3588).
- Another possibility: only some of the shader cores are running (the unresolved "shader stack 2 not ready", clock 18 MHz).
- The child process ended with exit 1. init did not crash and sat idle until STOP.

## Next
Investigate coherency and cache handling and the shader-core readiness state, and build v29.
