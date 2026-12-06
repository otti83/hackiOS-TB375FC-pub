# Breakdown of about 24 ms/frame after unlock, and the limiting factors (v55r run1 and others)

Read-only analysis. Evidence is logs/stage2b-v55r-run1/run-records.txt and the same-named files of v52 / v53c / v54b. The driver is device-tb375fc-17.

## 1. Breakdown of the 24 ms (steady state t=241.0 to 242.55 s, about 60 K-flip frames)
In the steady state after unlock, 2 buffers each for rendering and for the blit are committed alternately (the `mali: user: status: K...` lines).

| Interval | Value | Source |
|---|---|---|
| Render commit -> GPU start (st) | 5.9 to 6.6 ms | K231/233/235 (v55r) |
| GPU execution of render (gpu) | 13.2 ms (draw 37 to 47, 5290 kpx = one full screen) | same |
| Render commit -> completion (ctc) | 17.5 to 19.6 ms (st + gpu + about 0.4) | same |
| Render completion -> blit commit | about 2.4 ms | Blit commit at render commit +22.0 ms. Difference from ctc 19.6 |
| Blit (hand->done) | 3.9 ms (st 0.5 + gpu 2.9 + about 0.3) | K-flip and K232/234 |
| Blit commit -> next render commit | 1.6 to 3 ms | K232 .530 -> K233 .532 |
| flip (OVL L0_ADDR) | 8 to 9 us | K-flip |
| offer->hand | 13 to 38 us | K-flip |
| Total (render commit -> next render commit) | 23.6 to 24.0 ms | K231 .508 -> K233 .532 -> K235 .555 |

The since-prev-offer of K-flip is 23.6 to 24.9 ms, with a median of 24.06 ms. The mean over 70 frames is 24.4 ms (including outliers).

- Waiting for vsync does not show up in this frame interval.
  - The interval is not a multiple of 16.67 ms (it is 24.0 ms).
  - v52 was 31.8 ms and v53c / v54b were 25 to 26 ms, shrinking continuously.
- Within one frame, the CPU-side encode of render and blit (gop: encode 0.33, commit 0.15, import 0.44 ms) is under 1 ms.
- The CPU time of backboardd cannot be determined from this log.
- K-disp2 / K-dtr were not output during unlock (K-disp2 only goes up to shot 0, that is t of about 240 s).

## 2. Limiting factors
**Frames are processed serially one at a time, and the render commit->completion of about 19.5 ms accounts for almost all of it.**

- The period is the sum of render ctc about 19.5 ms, completion to blit commit about 2.4 ms, and up to the next render commit about 1.7 ms, which matches 23.6 to 24 ms exactly.
- The GPU execution of the blit overlaps with the st of the next render, so it is not added directly to the period. However, the GPU idles for about 4 ms. This is because the blit completes at .5337 and the next render's GPU starts at .5379, with an st of 5.9 ms.
- The breakdown of the period is as follows.
  - GPU execution 13.2 ms (55 %)
  - st (commit to GPU start) 5.9 ms (25 %)
  - Hand-over (CA -> swap -> presenter) 4 ms (17 %)
- Raising the CPU clock affected only st; it did not affect the GPU.

| Version | st | gpu | Interval |
|---|---|---|---|
| v52 | 15 ms | 30 ms (compared on the same heavy frame) | 31.8 ms |
| v53c | 6.4 to 10 ms | 13.1 to 13.3 ms | 25 to 26 ms |
| v55r | 5.9 to 6.6 ms | 13.2 ms | 24.0 ms |

- gpu stays at 13.1 to 13.3 ms regardless of the CPU clock. This is consistent with the fact that raising the prime core did not change it.
- The time the GPU is actually working in one frame is 16.1 ms (13.2 + 2.9). Even if the pipeline overlapped perfectly, there is almost no margin against the 60 fps budget (16.7 ms).
- In other words, both the amount of GPU work itself and the serial structure are insufficient.
- The slowness of the GPU itself is also suspicious.
  - The render does 5.3 Mpx in 13 ms, which is about 0.4 Gpx/s, quite low for a G615.
  - The blit reads and writes 43 MB in 2.9 ms, which is about 30 GB/s, below the LPDDR5X ceiling.
  - The GPU is at OPP 36 (820 MHz), and the table runs from OPP 0 (1400 MHz) to OPP 16 (1142 MHz).
  - The DRAM DVFSRC prints nothing in the log.

sheng-vsync is not the culprit.
- The implementation is a 1/60 s work-loop timer that only calls `native_legacy_vsync_notify`. There is no decimation to 1 in N and no fixed delay.
- On the driver side, a swap is retired early at offer time (sheng-early-retire defaults to 1). Neither vsync nor swap completion blocks the flip.
- Since the timer is 60 Hz, if it were binding to 24 ms, the interval would be quantized to 16.7 or 33.3 ms. It is not.

## 3. Proposals in order of cost
1. **Raise the GPU clock (hgpu-mhz=820 -> 1142, i.e. OPP 16).** A payload-only change.
   - Expected: the render gpu goes from 13.2 to about 9.5 ms (if proportional to frequency), and the period to about 20 ms (about 50 fps). At 1400 MHz, about 18.5 ms.
   - What we learn at the same time: if the blit gpu (2.9 ms) does not shrink, it is memory-bound and the DRAM side is the next move.
   - Risk: low. 1142 is a signoff OPP. The temperature peaks at 42.7 C, so there is margin. Watch the rise of vgpu (currently 0.76875 V) and power stability.
