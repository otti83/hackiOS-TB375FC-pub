# v36 run 1 result (2026-12-02 07:37 → returned to Android at 07:48)

- Image: `loader-payload-boot_a-full-v36.bin` (sha256 `2a684a18…`). xnu-hakios is `8a22727`, device repo is `e6f8ddd`.
- Entry: `m2`. It is v34's `m` (GPU compositing) plus `cpus=2` and SPI-based IPIs. Reviewer SIGN-OFF.
- Ending: **stable until the 600 s STOP**. Returned to Android via PSCI. No panic.

## Result: **the GPU-composited home screen ran on 2 cores**
- `all 2 CPUs online` at t=2 s.
- IPIs: sent 2211 / taken 2211 (at t≈40 s).
- Both cores enter WFI. Idle was 24 to 42 % during boot and 54 to 60 % later.
- K-disp: all 31 swaps accepted. Copy averaged 23.6 ms (33.8 ms in v34).
- Thumbnail shot 8 (t=540 s, `fb/shot8-t540s-synth+300-x8.png`): **home screen with wallpaper**, Dock and widgets.

## What could not be obtained
- Not a single `mali: user:` line (plugin st/ctc) was kept. Shots 0 to 7 are also gone.
  - The cause is that the pmsg ring overflowed. Almost everything between t≈40 s and 540 s was lost.
  - We believe the K-touch2 raw dump (up to 400 lines, about 200 B per line) and the extra lines from the 2 cores pushed the ring out.
- Because of this, the perceived-speed comparison with v34 (st and ctc) could not be made.

## Next
- Reduce the log volume. Stop the raw touch dump and limit K-fb to a few frames. Then run `m2` once more and compare st and ctc.
- After that, `s4` (4 cores).
