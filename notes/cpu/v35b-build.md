# v35b build record (why run 1 of v35 stopped: split the conditions and add diagnostics that do not stop)

2026-12-02. The device was not touched. Nothing was pushed. The premise is [v35-build.md](v35-build.md) and `logs/stage2b-v35-run1/`.
**Do not try this on the device until the review is finished.**

## 1. What happened in run 1 of v35 (run-records.txt lines 1080–1113)
- Inside bsd_autoconf, `mali_start` (GPUEB INIT and POWER_CONTROL(on)) and IOKit's ArmCpu (the boot CPU's nub, `IOCPUInterruptController: not registry member`) ran side by side.
- First pulse (about 1 s after K11): `K-smp: topology cpus=2 … avail=1 … conduit=none-yet`, `cpu1 step 1 (nub started) … CPU_ON not issued … t=1s`.
- After that, for 150 s, **no thread wrote anything**. The rest of the GPU OPP table (which came out in a few ms in v34) did not appear, nor did the pulse's `mem:` / `smp:` lines every 10 s. Finally pulse issued the stall STOP and it returned to Android via PSCI.
- It was not reset by the watchdog (31 s, kicked only by pulse), so pulse ran at least a few times during the 150 s. But it did not reach 10 runs (the `mem:` line would have appeared). This reads as **the boot CPU being occupied by something, so threads could hardly run**.

## 2. What was examined in the code
| Suspicion | Finding |
|---|---|
| Start-up order of ArmCpu (`IOCPUInterruptController::registerInterrupt` waits until all CPUs are present) | **No.** ArmCpu is created with `initCPUInterruptController(cpuCount, 1)`, that is, sources = number of CPUs and **cpus = 1**, so the boot `enableCPUInterrupt` releases the wait (xnu-10063 iokit/Kernel/IOCPU.cpp 559-568, 636-647, 690-700). It cannot stall here |
| The "boot GIC" values are 0 (GICD_CTLR, TYPER, PMR) | The v35 line printed ArmCpu's own record array (`armcpu_gic_boot[]`, values read right after enableGic). The code that builds this array is the same in v34 (`cpus=1`), and v34 ran with the same GIC state. **The GIC values did not change in v35; they just became visible for the first time** (GICD may look RAZ under GenieZone). v35b re-reads them itself at the ADT address |
| `hk_out` (ring lock), `hk_lock` (screen) | Only one core is running (cpu1 is before CPU_ON), so the owner is always ourselves. Re-entry on the same core passes, so there is no waiting. `hk_lock` is a trylock |
| K-smp's once-per-second display | It writes only when something changes. It was silent because the thread that writes it (pulse) could not run |
| Idle and caches | The paths that change when `real_ncpus` becomes 2 were examined (caches.c 348, cpu.c 219). Both behave as in v34 (`up_style_idle_exit` is false by default) and are not the cause |
| What **newly happened** in v35 | (1) The boot CPU's SGI to itself (`armcpu-self-ipi=1`, the end of ArmCpu's boot `initCPU`). (2) From cpu1's `ml_processor_register` (`real_ncpus` = 2, cpu1 in the pset) until CPU_ON. (3) The two above overlapped in time with the GPUEB's busy polling (OPP table, 65 times) |

**Conclusion: the code alone could not narrow it to one cause.** The leading candidates are: (1) the SGI to itself caused an interrupt storm or a priority stall on this board (under GenieZone); (2) the boot CPU went into a spin somewhere between cpu1's registration and CPU_ON. Pulse is a thread, so in either case it cannot write anything.
→ v35b contains no "change that is supposed to fix it". It has **(a) diagnostics that do not depend on threads** and **(b) entries with the conditions split**.

