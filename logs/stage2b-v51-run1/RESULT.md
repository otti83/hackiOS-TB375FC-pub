# v51 run 1 result (2026-12-02 18:41 → returned to Android at 18:47. 300 s)

- Image: `loader-payload-boot_a-full-v51.bin` (sha256 `bce7fa27…`). The default m8g with `sheng-fb-gpu=1` added. A new GPU presenter was hooked up.
  - Reviewer verdict: SIGN-OFF.
- Ending: STOP at 300 s, returned to Android via PSCI. No panic.

## Result: **GPU-based screen hand-off (plan D) worked for the first time**
- `TB375FC DISPLAY: GPU hand-off presenter attached (sheng-fb-gpu=1)`
- `gop: scanout mapped at 0x10749b000 (21667840 bytes), the GPU copies the frames`
  - The GPU could write to LK's screen buffer. It was not rejected by the EMI MPU and there was no fault.
- CPU copies dropped to 0 (`copies 0`). There were 22 swaps on the display side, all through the GPU.
- Time per frame (presenter totals, 23 frames):

  | Item | Average |
  |---|---|
  | import | 0.8 ms |
  | copy and wait | 19.7 to 21.2 ms (the GPU blit itself is about 3 ms, the rest is time waiting for rendering to finish) |
  | complete | 0.7 ms |
  | total | about 21 to 23 ms (longest 77 ms) |

- For comparison, the CPU copy path averaged 37 ms from offer to the end of the copy.

## Points of concern
- During the unlock animation (t≈242.6 to 242.9 s), only 3 render frames were recorded. Previously there were around 8 in the same interval.
- It is not yet known whether frames were thinned out or only the recording format changed. Blit lines (bl1) are now mixed in.
- Whether the screen shows correctly cannot be verified with the K-fb thumbnails. K-fb reads LK's buffer, but it needs checking whether that is the same place the GPU writes to. Shot 0 remains.

## Next
- Measure the frame interval correctly. Use K-dtr or the presenter's timeline.
- Check the screen by eye (look at it on the device after this).
- It writes to a single surface, so tearing appears. Double buffering and flip will be added in stage 2.
