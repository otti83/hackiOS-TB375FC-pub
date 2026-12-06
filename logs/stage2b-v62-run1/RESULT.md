# v62 run 1 result (2026-12-03 03:37, 300 s, STOP -> back to Android via PSCI)
- Image: `loader-payload-boot_a-full-v62.bin` (`5b34eee0…`). The everyday default build.
  - Contents: the v58 defaults, mhpers=1 (freeze fix), mlogoff=7.
  - Compositing unlock is at 240 s. The page-swipe reproduction is not included.
- Results:
  - K-freeze: 0 times.
  - The unlock frame interval has a median of 19.0 ms and p90 of 45.8 ms (109 frames). Slightly slower than about 16.7 ms in v57q. We think submit became heavier from v61 onward (to be handled in v64).
  - The home screen at 255 s appeared correctly. The widgets are still white.
- boot_a still holds v62. It is used as the default for manual trials.
