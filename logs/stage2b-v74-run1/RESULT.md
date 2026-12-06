# v74 result (2026-12-03 09:17, m8g, reproduction of home screen page swiping, 300 s, STOP → back to Android via PSCI)
- The GPU had FIX_TARGET_OPPIDX(36) ok and actually ran at 819 to 820 MHz. K-freeze was 0 times.
- Page swiping (160 to 181 s) counted from seq:
  - **1002 frames / 20.9 s, 20.8 ms on average (about 48 fps)**. v70 (265 MHz) had 493 frames, 37.1 ms on average (27 fps).
  - Looking only at the slow frames that appear in K-flip, the median is 22.8 ms and p90 is 66 ms. The hitch after a swipe still remains.
- Peak temperature was 68.3 °C (LVTS). The thermal guard for the GPU works at 85 °C, the same as for the CPU.