2. **Measure what is inside the 5.9 ms of st, then hide or shrink it.**
   - It is enough to output the replayUs / submitUs of the TimelineRecord, which is already aggregated, in the same form as the K lines. Only log output is added.
   - Since it did not shrink from 6 ms even with a higher CPU clock, a timer wait or an IRQ / kernel submit delay is suspected. Eliminating this could shorten the period by up to 4 to 6 ms.
   - Risk: low if only diagnostics. The fix depends on the cause.
3. **Maximize the DRAM DVFSRC (or raise its floor).**
   - Expected: if the 2 GPU jobs (render and blit) are memory-bound, both may shrink by 20 to 40 %. Combined with 1., about 16 to 17 ms at best.
   - Risk: medium. Power consumption, temperature, and registers not yet investigated.
   - Alternative: M4U zero-copy scanout, which eliminates the blit (approved). It can remove the hand-over of about 2.4 ms and the GPU memory bandwidth of 2.9 ms, but it is a large piece of work.

## 4. Unconfirmed
- The CPU time of backboardd, and the exact reason a commit waits for the completion of the previous frame.
- The behavior of the vsync timer in the steady state. It would be good to output the next K-disp2 shot after unlock as well.

---
# Addendum: comparison of v55g (GPU 1142 MHz) and the real limiting factor

## 5. Side-by-side of v55r and v55g (steady unlock frames)
| Item | v55r (820 MHz) | v55g (1142 MHz) |
|---|---|---|
| Measured GPU clock | 820 MHz (fmeter 820015) | 1142 MHz (fmeter 1141968, vgpu 0.76875 -> 0.86875 V) |
| K-flip interval median (70 frames) | 24.06 ms | 24.27 ms |
| Render gpu (dr37 to 47, 5290 kpx) | 13.1 to 13.3 ms | 13.2 ms (K218) |
| Render st | 5.9 to 6.6 ms | 6.4 ms |
| Render ctc | 17.5 to 19.6 ms | 19.9 ms |
| Blit gpu / hand->done | 2.7 to 2.9 ms / 3.96 ms | 2.8 to 3.1 ms / 4.04 ms |
| Heavy frame (dr80, 10.6 Mpx) gpu | 30.2 to 30.4 ms | 30.2 to 30.8 ms |

- No component absorbed the change. gpu, st, and blit are all the same.
- The gpu of the one heavy frame during unlock (dr70, 5290 kpx) did not move when the GPU clock was changed.

  | GPU clock | gpu |
  |---|---|
  | 502 MHz (v34 / v38f / v42) | 26.07 to 26.08 ms |
  | 820 MHz (v47 / v50 / v52 / v55r) | 25.7 to 26.2 ms |
  | 1142 MHz (v55g) | 25.96 ms |

  There is no change from 502 to 1142 MHz (2.3 times), so it is not clock-bound (shader arithmetic).
- gpu is roughly proportional to the number of draws, not the number of pixels. For one screen's worth (5290 kpx):
  - dr2 -> 4.4 ms
  - dr39 -> 13.2 ms
  - dr70 -> 26 ms
  - The slope is about 0.25 to 0.4 ms per draw.
- The blit (copy only) also stays at 2.8 to 3.1 ms.

## 6. There is no fixed ~24 ms pace. The interval is a serial sum
- The interval follows ctc.
  - The K-flip right after ctc 17.5 ms (K235, gpu 10.6 ms) is 21.6 ms.
  - Right after ctc 19.6 ms it is 23.8 to 24.0 ms.
  - If there were a fixed timer, this difference would not appear.
- The 1/60 s timer of sheng-vsync is not the cause either. This version issues 60 Hz.
  - registerService issues IOMFBDisplayRefresh (minimum 1/60 s, maximum 1/24 s).
  - The interval is not a multiple of 16.67 ms.
- There is no sleep / poll in the driver's frame path. Grepping device-tb375fc-17/drivers finds only IOSleep(1) at NativeLegacyDisplay.cpp:336. That is a one-time wait during fastcopy import, not in the frame path.
- The wait_for_fences of metal2vulkan has a WAIT_SLICE, but it returns immediately once the fence is signaled. It does not create a 24 ms period.

## 7. Direct cause of the serialization: mali-sched-wait=2
- The boot-args of v55 contain `mali-sched-wait=2`.
- didSchedule at NativeBridgeMetalFrontend.mm:3136 holds the scheduled notification of command buffers that use an IOSurface until GPU completion.
  - `=2` also covers the render server's buffers.
  - 1 covers only those other than the render server.
- In other words, backboardd's waitUntilScheduled effectively becomes waitUntilCompleted.
  - The average of "J scheduled wait" is about 22 ms (n=114, total 2571 ms).
  - This nearly matches the render ctc of 19.5 ms.
- During this time the render server cannot proceed to the commit of the next frame, so GPU execution (13.2) + st (6) + hand-over (4) all add up.
- With real Metal, the encode / commit of the next frame could overlap with the GPU work of the previous frame.

