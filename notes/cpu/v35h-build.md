# v35h build record (IPIs do not arrive: IPI via SPI, and SGI diagnostics)

2026-12-02. The device was not touched. Nothing was pushed. Premise: `logs/stage2b-v35g-run1` (v35g `s`, ran the full 600 s).
**Do not try this on the device until the review is finished.**

## 1. What run 1 of v35g showed
- **SMP worked**: `K-smp: cpu1 step 7 (running) mpidr 0x100 CPU_ON rc 0 (SUCCESS) seen mpidr 0x81000100 … t=2s`, `all 2 CPUs online: processor_avail_count=2 ArmCpu running=2`. cpu1 received its own timer interrupts and exec'ed 545 times in 600 s. No panic.
- **No IPI ever arrived**: `smp: … ipi sent=2 taken=0`, and `sgi=0` on both cores. The 2 that were sent are only the SGIs to itself from ArmCpu's `armcpu-self-ipi=1` (the boot CPU's and cpu1's `initCPU`). XNU's `cpu_signal` sends nothing while the other core's `SIGPdisabled` is set (it clears only on the first IPI), so nothing more is sent. As a result neither core enters WFI (`wfi=0`, idle 0 %).
- GIC state (pulse's K-gic, frame 0): GICD_CTLR 0x12 (ARE_NS, EnableGrp1A), ISENABLER0 of the SGI frame 0x0800dfff (SGI 0–12, 14, 15 and PPI 27 enabled. SGI 13 cannot be set by writing = it belongs to the secure side), ISPENDR0 0 (no sign of the SGI to itself ever pending), IPRIORITYR0 0x80808080, ICC PMR 0xf0, IGRPEN1 1, RPR 0xff.
- `last_id 1023` in `K-irqx` is the spurious ID that ArmCpu's interrupt loop reads last (the end-of-loop marker), and is like this every time. It is not a meaningful value.

## 2. What was examined in the code
- **ArmCpu writes the SGI correctly** (drivers/ArmCpu/ArmCpu.cpp `signalCPU`): `ICC_SGI1R_EL1 = Aff3<<48 | Aff2<<32 | Aff1<<16 | (1 << Aff0)`, INTID 0 (bits 27:24), IRM 0, RS 0.
  - Boot CPU (MPIDR 0x81000000): Aff3.Aff2.Aff1 = 0.0.0, TargetList = bit 0. The MT bit (bit 24) does not go into the Aff fields.
  - cpu1 (DT reg 0x100): Aff1 = 1 (bits 23:16), TargetList = bit 0.
  - On MT6897 Aff1 is the core number and Aff0 is always 0, so we do not hit the problem of "building the TargetList from Aff0 only". ICC_CTLR's RSS is 0 (Aff0 is limited to 0–15; here it is 0, so no problem).
- **SGI 0 is enabled as non-secure Group 1**: bit 0 of ISENABLER0 reads as set. On a GIC with security enabled (DS = 0), the enable bits of secure interrupts are RAZ/WI from the non-secure side, so if it reads set, it is a non-secure one. Priority 0x80 is higher than PMR 0xf0.
- Even so, the SGI to itself never becomes pending. → It is natural to conclude that **the write to ICC_SGI1R_EL1 does not reach the GIC**. EL2 (presumably GenieZone) may be trapping the write and discarding it (SGI generation is sent to EL2 through `HCR_EL2.IMO` etc.). There is no proof yet → the K-sgi in §3 measures the time of the write (a trapped write is orders of magnitude slower) and whether anything becomes pending.
- Linux (on this tablet) also sends IPIs with ICC_SGI1R_EL1 (SGI 0–7). How EL2 is handled when Linux runs (pKVM or GenieZone) may differ from our path (LK → loader → UEFI → XNU, EL1), and has not been checked.
- **ArmCpu already has an alternative**: `armcpu-spi-ipi=1`. It is meant for "boards where ICC_SGI1R_EL1 does nothing" (SM8550 under Gunyah), and sends the IPI as an SPI that is made pending in software with GICD_ISPENDR (one per core, routed to that core with GICD_IROUTER). But it is fixed at INTID 1008–1015, and this GIC has GICD_TYPER.ITLinesNumber = 30 (0x79051e), so **it only goes up to INTID 991**. It cannot be used as is.

## 3. What changed
| File | Content | Kind |
|---|---|---|
| `drivers/ArmCpu/` (new, the board's copy) + `patches/armcpu/make-armcpu-v35h.py`, `armcpu-v35h.diff` (86 lines) | A copy of UniXNU's ArmCpu (`drivers/ArmCpu` in UniXNU's tree, `696e092`, BSD-2-Clause-Patent) with small changes: (1) `armcpu-spi-ipi-base=<INTID>` (default 1008 = unchanged). Moves the start of the 8 SPIs used for IPIs. If it is outside the range of GICD_TYPER it is not set (`armcpu_spi_ipi_base` stays 0). (2) Read-only records: the value of the last IPI written (the `ICC_SGI1R_EL1` word, or `(1<<63) | INTID` for an SPI), the core it was sent to, the read-back of each core's IPI SPI configuration (group, enable, edge, priority) and GICD_IROUTER. Nothing else is modified. Used in the kernel build as `--local-module driver:ArmCpu=…/drivers/ArmCpu` (a UniXNU mechanism; sirius also keeps a board copy) | reuse + small change |
| `patches/gen35h.py` (new) → `hakios-ramoops-console.patch` | With `hakios-smp=1`, from pulse: `K-ipi:` (the record above, the IPI counts, the SPI's ISPENDR), `K-gicr:` (TYPER affinity of GICR frames 0 and 1, WAKER, ISENABLER0 / ISPENDR0 / ISACTIVER0 of the SGI frame. The mapping was widened to 0x40000), `K-sgi:` (once per core, with interrupts masked, sends itself Group 1 SGIs 0–7 with ICC_SGI1R_EL1, and checks whether they became pending (HPPIR1 and the GICR's ISPENDR0), and the time of one write and one PMR read. ICC_SGI0R is not used, so no secure Group 0 SGI is raised) | own (diagnostics) |
| `scripts/v35h-menu.sh` (new) | **Default `s`** = v35g's `s` + `armcpu-spi-ipi=1 armcpu-spi-ipi-base=984` (INTID 984–991. The last 8 of this GIC; the highest SPI used in the vendor DT is INTID 943). **New `sg`** = v35g's `s` (SGI IPIs) plus the diagnostics (for comparison). `sk`, `s0`, `si`, `sj` and `sm` are the same as v35g. The 9 entries of v34 are the same | configuration |

### Fixes after reviewer's review (CHANGES REQUIRED on `68add12` / `4d80173`)
1. **(Required) K-sgi could leave an SGI pending**: the wait loop could also exit on just the bit in the GICR's ISPENDR0, so if the CPU interface (HPPIR1) had not yet seen that SGI, IAR1 / EOIR1 were skipped, and right after interrupts were restored ArmCpu took that SGI. SGI 0 is treated as an IPI, but **SGI 1–7 cause ArmCpu's "unexpected architectural IRQ" panic**. This also ran in the default `s`. → (A) The wait lasts until HPPIR1 matches (up to 2000 iterations) and does not exit on the GICR bit alone. (B) An SGI that could not be confirmed, and an SGI for which IAR1 returned a different INTID, is cleared with our own SGI frame's GICR_ICPENDR0 (+0x280) before restoring interrupts (recorded in `cleared`). (C) If IAR1 returns a different INTID, write that value as `IAR1-other` (and EOI it if it is a real INTID). If our own GICR frame is not found, only SGI 0 is tried.
2. **(Recommended) Reading GICR frame 1**: in the `cpus=1` entries (`sk` / `si` / `sj`), cpu1 stays powered off. → Frame 1 is read only when ArmCpu's cpu1 is at step 7 (running) (`K-gicr`, and K-sgi's frame search).
3. A caution for 4 cores (not changed this time): `spiIpiConfigure` does read-modify-write on IGROUPR / ICFGR, so when `initCPU` of core 2 and later runs at the same time, they race on the same word. Fix this before going to 4 cores.

### What to look at in the run (`s`)
- `K-ipi: spi-base 984 …` and the read-back of `cpu0 cfg` / `cpu1 cfg`: if bit 0 (group 1) and bit 1 (enable) are set, that SPI is usable as non-secure. If 0, it is a secure-side SPI, or the write did not arrive. Whether route is 0x0 / 0x100.
- Whether `ipi … taken` grows, and the `sgi` count (ArmCpu also counts SPI IPIs in `armcpu_core_sgi`). If an IPI to itself clears `SIGPdisabled`, `wfi` in the `smp:` line grows and idle is no longer 0 %.
- `pending via HPPIR1` / `via GICR` and `SGI1R write … ticks` in `K-sgi:`: whether the SGI is really not created, or created but not delivered. If the write time is orders of magnitude longer than the PMR read, EL2 is trapping it.

## 4. Artifacts


## 5. What the review should look at
1. The ArmCpu change (`make-armcpu-v35h.py` and the diff): defaults are unchanged. Range check; the record writes are only on the sending side and in `spiIpiConfigure`.
2. Whether INTID 984–991 may be used (they are not in the vendor DT, but the secure side or hardware may use them. The read-back will tell).
3. The `K-sgi` procedure: only Group 1 SGIs to itself, with interrupts masked. IAR1 / EOIR1 only when HPPIR1 matches.
4. How the kernel build swaps ArmCpu for the board's copy (`--local-module`).

## 6. Artifact values
| Item | Value |
|---|---|
| Image (full) | `stage2b-out/loader-payload-boot_a-full-v35h.bin` (also copied to `artifacts/images/`)  sha256 **`742312e457b9248c9478baf6a7ae722776f79a1e26f2c1fd5062c4cd4151599b`** |
| Image (img) | `stage2b-out/loader-payload-boot_a-v35h.img`  sha256 `e4c3044297ebd562017a994ab706f4d4720f5efd429d9f5aadf87341ceafacc7` |
| verify_candidate | **ALL PASSED (72 items)**. Kernel field after expansion **53,299,136 B** (limit 54,231,360) |
| payload | `stage2-out/payload-v35h/payload.img`  sha256 `7bafe3c8746685fe8908888e8a11dc044f25392b9828fe417e2205a6b7670674` (free space 2,660,352 B). Kernel inside `3db0fc19…`. Menu: `s` 861 B, `sg` 820 B, `sk` 791 B, `s0` 738 B, `si` 809 B, `sj` 791 B, `sm` 959 B |
| Kernel | `stage2-out/kernel-v35h/kernel.macho`  sha256 `a80008bf2863ced5ff0250a18373dbe82ce6d2aea182e873cb8ff3355a49156c` (ArmCpu is the board's copy. Confirmed that the tree's `drivers/ArmCpu` points to the copy, and the string `armcpu-spi-ipi-base`) |
| Loader / FD | unchanged |
| Commits | device-tb375fc-17 `4d80173` → **`c5491c0`** (reviewer's 2 points), xnu-hakios `hakios/v35h-smp` `68add12` → **`07f95aa`**. All artifacts are from `c5491c0` |

Scripts: `stage2-out/v35h-gen.sh`, `/root/stage2/v35h-kbuild.sh` (`153-kernel-v35h.log`, `--local-module driver:ArmCpu=…`), `stage2-out/payload-v35h/mk-v35h.sh` (`153d-payload-v35h.log`), `stage2b-out/fd/sources/100-candidate-v35h.sh`.
Note: if you run `unixnu build kernel` without `--local-module` after this, the tree's `drivers/ArmCpu` goes back to UniXNU's original.
