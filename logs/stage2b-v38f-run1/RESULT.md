# v38f run 1 result (2026-12-02 11:24 → back to Android at 11:36)

- Image: `loader-payload-boot_a-full-v38f.bin` (sha256 `ac47beb6…`). Same kernel as v38, with the default changed to `m8full` (GPU compositing on 8 cores).
- Ending: stable until the 600 s STOP. Returned to Android via PSCI. No panic and no EL0 abort.

## Result: **GPU compositing worked on all 8 cores (including the prime core)**
- At t=2 s: `all 8 CPUs online`.
- Commit to completion: average **32 ms** (n=59, max 163 ms). v37m with 7 cores was 42 ms.
- Unlock animation (K50–K57, t≈242 s):
  - A frame about every 60 ms (about 16 fps), the same as v37m.
  - st is 6–7 ms, ctc about 20 ms, GPU about 13 ms.
- The first frame is at t≈77 s.
- Thumbnails shot 0, 7 and 8 were kept.

## Interpretation
- The prime core's "counter offset" was an artifact of how CNTPCT was read (see v38). Using 8 cores caused no problems.
- The frame interval (60 ms) is longer than CPU, GPU or ctc. We think the interval is set somewhere else (the display-side copy, vsync, or the render server's period).

## Next
- v39: align our own clock to CNTVCT. Check that CNTVCT agrees across cores (K-xc). Make `m8` use `cpus=8` and make it the default.
- Investigate the cause of the frame interval (K-disp copy time, the sheng-vsync=60 path).

## Correction (2026-12-02, first review of v40, reviewer. `notes/cpu/v40-build.md` §2)
This kernel targets Mach-O arm64, and in its **assembler `;` starts a comment** (the separator is `%%`). As a result, in inline asm strings every instruction after the first `;` was silently dropped. For example `isb; mrs %0, cntvct_el0` became just the ISB, and the output register held whatever value happened to be there (in v38, the address of `_hk_out_owner`).

**So the following are bugs in the diagnostic code, not properties of the hardware or EL2.**
- v37's "core7's CNTVCT is off by about 4,874 s"
- v38's K-tb "CNTVCT−CNTPCT swings to and fro around about 6.86e10", and the headline "CNTPCT ≈ −6.86e10"
- The K-xc values of v39

`hk_now()` (an intrinsic that emits MRS) and XNU's own clock were correct. In v40, all 12 asm strings containing `;` in the generated pe_init.c were changed to `\n\t`, and MRS was verified in the shipped binary.
