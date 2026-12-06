# v52 run 1 result (2026-12-02 19:13 → returned to Android at 19:20. 300 s)

- Image: `loader-payload-boot_a-full-v52.bin` (sha256 `7d3235cd…`)
  - The default m8g with `sheng-fb-gpu=1 sheng-fb-flip=1` added.
  - The GPU writes to the back surface, and the displayed surface is switched by rewriting L0_ADDR of OVL0 and OVL1.
  - Reviewer verdict: SIGN-OFF.
- Ending: STOP at 300 s, returned to Android via PSCI. No panic.

## Result: **all flips succeeded, and the frame interval shrank from 60 ms to about 31 ms (about 32 fps)**
- K-flip: on 1, shown 1. All 21 frames were latched, not-latched was 0, restore was also 0.
  - The flip itself took 17 µs on average, 128 µs at most.
- Unlock timeline (t=240.0 to 241.35 s):
  - The first half is every 50 to 106 ms (the start of the animation).
  - **From t≈240.99 s on it is stable at every 31 to 35 ms** (seq 35 to 46). It used to be every 60 ms.
  - The GPU blit (from hand to done) is 4.4 to 5.9 ms.
  - From offer to hand it is 22 to 98 µs.
- Surface 0 and surface 1 are used alternately.

## Next
- Look at the breakdown of the roughly 31 ms. The render server's CPU and GPU take about 25 ms, the blit 4.5 ms.
- Ways to aim above 30 fps:
  - Remove the blit with M4U (expected to save 4.5 ms).
  - Line up the P cores first, as on EVB10.
  - Overlap drawing and copying.
