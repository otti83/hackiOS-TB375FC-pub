# Results of v81n / v81 / v81c (2026-12-03 14:36 to 15:00, m8g page swiping, GPU 820 MHz, STOP → back to Android via PSCI)
- The first v81 run hung early, right after the GPU went ACTIVE (logs/stage2b-v81-run1-hang, the third time at the same position). The rerun ran to completion.

  | Version | GPU change | Total GPU time of 80 full-screen passes | Average of large passes | p90 |
  |---|---|---|---|---|
  | v81n | none | 205.8 ms | 6.0 ms | 6.7 ms |
  | v81 | half-precision claim only | 382.0 ms (worse) | 13.9 ms | 15.5 ms |
  | v81c | half-precision claim + MetalColorWrites | **122.8 ms (−40 %)** | 3.4 ms | 3.0 ms |

- In v81 there was one K-freeze (no submit for 10.4 s). With the half-precision claim alone, it is both slower and unstable.
- **In v81c the home screen at 210 s was normal and there was no freeze.** The GPU drawing time dropped by about 40 %.
- The frame interval could only be measured for 3.4 s because of the K-flip limit (150 lines) (22.8 ms on average). The measurement window will be widened in the next version.
- The short brightness and battery arguments (hbl, hbll, hbg) had no effect (gauge mode 0). A fix was requested.
