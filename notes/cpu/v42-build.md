# v42: faster screen copy (m8f), three fixes from reviewer's v41 review, and a diagnostic for c4's timer interrupts

2026-12-02. The device was not touched. Nothing was pushed.

**rev 2 (addressing points 1–6 of reviewer's v42 review) is the current v42.** The early retire (bit 1, m8fr) and the handling of the destination attributes in §5, the default m8f in §6, and the values in §7 are from rev 1; §8 replaces them.

## 1. Premise
- v41g (`f01c5847…`, default m8g) ran normally for 600 s (`logs/stage2b-v41g-run1`).
  - IPIs arrive over the real SGI. `first IPI taken` appeared on all 8 cores.
  - From GPU commit to completion averages 33.4 ms, the same as with SPI.
- reviewer's v41 review (the last block of `notes/cpu/v41-reviewer-review.txt`): ArmCpu A–D, the m8 arguments and the m8g encoding are correct.
  CHANGES REQUIRED has the following 3 points.
  1. Audit: with `src != dst` it cannot find a %0/%1 swap, and it rejects correct register reuse. Check the value flow. Check the DAIF restore on every exit. Check waitClear and the D barriers one by one.
  2. The stale-gpu counter: use a relaxed atomic add and read.
  3. Errors in the record: the abort condition of waitClear, and a mix-up of hk_sgi_probe and armcpu_sgi_selfprobe.
- Coordinator's instructions:
  - Put the display speed-up ((iii) of `notes/display/fast-present-plan.md`) into the board's copy of GopFramebuffer.
  - The new default `m8f` is based on m8g's arguments (SGI IPIs; the argument string also gets shorter).
  - Keep m8 and m8g, not as defaults.
  - For the many timer interrupts on c4, add a diagnostic if it is cheap.

## 2. Audit by value flow (review point 1): `patches/asm-audit-diff.py --seq`
- In addition to the instruction sequences (16 items from v41), items that check the **value flow** were added.
- Results are reported as "function + offset". This is the same form as the review's `+0xc4`, `+0xb1e8` etc., which makes it easy to cross-check against the disassembly.

| Item | What is checked |
|---|---|
| SGI value | Trace the register written by MSR ICC_SGI1R_EL1 / SGI0R_EL1 back to its definition. The trace must contain "`mov #1` → `lsl`" (the TargetList bit) and Aff1's `bfi #16,#8`. For the two probes it must reach MRS MPIDR_EL1. It must not reach a counter read. v40's %0/%1 swap (which wrote the clock register) is caught here. Register reuse is not rejected. |
| Time | The CNTVCT after the SGI write, and the CNTVCT after the PMR read, must go into a `sub` with the preceding CNTVCT. |
| DAIF | For each region that starts with `mrs R, daif` and `msr daifset`, follow the control flow. FAIL if it branches or RETs out of the region while still masked. FAIL if R is overwritten in between (a call is assumed to clobber x0–x18). Every restore is reported by address. For hk_pulse, both the early return `+0xb050` and the normal exit `+0xb1e8`. |
| waitClear | For each of the 4 inlined copies (2 in initDistributor, 2 in wakeRedistributor), check: the same GIC register (same base and offset) is re-read every time inside the loop, the same bit is tested with `tbz`, the poll count is compared with 100000, the start time is subtracted after `isb` + CNTVCT and compared with CNTFRQ. Inside the loop, the base, start-time and CNTFRQ registers must not be overwritten. |
| The 9 D items | SRE + ISB, IGRPEN1 + DSB SY + ISB (enableGic, quiesceCPU), EOIR1 + ISB (interrupt, selfprobe), EOIR0 + ISB, DAIF restore + ISB, CNTV_CTL + ISB, DSB SY + ISB after DC CIVAC (cleanToMemory; inlined at 3 places in startCPU). Each place is reported by address. |

- With the **shipped v41 kernel** (`9f9a03b6…`), all items PASS.
  - The positions found match the review: x12 at selfprobe `+0xc4` is built from the MPIDR at `+0x0`, the bfi at `+0x74` and the lsl at `+0x7c`. The CNTVCT at `+0xcc` becomes a difference with `+0xbc` at `+0xd4`. hk_pulse's DAIF is restored at `+0xb050` and `+0xb1e8`.
- **Negative tests** (`patches/asm-audit-selftest.py`): rewrite the disassembly listing and check that each item turns FAIL. All 9 cases were as expected.
  - 8 cases that should FAIL (all FAILed):
    - %0/%1 swap
    - Wrong register in the time difference
    - Remove the DAIF restore at the normal exit
    - Remove the DAIF restore at the early return
    - Restore DAIF from a different register
    - Change the re-read offset in waitClear
    - Remove the ISB in waitClear
    - Remove the ISB in D4
  - 1 case that should stay PASS (it PASSed): reusing x26 for the time after it was written to the SGI, a correct reuse. v41's rule rejected this.
- Limit: definitions are found by tracing backwards in address order. That is enough for the straight-line code examined here, but it does not prove every path. DAIF regions are examined by following the control flow.

## 3. stale-gpu (review point 2)
- Add: `__atomic_fetch_add(&hakios_gpu_stale_completions,1u,__ATOMIC_RELAXED)` in `NativeLegacyDisplay.cpp` (`make-gopfb-v42.py`).
- Read: `__atomic_load_n(…, __ATOMIC_RELAXED)` in `LegacyDisplayProbe.cpp` (`v42-display-probe.py`).

## 4. c4's timer interrupts
**What is known** (the `smp:` lines of `run-records.txt`)
- Only c4 (the first A715, the head of the P cluster) receives 13–14 million timer interrupts in 600 s (about 23 kHz).
  - v39: 13,245,632
  - v40: 13,866,342
  - v41g: 13,649,816
  - c5 has 0.86–1.0 M, the others 7 k–0.2 M.
- **It has been there since v39, regardless of SGI or SPI.**
- c4 has far more timer interrupts than WFIs (in the middle of v41g, +240 thousand and +9 thousand per 10 s). Interrupts keep coming while it is not asleep.
- idle is 66 %.

**Hypotheses**
1. XNU keeps setting deadlines that have already passed on c4 (a timer storm).
2. Interrupts arrive although the condition is not met (spurious).
3. A thread running on c4 (Edge puts the UI on the P cluster) keeps arming very short timers.

**Diagnostic** (ArmCpu `make-armcpu-v42.py`, counting only): per core, before and after `rtclock_intr()`, count the following.

| Name | Meaning |
|---|---|
| fast | within 100 µs of the previous timer interrupt |
| spurious | CNTV_CTL.ISTATUS is 0 at entry |
| past | at exit, the timer is enabled and not masked, and CNTV_CVAL ≤ CNTVCT (XNU left a deadline that has already arrived) |
| pid / tid | every 65536 times, the pid of the interrupted task (`task_pid`: −1 if there is no BSD process) and the thread ID |

- Cost: 4 MRS and 2 counter reads per interrupt.
- Output is the `K-tmr` line of the package, once per fb shot (hfb=385, so 0, 7, 8).

**How to read it**
- Many past → 1. Many spurious → 2. Many fast and few past → 3.
- For 3, see which thread from pid and tid. pid 0 is a kernel thread.

## 5. Faster display (`gopfb-fastcopy`, the board's copy `make-gopfb-v42.py`)
v41's CPU copy path (`fast-present-plan.md` §1):
- One thread runs `flush_dcache64` over the whole 21.7 MB source (about 10 ms).
- Then it copies to the uncached device destination with 64-bit scalar stores (about 23.6 ms).
- It retires only after the copy finishes. In v41g, offer to copy end averaged 35 ms.

| Bit | Content |
|---|---|
| 0 (m8f) | Make the destination map `kIOMapWriteCombineCache` (Normal non-cached). If it is refused, fall back to the old uncached and print `K-fc map 2`. The full-screen BGRA copy uses NEON (`ldp/stp q`, 64 B at a time), done in bands of rows. This (work loop) thread takes band 0, helper threads take the remaining bands. The default is 4 threads, changeable from 1 to 8 with `gopfb-fcthreads`. Each band cleans + invalidates only the source rows it reads before reading, and issues DSB SY at the end. |
| 1 (m8fr) | In addition to 0, retire the swap before starting the copy. |

If the bit is 0 or there is no argument, the v41 path is used as is. The diff copy (`sheng-fb-diff=1`) and half-float frames also go through the v41 path.

**Why it is correct**
- **Is it fine to use NEON in the kernel?** XNU saves q0–q31 at the entry of every exception, including those from kernel mode (SPILL_REGISTERS in `osfmk/arm64/exception_asm.h`). It does no lazy saving. The shipped kernel's hk_pulse already uses `movi v0` / `stp q0` at EL1.
  - This asm statement declares q0–q3 as clobbers and carries no value out of the statement.
  - This file is built with `-mkernel` (the compiler emits no FP), so `.arch_extension fp/simd` is declared inside the asm.
- **Source cache.** v41 cleaned + invalidated the whole cacheable-mapped source before reading. In v42 each band cleans + invalidates the range it reads (from the start of the first row to the width of the last row) before reading.
  - DC CIVAC applies to all inner-shareable cores, so it is the same whichever core runs it.
  - Stale values matter only for lines that were in the cache before the GPU wrote. Lines brought in by prefetch after the flush hold the current memory value.
- **Is it fine to make the destination WC?**
  - XNU itself also maps the console framebuffer with `VM_WIMG_WCOMB` on machines that have UC-normal (`osfmk/console/video_console.c`). A comment there says "a buffer prepared by the boot loader needs no D$ clean".
  - The other readers are K-fb's thumbnails (`ml_phys_read_word`, uncached) and the console's map (`VM_WIMG_IO` on this machine). Neither uses the cache, so ordering is kept by the DSB SY at the end of the band and the caller's DSB SY.
  - During the copy the console does not write (it is stopped in `native_legacy_prepare_scanout`).
- **Helpers.** The shape is the same as the `fb_threads` of the MT6833 HakiOS (helperMain in `MiniIOMobileFramebuffer.cpp`): wake them with a generation number, and wait until busy is 0.
  - Until all helpers have registered, this thread copies everything alone.
  - The wait has no time limit. If a helper cannot run, the display stops, and the run ends by itself through the stall check and the 600 s STOP.
- **Early retire (bit 1).** The reasoning is the same as for the GPU path.
  - Even after retiring, `transferred` stays set until the copy ends, so the next swap's transfer waits for this copy.
  - The source memory keeps being read through its own `IOMemoryMap` (which holds the memory descriptor). So even if the family drops its reference, the pages do not disappear.
  - The remaining risk is only visual: if the client draws the next picture into this very surface during the copy, that one frame tears.
  - To measure this, after the copy, 16 places of 64 B are re-read from the source (after invalidating) and compared with the destination. A mismatch is counted in `K-fc changed`. Frames without bit 1 are compared the same way and counted in `control` (should be 0).

**Expectation** (`fast-present-plan.md`): P→C goes from 34 ms to a few ms. One frame is about 30 ms (about 30 fps). With the early retire as well, the client's roughly 25 ms is the upper limit.

**How to measure**
- K-disp's `copies … mean` includes the source flush in v42.
- K-disp2's `cpu swaps … offer->copy-end` has the same definition as v41g and is comparable.
- K-fc line: number of bands, number of helpers, mean and max copy time, time spent waiting for helpers, changed / control.

## 6. Menu (`scripts/v42-menu.sh`, made from v41-menu.sh by `patches/make-menu-v42.py`)
- Default **`m8f`** = m8g + ` gopfb-fastcopy=1` (968 B).
- **`m8fr`** = m8g + ` gopfb-fastcopy=3` (968 B).
- m8 (SPI IPIs), m8g and the other entries have the same arguments and titles as v41 (checked by `mk-v42.sh`).
- It does not exceed 1000 B, so no argument was dropped.

## 7. Build result (2026-12-02)
- Commit: device repo **`29d1dc9`** (on top of 7da0eaf). The kernel tree was not changed (xnu-hakios `hakios/v41-smp` a1050ce).
- Kernel `2489c80fe48651da56f588e3a0637796e0436d2e3919f0d83c9059d21f3b9a2f` (`/root/stage2/v42-kbuild.sh`, log 162-kernel-v42, rc=0). Kernel inside the payload `6d415e77…`.
- payload `e92654a22ad2b876ffbd14f12f0061742a45ddb8267d0c437f41b87b168bb359` (2,592,256 B free, `stage2-out/payload-v42/mk-v42.sh`, log 162d). Menu check: v41's 23 entries are unchanged. m8f = m8g + gopfb-fastcopy=1 (968 B), m8fr = m8g + gopfb-fastcopy=3, default m8f.
- Candidate (`stage2b-out/fd/sources/115-candidate-v42.sh`, FD v21, loader `a9f7e4cd…` unchanged):
  - full `e7380909793636ecc258dd601fd8d582dae7897203c8829902c2de33c891765f` (`stage2b-out/loader-payload-boot_a-full-v42.bin`)
  - img `8e08a5354b29794ef0001ea15868b390e249432f3a13caa158e37f1d7948d9e6`
  - verify_candidate **ALL PASSED (72)**. The expanded kernel is 53,320,208 B (limit 54,231,360 B).
- Checks on the shipped kernel:
  - The NEON copy (`ldp/stp q0–q3`) is in `fcBand`.
  - The strings `K-fc: shot`, `K-tmr: shot`, `gopfb-fastcopy` and `gopfb-fcthreads` are present.
- `asm-audit-diff.py --seq payload-v42/payload-kernel.macho --expect v42`: **ALL PASS** (16 sequence items + 26 value-flow items).
  - The first run FAILed, reporting 5 waitClear sites. It had mistaken v42's timerDiagEnter "CNTFRQ + ISB + CNTVCT" for the start of a waitClear.
  - The start of waitClear was narrowed to "followed by a 32-bit GIC read". A waitClear that lost its read is caught by the check that there are 4 sites.
  - With the fixed audit, the v41 kernel still gets ALL PASS. All 9 negative tests are as expected.

```
== sequences
PASS SGI probe: DAIF save + mask                          v40  _hk_pulse+0xb00c
PASS SGI probe: timing before the SGI                     v40  _hk_pulse+0xb108
PASS SGI probe: SGI write then time                       v40  _hk_pulse+0xb118
PASS SGI probe: PMR read between ISBs and times           v40  _hk_pulse+0xb1d0
PASS SGI probe: DAIF restore                              v40  _hk_pulse+0xb050
PASS K-smp first idle: vct + pct                          v40  _hakios_before_wfi+0x260
PASS ring wait: counter read                              v40  _hakios_prz_putc+0xb0
PASS ArmCpu counter(): ISB + MRS                          v41  __ZN6ArmCpu15initDistributorEv+0x18, __ZN6ArmCpu17wakeRedistributorEb+0xac, __ZN6ArmCpu9interruptEv+0x100
PASS ArmCpu v36 lock: DAIF save + mask                    v41  __ZL15spiIpiConfiguremjy+0x0
PASS ArmCpu signalCPU: SGI write                          v41  __ZN6ArmCpu9signalCPUEP5IOCPU+0xd8
PASS ArmCpu ipi_selftest: SGI write                       v41  _armcpu_ipi_selftest+0x84
PASS ArmCpu selfprobe: DAIF mask                          v41  _armcpu_sgi_selfprobe+0x4
PASS ArmCpu selfprobe: SGI1R write then time              v41  _armcpu_sgi_selfprobe+0xc4
PASS ArmCpu selfprobe: SGI0R write                        v41  _armcpu_sgi_selfprobe+0xfc
PASS ArmCpu selfprobe: PMR timing                         v41  _armcpu_sgi_selfprobe+0x14c
PASS ArmCpu enableGic: ISB after SRE write                v41  __ZN6ArmCpu9enableGicEv+0x8
== value flow
PASS flow: SGI1R value is the target                      v40  _hk_pulse+0xb118 x26 <- +0xb018 +0xb0f8 +0xb100
PASS flow: SGI1R value is the target                      v41  __ZN6ArmCpu9signalCPUEP5IOCPU+0xdc x8 <- +0xbc +0xc8
PASS flow: SGI1R value is the target                      v41  _armcpu_sgi_selfprobe+0xc4 x12 <- +0x0 +0x74 +0x7c
PASS flow: SGI0R value is the target                      v41  _armcpu_sgi_selfprobe+0x100 x12 <- +0x0 +0x74 +0x7c
PASS flow: SGI1R value is the target                      v41  _armcpu_ipi_selftest+0x88 x8 <- +0x74 +0x7c
PASS flow: SGI write time = after - before                v40  _hk_pulse+0xb118: +0xb120 - +0xb110 at +0xb12c
PASS flow: PMR read time = after - before                 v40  _hk_pulse+0xb1dc: +0xb1e4 - +0xb1d4 at +0xb204
PASS flow: SGI write time = after - before                v41  _armcpu_sgi_selfprobe+0xc4: +0xcc - +0xbc at +0xd4
PASS flow: PMR read time = after - before                 v41  _armcpu_sgi_selfprobe+0x158: +0x160 - +0x150 at +0x164
PASS flow: DAIF restored on every exit (2+)               v40  _hk_pulse save x9 at +0xb00c, restores +0xb050 +0xb1e8
PASS flow: DAIF restored on every exit (1+)               v41  __ZL15spiIpiConfiguremjy save x8 at +0x0, restores +0x134
PASS flow: DAIF restored on every exit (1+)               v41  _armcpu_sgi_selfprobe save x8 at +0x4, restores +0x16c
PASS flow: waitClear re-read/compare/branch               v41  __ZN6ArmCpu15initDistributorEv+0x14: [x9] bit #0x1f, re-read +0xa8, tbz +0xac, count +0xa4 vs 100000 +0xb0, time +0xbc vs x10
PASS flow: waitClear re-read/compare/branch               v41  __ZN6ArmCpu15initDistributorEv+0x38: [x8] bit #0x1f, re-read +0xe8, tbz +0xec, count +0xe4 vs 100000 +0xf0, time +0xfc vs x9
PASS flow: waitClear re-read/compare/branch               v41  __ZN6ArmCpu17wakeRedistributorEb+0xa8: [x8, #0x14] bit #0x2, re-read +0x14c, tbz +0x150, count +0x148 vs 100000 +0x154, time +0x160 vs x9
PASS flow: waitClear re-read/compare/branch               v41  __ZN6ArmCpu17wakeRedistributorEb+0x11c: [x8] bit #0x3, re-read +0x18c, tbz +0x190, count +0x188 vs 100000 +0x194, time +0x1a0 vs x9
PASS flow: waitClear sites (4 calls in ArmCpu.cpp)        v41  4 found
PASS flow: D1 SRE write + ISB                             v41  __ZN6ArmCpu9enableGicEv+0x8
PASS flow: D2 IGRPEN1 + DSB SY + ISB (enableGic)          v41  __ZN6ArmCpu9enableGicEv+0x8c
PASS flow: D3 IGRPEN1 + DSB SY + ISB (quiesceCPU)         v41  __ZN6ArmCpu10quiesceCPUEv+0x38
PASS flow: D4 EOIR1 + ISB (interrupt)                     v41  __ZN6ArmCpu9interruptEv+0x84
PASS flow: D5 EOIR1 + ISB (selfprobe)                     v41  _armcpu_sgi_selfprobe+0x9c
PASS flow: D6 EOIR0 + ISB (selfprobe)                     v41  _armcpu_sgi_selfprobe+0x140
PASS flow: D7 DAIF restore + ISB (selfprobe)              v41  _armcpu_sgi_selfprobe+0x16c
PASS flow: D8 CNTV_CTL + ISB (enableCPUTimeBase)          v41  __ZN6ArmCpu17enableCPUTimeBaseEb+0xc
PASS flow: D9 DSB SY + ISB after DC CIVAC (cleanToMemory x3) v41  __ZN6ArmCpu8startCPUEmm+0x198, __ZN6ArmCpu8startCPUEmm+0x1dc, __ZN6ArmCpu8startCPUEmm+0x220
== ALL PASS
audit v42 rc=0
```

## 8. rev 2: response to reviewer's v42 review (the last block of `notes/cpu/v42-reviewer-review.txt`)
The review is CHANGES REQUIRED and includes safety-related points. The sources were rebuilt from v41 (7da0eaf) with the fixed scripts. The name stays v42.

| Point | Response |
|---|---|
| 1 (required) The same physical address is touched both as Normal-NC (m8f's copy) and as Device (the console's map, K-fb thumbnails' `ml_phys_read_word`). Even when WC is refused (map 2), `stp q` is issued to Device | **WC check:** translate the first and last pages of the map with AT S1E1W, and treat it as WC only when PAR_EL1.F=0 and ATTR=0x44 (Normal, inner and outer non-cached). If it was refused or cannot be confirmed, use the same uncached map and scalar copy as v41 (no NEON store is issued at all). **Unifying attributes:** all write paths go through `hkPrepareScanout`. Before the first write to the WC map, `fcTakeOver` is done once, stopping reads and writes from other CPUs (the 3 items below). **The default goes back to m8g, and m8f is not a default.** |
| 2 asm constraints, alignment, flush range | Make d and s `"+&r"` (because they are rewritten before the last use of the end pointer). Also require 16 B alignment of the source VA and stride. Split flushes to 1 GiB or less (`fcFlush`). |
| 3 When a helper does not return, when retire is refused | The job is static (`gFcJob`). If a helper does not finish within 250 ms, the fast path is stopped from then on, the source map is kept forever (`gFcOrphan`), and gFcJob is never written again. That frame is retired normally. If retire is enabled but refused (activateOnlyPendingSwap fails), retry once. If it is still refused and the transfer generation (`gXferGen`, incremented at the start of a fast transfer and by cancelSwapsAfterTimeout) has not changed, remove that request from validated and clear the latch explicitly. Both are counted in K-fc. |
| 4 Early retire | Bit 1 was disabled (`fcMode` looks only at bit 0). m8fr was also deleted. |
| 5 Mutations the audit misses | The SGI value must come from the ORR that combines the TargetList lsl and Aff1's bfi (or ORR + INTID<<24). The tbnz and tbz of waitClear must examine the register that was read. After the compare, it must be a `b.ls` back to the poll count. A `br` inside a DAIF region is FAIL. The 3 mutations from the review were added to the negative tests (orr→and at `signalCPU+0xcc`, tbz w13→w11 at `wakeRedistributor+0x150`, b.ls→b.hi at `+0x158`). |
| 6 Timer diagnostic | Count ENABLE=0 (`disabled`) and IMASK=1 (`masked`) separately. `spurious` only when enabled, not masked, and ISTATUS=0. K-fc's `[3]` is read with a relaxed atomic. |

**The 3 things stopped by take-over**
- HakiOS's on-screen log: already backed off by `hakios_screen_yield` inside prepare_scanout.
- XNU's video console: stopped with `PE_initialize_console(nullptr, kPEDisableScreen)`. This amounts to `gc_pause`, after which neither vcputc nor progress drawing happens. Output switches to serial. The hook to the ramoops ring is inside `console_write`, before this check, so the ring log continues.
- K-fb's thumbnails: switched to read from this map through `hakios_scanout_wc_va`.
  - The switch is a Dekker-style procedure, all seq_cst: the capturing side sets busy and then reads the VA. The take-over side writes the VA and then waits for busy to drop.
  - So either the capture sees the VA and reads through WC, or the take-over waits for the capture to finish.

The console's Device map remains, but nobody touches it after take-over.

**K-fc line (rev 2)**
- map: 1 = WC confirmed, 2 = refused, 3 = mapped but not confirmed
- The PAR value
- taken (whether the take-over finished) and the ms spent then waiting for captures
- Number of frames, bands and helpers
- Mean, max and last copy time, and time spent waiting for helpers
- changed (frames where the source changed during the copy) / number of samples
- Number of frames that went through the v41 path
- Number of helper timeouts, and number of explicitly cleared retires

## 9. Build result of rev 2 (2026-12-02)
- Commit: device repo **`47fb33e`** (on top of 29d1dc9).
- Kernel `b933d7dc87501e11bd141361a1a83c5bee53b340d71bf3d129601ecda1c231f4` (log 162-kernel-v42, rc=0).
- payload `23ec1770807c428a91a31dbd175eed85b58d6b2293d3ba9a0b5bc88c88dfd354`. Menu check: v41's 23 entries are unchanged. m8f = m8g + gopfb-fastcopy=1 (968 B, not a default). The default is m8g.
- Candidate (`115-candidate-v42.sh`, FD v21, loader `a9f7e4cd…` unchanged):
  - full `5f80308db56a971a8eda78b3ee6f4f5eea95fdd7de445d91dbead1e8e975bb52` (`stage2b-out/loader-payload-boot_a-full-v42.bin`)
  - img `252eeb95d19748b378ab1d4293e7999f4cd2819721d3f3ef8bc89ebc100adec0`
  - verify_candidate **ALL PASSED (72)**. The expanded kernel is 53,346,736 B (limit 54,231,360 B).
- `asm-audit-diff.py --seq … --expect v42`: **ALL PASS**. The v41 kernel still gets ALL PASS.
- Negative tests (against the v42 rev 2 disassembly): all 12 cases are as expected.
  - The 3 mutations raised in the review (orr→and, tbz w13→w11, b.ls→b.hi) all turned FAIL.
  - The 1 correct-reuse case still PASSes.
- Checks on the shipped kernel:
  - In the NEON loop (`fcBand`), the destination, source and end pointers are x12, x13 and x15, separate registers.
  - AT S1E1W and MRS PAR_EL1 are in `fcPar`.
  - The strings `K-fc: shot`, `K-tmr: shot`, `gopfb-fastcopy` and ` (WC mapping)` are present.
