# v35i build record (v35h panic: a late-arriving SGI 1)

2026-12-02. The real device was not touched. Nothing was pushed. Premise: `logs/stage2b-v35h-run1`.
**Do not try this on the real device until the review is finished.**

## 1. What happened in v35h run 1 (`s`) (run-records.txt lines 1109-1129)
- At t≈1 s it panicked with `ArmCpu: unexpected architectural IRQ 1 @ArmCpu.cpp:694`. The panic path (the K-smp panic line, hold, PSCI) worked.
- At that point cpu1 was at step 1 (before CPU_ON). `K-ipi: spi-base 0 … sent 0 taken 0 | cpu0 cfg 0x0`.
- At the entry of the next IRQ (t=1035 ms), the SGI frame showed ISPENDR0 0x1 and HPPIR1 0x0 (SGI 0 pending). At exit, K-irqx showed `sgi 1/0` (ArmCpu received SGI 0 once as an IPI). After that SGI 1 reached ArmCpu and it panicked. No K-sgi line was printed before the panic.

## 2. Analysis
### 2.1 The SGI 0 and SGI 1 that arrived were sent by the K-sgi probe
- K-ipi `sent 0`: at that point ArmCpu itself had not sent a single IPI. (The boot `initCPU` was interrupted by the first IRQ in the middle of enableGic, and the pulse run from that interrupt wrote K-ipi first. The IPI to itself and `spiIpiConfigure` had not happened yet.)
- Only the K-sgi probe sends SGI 1. The probe stops interrupts and sends SGI 0 to 7 in order. For each SGI it waits by reading HPPIR1 up to 2000 times, and if the SGI is not seen it clears it with GICR_ICPENDR0 and moves on (the v35h fix B). If an SGI becomes pending after being cleared, ArmCpu receives it right after interrupts are re-enabled. That is what actually happened.
- → **SGIs built with ICC_SGI1R_EL1 do arrive on this board too, but they arrive late** (later than at least 2000 HPPIR1 reads after the write, i.e. tens to hundreds of µs). ArmCpu (which panics on anything other than SGI 0 and PPI 27) received the late SGI 1.

### 2.2 Why SGI 0 never arrived in v35g (inference)
- All that v35g sent was the self-directed SGI 0 that ArmCpu's `initCPU` sent once on each of the two cores (`sent 2`). Over 600 s it never became pending and was never received.
- In v35h, of the 8 consecutive writes, at least SGI 0 and 1 arrived late.
- The difference: v35g wrote "once", v35h wrote "8 times in a row". Both fit the idea that EL2 (presumed to be GenieZone) intercepts the ICC_SGI1R_EL1 writes, queues them, and flushes them on some later event (the next write, for example). **This is only an inference and has not been verified.** "Self-directed or cross-core" does not explain the difference, because both runs sent self-directed SGIs only.
- XNU does not send IPIs until `SIGPdisabled` is cleared. In v35g neither of the two self-directed SGIs arrived, so no IPI was ever sent after that.

### 2.3 Was the SPI IPI configured?
- The `spi-base 0` / `cfg 0x0` at t=1 s are because the boot `initCPU` (which includes `spiIpiConfigure`) had not finished yet. The panic came about 40 ms later, so **it is not known whether it was configured**. v35i also writes K-ipi when the base becomes non-zero and when cpu1 reaches step 7.

## 3. What was changed
**Chosen approach: restrict the probe to SGI 0 only, and also make the ArmCpu copy count SGI 1-15 and finish them without panicking** (both).
- If the probe sends only SGI 0, ArmCpu just takes it as an IPI even if it arrives late, which does no harm.
- Even so, SGI 1-15 could still come from other paths (firmware, queued SGIs). Since SGI delivery on this board turned out to be unusual, ArmCpu also counts and EOIs them, so that a diagnostic-only SGI does not bring the board down. PPIs (16-31, other than 27) still panic as before.

