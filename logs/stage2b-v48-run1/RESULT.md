# v48 run 1 result (2026-12-02 16:54 -> back to Android at 17:00, 300 s)

- Image: `loader-payload-boot_a-full-v48.bin` (sha256 `58a53dec…`). Default is `m8g` (820 MHz).
  - Change: the condition for the display to publish IOMFBDisplayRefresh is now `>= 60`.
  - Reviewer verdict: SIGN-OFF.
- Ending: STOP at 300 s, back to Android via PSCI. 8 CPUs online, no panic.

## Result: **vsync still does not come. The frame interval is still 60 ms**
- K-disp2 values: `vsync 60 Hz events arm 0 tick 0 … start 1 attr 0`, zero samples of the tick interval.
  - `attr 0` shows that getRefreshAttributes was never called. Even after changing the publish condition, the render server does not ask for the refresh attributes. No vsync registration is made either.
- The unlock frames (K51–K56) are 60.0–60.1 ms apart, unchanged.
- The average time from commit to completion is 39.2 ms (n=60).

## Interpretation
- The 60 ms period did not change with the vsync publish condition alone. We need to find out what the render server bases its period on.
- EVB10 (MaliMetal) writes that it reached 50 fps with "zero-copy, GPU fence, 750 MHz, YCbCr filter, numbering the A76 first" and so on (the "frame rate" section of its README, written in Chinese). That procedure should be investigated first.
