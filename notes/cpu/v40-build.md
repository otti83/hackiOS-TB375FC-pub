# v40 build record (the `;` bug in inline asm, K-xc, display diagnostics by swap generation)

2026-12-02. The real device was not touched. Nothing was pushed.
**Do not try this on the real device until the review (reviewer, second round: `notes/cpu/v40-review2-brief.md`) is finished.**
The first review (`notes/cpu/v40-reviewer-review.txt`) was CHANGES REQUIRED (1-7). It was rebuilt under the same name v40 (the first build `db3b246a…` is replaced).

## 1. Background (v39 run 1, `logs/stage2b-v39-run1/RESULT.md`)
- Stable for 600 s on 8 cores and returned via PSCI.
- All display output is CPU copy. One frame ≈ 60 ms, made up of client ≈ 25 ms and copy ≈ 34 ms in series. See `notes/display/fast-present-plan.md` for details.
- The K-xc values were clearly wrong.

## 2. The `;` in inline asm (reviewer's findings 1 and 2) and its audit
- **Cause**: this kernel targets Mach-O arm64, and in its assembler **`;` starts a comment** (the statement separator is `%%`). In inline asm strings, instructions after the first `;` were silently dropped.
  - `isb; mrs %0, cntvct_el0` became just an ISB, and the output register kept its previous value. In v38 it was the address of `_hk_out_owner` (confirmed by the reviewer).
- **Impact (generated pe_init.c, 12 places)**:
  - The deadline of the ring wait in `hk_out_enter`: `now` was an indeterminate value, so the 10 ms upper limit was not guaranteed.
  - vct/pct of K-smp's first idle: the "core7 skew" of v37 was this.
  - K-tb (v38): the "about 6.86e10" of CNTVCT-CNTPCT was this.
  - K-xc (v39 and the first v40).
  - The probe of an SGI to itself (only with `hakios-irqsample=1`): the DAIF mask and the time measurement were missing.
  - The time readout of K-ipi.
  - **The interpretation "the counter returns low values when read from EL1" was wrong.** Corrections were written in the v38 and v39 notes and RESULT, and in the v37s/v38/v39 rows of MANIFEST.
  - `hk_now()` (`__builtin_arm_rsr64`) and XNU's own time were correct. STOP, stall and the 15 s hold use `hk_now()`, so they are unaffected.
