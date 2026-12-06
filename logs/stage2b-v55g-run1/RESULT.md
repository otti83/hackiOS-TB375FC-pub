# v55g run 1 result (2026-12-02 21:27 → back to Android at 21:33. 300 s)

- Image: `loader-payload-boot_a-full-v55g.bin` (`cda8842d…`).
  - The v55r payload, with only m8g's `hgpu-mhz` changed from 820 to 1142 (a menu-only change).
  - Built with `stage2-out/payload-v55g/mk-v55g.sh` and `137-candidate-v55g.sh`.
  - Verify result: ALL PASSED.
- Ending: STOP at 300 s, returned to Android via PSCI. No panic.

## Result: **the GPU ran at 1142 MHz, but the frame interval did not change**
- GPU state: K-gpu shows OPP 16, the fmeter measurement is 1141.97 MHz, vgpu is 0.869 V.
- Unlock frame interval: 23.6–24.8 ms. The same as v55r's about 24 ms.
- Temperature: peak 72.2 °C at t=65 s (v55r: 68.9 °C). Normally 39–40 °C.
- What we learned: the roughly 24 ms is not determined by the GPU core clock.
  - Two candidates are being examined: memory bandwidth, and some fixed tick somewhere.
