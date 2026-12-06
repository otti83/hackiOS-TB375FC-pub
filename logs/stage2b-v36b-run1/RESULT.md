# v36b run 1 result (started 2026-12-02 08:04, logs collected at 09:46)

## What was run
- Image: `loader-payload-boot_a-full-v36b.bin` (sha256 `9a8426a0…`)
- Entry: `m2` (GPU compositing and cpus=2, IPI over SPI, `hfb=385 htdump=40`)
- reviewer SIGN-OFF
- Ran until the 600 s STOP and returned to Android via PSCI

## Result: logs were kept, and **rendering became much faster with 2 cores**
- 469 `mali: user:` lines were kept. Reducing the log volume paid off.
- The per-frame numbers (K lines) were compared with v34 (1 core).

| Metric | v34 (cpus=1) | v36b (cpus=2) |
|---|---|---|
| st (CPU encode and submit) | 50–1260 ms | **10–40 ms** (mostly 15–27 ms) |
| ctc (commit to completion) | 100–400 ms | **30–60 ms** (heavy frames 150–860 ms) |
| GPU time | 3–40 ms | 4–36 ms (a single 141 ms) |

- The composited swipe unlock (K30–K37, t≈242 s) came at about 100 ms intervals. ctc for one frame is about 30 ms, st about 15 ms.
- ctc of the first frame (K2) is 21.5 s. It is the pipeline build, which only costs time the first time.

## Next
- Try 4 cores (`s4`, the 4 A510 cores).
- Then go on to 8 cores including the P cores (A715) (needs kernel MAX_CPU_CLUSTERS support).