- **Fix**: at the end of `gen40.py`, all asm strings containing `;` in the generated C are rewritten with `\n\t` separators (12 places; the log prints a list). An assert confirms that no asm with `;` remains after the rewrite. The K-xc readout was changed to an intrinsic.
- **Audit**: disassembly of the distributed kernel (`patches/asm-audit.sh`, `patches/asm-audit-diff.py`).

  Number of counter reads (MRS CNTVCT/CNTPCT) per function:

  | Function | First v40 | Rebuilt v40 |
  |---|---|---|
  | `hakios_before_wfi` | 2 | 6 |
  | `hk_pulse` | 1 | 13 |
  | `hakios_bp_irq_exit` | 1 | 3 |
  | `hakios_bp_irq` | 1 | 2 |
  | `hakios_prz_putc`/`puts`/`write`/`flush_repeats`, `hk_reset`, `hk_smp_line` (where the ring wait is inlined) | 0 | 1 |

  - Whole kernel: MRS CNTVCT 105 -> 128, MRS CNTPCT 3 -> 4 (K-smp's first idle).
  - DAIFSet and ICC_PMR reads now also appear in `hk_pulse`.
  - The package (LegacyDisplayProbe.cpp) and the GopFramebuffer copy never had asm with `;` (they use `\n\t` separators; make-gopfb-v40.py also asserts this).
- **ArmCpu (UniXNU's own code, board copy) has the same pattern. It was not changed this time (a decision is needed).**
  - `signalCPU`/`armcpu_ipi_selftest`: `"dsb ishst; msr icc_sgi1r_el1, %0; isb"` is just a DSB, and **never writes the SGI**. There is no MSR ICC_SGI1R in the disassembly either. This is why v35 looked like "SGIs do not reach the CPU", and the SPI IPI (`armcpu-spi-ipi=1`) avoided it.
  - `counter()` (`"isb; mrs %0, cntvct_el0"`) reads nothing. The cutoff in `waitClear` happens when "polls exceed 100,000 **and** 1 s has passed", so with an indeterminate counter it is undetermined when the cutoff happens (it may cut off right after 100,000, or never). **Correction (v40 review, second round): the first wording "the 100,000-poll upper limit works" was wrong.**
  - The v36 lock (`spiIpiConfigure`) `"mrs %0, daif; msr daifset, #3"`: the mask was missing, so it locked with interrupts left open.
  - The DAIF mask and the time measurement in `armcpu_sgi_selfprobe` are also missing.
  - Fixing this changes SMP behavior (SGIs are actually sent, the mask takes effect). The fix goes into a separate build, pending the coordinator's decision.

## 3. Other fixes (reviewer's findings 3-7)
| Finding | Response |
|---|---|
| 3. volatile of T/R, shared jump slot, line length | T and R are relaxed atomics on both sides (only the pulse writes; a seqlock). jump is a separate slot for the lag side (idle) and the lead side (pulse). The report is the heading plus one line per core |
| 4. Stale GPU completion after a cancel | The presenter's offer returns its own sequence, and completion and abandon pass `done.sequence` through to the work loop. `finishGpuSwap` finishes only when it matches the sequence of the offer currently outstanding; otherwise it counts and ignores it (`hakios_gpu_stale_completions`). A cancel discards the sequence |
| 5. Unsynchronized generation table | Generation numbering and state changes are protected by a single lock (a short spin with interrupts stopped). The generation obtained at Q (transfer start) is passed to the offer, and the offer checks that this generation is the same request and in an open or failed state |
| 6. Reading the reservation count, the 255 B heading | The reservation count is read with a relaxed atomic. The K-dtr heading was split into 3 lines. Data lines are appended after checking the remaining space including the newline (up to 240 B per line). The long K-disp2 line was also split into 2 lines |
| 7. The format was dropped in the GPU offer relay | The declaration was unified in the shared header `drivers/GopFramebuffer/NativeGOPHandoff.h`, and the relay (LegacyDisplayProbe.cpp) passes the format through to the presenter. **Behavior does not change on this board** (`gpuHandoffPresenter` is not set and the GPU path is not used). On a board that uses the GPU path, the format the presenter receives becomes the correct value (BGRX or RGBA16F) instead of whatever was left in the register |

## 4. How to read it
- `K-xc: c<N> lag <min> n<count>+self<count> jump<count>(last); lead <min> n<count> jump<count>(last); back <count>(most negative) fwd <count>`
  - lag/lead are computed only from samples with |d| < 2^30. If >= 0, "no skew was detected within the range of the observed delivery delay".
- `K-dtr:` is in time order. It can be followed by generation: `A12` -> `Q#12` -> `P#12` -> `C#12`.
- The `K-disp2: … generations` line, and the waits per path (direct/gpu/cpu/blank/retry). `stale-gpu` is the number of ignored stale GPU completions.

## 5. Artifact values
| Item | Value |
|---|---|
| Image (full) | `stage2b-out/loader-payload-boot_a-full-v40.bin` (also copied to `artifacts/images/`)  sha256 **`3bcdf9af170697479be7f45f5991b89cdc30c4e193c4d5afc9d25e5969f7ad26`** |
| Image (img) | `stage2b-out/loader-payload-boot_a-v40.img`  sha256 `8648fb6afe255a84f2d377b0a48219b857a939a74ea646edce95250c7288e44d` |
| verify_candidate | **ALL PASSED (72 items)**. Kernel field after expansion **53,321,728 B** (limit 54,231,360) |
| payload | `stage2-out/payload-v40/payload.img`  sha256 `12ad069cbc13aaa147acd8707a706d44ccb81ff20d0be42b785b0ff746ed0ed3` (free space 2,599,936 B, passed the 95 % check). Kernel inside: `a4e1c27e…`. Default `m8` (992 B). The 22 entries of v39 are identical, with only the title of `m8` changed |
| Kernel | build output `1f79039c…` |
| Loader/FD | unchanged |
| Commits | device-tb375fc-17 **`d15007e`** (on top of the first `a799ce9`), xnu-hakios `hakios/v40-smp` **`34371cb`** |

Scripts:
- `stage2-out/v40-gen.sh`
- `/root/stage2/v40-kbuild.sh` (`160-kernel-v40.log`)
- `stage2-out/payload-v40/mk-v40.sh` (`160d-payload-v40.log`)
- `stage2b-out/fd/sources/112-candidate-v40.sh`
- Audit: `patches/asm-audit.sh <kernel>`, `python3 patches/asm-audit-diff.py`
