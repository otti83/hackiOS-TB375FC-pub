# Result of v61b run 1 (2026-12-03 03:17, 300 s, STOP → back to Android via PSCI)
- Image: `loader-payload-boot_a-full-v61b.bin` (`e10a639c…`). The v61 fix (mhpers=1) plus log narrowing (mlogoff=7).
- **The freeze is fixed**:
  - K-freeze dumped 0 times.
  - During 20 page swipes, backboardd's submit did not stop (time since the last submit was 0 ms).
- **The screen is correct**: the 210 s K-fb capture showed the home screen (wallpaper, dock, icons). The same appearance as v59.
  - The widgets remain white squares, which is a separate problem.
- Log: 4,775 lines; the ring did not wrap.
- Frame interval during home screen page swipes: median 36.5 ms, p25 34 ms, p90 79 ms (450 frames).
  - Heavier than at unlock (about 16.7 ms), because the number of blurs and draws increases.
