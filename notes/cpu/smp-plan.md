# Multi-core (SMP) plan

2026-12-02. The real device was not touched. This summarizes what was investigated and how to proceed, step by step.
[V] means confirmed from source or logs; [I] means inferred.

## 0. Key points
- **SMP has never been tried so far.** I searched the logs and notes; there is no record of an attempt to wake a second core (0 hits for real-device logs of `armcpu`, `self-ipi`, `CPU_ON`). `cpus=1` has remained since the very first boot (copied from the tb365fc configuration).
- **The needed parts already exist** (reuse).
  - UniXNU's `ArmCpu` (`drivers/ArmCpu/ArmCpu.cpp`) handles PSCI CPU_ON, the per-core GIC redistributor, IPIs via SGI, and the timer. It is enabled by the boot argument `sheng-smp=1`. sheng, fuxi, sirius, and oneplus13t run 8 cores with it.
  - XNU's `native-smp-secondary.patch` (MAX_CPUS 8, counting cores by MPIDR Aff1) is already in our kernel.
  - Our DT (`soc/mt6897/dts/mt6897.dtsi`) already lists all 8 cores, `unixnu,cluster-type` (E/P), `/psci` (smc), and `redistributor-stride`.
- **The current kernel can run up to 4 cores.** Going to 8 cores requires a kernel change (number of clusters) (§3.5).
- **FD, DarwinBoot, the loader, and LK do not need to change.** In v35 only the kernel's diagnostic code (our own) and the boot arguments change.
- Order of work: `cpus=2` -> `cpus=4` -> 8 cores (kernel change, separately) -> CPU DVFS.

## 1. Why it has been `cpus=1` until now
| When | What | Record |
|---|---|---|
| v1-v5 | The first boot copied the tb365fc configuration (`cpus=1`). Note in board.toml: "At first only the boot CPU (A510, MPIDR 0x000). For SMP, an E+P configuration needs MAX_CPU_CLUSTERS 2" | `board.toml` line 93, `notes/unixnu-analysis/stage2-xnu-first-boot.md` §4 |
| v7 | Decided the order: idle -> storage -> SMP. `IOCPUInterruptController: not registry member` is harmless with 1 CPU; check it before SMP | `stage2-xnu-v7-run.md` |
| v8 | [V] With `cpus=1` no IPI ever arrives, so the boot CPU's `SIGPdisabled` is never cleared and `cpu_idle` does not do WFI | `stage2-v8-plan.md` |
| v11w-v12 | `hakios-idle=1`: **only when `cpus=1`**, ignore `SIGPdisabled` and do WFI (`hakios_idle_uniproc`). Stable for 10 minutes | `stage2-v11w-idle.md`, `logs/stage2b-v12-run1` |
| v34 | GPU compositing worked, but the render server's CPU side (encode and send) took 50-1260 ms per frame. `idle: … idle=0%` (100 % busy all the time) | `logs/stage2b-v34-run1/RESULT.md` |

SMP has never been tried and failed. It was only put off.

## 2. How other UniXNU boards do it (as far as investigated)
| Board | SoC | Arguments | Notes |
|---|---|---|---|
| sheng, fuxi | SM8550 (A510x3 + Px5) | `sheng-smp=1 armcpu-spi-ipi=1` | Under Gunyah, SGIs cannot be sent via ICC_SGI1R_EL1, so the IPI is substituted with SPI 1008 + core. AMP: `zzyf-sheng-amp.patch` (MAX_CPU_CLUSTERS 2, `__ARM_AMP__`, Edge scheduler) |
| sirius | SM8250 | `sheng-smp=1 cpus=8 armcpu-self-ipi=1` (+ board-specific timer INTID) | Without `sheng-smp=1`, AppleARMCPU takes the nub and panics because `/cpus/max_cpus` is missing |
| oneplus13t | SM8750 | `cpus=8 sheng-smp=1 sheng-smp-gic=1 armcpu-self-ipi=1` | With 2 clusters, Clutch's `multiple_psets_enabled` has a bug (double lock acquisition) -> reverted to 1 pset |
| evb10 | - | `cpus=240` (for testing) | - |

