# Results of v77 / v77b / v77c (2026-12-03 11:09 to 11:59, m8g page swipe, GPU 820 MHz, 300 s each, STOP → back to Android via PSCI)
- In v77 and v77b the shadow did not take effect (a matching bug). In v77c, 146 passes to the display IOSurface could be swapped for the shadow (private, OPTIMAL).
- The screen (K-fb at 210 s) is normal. There was no freeze either.
- **Speed did not change**:

  | Version | Average interval | Median of hand→done |
  |---|---|---|
  | v77c | 20.25 ms | 15.8 ms |
  | v76 | 21.3 ms | 15.2 ms |

- The shadow is `u97 F8 tO a1`. F8 is MUTABLE_FORMAT (the sRGB twin), and AFBC may be disabled in PanVK.
- Conclusion: load/store of the LINEAR surface is not the main bottleneck (at least, merely switching to OPTIMAL does not help).
- Next v78: measure per-pass and per-draw GPU time with GPU timestamps. Identify the heavy draws.