| File | Contents |
|---|---|
| `patches/armcpu/make-armcpu-v35i.py` (new, applied to the v35h copy) → `drivers/ArmCpu/ArmCpu.cpp`, `armcpu-v35i.diff` (105-line diff from UniXNU) | (1) SGI 1-15 are counted per INTID (`armcpu_sgi_other[16]`, `armcpu_sgi_other_last`) and EOIed like the others. No panic. (2) The time at which each core first received SGI 0 (CNTVCT, `armcpu_sgi0_first_t[8]`) |
| `patches/gen35i.py` (new) → `hakios-ramoops-console.patch` | (1) K-sgi sends SGI 0 only: it records the write time, stops interrupts, and waits up to 1 ms (13,000 ticks) for HPPIR1 ≠ 0 or bit 0 of ISPENDR0 in GICR. If it is visible at the CPU interface it is taken and EOIed here; if not, it is left to ArmCpu. The line says `seen at the CPU interface after N ticks`, `pending in GICR only`, or `not seen within 1 ms`. (2) One line added to K-ipi: the number of SGI 1-15 counted by ArmCpu and the last INTID, and per core how many ticks after the probe's write the first SGI 0 arrived. (3) K-ipi / K-gicr are also written once each when cpu1 reaches step 7 and when the base of the IPI SPI is configured |
| `scripts/v35i-menu.sh` (new) | Same entries and arguments as v35h (only the title is v35i). **Default `s`** (SPI IPI, INTID 984), **`sg`** (SGI IPI) |

## 4. What to look at in the run
- `s`: the cfg (group 1 / enable) in K-ipi when the base becomes 984, K-ipi and K-gicr when cpu1 reaches step 7, how `taken` grows, and the wfi in `smp:`.
- `K-sgi`: the time until SGI 0 shows up at the CPU interface, or whether it is not seen within 1 ms. If not seen, the "SGI0 first … ticks after the probe" in the later K-ipi shows how late it was.
- `K-ipi: SGI 1..15 taken`: should be 0 (the probe now sends only SGI 0). If not 0, something else is sending SGIs.
- Next comparison: `sg` (SGI IPI).

## 5. Artifacts (§6 below)


## 7. What to check in review
1. The ArmCpu copy does not panic on SGI 1-15 (counts and EOIs). PPIs unchanged.
2. The K-sgi wait: interrupts stopped, at most 1 ms.
3. The next step to verify the §2.2 inference (writes are queued and flushed).

## 6. Artifact values
| Item | Value |
|---|---|
| Image (full) | `stage2b-out/loader-payload-boot_a-full-v35i.bin` (also copied to `artifacts/images/`)  sha256 **`302f39821f6bbc866a435815042110f7a1935ee198d9bc7c28a80b6ce6c8fa7c`** |
| Image (img) | `stage2b-out/loader-payload-boot_a-v35i.img`  sha256 `004b61004c9260e051fbe18994d950dedf334ea2ff976f938247c7ea7d1dc190` |
| verify_candidate | **ALL PASSED (72 items)**. Kernel field after unpacking **53,308,384 B** (limit 54,231,360) |
| payload | `stage2-out/payload-v35i/payload.img`  sha256 `9b2d12875ef472c895458c9236ae4070c08c6fe9800d480c383fa0f0c01fdc94` (free 2,660,352 B). Kernel inside `5dec9f07…`. The menu is the same as v35h (`s` 861 B, `sg` 820 B, etc.) |
| Kernel | `stage2-out/kernel-v35i/kernel.macho`  sha256 `a99267ab4809198aa38de16920dbd6645956eb2ac54506166ac9192f4ad044ee` (the board's ArmCpu: `--local-module`) |
| Loader / FD | unchanged |
| Commits | device-tb375fc-17 **`54f212b`**, xnu-hakios `hakios/v35i-smp` `3d1a3f9` |

Scripts: `stage2-out/v35i-gen.sh`, `/root/stage2/v35i-kbuild.sh` (`154-kernel-v35i.log`), `stage2-out/payload-v35i/mk-v35i.sh` (`154d-payload-v35i.log`), `stage2b-out/fd/sources/101-candidate-v35i.sh`.
