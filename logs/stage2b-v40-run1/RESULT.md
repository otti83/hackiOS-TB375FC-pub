# v40 run 1 results (2026-12-02 13:14 -> back to Android at 13:26)

- Image: `loader-payload-boot_a-full-v40.bin` (sha256 `3bcdf9af…`). Default is `m8` (GPU compositing on 8 cores).
  - Includes the diagnostics with the inline asm `;` fixed.
  - Reviewer verdict: asm, ring, K-dtr and format are resolved. CHANGES REQUIRED remains on diagnostic consistency.
- Ending: stable until the 600 s STOP, returned to Android via PSCI. `all 8 CPUs online`, no panic.

## K-xc (CNTVCT read correctly, cross-core comparison)
- **On all 8 cores the minimum lag and lead are 0 or more, and jump and back are both 0** (samples with |d| < 2^30, 300-600 per core).
  - c0-c3 (A510): minimum lag 8-151 ticks, minimum lead 223-860 ticks.
  - c4-c7 (A715; c7 is the prime core): minimum lag 12-40 ticks, minimum lead 4-20 ticks.
- Conclusion: within the observed range of delivery delay, **no CNTVCT skew between cores was found**. The prime core is the same.
- Rendering: commit-to-completion averages 33.7 ms (n=79, max 164 ms). Almost the same as v38f.

## Next
- v41: ArmCpu fixes (read time via counter(), DAIF mask before the lock, SGI write) and diagnostic consistency.
- After that, speed up the display copy (write-combining, NEON, multiple cores).
