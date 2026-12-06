# v34 run 1 results (2026-12-02 01:30 -> back to Android at 01:41)

- Image: `loader-payload-boot_a-full-v34.bin` (sha256 `fc7583cb…`, device repository `7ede811`).
  - Entry `m` with `hgpu-mhz=502` specified. Three reviewer findings fixed, then SIGN-OFF.
- Ending: returned to Android via 600 s STOP, then PSCI.
- **A person touched the device during this run** (which is why there are many touch records).

## GPU clock: **26 MHz -> 502 MHz (measured)**
- Before: OPP 64, cur_fgpu 26000 kHz, dvfs_state 0x20 (DVFS_SLEEP; MUX on the crystal side), active_sleep_control 1.
  - Measured values: fmeter 264976 kHz, con1_fgpu 265000 kHz. The PLL was already set to 265 MHz.
- ACTIVE_SLEEP_CONTROL(on): result 1. dvfs_state became 0 and cur_fgpu 265000 kHz. Settled in 108 ms.
- COMMIT OPP 52: result 0. Settled in 55 ms.
- Measurement afterwards: **fmeter 501921 kHz**, cur_fgpu 502000 kHz, vgpu 67500 (probably 0.675 V).
- Ken-u/Mali's `clock probe` still reads 18 MHz. This probe does not measure the GPU core clock (the GPU_CYCLE_COUNT reference is different). Do not use it for future decisions.

## Display and rendering
- backboardd, SpringBoard and WidgetRenderer loaded the plug-in and created a Metal device (logs were left; STATUS_GATE works).
- Frames: 49 commits, all completed. 72 vkpipe with 0 failures (second run, so the cache hit 61 times).
- GPU time per frame: **3-5 ms** for light frames (v33: 11 ms or more), about 40 ms for heavy frames (13-14 passes).
- **The main cause of slowness is on the CPU side**: st (encode and submit) is 50-1260 ms, ctc (commit to completion) is 100-400 ms. With `cpus=1`, everything is processed on a single CPU core.
- Thumbnails:
  - shot 0 (t=230 s): lock screen clock.
  - shot 7 (t=440 s): **home screen with wallpaper**, Dock and widgets. There is a card in the center because it was touched.
  - Widgets are still gray.
- K-disp: accepted all 57 swaps; copy averages 34 ms.

## Next
1. **Multi-core CPU** (drop `cpus=1`): the biggest effect on perceived speed.
2. Widget contents.
3. Faster GPU OPPs (sign-off points 36, 16, 0).