## 3. What changed
| File | Content | Kind |
|---|---|---|
| `patches/gen35b.py` (new) → `hakios-ramoops-console.patch` | (1) `hakios-irqsample=1`: from the IRQ entry (`sleh_irq` → `hakios_bp_irq`; interrupts are masked), one line per second per core for the first 60 s, then one per 10 seconds: `K-irq: t=…ms cN pc <unslid> tid … pl … irqs … pulses … \| cpu1 step … rc … fail … sgi a/b sent … avail … ncpus …`. The first one also prints `vm_kernel_slide`. The pc is `pc - vm_kernel_slide`, so it can be matched directly against the build's unstripped kernel. (2) `K-gic`: from the ADT (the ranges of `/arm-io` and the reg of `/arm-io/intc`) it derives the GIC's physical address, `ml_io_map`s it at pulse start (before IOKit = before ArmCpu), and reads the GICD (CTLR, TYPER, IIDR, PIDR2), GICR frame 0 (CTLR, TYPER, WAKER), the SGI frame (IGROUPR0, ISENABLER0, ISPENDR0, ISACTIVER0, IPRIORITYR0) and this core's ICC (PMR, IGRPEN1, SRE, CTLR, RPR, HPPIR1, BPR1). Once at pulse start, and once from the IRQ sampler after cpu1's nub exists (or at the 5th time). Read only. It does not read the GICR frames of other cores that are powered off | kernel (our own, diagnostics) |
| `scripts/v35b-menu.sh` (new) | **`s` (default)** = `o` (launchd and the CPU-rendered UI; no touch, no Mali/GPUEB), stall 150, `sheng-lite=2` (same as `sheng-lite=1` plus 4 posters) + `cpus=2 sheng-smp=1 armcpu-self-ipi=1 hakios-smp=1 hakios-irqsample=1` (800 B). **`si`** = the same `o` with `cpus=1`, `armcpu-self-ipi=1 hakios-smp=1 hakios-irqsample=1` (only the SGI to itself, 788 B). **`sm`** = v35's `s` + `hakios-irqsample=1` (938 B). The 9 entries of v34 are byte-identical. v35's `s4` was removed | configuration |

**Why this split**
- Three new things were happening at the moment it stopped: the SGI to itself, cpu1's registration, and the GPUEB's busy polling. `s` removes the GPU to see whether SMP alone stops it. `si` removes cpu1 as well and looks only at the SGI. `sm` reproduces the same condition, and this time the IRQ sampler leaves the pc where it stopped.
- The idea "delay ArmCpu's second start until after mali_start" was not adopted. It would need changes to ArmCpu (a reused component) or a mechanism that depends on IOKit's order, and adding it before we know the cause is the overlap with the GPU would not help decisions. If `s` passes and `sm` stops, then the delay idea (or changing how the GPU side waits) will be considered.
- Recommended order: **`s` (default) once**. If it stops, `si` next. If `s` passes, `sm`.

## 3b. Fixes after reviewer's review (CHANGES REQUIRED on `c3ef1f7`)
1. **(Required) ICC system registers**: K-gic at pulse start runs before ArmCpu sets `ICC_SRE_EL1.SRE`. If SRE is 0, reading the other ICC registers is UNDEFINED and panics before K11. → Read `ICC_SRE_EL1` first, and if bit 0 is 0, write `ICC SRE … (SRE 0: the other ICC registers are not read)` and read nothing else.
2. **(Strongly recommended) ArmCpu's own records**: `hakios_bp_irq` counts each IRQ exception (sleh.c:2118). ArmCpu::interrupt services interrupts in a loop while any remain, so a storm inside that loop does not show in `irqs`. → After K-irq, print `K-irq2: cN armcpu timer0 … timer1 … ipi_taken … drain_most … long_drains … last_id … phase … spi_unhandled … id …` (`armcpu_core_timer[0/1]`, `armcpu_ipi_interrupts`, `armcpu_irq_drain_most`, `armcpu_irq_long_drains`, `armcpu_irq_id`, `armcpu_irq_phase`, `armcpu_spi_unhandled(_id)`). v35 stopped after the boot CPU's enableGic and the SGI to itself, before drainPending (step 2), so the prime suspect is that the SGI keeps being raised. These values can tell.
   - If it stays inside that loop forever (interrupts stay masked), K-irq itself is not printed. Sampling from pulse was considered, but pulse cannot run at that time either (proven in v35). If K-irq stops midway, and the last K-irq2 shows `last_id 0` / `phase 4–5` (SGI being handled) or a large `drain_most`, read it as an SGI storm.

