# v50d run 1 results (2026-12-02 18:27 -> back to Android at 18:34; 300 s)

- Image: `loader-payload-boot_a-full-v50d.bin` (sha256 `899515a5…`). v50's m8g plus `sheng-fb-gpu=1`. Reviewer SIGN-OFF.
- Ending: STOP at 300 s, returned to Android via PSCI. No panic.

## Result: **the GPU hand-off did not take effect**
- `mali: user: gop: no GPU hand-off in the display driver (0xe00002d8): the CPU copies its frames`
  - 0xe00002d8 is kIOReturnNotAttached. No GPU presenter is connected on the display driver side. This is the same state as "gpuHandoffPresenter is unset on this board" in the v42 reviewer review.
- Therefore the display used the CPU copy as before.
  - The copy averages 24.6 ms. Offer to copy end averages 37.2 ms.
  - The frame interval is about 60 ms, unchanged from v48.

## Next
Following the GopFramebuffer model, create a NativeGOPPresenter and connect it to the display driver, so that a presenter is attached when `sheng-fb-gpu=1`.
