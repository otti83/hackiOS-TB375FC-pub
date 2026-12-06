# v46f run 1 result (2026-12-02 16:29 → back to Android at 16:35. 300 s)

## What was run
- Image: `loader-payload-boot_a-full-v46f.bin` (sha256 `0c36a518…`). v46 with the default set to `m8f`.
- What `m8f` does: a single display work loop that copies into a WC map using NEON.
- Review: reviewer SIGN-OFF.
- Ending: STOP at 300 s, returned to Android via PSCI. 8 CPUs online, no panic.

## Result: the fast copy became active, but **it was not faster**
- K-fc values:
  - `map 1`, `taken 1`, `scalar-path 0`: the NEON copy to WC was actually used.
  - Attribute: par is 0x44.
  - Hand-over wait is 0 ms.
- **Copy time averages 32.3 ms, max 34.1 ms**. Slower than the v41 scalar copy (23.6 ms).
- From offer to copy completion: average 33.7 ms.
- The frame interval (unlock, K57–K62) was about 55 ms, almost unchanged.

## Interpretation
- 21.7 MB in 32 ms is about 0.68 GB/s. Making the destination WC and using NEON does not make it faster.
- The limit appears to be reading the source surface (written by the GPU) and cache cleaning, that is, memory bandwidth.
- As long as a whole surface is copied, it will not shrink much. To go faster, the copy must be removed (direct scanout) or the amount copied must be reduced.

## GPU OPP table (sign-off point)
| OPP | Frequency |
|---|---|
| OPP 16 | 1,142 MHz |
| OPP 36 | 820 MHz |
| OPP 52 | 502 MHz (current setting) |

- GPU time per frame is 13–30 ms. At 820 MHz it should shrink by about 40 %.
