# v70g / v70 results (2026-12-03 07:26 and 07:33, 300 s each, STOP -> back to Android via PSCI)

## v70g (entry g, vk-bench, gpu-test DRM_DARWIN_TRACE off)
- The waits are gone.
  - vkQueueSubmit is 0.11 ms and vkWaitForFences is 0.12 ms (v69g: 5.2 ms and 10.2 ms).
  - The 15 ms was caused by the bench's output and had nothing to do with GPU performance.
- Real numbers (1072×1904 = 2.04 Mpx, GPU core still at 265 MHz):

  | Item | Value |
  |---|---|
  | Empty pass | 0.048 ms (0.29 ms per command buffer for 6 passes) |
  | Full-screen fill with constant color | 0.068 ms each (about 30 Gpx/s) |
  | Full-screen fill with source-over blend | 0.55 ms each (about 3.7 Gpx/s) |
  | ALU-heavy | 0.25 ms each |

- Remaining bottleneck: blending is slow (265 MHz × 5 cores, about 2.8 px per clock). Raising the core clock is the real fix.

## v70 (m8g, home-screen page swipe)
- K-freeze 0 times. Page-swipe median is 34.2 ms, p90 is 82.7 ms (same as v64p). There was no 15 ms problem in the UI.
