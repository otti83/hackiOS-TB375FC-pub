# v47 run 1 result (2026-12-02 16:41 → returned to Android at 16:48. 300 s)

- Image: `loader-payload-boot_a-full-v47.bin` (sha256 `dea418bb…`). Default is `m8g`, `hgpu-mhz=820`. Reviewer SIGN-OFF.
- Ending: STOP at 300 s, returned to Android via PSCI. 8 CPUs online, no panic.

## GPU: **reached 820 MHz**
- The COMMIT targeted OPP 36 (820000 kHz) and the result was 0 (ok). fmeter measured 820015 kHz, vgpu was 76875.
- **Even so, the GPU time per frame did not change.** A light frame took 13.1 ms, almost the same as 12.9 ms at 502 MHz. The time is not determined by the GPU clock (it is determined by memory or by waiting).

## Copy breakdown (K-fc2)
- Cache cleaning on the sending side took **11.1 ms on average** (max 12.3 ms). That is about half of the 24.1 ms average of the whole copy.
- The sending-side PAR value was F=1, meaning the translation failed. The value on this line cannot be used for diagnosis.

## Frame interval: **exactly 60 ms in every version**
- This time too K52 to K57 arrived every 60.0 to 60.1 ms.
- With 2, 4, 7 or 8 cores, with any copy method, and with any GPU clock, the interval stays at about 60 ms. Adding up the time one frame takes gives about 44 ms, which does not reach 60 ms.
  - ctc is about 20 ms, the copy is about 24 ms.
- It is natural to conclude that **drawing starts at a fixed interval**, not that processing is slow. No vsync tick has ever arrived (confirmed in v39), so there is a strong suspicion that Core Animation is running on a substitute interval instead of vsync.
- Next, try to deliver vsync correctly. Fix the issue that the display side does not publish a refresh rate (when `sheng-vsync=60`).