## 8. Most likely limiting factors
1. Dominant: **serialization** (mali-sched-wait=2), so the whole 19.5 ms of render commit->completion enters the period.
2. Second: **the 13.2 ms of GPU execution does not depend on the clock**.
   - Suspicion 1: memory-bound. Either the DRAM DVFSRC / EMI stays low, or the GPU MEMATTR is non-cached (`0x4c4c4c4c8c4c8f4c`, non-coherent).
   - Suspicion 2: a fixed delay per draw (MCU firmware processing, MMU page walks).
   - Neither is confirmed. There is not a single DRAM / EMI clock line in the v55g log.

## 9. Next cheapest experiments
1. **Change to `mali-sched-wait=1` (payload boot-arg only).**
   - Aim: make the render server's buffers scheduled at submit time, so that CA can overlap the GPU execution of the previous frame with the encode / commit of the next frame.
   - Prediction: the period comes near max(total GPU about 16.1 ms, CPU side), about 17 to 19 ms (about 55 to 60 fps). st (6 ms) and the hand-over (about 4 ms) are hidden.
   - Safety: the presenter waits for in-flight GPU work before the copy (NBWaitInFlight), so the correctness of the displayed picture is kept.
   - Risk: the hand-over of offscreen rendering inside the render server, such as snapshots, might become too early. There might be missing wallpaper previews or black blocks in an app's first frame. Display must be checked.
2. Isolate the cause of the GPU 13.2 ms.
   - Pin the DRAM DVFSRC / EMI clock at maximum, or output measured lines.
   - Change the GPU MEMATTR to coherent / WB and see whether gpu drops.
   - If the blit's 2.9 ms has the same cause, both shrink at the same time.

---
# Addendum 2: breakdown of v55w (mali-sched-wait=1)

## 10. Numbers (K-flip 70 frames, t=241.2 to 242.6 s)
- The interval is 20.07 ms mean, 20.08 ms median, 19.2 ms minimum, 20.4 ms maximum. All frames are latched.
- hand->done is 16.9 ms (3.96 ms in v55r). flip is 8 to 9 us and offer->hand is a dozen or so us.
- J scheduled wait totals 104 ms at n=137 (sharply down from 2571 ms in v55r). backboardd is no longer blocked waiting for GPU completion.
- K lines of a steady frame (render / blit):

  | Item | Render | Blit |
  |---|---|---|
  | gpu | 13.2 ms | 3.0 to 3.1 ms |
  | st (commit to GPU start) | 18.3 to 18.6 ms | 12.9 to 13.5 ms |
  | ctc | 31.8 to 32.2 ms | 16.2 to 16.9 ms |

- st swelled to 13 to 18 ms because commits are queued ahead of the GPU and wait (a queue of one frame has built up). The commit period is 19 to 20 ms.

## 11. What the 20 ms is: the limit of a pipeline that uses the GPU in a single line (not a pace source)
- The GPU timeline was assembled from the K lines (commit time + st = GPU start, + gpu = end).
  - K260 (render): start .5463 -> end .5595
  - K261 (blit): start .5595 (gap 0) -> end .5626
  - K262 (render): start .5656 (gap 3.0 ms) -> end .5788
  - K263 (blit): start .5799 (gap 1.1 ms) -> end .5829
  - K264 (render, light): start .5847 (gap 1.8 ms)
- One frame is GPU execution of 16.2 ms (13.2 + 3.0) plus gaps between jobs of about 3 to 4 ms. The total is about 20 ms.
- The GPU is 81 % busy, and although there are gaps, the queue is stacked up. That is, the next job is not starting at the GPU's convenience even though it has been committed.
- There is no evidence of a 50 Hz pace source.
  - flip is 8 us, with no OVL wait and no vsync wait.
  - The driver has no 20 ms (50 Hz) timer, and grep did not find one.
  - The interval varies between 19.2 and 20.4 ms. It is not exactly 20.000.
  - The 24.0 ms of v55r was just as constant, so the constancy comes from being "the sum of fixed GPU work".
- The actual refresh of the panel could not be confirmed because the log has no dump of the DSI / OVL timing registers.
  - NT36532, up to 144 Hz, dual DSI, video mode (existing investigation in notes/display).
  - sheng-vsync=60 issues 60 Hz. The K-disp2 log goes only up to shot 0 (t of about 240 s, before unlock), with 0 ticks.
  - Vsync ticks during unlock have not been observed.

