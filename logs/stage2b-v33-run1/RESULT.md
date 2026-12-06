# v33 run 1 result (2026-12-02 00:28 → returned to Android at 00:39)

- Image: `loader-payload-boot_a-full-v33.bin` (sha256 `97865a46…`, device repo `86984c9`).
  - Entry `m` (default) is `u` plus `mali=8 mali-metal=1 sheng-gpu-addon=1 mali-sched-wait=2 mali-oom=1 mali-ycbcr-filter=device hgpu-mhz=1`, `sheng-lite=2`, stall 150.
  - Following reviewer finding 1, the OPP is only read (no COMMIT).
- Ending: STOP at 600 s, then back to Android via PSCI.

## Result: **the lock screen and home screen were composited on the GPU (Metal → metal2vulkan → PanVK → Mali-G615)**
- backboardd plugin statistics (`mali: user: status:`):
  - 12 commits, 12 completed by the GPU, 56 vkpipe (0 failures).
  - Frame records: from K3 (t=186.7 s, the first frame; 4.58 s from commit to completion because pipelines are built) to K12 (t=275.5 s). GPU time per frame was 11 to 40 ms.
  - K6 to K11 cluster around the synthetic swipe at t=240 s (the unlock animation).
- `K-disp:`: all 12 swaps were accepted, 12 copies (30 ms on average). No render-server GPU jobs were left at the end of the copy (pending 0, idle 12). The race of copying before drawing finished did not occur.
- Thumbnail of the screen (shot 8, t=540 s, `fb/shot8-t540s-synth+300-x8.png`): **home screen**. Four app icons in the Dock. The widgets are white squares and the wallpaper is black.
- The backboardd.plist prefs could be written (0 failures).
- GPU OPP (read only): `cur_oppidx_gpu 64 / opp_num_gpu 65`, `cur_fgpu 26000 kHz`, vgpu 60000, dvfs_state 0x20. **The GPU is running at the slowest OPP (26 MHz).**
- Touch: spi-err 237 (233 recovered, 2 failed).

## Problems
- The pmsg ring was overwritten by the plugin status lines (25 lines about every 10 s). As a result the first half of the log (plugin load, shot 1 to 6) was not kept.
- The widgets are white and the wallpaper is black (the wallpaper was also black with v24 software rendering).
- The GPU is slow at 26 MHz.

## Next (v34)
1. Move to a fast OPP with a GPUEB COMMIT (`hgpu-mhz`). As the reviewer proposed, check dvfs_state after the COMMIT before starting Mali.
2. Reduce the volume of the plugin status log (lengthen the interval, or print only when something changes).
