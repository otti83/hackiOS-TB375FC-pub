# Result of v74g (2026-12-03 09:10, entry g, 300 s, STOP → back to Android via PSCI)
- The first run (`logs/stage2b-v74g-run1-hang`) froze early in boot and was recovered by the WDT. The stall position was the same as in v53c run 1, and we think it is an occasional early hang. The second run completed normally.
- **The GPU ran at a real 820 MHz for the first time.**
  - The result of FIX_TARGET_OPPIDX(36) was 0 (ok). Per K-gopp, cur_oppidx was 36 and fmeter stayed at 820 MHz for 300 s (fixed 36).
  - The cycle counter (while busy) was 819 to 820 MHz. v66 to v73 were at 265 MHz.
- vk-bench (1072×1904):

  | Item | 265 MHz (v70g) | 820 MHz (v74g) |
  |---|---|---|
  | Empty pass | 0.048 ms | 0.019 ms |
  | Constant-color full-screen fill | 0.068 ms | 0.022 ms (93 Gpx/s) |
  | source-over blend | 0.548 ms | 0.178 ms (11.4 Gpx/s) |
  | ALU-heavy | 0.249 ms | 0.081 ms |

  Every item is about 3.1 times faster, matching the clock ratio 820/265.
- After the run, Android's GPU was at OPP 64 / floor 64, and no pinning remained.
