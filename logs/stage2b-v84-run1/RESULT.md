# v84 run 1 results (2026-12-03 15:28, rerun without touching, m8g page swipe, GPU 820 MHz, v81c GPU settings, battery on, brightness read-only)
- **Home screen page swipe (161-179 s, per second): 51-53 frames/s**. Mean interval is 17.8-20.8 ms. Max interval is 59-93 ms, a hitch after the swipe.
  - For reference: v70 (265 MHz, without the v81c fix) was about 27 fps, v74 (820 MHz) about 48 fps.
- K-freeze fired once. HID +7 and no submit for 29 s; believed to be a false positive while idle after the page swipe ended. The screen at 210 s (home screen) is normal.
- The first run (`-touched`) was the one where the user touched the device by hand. There was no freeze. HID was 3,297 events, and the log wrapped.
