# v37m run 1 result (2026-12-02 10:45 -> back to Android at 10:56)

- Image: `loader-payload-boot_a-full-v37m.bin` (sha256 `13320976…`)
  - The v37 kernel with `m8` set to `cpus=7`. It uses A510×4 and A715×3, and leaves out the prime core 0x700.
- Ending: ran stably up to the 600 s STOP and returned to Android via PSCI. No panic and no EL0 abort.

## Result: **GPU compositing became much faster with 7 cores (including 3 P cores)**
- `all 7 CPUs online` at t=2 s.
- The first frame appeared at t≈77 s. Boot is earlier than v36d (4 cores).
- The average time from commit to completion (n=55) is as follows.

  | Version | Cores | Average |
  |---|---|---|
  | v34 | 1 | (reference: 100–400 ms) |
  | v36b | 2 | 702 ms |
  | v36d | 4 | 306 ms |
  | **v37m** | **7** | **42 ms** |

- Unlock animation (K46–K54, t≈242 s):
  - A frame **every 60 ms (about 16 fps)**. v36d was every 120 ms.
  - st (CPU side) is about 6 ms, ctc about 19 ms, GPU about 13 ms.
- Heavy frame (6 passes): GPU 30 ms, ctc 42 ms.
- Thumbnails shot 0, 7 and 8 were kept.

## Next
- Make a diagnostics-only build that records CNTPCT and CNTVCT of each core, to investigate the CNTVOFF skew of the prime core (core7).
- Run the GPU at a faster OPP (sign-off point 36 and so on).
- Shrink the frame interval (60 ms). Investigate vsync and the display copy.

## Correction (2026-12-02, first review of v40, reviewer. `notes/cpu/v40-build.md` §2)
This kernel targets Mach-O arm64, and in its **assembler `;` starts a comment** (the separator is `%%`). As a result, in an inline asm string every instruction after the first `;` was silently dropped. For example `isb; mrs %0, cntvct_el0` became just an ISB, and the output register held whatever value happened to be there (in v38, the address of `_hk_out_owner`).

**Therefore the following are bugs in the diagnostic code, not properties of the hardware or EL2.**
- v37: "the CNTVCT of core7 is off by about 4,874 s"
- v38: K-tb "CNTVCT−CNTPCT swings back and forth around about 6.86e10", and the heading "CNTPCT ≈ −6.86e10"
- v39: the K-xc values

`hk_now()` (where the compiler intrinsic emits the MRS) and XNU's own time were correct. In v40, all 12 asm strings containing `;` in the generated pe_init.c were changed to `\n\t`, and the MRS was verified in the shipped binary.
