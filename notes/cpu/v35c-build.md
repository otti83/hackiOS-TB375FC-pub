# v35c build record (run 1 of v35b: no IRQs arrived after the first interrupt)

2026-12-02. The device was not touched. Nothing was pushed. Premise: [v35b-build.md](v35b-build.md), `logs/stage2b-v35b-run1/`.
**Do not try this on the device until the review is finished.**

## 1. Data from run 1 of v35b (run-records.txt lines 975–1109)
- `K-gic pulse-start` (before ArmCpu): GICD pa 0xc400000 CTLR 0x10 TYPER 0x79051e IIDR 0x402143b PIDR2 0x3b. GICR0 CTLR 0x2 TYPER 0x20 WAKER 0. SGI frame IGROUPR0 0, ISENABLER0 0, **ISPENDR0 0x08000000 (INTID 27 = the virtual timer is pending)**. ICC PMR 0xf0, **IGRPEN1 0**, SRE 0x7, CTLR 0x88400.
  → Until ArmCpu enables the GIC, the boot CPU has received no interrupts at all (`irqs 1` is the first one). This should be the same in every version.
- `K-irq t=1033ms` (the first and only one): pc (unslid) `0xfffffff007a9a4a8` is **`ArmCpu::enableGic` +0xc8** (right after IGRPEN1 was set, just before the `str` that writes GICD_CTLR into its own record `armcpu_gic_boot[2]`). That is, the instant Group 1 was enabled, the pending timer 27 came in. K-irq2 holds the values before that IRQ was handled (timer0 0, last_id 1023).
- `K-gic irq` (the entry of the same IRQ): GICD CTLR 0x12, ISENABLER0 0x800dfff, IGROUPR0 0, ICC IGRPEN1 1, RPR 0xff, **HPPIR1 0x1b**.
- After that, for 150 s, no IRQ entry was ever recorded. ArmCpu's record array from [2] onward stays 0 (the K-smp line).
  - **Correction (reviewer's review)**: this K-smp line was written by a pulse that ran at the exit of that IRQ. So we cannot say "it did not return from the first IRQ". After returning, the rest of enableGic and the SGI to itself (a write to `ICC_SGI1R_EL1`) should have run a few µs later.
  - **The prime suspect is the SGI to itself**: GenieZone may have trapped ICC_SGI1R_EL1 and stopped delivery to this core.

## 2. Checking the "SGI/PPI stay in Group 0" theory
- **ArmCpu already does the same as Linux**: `wakeRedistributor` sets `GICR_IGROUPR0 = 0xffffffff`, `GICR_IGRPMODR0 = 0` (drivers/ArmCpu/ArmCpu.cpp 361-363; the same as Linux's `gic_cpu_config`). The read-back afterwards is 0.
- From how the non-secure side sees GICD_CTLR, 0x10 / 0x12 (ARE_NS, EnableGrp1A), security is enabled (DS = 0). In this case GICR_IGROUPR0 / IGRPMODR0 are **RAZ/WI** from the non-secure side. Reading 0 is per spec and does not represent the group. Writes have no effect.
- **ICC_HPPIR1_EL1 = 0x1b**: HPPIR1 returns only the highest-priority pending Group 1 interrupt. Timer 27 is visible to the CPU interface as Group 1. Priority 0x80 is higher than PMR 0xf0, RPR is 0xff (nothing in service), IGRPEN1 is 1, so the conditions for delivery are met. It actually did arrive once as an IRQ.
- **With the same GIC state, v34 (`cpus=1`) ran for 600 s** (ArmCpu's GIC initialization code is the same).
→ We judged that **the group setting is not the cause**. v35c does not change the group (and there is no way to: it cannot be written from the non-secure side). Linux also runs on the premise that the firmware has set Group 1 NS.

## 3. What is not known
How the first IRQ ended (whether ArmCpu took timer 27 and sent EOI, whether the priority dropped, whether the timer was re-armed), and why no IRQ came afterwards. In v35 / v35b the new kernel (gen35 / gen35b) and the SMP arguments were changed at the same time, so we also do not know which of the two is responsible (a v35-series kernel has never been run with `cpus=1` and no SMP arguments).

## 4. What changed
| File | Content |
|---|---|
| `patches/gen35c.py` (new) → `hakios-ramoops-console.patch` | In `sleh_irq`, call `hakios_bp_irq_exit()` right after the registered handler (ArmCpu::dispatch) returns (osfmk/arm64/sleh.c, before `entropy_collect`). With `hakios-irqsample=1`, for the first 24 IRQs every time, then once per second per core, it writes `K-irqx: n= t= cN irqs tmr a/b sgi a/b sent last_id ph drain \| RPR HPPIR1 PEND ACT \| CNTV_CTL cval-vct`. RPR / HPPIR1 are read only when SRE = 1. PEND / ACT are the boot CPU's SGI frame ISPENDR0 / ISACTIVER0. Read only |
| `scripts/v35c-menu.sh` (new) | (`sj` was added after the review, §4b) **Default `si`** = `o` + `cpus=1 armcpu-self-ipi=1 hakios-smp=1 hakios-irqsample=1` (788 B). **`sk`** = `o` + only `hakios-smp=1 hakios-irqsample=1` (`cpus=1`, no ArmCpu SMP arguments, 770 B). `s` (800 B) and `sm` (938 B) are the same as v35b. The 9 entries of v34 are the same |

**Why `si` is the default**: `si` does not use a second core and only adds the boot CPU's SGI to itself. K-irqx shows whether the first timer IRQ ended correctly (`tmr 1`, bit 27 of ACT is 0, RPR 0xff, `cval-vct` positive), whether the SGI came afterwards (`sgi`, `last_id 0`), and where the IRQs stopped. If `si` stops, next is `sk` (only the new kernel and the diagnostics) to separate the kernel from the SGI. If `si` passes, the problem lies after cpu1's registration, and next is `s`.

## 4b. Added after reviewer's review (CHANGES REQUIRED on `cbfe327`)
1. **(Required) Records from the thread side**: K-irq / K-irqx are written only inside IRQs, so nothing is left once IRQs stop. Pulse, however, kept running a few more times afterwards (it was pulse that issued v35b's stall STOP). → With `hakios-irqsample=1`, pulse writes `hk_gic_dump("pulse")` (ISPENDR0 / ISACTIVER0, PMR, IGRPEN1, RPR, HPPIR1) and `K-pulse: n= cN DAIF irqs fiqs tmr0 sgi0 sent last_id ph | CNTV_CTL cval-vct` every time for the first 30 runs, then once every 10 runs. Read only (inside the thread, inside `hk_out`).
2. **Entry `sj`** = `sk` with `hakios-idle=1` changed to `0`. `si` / `sk` use `cpus=1`, so the WFI of hakios-idle takes effect. In `s` (`cpus=2`), `hk_idle_arg` is 0 and the idle keeps spinning until `SIGPdisabled` clears (there is no FIRST WFI in the v35 / v35b logs). This separates the spinning idle from cpu1's registration.
3. **FIQ count**: count `hakios_fiqs` at the entry of `sleh_fiq` and print it in the K-pulse line, to rule out interrupts arriving as FIQs.

**Order of runs**: `si` → (if it stops) `sk`. (If it passes) `sj` → `s`.

## 5. Artifacts
| Item | Value |
|---|---|
| Image (full) | `stage2b-out/loader-payload-boot_a-full-v35c.bin` (also copied to `artifacts/images/`)  sha256 **`f3df0c8db7f345757781b72bb1e24f102d6a30f8628389fc9d4dfd0c5075f1ae`** |
| Image (img) | `stage2b-out/loader-payload-boot_a-v35c.img`  sha256 `7c03c80efb6332f04b2d1f26d52b515ad96f8710f33a6f41dae71d8cb5e795fc` |
| verify_candidate | **ALL PASSED (72 items)**. Kernel field after expansion **53,298,560 B** (limit 54,231,360) |
| payload | `stage2-out/payload-v35c/payload.img`  sha256 `c02470d85f23f79ee1121034db4a74728f30b3814376b5ac9a4f4586c2f5b38c` (free space 2,679,296 B). Kernel inside `ca4edcc6…` |
| Kernel | `stage2-out/kernel-v35c/kernel.macho`  sha256 `6c03bb61df026dbba143f9d4913e68bcb80e731942e7e1fc9c29735f9d82fbeb` |
| Loader / FD | unchanged (`a9f7e4cd…`, FD v21) |
| Commits | device-tb375fc-17 `6a1e907` → **`f74a13c`** (reviewer's 3 points), xnu-hakios `hakios/v35c-smp` `cbfe327` → **`08df9d5`**. All artifacts are from `f74a13c` |

Scripts: `stage2-out/v35c-gen.sh`, `/root/stage2/v35c-kbuild.sh` (`150-kernel-v35c.log`), `stage2-out/payload-v35c/mk-v35c.sh` (`150d-payload-v35c.log`), `stage2b-out/fd/sources/95-candidate-v35c.sh`.

## 6. How to read it (`si`)
| First K-irqx line | How to read it |
|---|---|
| `tmr 1`, bit 27 of ACT is 0, RPR 0xff, `cval-vct` positive | The first IRQ ended correctly. If no IRQ comes afterwards, interrupts stayed masked in PSTATE or the GIC stopped delivering. Look at whether later lines (n=2…) exist |
| `tmr 0`, `last_id 1023` | ArmCpu could not take 27 with IAR1 (spurious). Mismatch between delivery and acknowledgement |
| Bit 27 of ACT is 1, or RPR is 0x80 | EOI did not make it inactive, and the in-service priority remained. From then on, interrupts of the same priority (0x80) will not arrive |
| `cval-vct` is negative and ISTATUS (bit 2) of CNTV_CTL is 1 | The timer was not re-armed |
| Stops after an SGI (right after `sgi` increased, `last_id 0`) | The SGI to itself is the cause |
| Runs 600 s with no problem | Neither the SGI to itself nor the kernel is a problem. Suspect what comes after cpu1's registration (`s`) |

## 7. What the review should look at
1. The added call in `sleh_irq` (right after the handler, interrupts masked. It does not change the preemption level. It does not touch the MACH_ASSERT checks).
2. Reads inside the IRQ: read ICC_SRE first, and RPR / HPPIR1 only when SRE = 1. CNTV_CTL / CVAL / CNTVCT can be read from EL1. The GICR SGI frame was readable at pulse start in v35b.
3. The first 24 are written every time (about 200 B per line, under 5 KB in total).
4. The decision not to change the group setting (§2).

> **Correction of 2026-12-02**: the stop at about 1 s in a run of this version was an `hk_exit` caused by a false stall detection (unsigned overflow in `now - hk_last_progress`). The cause estimated here is wrong. See [v35g-build.md](v35g-build.md) §1.
