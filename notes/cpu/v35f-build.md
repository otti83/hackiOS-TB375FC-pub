# Build record of v35f (isolating the "stops after about 1 s" problem of the v35-series kernel)

2026-12-02. The device was not touched. Nothing was pushed. Prerequisites: [v35c-build.md](v35c-build.md), `logs/stage2b-v35c-run1`, `v35d-run1`, `v35e-run1`.
**Do not try it on the device until the review is finished.**

## 1. Runs so far
| Run | Entry | Diagnostic arguments | Result |
|---|---|---|---|
| v35 | s (m + cpus=2 + SMP) | hakios-smp=1 | stopped about 1 s after K11 |
| v35b | s (o + cpus=2 + SMP) | hakios-smp=1, hakios-irqsample=1 | same |
| v35c | si (o + cpus=1 + self-addressed SGI) | same as above | same. No IRQ after the first IRQ |
| v35d | sk (o + cpus=1, no SMP arguments) | same as above | same |
| v35e | u (same arguments as v34) | none | ran to about 130 s, 45 s stall |

Common to v35c / v35d: at K-irqx (the exit of the first IRQ) `tmr 1/0`, GIC is normal (nothing pending or in service, RPR 0xff, IGRPEN1 1), fiqs 0, `CNTV_CTL 0x1`. `cval-vct` is 31,328,309,386 / 29,614,518,510 (at the IRQ exit), and 68,983,683,454 / 68,983,601,522 in the pulse.

## 2. Findings

### 2.1 "WFI stopped partway in v35e" is not a regression
The `idle:` lines of v34 run 1 (`logs/stage2b-v34-run1/run-records.txt`) have the same shape:
`wfi=21094 (pulse=10) → 23248 (20) → 25477 (30) → 28379 (40) → 29280 (50)`, **and after that it stays at 29280 until 600 s** (irq keeps increasing).
→ In v34 as well, after t≈45 s it does not enter idle (the CPU is always busy with UI work). Stopping at 31721 in v35e is the same phenomenon.
The stall threshold of v35e is `u`'s 45 s (`m`, which ran for 600 s in v34, uses 150 s). v35e stopped after 45 s of silence, but it was not compared with a recent run of `u` with the same threshold on the v34 kernel. **The WFI stop cannot be called evidence of a regression in the v35-series kernel** (it is unconfirmed whether the 45 s stall is a phenomenon of the v35 series only).

### 2.2 About "the timer is set far away"
- XNU's rtclock writes a 32-bit value (at most `DECREMENTER_MAX` = 0x7FFFFFFF) to `CNTV_TVAL_EL0` (osfmk/arm64/machine_routines.c 2167-2178, osfmk/arm/rtclock.c 373-404). Writing TVAL makes CVAL = CNTVCT + TVAL, so `cval-vct` should not exceed 2^31 (about 165 s at 13 MHz). **The measured 3.1e10 to 6.9e10 cannot come from the way XNU writes it.** It depends on how GenieZone handles the virtual timer (how CNTVOFF and CVAL reads appear), and cannot simply be read as "1000 to 2500 s ahead".
- On the other hand, the runs that stopped ended with a stall STOP (150 s). The timing fits if XNU decided "there is no near timer" and wrote `DECREMENTER_MAX` (about 165 s), and the pulse's re-arm had no effect.
- We read XNU's timer re-arm path (`timer_queue_assign` → `timer_set_deadline` → `setPop`, `timer_resync_deadlines`, `cpu_running`). None of the code changed in the v35 series touches this.

### 2.3 Inventory of the code changed in the v35 series (`7ede811` → `08df9d5`)
- **Things that run in every run** (including v35e): the ring lock (`hk_out`, stops IRQ + FIQ), the one-line batching of `console_write`, making the WFI accounting per core (reads MPIDR, CurrentEL, CNTVCT, CNTPCT at the first idle), atomic `hk_irqs` / `hk_wfis`, the pulse's `hk_frozen` check, how the screen's `hk_fb` is read, the exit / panic CPU records, and the `sleh_fiq` counting. **Nothing writes timer registers, `cpu_data`, or XNU's timer state.** No out-of-range writes were found either (array indices are 0 to 7, strings are concatenated after checking length).
- **Things that run only in the runs that stopped**: the K-smp report from `hakios-smp=1` (all 4 runs; from the pulse; the first one is also drawn on screen). From v35b on, the GIC `ml_io_map` and ICC register reads from `hakios-smp=1` / `hakios-irqsample=1` (at pulse start), the IRQ entry and exit records, and the pulse's K-gic / K-pulse lines.
- All of them only read, and no reason for them to stop the timer could be found in the code. **No concrete bug has been identified.** However, all 4 runs that stopped had a diagnostic argument (`hakios-smp=1`), and the 1 run that worked did not. The v35-series kernel has never been run on the `o` path without diagnostics (v35e was `u`).

