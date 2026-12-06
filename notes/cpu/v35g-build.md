# Build record of v35g (the roughly 1 s "stop" was a false stall detection)

2026-12-02. The device was not touched. Nothing was pushed.
**Do not try it on the device until the review is finished.**

## 1. Cause (identified by the reviewer)
- `hk_pulse` reads `now` only once at its entry.
- Then, within the same pulse, `hk_smp_report` → `hk_smp_line(l, 1)` → `hk_prog_add` → `hk_prog_store` writes `hk_last_progress = hk_now()`. This is newer than `now`.
- The stall check computed `now - hk_last_progress > hakios-stall × hz` as an **unsigned 64-bit** value, so a difference that should have been negative became a huge value and was judged "150 s of silence". `hk_exit` was entered within that pulse (interrupts are stopped during the 15 s hold, so only one IRQ was visible too).
- With `hakios-smp=1` it always happens on the K-smp topology line (also drawn on screen) in the first pulse. This matches the logs of the four runs v35, v35b, v35c (si) and v35d (sk) (STOP right after `K-smp: topology`, and K-pulse only n=1).
- The same race can happen any time a console line is written in the middle of a pulse (`hakios_scr_putc` → on-screen log). It is a latent bug that predates v35.

### Corrections to earlier analysis
- The statements written in v35-build / v35b-build / v35c-build / v35f-build that "interrupts stopped", "the timer was set far away", "SGI is suspect" and "the diagnostics were the trigger" are **all wrong**. What actually happened was that a false stall detection entered `hk_exit`, held (interrupts stopped for 15 s), and returned via PSCI. The large `cval-vct` was also a value taken while interrupts were stopped inside `hk_exit`, not a timer problem.
- The statement in v35b-build that "the pulse was starved" is also wrong. The pulse exited on that very first run.
- v35f-build §2.1 (the WFI hang also exists in v34) remains correct.
- **SMP (starting the second core) has still never been tried** (every time it entered the false-detection exit at the first pulse).

## 2. What changed
| File | Content |
|---|---|
| `patches/gen35g.py` (new) → `hakios-ramoops-console.patch` | (1) Stall check: read `hk_last_progress` only once (atomic), and treat it as a stall only when `last < now && now - last > limit`. The measured elapsed time is put in the STOP reason: `no new log line for 150 s (stall; last line N s ago); …`. (2) Reviewed all unsigned elapsed-time computations of the same shape. The same guard was added where another context can store a time newer than `now` (`hk_wfi_first` in the status line and in the pulse's `idle:` line, and the per-core `hk_core_first[c]` in the `smp:` line). The others (`hk_t0`, `hk_tk3`, `hk_exit_t`, WFI enter/exit on the same core, the `hk_out` wait) are fine because they are fixed before the `now` they are compared to, or are within the same core with interrupts stopped |
| `scripts/v35g-menu.sh` (new) | **Default `s`** = `o` (stall 150, `sheng-lite=2`) + `cpus=2 sheng-smp=1 armcpu-self-ipi=1 hakios-smp=1 hakios-irqsample=1 hakios-diag-delay=0` (diagnostics from the start). `sk`, `s0`, `si`, `sj` and `sm` are the same as v35f (delay stays 20 s). The 9 entries of v34 are identical |

`hakios-diag-delay` was kept (default 0).

## 3. Artifacts (§5)
(Filled in at §5)

## 4. What to look at in the run (`s`)
- The pulse continues after `K-smp: topology …` (K-pulse n=2, 3, …).
- Whether `K-smp: cpu1 step …` advances to 7 (running), or where it stops. The CPU_ON return value, `seen mpidr`, `first IPI taken`, `K-smp: all 2 CPUs online`.
- The 600 s STOP and PSCI.
- If it stopped on a stall, `last line N s ago` in the reason is the true length of the silence.

## 5. Artifact values
| Item | Value |
|---|---|
| Image (full) | `stage2b-out/loader-payload-boot_a-full-v35g.bin` (also copied to `artifacts/images/`) sha256 **`83e2cd17c4d237ace2f47820bddc45bf52d9b5ce43d8f9b6af6153e1ee9956a8`** |
| Image (img) | `stage2b-out/loader-payload-boot_a-v35g.img` sha256 `8fe3be2df4fb4322833d38ad114e5741ff65faa5901b2787a30bf4a50caf5cfb` |
| verify_candidate | **ALL PASSED (72 items)**. Kernel field after inflation **53,292,720 B** (limit 54,231,360) |
| payload | `stage2-out/payload-v35g/payload.img` sha256 `3f86440d2f76d290a4550c86fbed0a0fb5b25985d62e034b61dce5d8a9e7810a` (free space 2,677,760 B). Kernel inside `ab18933e…`. Menu: `s` 820 B, `sk` 791 B, `s0` 738 B, `si` 809 B, `sj` 791 B, `sm` 959 B |
| Kernel | `stage2-out/kernel-v35g/kernel.macho` sha256 `d5a96cfaff7a954fb8d8dd0502cfd1e1998779b3adde76bfb3243562dad1294d` |
| Loader / FD | unchanged |
| Commits | device-tb375fc-17 **`abbf648`**, xnu-hakios `hakios/v35g-smp` `682bf54` |

Scripts: `stage2-out/v35g-gen.sh`, `/root/stage2/v35g-kbuild.sh` (`152-kernel-v35g.log`), `stage2-out/payload-v35g/mk-v35g.sh` (`152d-payload-v35g.log`), `stage2b-out/fd/sources/99-candidate-v35g.sh`.
