# Result of v37s run 1 (2026-12-02 10:31 → back to Android at 10:42)

- Image: `loader-payload-boot_a-full-v37s.bin` (sha256 `c9f29774…`). The v37 kernel with the default set to `s8`. `s8` combines `o`, `cpus=8`, `armcpu-edge=1`, IPI via SPI, and diagnostics.
- How it ended: it ran stably until the 600 s STOP and returned to Android via PSCI. No panic occurred, and there was no EL0 abort.

## Result: **all 8 cores came up**
- cpu4 to cpu7 (A715, MPIDR 0x400 to 0x700) got SUCCESS for CPU_ON and progressed to step 7.
- `all 8 CPUs online: processor_avail_count=8 ArmCpu running=8 t=2s`
- IPI: at 590 s, 618,955 sent and 613,121 received (difference about 1 %, from batched handling).
- All 8 cores are in WFI. Idle is 89 to 95 %.
- **A point of concern: only core7 (the A715 prime core) shows `cntvct-cntpct -63368317278 ticks`**.
  - The difference on the other cores is −6 to 13 ticks.
  - Only core7 has a large offset in the virtual counter (CNTVOFF). We think it is an EL2 setting.
  - It did not stall during the 600 s, but there is a worry that timekeeping may go wrong.

## Next
- Remove core7 from `m8`. Run GPU compositing with `cpus=7` (only the menu changes).
- Investigate the CNTVOFF offset of core7. Check which counter XNU uses, the EL2 setup, and how the vendor Linux handles it.

## Correction (2026-12-02, v40 review round 1, reviewer. `notes/cpu/v40-build.md` §2)
This kernel targets Mach-O arm64, and in its **assembler `;` starts a comment** (the separator is `%%`). As a result, in inline asm strings every instruction after the first `;` was silently discarded. For example, `isb; mrs %0, cntvct_el0` became just the ISB, and the output register held whatever value happened to be there (in v38, the address of `_hk_out_owner`).

**Therefore, the following are bugs in the diagnostic code, not properties of the hardware or EL2.**
- The v37 claim "the CNTVCT of core7 is off by about 4,874 s"
- The v38 K-tb claim "CNTVCT−CNTPCT oscillates between about 6.86e10 and the other value", and the headline "CNTPCT ≈ −6.86e10"
- The values of v39 K-xc

`hk_now()` (where MRS is emitted by an intrinsic) and XNU's own timekeeping were correct. In v40, all 12 asm strings containing `;` in the generated pe_init.c were changed to `\n\t`, and MRS was verified in the distributed binary.
