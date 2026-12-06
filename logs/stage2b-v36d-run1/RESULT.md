# v36d run 1 result (2026-12-02 10:01 -> back to Android at 10:13)

- Image: `loader-payload-boot_a-full-v36d.bin` (sha256 `554443c4…`).
  - Kernel and menu are the same as v36b. The only change is `cpus=2` of `m2` became `cpus=4`.
- Ending: ran stably up to the 600 s STOP and returned to Android via PSCI. No panic.

## Result: **GPU compositing worked with 4 cores**
- `all 4 CPUs online` appeared at t=2 s (processor_avail_count=4).
- Drawing statistics: 52 commits. The average time from commit to completion is 306 ms, shorter than 702 ms for v36b (2 cores).
- Unlock animation (K42–K48, t≈360 s):
  - Frame interval is about 120 ms.
  - st is about 25 ms, ctc about 56 ms, GPU about 30 ms (6 passes).
- Quiet frames (K50–K52): st 7 ms, ctc 10 ms, GPU 3 ms.
- Thumbnails shot 0, 7 and 8 were kept.

## Interpretation
- Going from 2 to 4 cores did not change the per-frame time much.
  - All the added cores are A510 (little cores).
  - The GPU time per frame (about 30 ms) and the frame interval are what currently set the speed.
- What is likely to help next:
  - 8 cores including the P cores (A715). This needs cluster support in the kernel.
  - Running the GPU at a faster OPP.
  - The frame interval (vsync and scheduling).
