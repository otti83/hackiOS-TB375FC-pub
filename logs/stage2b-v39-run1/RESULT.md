# v39 run 1 result (2026-12-02 12:19 -> back to Android at 12:31)

- Image: `loader-payload-boot_a-full-v39.bin` (sha256 `d6f259a0…`). Default is `m8` (GPU compositing on 8 cores).
- Reviewer verdict: safety and automatic termination are OK. The display diagnostics got CHANGES REQUIRED, so the display numbers were treated as approximate.
- Ending: stable up to the 600 s STOP and returned to Android via PSCI. `all 8 CPUs online`, no panic.

## Display (K-disp / K-disp2): **the CPU copy is the main cause of the roughly 60 ms**
- The display went only through the CPU-copy path. GopFramebuffer copies the entire 2944×1840 surface every time.
  - One copy takes 23.6 ms on average, 26 ms at most.
  - From offer to the end of the copy is 35–37 ms on average, 52 ms at most.
  - From submit to offer is 0.4–0.5 ms.
- The interval between copy completions (shot 7, n=62) was less than 40 ms zero times.

  | Bucket | Count |
  |---|---|
  | 40–70 ms | 33 |
  | 70–150 ms | 24 |
  | 150 ms–1 s | 5 |
  | 1 s or more (while idle) | 10 |

- **Not a single vsync tick came** (tick gaps n 0, `arm 0 tick 0`). The display copies for every swap it receives, regardless of vsync.
- Conclusion: the display-side time per frame is about 35 ms (23.6 ms of copy plus waiting). The CPU and GPU times overlap with it, giving a frame about every 60 ms.
  - There are two ways to speed it up. Remove the full copy (direct scanout to the panel, or hand the GPU buffer straight to the OVL/RDMA of the display controller), or make the copy itself faster (copy only the differences, NEON, split among several cores).

## K-xc (comparison of CNTVCT between cores)
- The values are obviously wrong. The minimum lag is about −2.3e18, the minimum lead is −7.1e10 to −8.4e10 and grows slightly per core. back (time going backwards) happened 184–205 times, and the largest step back was 0.
- We think the diagnostic code (how it packs words and how it compares) has a bug. The 8 cores ran normally for 600 s.
- Asking the builder for an analysis.

## Next
- v40: fix the display diagnostics (the reviewer's 4 points) and fix the K-xc bug.
- Decide the display speed-up approach: direct scanout, or a faster copy.

## Correction (2026-12-02, first review of v40, reviewer. `notes/cpu/v40-build.md` §2)
This kernel targets Mach-O arm64, and in its **assembler `;` starts a comment** (the separator is `%%`). As a result, in an inline asm string every instruction after the first `;` was silently dropped. For example `isb; mrs %0, cntvct_el0` became just an ISB, and the output register held whatever value happened to be there (in v38, the address of `_hk_out_owner`).

**Therefore the following are bugs in the diagnostic code, not properties of the hardware or EL2.**
- v37: "the CNTVCT of core7 is off by about 4,874 s"
- v38: K-tb "CNTVCT−CNTPCT swings back and forth around about 6.86e10", and the heading "CNTPCT ≈ −6.86e10"
- v39: the K-xc values

`hk_now()` (where the compiler intrinsic emits the MRS) and XNU's own time were correct. In v40, all 12 asm strings containing `;` in the generated pe_init.c were changed to `\n\t`, and the MRS was verified in the shipped binary.
