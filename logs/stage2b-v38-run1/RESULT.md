# Result of v38 run 1 (2026-12-02 11:11 → back to Android at 11:22)

- Image: `loader-payload-boot_a-full-v38.bin` (sha256 `97381606…`). Entry `s8` (8 cores, no GPU, with the K-tb diagnostics). reviewer SIGN-OFF.
- How it ended: it ran until the 600 s STOP and returned to Android via PSCI. `all 8 CPUs online`, no panic.

## K-tb (CNTVCT − CNTPCT viewed per core)
- **The offset was not only a core7 problem**. On all cores, the difference oscillates repeatedly between "about 1" and "about 68,600,000,000".
  - Jump counts: c0 129120, c4 119199, c7 17404, and so on.
  - The minimum is −5 and the maximum is about 6.86e10, nearly the same on all cores.
- The headline `cntpct now` is 18446744005120247036. Read as signed, that is about −6.86e10.
  - **The CNTPCT value itself read from EL1 is wrong**. Occasionally it returns a value (a negative one) about 6.86e10 smaller than the real value.
  - It can be read as EL2 (GenieZone) intercepting reads of CNTPCT and returning a different value.
- The v37s observation "only core7 is −6.3e10" is thought to be just the first sample of core7 happening to hit this state.

## Meaning
- XNU's timekeeping and timers use only CNTVCT (the virtual side). CNTPCT is read only by our diagnostics (hk_now, etc.).
- There is no evidence that the CNTVCT of core7 is offset from the other cores. The path to using 8 cores is open.
- The parts of our diagnostics that use CNTPCT (elapsed time, the stall decision) would be safer if switched to CNTVCT.

## Next
- Run `m8full` (GPU compositing on 8 cores).
- Change the diagnostics to a cross-core CNTVCT comparison, and make hk_now use CNTVCT (request to the builder).

## Correction (2026-12-02, v40 review round 1, reviewer. `notes/cpu/v40-build.md` §2)
This kernel targets Mach-O arm64, and in its **assembler `;` starts a comment** (the separator is `%%`). As a result, in inline asm strings every instruction after the first `;` was silently discarded. For example, `isb; mrs %0, cntvct_el0` became just the ISB, and the output register held whatever value happened to be there (in v38, the address of `_hk_out_owner`).

**Therefore, the following are bugs in the diagnostic code, not properties of the hardware or EL2.**
- The v37 claim "the CNTVCT of core7 is off by about 4,874 s"
- The v38 K-tb claim "CNTVCT−CNTPCT oscillates between about 6.86e10 and the other value", and the headline "CNTPCT ≈ −6.86e10"
- The values of v39 K-xc

`hk_now()` (where MRS is emitted by an intrinsic) and XNU's own timekeeping were correct. In v40, all 12 asm strings containing `;` in the generated pe_init.c were changed to `\n\t`, and MRS was verified in the distributed binary.
