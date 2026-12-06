# v38 build record (measuring the prime core's counter offset: diagnostics only)

2026-12-02. The real device was not touched. Nothing was pushed.
**Do not try this on the real device until the review is finished.**

## 1. Premise
- v37s (`s8`, 8 cores): stable for 600 s. But only core7 (the A715 prime core, MPIDR 0x700) had `cntvct-cntpct = -63,368,317,278 tick` (about 4,874 s at 13 MHz). Cores 0-6 were -8 to +13.
- v37m (`m8` with `cpus=7`): stable for 600 s. Average time from commit to completion 42 ms (v36d 306 ms, v36b 702 ms), unlock animation about every 60 ms (st about 6 ms, ctc about 19 ms, GPU about 13 ms), first frame at t≈77 s.
- XNU's time and timers use the virtual counter (CNTVCT, CNTV_TVAL, PPI 27). User space also reads CNTVCT directly (`USER_TIMEBASE_SPEC`; the commpage correction is common to all cores). CNTVOFF_EL2 cannot be read or written from EL1.
- Before deciding on a correction (changing `cpu_base_timebase` and the way user time is read), we want to know whether the offset is constant, whether it changes with WFI (power-down of the prime core), and what value it equals.

## 2. What was changed
| File | Contents |
|---|---|
| `patches/gen38.py` (new) → `hakios-ramoops-console.patch` | (1) With `hakios-smp=1`, each core reads CNTVCT and CNTPCT just before and just after WFI, **in its own idle path** (`cpu_idle`; interrupts are stopped; it writes only its own field). Per core it keeps the first, last, minimum, and maximum of CNTVCT−CNTPCT, the CNTPCT at the first read, the number of times the value changed by more than 64 ticks across a WFI, and the last change amount. Every 10 seconds the pulse writes a `K-tb:` heading (current CNTPCT, CNTPCT at K3, CNTPCT at pulse start) and lines for two cores each. (2) The ring lock wait goes from 2 ms to 10 ms (in v37s with 8 cores, lines written after giving up on the wait were mixed in) |
| `scripts/v38-menu.sh` (new) | **Default `s8`** (`o` on 8 cores, no GPU. Arguments identical to v37, only the title changed). **`m8`** uses `cpus=7` (same as v37m; leaves out the prime core). **`m8full`** = v37's `m8` (`cpus=8`, not the default). The other entries are identical to v37 |

## 3. How to read it
- `K-tb: c7 <last> [<min>,<max>] first <first>@<CNTPCT at that time> jumps <count>`
  - Min and max equal (±a few tens of ticks) and `jumps 0`: the offset is constant. → Likely fixable by a per-core correction.
  - `jumps` grows: CNTVOFF changes across WFI (including power-down). → Either the correction must be redone at every WFI, or the prime core must be left out.
  - `−first` is close to the "CNTPCT at K3" in the heading or the "CNTPCT at the first read": it can be read as the EL2 side having started core7's virtual counter from 0 around then (CNTVOFF = the CNTPCT at that time).
- Also check whether the other cores (c0-6) stay within ±a few tens of ticks.

## 4. Artifacts (§5)


## 6. What to check in review
1. The read in the idle path (two `mrs` before and after WFI, writing only its own field).
2. The ring wait of 10 ms (the worst-case wait in the STOP and panic paths also becomes 10 ms).
3. The menu: `m8` now uses 7 cores (v37's `m8` is `m8full`).

## 5. Artifact values
| Item | Value |
|---|---|
| Image (full) | `stage2b-out/loader-payload-boot_a-full-v38.bin` (also copied to `artifacts/images/`)  sha256 **`9738160651a1d1767ff6042bc03be76098e9e8f059309f62a40c51ac7e28ee25`** |
| Image (img) | `stage2b-out/loader-payload-boot_a-v38.img`  sha256 `b1d586dcf3bd9a39442de3432dd3f6f6ac9f14ede45676cc2d41af1dbcf441c1` |
| verify_candidate | **ALL PASSED (72 items)**. Kernel field after unpacking **53,307,280 B** (limit 54,231,360) |
| payload | `stage2-out/payload-v38/payload.img`  sha256 `3bfa919152f1205dd8327bc3c59d31d44ceee9a35b8642f692f4cb994bc11d39` (free 2,601,472 B). Kernel inside `99361aa9…`. `m8` 992 B. The 18 entries of v37 are identical, and the arguments of `s8` are identical (confirmed with mk-v38.sh) |
| Kernel | `stage2-out/kernel-v38/kernel.macho`  sha256 `ecb395d98b312d4b1c93320de885cc64bbf5ee888018925a7f8d3afdfc2c04a6` |
| Loader / FD | unchanged |
| Commits | device-tb375fc-17 **`073d8f1`**, xnu-hakios `hakios/v38-smp` `cf61e14` |

Scripts: `stage2-out/v38-gen.sh`, `/root/stage2/v38-kbuild.sh` (`158-kernel-v38.log`), `stage2-out/payload-v38/mk-v38.sh` (`158d-payload-v38.log`), `stage2b-out/fd/sources/109-candidate-v38.sh` (107 and 108 were used for v37s and v37m).

## Correction (2026-12-02, v40 review round 1, reviewer. `notes/cpu/v40-build.md` §2)
This kernel targets Mach-O arm64, and in its **assembler `;` starts a comment** (the separator is `%%`). As a result, in an inline asm string every instruction after the first `;` was silently dropped. For example `isb; mrs %0, cntvct_el0` became just an ISB, and the output register held whatever value happened to be there (in v38, the address of `_hk_out_owner`).

**Therefore the following are bugs in the diagnostic code, not properties of the hardware or EL2.**
- v37's "core7's CNTVCT is off by about 4,874 s"
- v38's K-tb "CNTVCT−CNTPCT oscillates between about 1 and about 6.86e10" and the heading "CNTPCT ≈ −6.86e10"
- The values of v39's K-xc

`hk_now()` (an intrinsic that emits MRS) and XNU's own time were correct. In v40, all 12 places in the generated pe_init.c that had asm containing `;` were changed to `\n\t`, and MRS was confirmed in the shipped binary.
