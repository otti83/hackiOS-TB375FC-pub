# v55w run 1 results (2026-12-02 21:39 -> back to Android at 21:45. 300 s)

- Image: `loader-payload-boot_a-full-v55w.bin`.
  - m8g of v55r with `mali-sched-wait=2` changed to `=1` (menu-only change). The payload is `a1e90ffd…`.
  - Built with `stage2-out/payload-v55w/mk-v55w.sh` and `138-candidate-v55w.sh`. The verify result is ALL PASSED.
- Ending: STOP at 300 s, back to Android via PSCI. No real panic (the only lines containing panic are the menu names and the boot-time notice).

## Result: **the frame interval shrank from 24 ms to 20.0 ms (50 fps)**
- Frame interval at unlock: almost all between 19.8 and 20.3 ms. The values are very uniform.
- K-flip: all 33 frames latched.
- Screen: the K-fb lock screen (t=230 s) is normal (clock, wallpaper, home indicator).
- Mechanism: while the GPU is drawing the previous frame, preparation of the next frame now proceeds. As in the analysis (`notes/display/frame-24ms-analysis.md`).

## Next
- Find out why it lands exactly on 20.0 ms: is it synchronized to something at 50 Hz, or is the GPU processing (13 ms drawing plus 3 ms blit) directly the upper limit?
- Touch the real device by hand and check that no black gaps appear in the wallpaper preview or in apps.