Flow of `ArmCpu` ([V] ArmCpu.cpp):
1. `probe`: CPUs other than the boot CPU are taken only when `sheng-smp=1`, and only those in the XNU topology (the count can be limited with `cpus=N`).
2. Boot CPU `start`: map the GIC, initialize the distributor, wake its own redistributor, `ml_processor_register`, SGI to itself (`armcpu-self-ipi=1`).
3. Second and later cores: `finishSecondary` -> `ml_processor_register` -> `processor_start` in a thread -> `startCPU` = PSCI CPU_ON (`0xc4000003`, smc or hvc according to the `/psci` method, entry is the physical address of XNU's `LowResetVectorBase`, caches are flushed to the PoC first).
4. `initCPU` of the new core: check MPIDR, wake its own redistributor, enable the GIC CPU interface, enable the timer (CNTV, PPI 27), `running`, SGI to itself.
5. Progress is left in `armcpu_smp_step[]` (1-7), `armcpu_smp_psci_rc[]`, `armcpu_smp_seen_mpidr[]`, `armcpu_smp_fail[]`, `armcpu_core_sgi[]`, `armcpu_core_timer[]` (diagnosable just by reading them).
6. Device interrupts (SPI) are all directed to the boot CPU (`gBootAffinity`).

## 3. What MT6897 needs

### 3.1 Core configuration [V]
The vendor DT (`/cpus` and `cpu-map` in `third_party/mt6897/decoded/TB375FC_dtb.dts`) and our DT agree.

| MPIDR | Core | Linux cluster | capacity-dmips-mhz | Our DT |
|---|---|---|---|---|
| 0x000 (boot) | A510 | cluster0 | 338 | E |
| 0x100, 0x200, 0x300 | A510 | cluster0 | 338 | E |
| 0x400, 0x500, 0x600 | A715 | cluster1 | 1080 | P |
| 0x700 | A715 (prime) | cluster2 | 1024 | P |

-> The request's "1xA715 + 3xA715 + 4xA510" is correct. Physically it is one DynamIQ cluster (Aff1 is the core number, Aff0 is 0).

### 3.2 Can PSCI CPU_ON be used
- [V] XNU runs at EL1 (DarwinBoot rejects anything other than EL1). EL2 is presumed to be held by MediaTek's GenieZone ([I], `notes/agent-F-review.md`).
- [V] PSCI SYSTEM_RESET (SMC) from the same EL1 has worked in every run since v10 (loader, UEFI, XNU's `hk_reset`). The SMC reaches ATF (or ATF via GZ).
- [V] The vendor DT has `enable-method = "psci"` and `psci { compatible = "arm,psci-1.0"; method = "smc"; }`. Android's Linux also wakes the second and later cores with the same SMC.
- [V] UEFI does not wake the cores (the v34 log has no MpServices, only ArmCpuDxe and ArmGicDxe). When XNU starts, the non-boot cores should be stopped.
- **Unconfirmed [I]**: whether GZ intercepts CPU_ON, and at which EL the new core enters (XNU assumes EL1). The v35 diagnostics will show this: ArmCpu step 5 (the new core entered `initCPU`), `seen mpidr`, and our "core N first idle: EL…".
- MCUPM (`mcupm@c070000`) is for Linux's mailbox and is not needed for CPU_ON. Core power is applied by ATF via SPM/CPC ([I]; no preparation for CPU_ON was found on the Linux side).

### 3.3 GIC-v3
- [V] GICD 0x0c400000 (0x40000), GICR 0x0c440000 (0x200000, 8 frames of 0x20000 each, no VLPI; confirmed by reading GICR_TYPER with fbdiag).
- ArmCpu has the new core itself match its own MPIDR against GICR_TYPER to find its own frame and clear ProcessorSleep in `GICR_WAKER`. The stride uses the DT's `redistributor-stride`.
- **SGI (IPI) has never been tried on this board.** In v35, with `armcpu-self-ipi=1`, each core sends SGI 0 to itself right after startup, so if it arrives `armcpu_core_sgi[i]` increases.
  - Alternative if it does not arrive: `armcpu-spi-ipi=1` (SPI 1008 + core). However, it can be used only if ITLinesNumber in GICD_TYPER is 31 (up to INTID 1019). v35 records GICD_TYPER.

### 3.4 Timer
- [V] ArmCpu enables CNTV (virtual timer, PPI 27) per core, and XNU's rtclock sets the deadline per core. It already works on the boot CPU.
- Risk [I]: if GZ sets the virtual counter offset (CNTVOFF_EL2) to a different value per core, time drifts across cores. v35 records each core's `cntvct - cntpct`.

### 3.5 ADT and topology (clusters E/P)
- [V] XNU's `ml_parse_cpu_topology` (osfmk/arm64/machine_routines.c): without `HAS_CLUSTER` (the BCM2837 configuration), the cluster number is decided by `cluster_type == P` (E -> 0, P -> 1). BCM2837's `MAX_CPU_CLUSTERS` is **1** (`native-smp-secondary.patch` raised MAX_CPUS to 8, but clusters remain 1). When a P core enters the topology, it stops at `assert(cpu->cluster_id < MAX_CPU_CLUSTERS)` (it is a DEVELOPMENT kernel, so asserts are enabled).
- `cpus=N` takes the first N in DT order. Our DT order is 0x000, 0x100, 0x200, 0x300 (E), then 0x400-0x700 (P).
  -> **With the current kernel, `cpus=2` to `cpus=4` (A510 only, 1 cluster) works.** No kernel change is needed.
- Ways to get to 8 cores (stage 3; all are kernel or DT changes; not done in v35):
  - A: `MAX_CPU_CLUSTERS 2` and AMP (UniXNU-sheng's `zzyf-sheng-amp.patch`, Edge scheduler). A715 can be treated as P. Beware of oneplus13t's Clutch bug (2 psets).
  - B: In the DT, make all 8 cores E (or untyped = SMP) and treat them as 1 cluster. The kernel is not changed. The scheduler regards A510 and A715 as the same speed (performance distribution is coarse, but it is a small first move to get things running).
  - Before deciding, look at the results of stages 1 and 2 (IPI, timer, stability).

### 3.6 Relation to hakios-idle
- [V] `hakios_idle_uniproc()` is true only when `hakios-idle=1` **and `cpus=1`** (`hk_idle_arg = (idle == 1 && cpus == 1)`). With `cpus=2` or more it is automatically disabled and XNU's original behavior returns (WFI after `SIGPdisabled` is cleared by the first IPI).
- With `armcpu-self-ipi=1`, each core first sends an IPI to itself, so if the SGI arrives each core does a normal WFI. If it does not arrive, that core keeps spinning in idle (it works but uses more power; visible as `wfi=0` in the `smp:` line).

### 3.7 Are STOP, stall, and the PSCI return safe with multiple cores (what was fixed in v35)
| Path | Assumption with `cpus=1` | Problem with multiple cores | v35 fix |
|---|---|---|---|
| Ring (`hakios_prz_*`) | One core, so no contention | `console_write` writes to the ring **before** XNU's console lock. If 2 cores write at once, lines get mixed and the line buffer state breaks | `hk_out_enter/exit`: stop IRQ and FIQ on that core and take ownership (1 + core number). Re-entry on the same core (an exception or panic during writing) is allowed through. Other cores wait at most 2 ms and then write anyway (counted in `ring-steals`). So even if a core is stuck inside the ring, the STOP and PSCI paths do not stall. `console_write` writes one line (one printf) in a single piece |
| WFI accounting | Variables for 1 core | 2 cores overwrite the same variables, which breaks the idle ratio | Per-core arrays. `idle=` is the average over cores that have entered idle |
| `hk_pulse` (every 1 s; STOP, stall, watchdog kick) | While `hk_exit` holds for 15 s, interrupts are off so the pulse does not run | The pulse runs on another core, and a second `hk_exit` immediately issues a PSCI reset | If `hk_frozen`, the pulse returns immediately (no kick, no re-arm). The finishing core resets by itself with interrupts still off. The backstop (hold + 10 s) is armed beforehand |
| `hk_reset` (PSCI SYSTEM_RESET) | - | Other cores keep running while the SMC is issued | PSCI SYSTEM_RESET resets the whole system and does not depend on the state of other cores (per the spec). If it nonetheless returns, TOPRGU (0x2200007D) resets. `smc_tried` is atomic, so even if 2 cores arrive at once the SMC is issued once |
| The second core stops | - | If it stops while holding a lock, the whole system could stall | If the whole system stalls, the pulse stops, the kicks stop, and the watchdog resets after 31 s (demonstrated in v11b). If the whole system is running, the 600 s STOP works as usual. Even if some core does not arrive after CPU_ON, nothing keeps waiting (corrected per reviewer's comment: `processor_start`, called by ArmCpu's helper thread, has flags 0 and does not wait for the core to arrive; osfmk/kern/processor.c:1026. The ArmCpu comment "wait until the new core arrives" does not apply to this kernel). That core does not come online, and the `K-smp:` step stops there |

### 3.8 Our own drivers written assuming 1 core (to check in review)
- `Tb375fcTouchDiag.cpp` (polls SPI from one kernel thread, no locks), `Mt6897GpuPower.cpp` (one busy-wait at boot), `LegacyDisplayProbe.cpp` (static variables), `Tb375fcBattery.cpp`. None use locks. It is fine if they are touched from only one thread, but this has not been checked.
- The reused ones (ShengUfs, Ken-u/Mali, NativeHidInput, GopFramebuffer) run under SMP on their original boards.
- All interrupts go to the boot CPU, so interrupt handlers do not run in parallel with each other.

### 3.9 CPU clock
- CPU DVFS (MCUPM/cpufreq-hw) has not been touched. It is unknown whether the second and later cores run at the frequency left by LK/ATF or at the lowest frequency ([I]). To be handled in stage 4.

## 4. Plan by stage

| Stage | Content | What changes | Criteria |
|---|---|---|---|
| **1 (v35 `s`, default)** | `cpus=2` (0x000 + 0x100, both A510). Just add `sheng-smp=1 armcpu-self-ipi=1 hakios-smp=1` to `m` | Boot arguments, kernel diagnostics (gen35) | `K-smp: cpu1 step 7 (running)`, `first IPI taken`, `all 2 CPUs online`, return via the 600 s STOP and PSCI |
| 2 (v35 `s4`) | `cpus=4` (all the A510s) | Arguments only | Same as above with 4 cores |
| 3 | 8 cores (A or B in §3.5) | Kernel (A) or DT (B). Separate review | `all 8 CPUs online`, speed on A715 |
| 4 | CPU DVFS, idle states (PSCI CPU_SUSPEND) | Drivers (from investigating MediaTek's cpufreq-hw/MCUPM) | Measured frequency |

### 4.1 What to measure (stages 1 and 2)
- `K-smp:` lines: each core's step, the CPU_ON return value, the MPIDR the new core read, failure codes, and SGI and timer counts.
- `smp:` lines (every 10 s): `avail` (number of cores the scheduler can use), IPI sends and receives, `ring-steals`, and per-core WFI count, idle ratio, timer interrupt count, and SGI count.
- Perceived speed: st (encode and send) and ctc (from commit to completion) in the same `mali: user:` lines as v34. In v34, st was 50-1260 ms and ctc 100-400 ms.
- Whether it reaches the home screen with the same thumbnail (K-fb).

### 4.2 What is seen, and the next move
| What is seen | How to read it | Next |
|---|---|---|
| `CPU_ON rc 0 (SUCCESS)` with step staying at 4, `seen mpidr 0` | CPU_ON was accepted, but the new core does not reach XNU's reset vector (GZ entered it at a different EL, the entry address is not visible, caches) | Investigate how ATF/GZ enter on CPU_ON (the vendor kernel's psci call, GZ's handling) |
| rc `-2` (INVALID_PARAMETERS) / `-4` (ALREADY_ON) / `-3` (DENIED) | Shape of the MPIDR, UEFI or LK left the core awake, GZ refused | Check the MPIDR value and LK's state |
| step 7 but `sgi 0` stays, `wfi=0` | SGI does not arrive (GZ intercepts ICC_SGI1R_EL1?) | Try `armcpu-spi-ipi=1` (if GICD_TYPER goes up to 1019) |
| `fail 1` (MPIDR mismatch) / `fail 2` (redistributor not found) | The DT reg differs from the real MPIDR, or the GICR layout differs | Check the values against the DT |
| `cntvct-cntpct` differs per core | The virtual counter is offset per core | Think about time handling (e.g., switch to the physical counter) |
| All online, then it stops or panics | Races in our own drivers, etc. | Isolate by the panic location. Setting `s` back to `cpus=1` gives the same as v34 |
| `K-smp: WARNING only 1 of 2` | The second core does not reach registration | Locate the place from the step value |

### 4.3 What needs and does not need approval
- In v35 only our own diagnostic code and the boot arguments change. FD, DarwinBoot, LK, the preloader, and the loader are not changed.
- Stage 3 A (kernel cluster count and the AMP scheduler) is a non-trivial kernel change, so proceed only after presenting the content.