## 4. Artifacts
| Item | Value |
|---|---|
| Image (full) | `stage2b-out/loader-payload-boot_a-full-v35b.bin` (also copied to `artifacts/images/`)  sha256 **`06737d7a21c1a3cb2e939cd0ff8b4d95bd691bdae10e5b22f64208452b72fda0`** |
| Image (img) | `stage2b-out/loader-payload-boot_a-v35b.img`  sha256 `6e02a6f73607c7079d6e39c970eeb14d740a49f89044ad02ab9d4f2ef618fc08` |
| verify_candidate | **ALL PASSED (72 items)**. Kernel field after expansion **53,308,032 B** (limit 54,231,360) |
| payload | `stage2-out/payload-v35b/payload.img`  sha256 `2b9de31bdf27ba01faa2c87f71aa2055c0d2f0197ddd0e3498f17e1c9a9b123c` (free space 2,697,728 B, passed the 95 % check). Kernel inside `cdeecfe6…`. Add-ons and trust bundle are byte-identical to v34 |
| Kernel | `stage2-out/kernel-v35b/kernel.macho`  sha256 `10a5c9728710e6c1e79d0f1d8495b6593f7d2c11f5ee206ef8719c88281a4106` (52,322,304 B) |
| Loader / FD | unchanged (`a9f7e4cd…`, FD v21 `ebc1608f…`) |
| Commits | device-tb375fc-17 `a6a3913` (first version) → **`e37d4a5`** (reviewer's 2 points). xnu-hakios `hakios/v35b-smp` `c3ef1f7` → **`8bf8712`**. All artifacts are from `e37d4a5` |

Scripts: `stage2-out/v35b-gen.sh`, `/root/stage2/v35b-kbuild.sh` (log `149-kernel-v35b.log`), `stage2-out/payload-v35b/mk-v35b.sh` (`149d-payload-v35b.log`), `stage2b-out/fd/sources/94-candidate-v35b.sh`.

## 5. What to look at in the run (`s`)
- The 3 `K-gic pulse-start:` lines: if GICD_TYPER is not 0, then v35's 0 was a problem with how ArmCpu's array was read. If it is 0, GenieZone does not expose the GICD.
- Whether `K-irq:` keeps appearing every second. **If it still appears after the stall**, `pc` (unslid), `tid` and `pl` (preemption depth) show where the boot CPU is spinning. If `irqs` grows abnormally fast, it is an interrupt storm (suspect the SGI). How far `cpu1 step` got, and `sgi a/b` (whether the SGI to itself arrived).
- If `K-irq:` also stops, interrupts themselves are not arriving (the timer stopped too). In that case the watchdog resets at 31 s.
- If it passes, as in v35: `K-smp: all 2 CPUs online` and the `smp:` lines.

## 6. What the review should look at
1. **Writing from the IRQ entry**: `hakios_bp_irq` is called with interrupts masked. Inside it uses `hk_out_enter` (re-entry on the same core passes; the interrupted side never holds `hk_out` on this core, because it masks interrupts while holding it), `thread_tid(current_thread())`, `get_preemption_level()` and `vm_kernel_slide`. Estimated a few tens of µs per line, once per second.
2. **The GIC address from the ADT and `ml_io_map`** (at pulse start, inside the thread). It reads only the GICD, the boot CPU's GICR frame 0 and the ICC system registers. Whether reading the GICD under GenieZone raises an exception (ArmCpu also reads the same GICD's PIDR2 and CTLR, so we think it is fine).
3. **How the entries are split**: the reason `s` is the default (§3).
4. The cause is not yet identified (§2). v35b is not a fix; it is a measuring version.

> **Correction of 2026-12-02**: the stop at about 1 s in a run of this version was an `hk_exit` caused by a false stall detection (unsigned overflow in `now - hk_last_progress`). The cause estimated here is wrong. See [v35g-build.md](v35g-build.md) §1.