## 12. Suspected causes of the gaps
- Suspicion 1: the render (backboardd process) and the blit (the presenter's kernel-side client) run in separate address spaces (CSG).
  - Every switch involves the MCU scheduler, an L2 flush, and an MMU AS switch.
  - This matches the numbers of a gap of about 1 to 3 ms occurring twice per frame.
  - Unconfirmed.
- Suspicion 2: a resource dependency, where the next render waits on the same surface as the previous blit (the read side).

## 13. Next cheapest steps (in order of effect)
1. **Measure the gaps: output the GPU start / end of each job, one line each.**
   - Just dump the existing TimelineRecord (startUs, gpuUs) for 100 frames of unlock.
   - This can distinguish whether the gap is a "switch to another process" or a "wait for a resource".
2. **Eliminate the blit (zero copy).**
   - Expected: in one frame the 3.0 ms of GPU and the 2 gaps (about 2 to 4 ms) disappear. The period becomes about 14 to 15 ms (about 65 fps).
   - This alone is the most likely way to reach 60 fps. The M4U plan (approved, notes/display/m4u-plan.md).
   - Medium amount of work.
3. **Move the blit into the backboardd-side process (same command queue).**
   - If the switching suspicion is right, only the gaps disappear (the 3.0 ms of GPU remains). The period is about 17 to 18 ms.
   - Decide this after seeing the result of 1.
4. **Shorten the GPU time (memory attributes / DRAM DVFSRC).**
   - It is the same from 502 to 1142 MHz, so it may work, but it is untested.
   - If it works, both the render's 13.2 ms and the blit's 3.0 ms shrink.
   - The investigation cost is high.

## 14. On an asynchronous presenter
- The blit is already committed before the render completes (K263: commit at .567, render end .5788, blit start .5799).
- Therefore, even making the presenter asynchronous, the overlap is already obtained. Only the gaps on the GPU side remain, and the effect would be small.

---
# Addendum 3: analysis of v56 (with trace)

## 15. How to read the 400 trace lines (t=240.82 to 241.27 s; the log has only submit lines, no fence lines)
- Two groups run in one frame. g2 has 9 submits (3 seq x q0/q1/q2), and g1 has 9 submits. Both are in as1 (the same address space).
- A submit happens about every 63 us, about 0.57 ms per group. The CPU-side submit cost is only about 1.1 ms per frame (matches the kernel's 47 us).
- Which one is the blit: subtracting hand->done from the flip time of K-flip gives the blit's submit time.
  - flip 241.205 - 16.68 ms = 241.188 -> matches the g1 block (241.1883).
  - flip 241.226 - 16.40 ms = 241.2096 -> matches the g1 block (241.2090).
  - Hence **g1 = blit, g2 = render**.
- Steady period (let R be the render's submit):
  - The submit of g2 (render) comes every 20.3 to 20.6 ms from R.
  - The submit of g1 (blit) is at R+6.9 to 7.2 ms.
  - The blit completion (flip) is 16.4 to 16.9 ms after that blit's submit.

## 16. (1) What are the gaps between frames: not the 1 ms of fence polling
The GPU order was assembled from the submits and the K lines (st, gpu).
- The completion of the previous blit N-1 is at R_N+3.2 ms.
- GPU start of the next render N -> end after +13.2 ms -> GPU start of blit N -> completion after +3.0 ms = R_N+23.5 ms.
- The total gap is 23.5 - 3.2 - 13.2 - 3.0 = **about 4.1 ms**. With 2 job switches, about 2 ms each.
- The period of 20.3 ms = GPU execution 16.2 ms + gaps of about 4.1 ms. This also matches the direct reading of the gaps in K260 to K264 (0 to 3 ms).

The 3 reasons it is not caused by fence polling:
- The jobs at both ends of the gap have already been submitted. Blit N was submitted at R_N+7, and the next render N+1 at R_N+20.3 (3.2 ms earlier than the previous blit's completion at R_N+23.5). The CPU is not waiting to detect completion.
- Polling delays only the CPU-side "detection of completion". Measured directly as ctc - (st + gpu), it is small.

  | K line | ctc - (st + gpu) |
  |---|---|
  | K261 | 0.43 ms |
  | K262 | 0.27 ms |
  | K263 | 0.19 ms |
  | K264 | 0.27 ms |

  The mean is 0.3 ms. Oversleeping in 1 ms steps is at most 1 ms, which does not explain a period of 20.3 ms.
- If gaps open although the GPU has queued work, the cause is the firmware or the GPU side (group switching).

The most likely cause of the gaps is switching between g2 and g1 (separate CSG slots).
- Even in the same address space, if the groups differ, the firmware switches endpoints. Save / restore and a cache flush could easily take about 2 ms.
- To confirm, do not cut the trace at 400 lines, and also output the GPU start / end of each job (the existing gpuStartUs).

## 17. (2) Is the DRAM reading (K-mem) meaningful: it is not
- +0x0 (basic control of the DVFSRC) is 0x00000008, and +0x8, SW_REQ, +0x80, and LEVEL are all 0 and never change in 300 s.
- On Android the same control register is 0x669c02ab (block enabled). On the XNU side it looks as if almost no enable bits are set.
  - That is, the block is not INITed and is disabled. LEVEL=0 is not a measurement of "highest OPP"; it is likely the reset value of a disabled block.
  - The decoding "OPP 0 = 8533 Mbit/s" cannot be trusted.
- The actual DRAM rate stays at whatever the bootloader or TF-A left. Unknown.
  - In buntOS's records the voltage before INIT is 0.725 V. It is not the highest OPP (0.800 V).
- Circumstantial evidence points to a low OPP. The blit's 15 GB/s is only about 1/4 of the theoretical value for 8533 Mbit/s (about 68 GB/s).
- v56d (INIT and pin to OPP2) is the right check. It would be decisive if the blit's gpu shrinks from 3.0 ms to about 1 ms.

## 18. (3) Where do the render's 13 ms go (cached, with 47 us per submit)
- What can be excluded:
  - MEMATTR: almost all write-back.
  - Number of submits: 9 submits per cb, about 0.6 ms of CPU.
  - GPU clock: the same from 502 to 1142 MHz.
  - tiler heap: not growing.
- What remains is memory bandwidth or latency.
  - A full-screen frame with 2 draws (dr2) takes 4.4 ms, and the blit 3.0 ms. One full-screen pass (21.6 MB written) takes about 3 to 4 ms. This matches a wall of about 12 to 15 GB/s.
  - Each added draw adds about 0.25 to 0.4 ms. If each draw reads a texture, that read also hits the same wall.
  - Three things line up: independence from frequency, slowness even when cached, and appearing at around the same 15 GB/s as the blit.
- However, with only the 21 MB written for 5.3 Mpx x 4 B and the texture reads for the non-overlapping area, 12 to 15 GB/s would give 4 to 5 ms. That does not reach 13 ms.
  - The rest comes from overdraw (blend read-back), texture reads outside the tile, and the read volume of multiple taps per layer (blur), which cannot be confirmed from the log.
  - If the 0.25 to 0.4 ms per draw is interpreted as "bytes read / 15 GB/s", that works out to 4 to 6 MB read per draw.

## 19. Next moves (in priority order)
1. **First measure v56d (DVFSRC INIT, DRAM OPP2) as it is.**
   - Prediction: if memory-bound, the blit gpu shrinks from 3.0 to about 1 ms, and the render from 13.2 to a few ms.
   - If it does not shrink, it is not the DRAM.
2. **Do not expect anything from v56f (mfs=20).** For the reasons above it should affect neither the gaps nor the period. It only makes completion detection about 0.3 ms faster.
3. **Put the render and the blit in the same group (same MTLCommandQueue; q3 is free).**
   - It is the same address space, so there is no separate-process issue.
   - If the gap is group switching, about 4 ms disappears, giving 16.2 ms (about 60 fps).
   - Strengthening the trace first with the GPU start / end of g1 / g2 would verify this hypothesis.
4. Eliminate the blit itself (M4U zero copy). The 3.0 ms of GPU and one of the gaps disappear. The last resort.

---
# home paging (v61b: 20 page turns after unlock, 160 to 180 s)

## 18. Usable and unusable data
- With `mlogoff=7`, the plugin's per-frame K lines (render gpu / st / ctc), vkpipe, and status are gone. The per-frame GPU time cannot be obtained from this run.
- What is usable: K-flip (341 lines, about 91 % of the 374 frames of frame seq 141 to 515), the plugin's z5 (c / d every 5 s, cumulative passes and draws), K-z5 (the number of Mali calls and submits by backboardd), the cumulative gop / calls (count and total ms per selector, lock-wait), and the per-core idle of K-xc / smp.
- For a guide to GPU time, borrow the ring from v57l (a run where the same page turning was done by hand): rp6 dr81 to 87 kpx106k gives gpu 31 ms, rp8 to 9 dr92 kpx167 to 176k gives gpu 39 to 42 ms.

## 19. Distribution of the frame interval (K-flip, 160 to 181 s)
- Interval p25 35.6, median 37.3, p75 60.3, p90 80.5 ms. Consecutive seq alone gives the same (median 37.0).
- Classified by how time is spent:

  | Class | Frames | Mean interval | Share of window time |
  |---|---|---|---|
  | Fast (<45 ms) | 213 | 35.8 ms | 43 % |
  | Middle (45 to 100 ms) | 101 | 66.0 ms | 38 % |
  | Slow (>100 ms) | 26 | 127.9 ms | 19 % |

- About 18.7 frames per swipe (1 s period). The pattern is the same every time.
  1. In the first half of the motion, about 8 frames of 34 to 37 ms.
  2. At about 0.5 s after the finger lifts, one frame of 130 to 147 ms and 3 to 4 frames of 60 to 110 ms (here hand->done jumps to 28 to 66 ms and offer->hand stretches to 188 to 840 us).
  3. Then it returns to 34 to 37 ms.
- This "bump at the 0.5 s point" appears at the same phase in all 20 swipes. The p90 of 80 ms comes from here.
- There are 2 kinds even within the fast region.
  - When hand->done is 7 to 8 ms (only the blit is visible), the interval is 34 to 35 ms. **The producer side (the render server's CPU) is the limit**, and the GPU has already finished.
  - When hand->done is around 35 ms (equal to the interval), **the GPU is the limit**, and the blit is queued behind the render.
- In both regions the interval stays within 34 to 37 ms. This is about twice the unlock case (17.8 ms in v57q, 19.2 ms around 151 s in v61b).

## 20. Breakdown of one frame (fast region, about 36 ms)
- Render passes: from the difference over a 5 s window, passes is 678 and draws is about 6700. Commits are about 205 (2 per render + blit pair), and frames about 102. So **1 frame = about 6.6 passes, about 65 draws**. A steady unlock frame is 1 pass, 41 draws. Passes are 6 times and draws 1.6 times.
- Area: from the v57l ring, 10 to 18 thousand kpx (2 to 3.3 screens' worth). Blurs (downsample_blur_vert_lph / single_pass_blur_3_lph) stack full-size passes.
- GPU: the presenter's gop averages (difference of frame 344 -> 553) are `GPU wait` about 22.9 ms, `copy+wait` about 23.0 ms, import about 0.09 ms, encode about 0.06 ms, commit about 0.015 ms, complete about 0.29 ms. So **the render's GPU wait (including st) averages 22.9 ms**. This is slightly heavier than the 13.2 + 6 = about 19 ms of unlock.
  - GPU time is proportional to area (2.4 to 2.9 ms/Mpx). It did not move with the GPU clock or with DRAM (v55g: the same at 1142 MHz; v56d: with DRAM at OPP2, 13.4 / 30.1 ms, the same).
- Blit: about 3 ms (2.7 to 3.3 ms also in the v57l ring).
- Gaps and queue: frame interval 36 - GPU wait 22.9 - blit 3 = about 10 ms is the share of the render server side (CA encode, replay, commit, hand-over). The GPU utilization is about 64 %.
- Submits: about 5450 submits per 5 s, about 53 per frame (about 8 per pass; unlock has 9 per pass of 1).
- CPU: from the difference of the per-core idle (pulse 130 -> 150, i.e. 160 to 180 s), c4 is about 62 %, c5 about 53 %, c6 about 41 %, and c7 about 30 % busy. No core is pinned at 100 % (error is +-7 %). It is not purely CPU-bound.
- The temperature peaks at 55.5 C (t=174 s). It does not even reach the guard and the clocks are not dropping.

## 21. Examination of the 4 suspicions
| Suspicion | Result | Evidence |
|---|---|---|
| Blur passes | **One of the main causes** | Passes are 6.6 per frame, and the area is 2 to 3 screens' worth. GPU time is proportional to area, and the GPU per frame grows from 13 to around 23 ms. |
| Re-allocation of offscreen buffers on every swipe | **Likely cause of the bump (0.5 s point)** | As in the table below, buffer-management calls increase and lock-wait also increases. |
| Pipeline-creation spikes | **Rejected** | The z5 "threads creating" is 0 in all samples. 7 to 11 ms each (74 ms total for 46 in v57l). Creation should be one-time, but the bump appears at the same phase in all 20 swipes. |
| Extra per-submit cost of the persistent pin (v61) | **Suspicious (needs confirmation)** | See below |

**Buffer management (difference over 160 to 180 s). The selector mapping from mali_uapi.h: 3 = BO_CREATE, 4 = BO_DESTROY, 5 = VM_BIND, 8 = GROUP_SUBMIT, 9 = FENCE_WAIT, 12 = BO_CREATE_HOST.**
- The count of "pool has no free entry" goes 16 -> 93 -> 166 (about 7.5 per swipe). One is about 22 MB (screen size). Every swipe, about 7 to 8 screen-size buffers that do not fit into the pool (32 granules) are created.
- The page count of client mappings (cumulative) goes 165,412 -> 560,032 -> 966,098. About 40 thousand pages (about 160 MB) per swipe. The final value of v57l was 134 thousand pages, so this is about 7 times.
- BO_CREATE (selector 3): 360 calls for +1509 ms (average 4.2 ms per call; v57l was about 0.6 to 2 ms).
- BO_DESTROY (4): 95 calls for +938 ms (average 9.9 ms per call).
- VM_BIND (5): 585 calls for +924 ms (average 1.6 ms per call; v57l was 0.29 ms).
- In total, about 170 ms per swipe goes to these calls. That is 17 % of the roughly 1 second period.
- The cumulative lock-wait of GROUP_SUBMIT goes 40 -> 650 -> 1316 ms. That is, about 1.3 s in 20 s, i.e. about 66 ms per swipe, where submits are made to wait because the buffer-management calls hold gLock.

**The cost per GROUP_SUBMIT is about 10 to 20 times higher.**
- Difference over 160 to 180 s of v61b: 10,938 calls for +6,599 ms. Average **about 0.60 ms per call** (the lock-wait part is about 61 us).
- Before: v57q about 65 us, v59 about 55 us, v57l (cumulative at 240 s with about 20 manual page turns) about 30 us, the kernel measurement of v56 about 47 us.
- 53 submits per frame x 0.6 ms = about 32 ms of call time. This is nearly the same size as the frame interval (36 ms).
- Candidates for what v61's change added:
  1. The forceCopy "refresh per submit (up to 4 MiB per submit)". A 4 MiB copy takes about 0.5 ms. This nearly matches 0.6 ms. The log has 12 host BOs that are `COPIED` (of which 3 are 21,667,840 B = screen size, and 2 are 1.4 MB). The cumulative refreshed is 395,648 KiB at t=70 s, about 0.37 MiB per submit.
  2. The GPU TLB flush in ctxUnmap.
  3. The per-BO cost of the persistent pin (wire via named entries) (consistent with BO_CREATE being 2 to 7 times slower).
- The unlock frame is also about 19 ms in v61b (17.8 ms in v57q). If the calls overlap asynchronously, this cost is not all on the critical path. Page turning has 3 times more submits, so it is more likely to show up. **The fraction that lands on the critical path is unconfirmed.**

## 22. Limiting factors
**Not one but a sum of three.**
1. Blur increases the GPU work: 6.6 passes, area 2 to 3 times the screen. GPU wait about 23 ms. GPU time is proportional to area and does not shrink with the clock or DRAM.
2. About 10 ms of CPU on the render server side, and about 0.6 ms per submit (53 per frame).
3. Every swipe, the allocation, release, and bind of about 7.5 screen-size buffers (about 170 ms) and the gLock wait (about 66 ms) create the bump at the 0.5 s point (p90 80 ms).

## 23. Three cheapest improvements
1. **Eliminate the buffer-management cost (removes 19 to 38 % of the time of the bump).**
   - On the plugin side, reuse the screen-size (about 22 MB) offscreen buffers without releasing them. If that is hard, raise the kernel's `granule` pool from 32 to 64 or more (the 167 "no free entry" events approach 0).
   - Expected: the bump (about 0.2 to 0.3 s per swipe) disappears, p90 goes from 80 to about 45 ms, and the average shortens by about 15 %.
   - Risk: enlarging the pool increases memory (+ about 180 MB; mem has room, with avail about 850k pages). Buffer reuse is a medium-sized plugin change.
2. **Measure what the 0.6 ms per submit is, and cut it.**
   - The diagnostics are cheap: add to K-z5 the breakdown of GROUP_SUBMIT over the last 5 s (refresh copy volume, number and time of TLB flushes, lock-wait). Or turn off the `mhcopy` / forceCopy refresh in an A/B test and see whether the time per call returns to about 60 us.
   - Expected: about 30 ms of call time per frame disappears. Only the portion on the critical path is cut, probably by about 5 to 15 ms (35 ms -> 20 to 30 ms).
   - Risk: with refresh off, the GPU's reads of the copied range become stale (the screen-size BOs are IOSurfaces that the GPU writes, so the refresh is needed only for the 2 of 1.4 MB). A fix that narrows the range may be needed.
3. **Reduce the blur.**
   - Settings side: make "Reduce Transparency" the default and remove the downsample / blur passes. No code change. GPU about 23 -> about 13 ms is expected, approaching the same level as unlock (about 20 ms).
   - Risk: appearance changes (the blur disappears).
   - Reference: why GPU time is proportional to area is unknown (it does not depend on the clock or DRAM). It is worth confirming whether frequency really has an effect, by measuring the real shader clock (measuring the same job with the GPU cycle counter and the timestamp).

## 24. Unconfirmed
- Why the `hand->done` of K-flip splits into the two regions of 7 ms and 35 ms.
- The per-frame GPU time and st (gone with mlogoff=7). In the next run, it would be good to bring back only the K lines every 5 s.

---
# home paging (v64p: after adding the BO cache and decimation of refresh)

## 25. First, a correction: the K-flip median does not count the fast frames
- K-flip outputs only frames that are "more than 28 ms after the previous flip" and those whose "seq is a multiple of 10". Most frames under 28 ms do not become lines. The median and p90 are biased toward the slow side.
- The seq number counts all frames. Filling in the frames missing between lines by dividing the time difference gives the real distribution (161 to 181 s).

  | Class | v61b | v64p |
  |---|---|---|
  | Total frames / mean interval | 355 / 48.7 ms | **475 (+34 %) / 37.4 ms** |
  | Light (<22 ms) | 26 frames, 14.5 ms | **114 frames**, 16.0 ms |
  | Flat part (22 to 45 ms) | 206 frames, 36.0 ms | 248 frames, 32.0 ms |
  | Bump (45 to 100 ms) | 96 frames, 60.9 ms | 92 frames, 60.3 ms |
  | Bump (>100 ms) | 27 frames, 135 ms | 21 frames, 117 ms |
  | Total time of the bump | 9.5 s (55 % of the window) | 8.0 s (45 %) |

- In other words, v64p increased the frames per second from 17.8 to 23.8 (+34 %). The light region is at 60 fps (about 6 frames per swipe). The bump remains at 113 frames over 20 swipes, about 400 ms each. The p90 does not move because the bump still occupies about 45 % of the window.

## 26. Frames are always linked in one chain
- For pairs of consecutive seq, **the offer interval of the next frame = the hand->done of the previous frame + 0.28 ms**.
  - v64p: holds in all 256 pairs of heavy frames (hd>25 ms) (100 %, mean difference 0.28 ms).
  - v61b: 110 of 154 pairs (71 %).
  - The unlock of v55w has the same form, with an interval of 20.1 ms against hd 16.9 (difference 3.2 ms).
- That is, the render server waits for the completion of the previous swap (blit completion) before issuing the next commit. **The swap depth is always 1**. Frame interval = the latency on the GPU side of one frame (render wait + blit), and the render server's CPU work is hidden inside this wait (the commit comes 0.28 ms after the previous done, so the CPU-side preparation finished during the previous wait).
- offer->hand is 54 us in the light region and 146 to 163 us in the heavy region (delayed when the CPU is busy). Either way, it is 0.3 ms or less.

## 27. (b) The 33 to 34 ms of the flat part is GPU-bound
- In the flat part hd = interval = 33.4 ms (example: 15 frames at 161.82 to 162.31 s are 33.1 to 35.0 ms).
- 33.4 ms = render GPU about 30 ms + blit about 3 ms. In the v57l ring, rp6 dr80 (kpx106k = exactly 2 screens) has gpu 30 to 31 ms and the blit 2.7 to 3.3 ms, so the numbers agree.
- Over the whole window, the presenter's `GPU wait` averages **about 31 ms** per frame (22.9 ms in v61b). With the increased frame count, the GPU is running with almost no idle time.
- The workload per frame is the same as v61b (per 5 s, passes about 950 = 6.9 passes per frame, draws about 8900 = about 65). Submits are about 7500 per 5 s.
- The shrinking of hd from 33 to 27 ms at the end is because the animation converges and the drawn area decreases.
- Conclusion: **GPU-bound**. The CPU is no longer the limit. Submits vanished at a groupSubmit total of 90 ms (37,388 calls).

## 28. (a) What the bump (60 to 153 ms after the swipe) is
Flow of one swipe (about 1 s):
1. While the finger moves: about 10 light frames, hd about 11 ms, interval 16.6 ms.
2. About 0.5 s after the finger lifts: the bump (about 0.34 to 0.39 s). Interval 50 to 153 ms (hd up to 152.8 ms).
3. Flat part: about 15 frames of around 33 ms.
4. It shrinks to 27 ms on convergence, then the next swipe.

Examination of the bump:
- **BO creation is still happening.** Selector 3 (BO_CREATE) is 479 calls in 160 to 181 s (about 24 per swipe, average about 1.5 ms), and selector 5 (VM_BIND) is 743 calls (about 37, average 1.3 ms). BO cache hits are 124 (about 6 per swipe), and "no free entry in the pool" is about 3.7 per swipe (about 7.5 in v61b).
  - Buffer management per swipe halved to about 86 ms (about 170 ms in v61b). The gLock wait also decreased from 66 ms to about 4 ms.
  - But 86 ms is only 20 % of the roughly 400 ms of the bump. Buffer management is a part of the cause of the bump, not the main cause.
- Pipeline creation: the z5 "creating" is 0 in all samples. The bump appears at the same phase all 20 times. **Rejected**.
- CPU-side stalls (SpringBoard layout or image decoding):
  - From the chain relation (next offer = previous done + 0.28 ms), even during the bump the render server commits the next frame right after the previous swap completes. If it were being held up on the CPU side, the offer should lag the done, but it does not (0.28 ms).
  - That is, the hd of the bump frames (50 to 153 ms) is the GPU-side time of that one frame's render (including the queue and the st from commit to GPU start). It is not hidden by a CPU stall.
- **The GPU is saturated**: as seen also in the v57l ring, the bump frames include heavy frames with 8 to 9 passes, about 90 draws, and 167 to 176 thousand kpx (3.2 screens) (gpu 39 to 42 ms). An hd over 100 ms is 2 to 3 times longer than that, and cannot be fully explained by area alone.
  - v52 also had a frame with rp6 dr36 and an area of 2 screens' worth with gpu 140 ms and st 17 ms (the first time). That is, frames of the same area span 30 ms to 140 ms. The explanation that **the first access to a newly allocated BO (GPU TLB / page walk, cache flush) is heavy** fits. However, the evidence is indirect (unconfirmed).
- To summarize: the bump is "the area grows to 2 to 3 screens because of blur" plus "the first access to the roughly 24 BOs created anew on every swipe", which stretches the GPU-side frame time to 50 to 150 ms. The CPU cost of buffer management (86 ms) is a part of it.

## 29. On the GPU's processing speed itself (hypothesis, untested)
- GPU time is almost proportional to area (2.4 to 2.9 ms/Mpx). It does not move with the GPU clock (502 -> 1142 MHz), with DRAM (OPP2), or with the submit cost.
- Clue: client mappings are almost all 4 KiB pages (against about 1.04 million pages, there are only 46 2 MiB blocks = 92 MiB). "BOs placed in a contiguous region of 2 MiB or more: 0". The pool is using 27 of 32 granules.
- The screen-size surfaces are scattered in 4 KiB pieces as host BOs (user pages of IOSurface). The GPU MMU (TLB) may be consistently losing on large surface accesses with 4 KiB pages.
- How to confirm: run the same job with a 2 MiB-contiguous BO and a 4 KiB-scattered BO and compare GPU time (probably doable with the existing gpu-test). If the difference is 2 times or more, this is the reason for "not depending on the clock or DRAM", and page-size countermeasures (contiguous allocation or block mapping) are the biggest lever.

## 30. Next 1 to 2 moves
1. **Remove the blur by measurement and see the effect (no code change).** Make "Reduce Transparency" the default (I think the plist key is `EnhancedBackgroundContrastEnabled`, but this needs confirmation) and run the same reproduction as v64p.
   - Prediction: area goes from 2 screens to 1, GPU from about 30 to about 13 ms, and the flat part is about 16 to 19 ms (including the chain's 0.3 ms and the blit's 3 ms). The same level as the 19 ms of unlock, falling a little short of 60 fps.
   - It also reveals whether blur is the main cause of the bump (whether the bump disappears). If the bump remains, the first-access hypothesis (BO) is the leading candidate.
   - At the same time, output per-frame K lines (render gpu, st, ctc, rp / dr / kpx) only for 160 to 181 s, and also the times and sizes of BO creation and bind. This allows separating the GPU time and st of the bump frames (log only).
2. **If you want to lighten it while keeping the blur**, shrinking the blur on the Metal->Vulkan side is riskier than disabling blur in the settings.
   - What could be effective is running the `downsample_blur` / `single_pass_blur_3` passes at half resolution (1/4 of the area). But these names are shaders on the CA side, and halving the output would change the picture.
   - First confirm with 1. whether blur is really dominant.
- Reference: since the chain has depth 1, allowing overlap between the render server side and the GPU (depth 2) would only shrink the GPU gap of about 0.3 to 3 ms in the flat part (about 1 to 10 %). It is not as effective as removing the blur or countering the first access to BOs.