## 3. What v35f changes
| File | Content |
|---|---|
| `patches/gen35f.py` (new) → `hakios-ramoops-console.patch` | (1) **`hakios-diag-delay=<s>`** (default 0 = same as v35c): the diagnostics enabled by `hakios-smp=1` / `hakios-irqsample=1` (the GIC mapping and first K-gic, K-smp, the pulse's K-gic / K-pulse, K-irq at IRQ entry, K-irqx at exit) start only `<s>` seconds after the pulse starts. When they start it writes `K-diag: diagnostics start at t=…s`. The GIC mapping was moved from `hakios_pulse_start` into the pulse (inside the thread). (2) K-smp lines are not drawn on the on-screen log (ring only). The K-smp report touches only its own statics, the ring and reads |
| `scripts/v35f-menu.sh` (new) | **Default `sk`** = `o` (stall 150, `sheng-lite=2`), `cpus=1`, no SMP arguments, `hakios-smp=1 hakios-irqsample=1 hakios-diag-delay=20`. **New `s0`** = the same `o` with no diagnostic arguments (the baseline for the `o` path of the v35-series kernel). `si`, `s`, `sj` and `sm` are the same as v35c with the delay added. The 9 entries of v34 are identical |

### How to read it (`sk`)
| Result | Meaning | Next |
|---|---|---|
| Passes 1 s and stops right after `K-diag: diagnostics start at t=20 s` | **The diagnostics are the trigger.** The last line printed after K-diag (K-gic diag-start, K-smp or K-irq) narrows down which one | Fix the offending diagnostic, then `si` |
| Stops around 1 s (before K-diag) | Not the diagnostics. It is the `o` path of the v35-series kernel itself | `s0` (no diagnostics) → if it stops, suspect the gen35 body, and revert the differences from the v34 kernel one by one |
| Runs for 600 s | The diagnostics are also fine (if delayed). Something breaks when it overlaps with the first 1 s | `si` (self-addressed SGI with delay) → `s` |

## 4. Artifacts
| Item | Value |
|---|---|
| Image (full) | `stage2b-out/loader-payload-boot_a-full-v35f.bin` (also copied to `artifacts/images/`) sha256 **`be0f222a6f4fada4a71a2a5f9218b09a2d7c5206788ddb2389f37742985e0d42`** |
| Image (img) | `stage2b-out/loader-payload-boot_a-v35f.img` sha256 `d6bb2add2a528d17a7e6db890c85435f09600d8e71b359e2e1d3681105f7e5c0` |
| verify_candidate | **ALL PASSED (72 items)**. Kernel field after inflation **53,317,120 B** (limit 54,231,360) |
| payload | `stage2-out/payload-v35f/payload.img` sha256 `0aa4cc70e593db791223ccfbf05c3eb46e8affb6d42abd8e5f4a743134243feb` (free space 2,678,272 B). Kernel inside `934d3b00…`. Menu: `sk` 791 B, `s0` 738 B, `si` 809 B, `s` 821 B, `sj` 791 B, `sm` 959 B |
| Kernel | `stage2-out/kernel-v35f/kernel.macho` sha256 `716529008ba5e19bec3768e429918405dbd27c04f1693a05f08e9936942b0364` |
| Loader / FD | unchanged |
| Commits | device-tb375fc-17 **`dbe4f25`**, xnu-hakios `hakios/v35f-smp` `2aa46ea` |

Scripts: `stage2-out/v35f-gen.sh`, `/root/stage2/v35f-kbuild.sh` (`151-kernel-v35f.log`), `stage2-out/payload-v35f/mk-v35f.sh` (`151d-payload-v35f.log`), `stage2b-out/fd/sources/98-candidate-v35f.sh` (96 and 97 were used by v35d and v35e).

## 5. What to look at in the review
1. The delay mechanism: `hk_diag_started` is set only by the pulse, and the IRQ entry and exit record only after seeing it. The GIC mapping is done in the pulse (inside the thread), before setting it.
2. The ordering at delay 0 differs from v35c (v35c does the mapping and the first dump in `hakios_pulse_start`, v35f does it in the first pulse).
3. The correction in §2.1 (the WFI stop is the same in v34) and the reading in §2.2.

> **Correction of 2026-12-02**: The run of this version stopped after about 1 s because of `hk_exit` triggered by a false stall detection (an unsigned overflow in `now - hk_last_progress`). The presumed causes written here are wrong. See [v35g-build.md](v35g-build.md) §1.
