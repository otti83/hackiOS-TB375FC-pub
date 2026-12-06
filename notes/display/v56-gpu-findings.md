# v56: investigation of why GPU time does not depend on the clock (read-only; memory attributes were not changed)

2026-12-02. Evidence: device-tb375fc-17 (package/Mali/Mali.cpp, drivers), Android (adb su reads only), logs of v55r/v55w.

## 1. DRAM (DVFSRC): Android readings and the vendor OPP table
- DVFSRC is at 0x1c00f000 (vendor DT `dvfsrc@1c00f000`, reg 0x1c00f000/0x1c001000). Android's `/sys/kernel/helio-dvfsrc/dvfsrc_opp_table`: 42 OPPs (6 vcore steps x 10 DRAM steps). OPP0 = 800 mV / 8533 Mbit/s is the highest. OPP2 = 800 mV / 8533. Idle Android is at OPP8 (725 mV / about 5500 Mbit/s). CONTROL of `dvfsrc_dump` = 0x669c02ab (block enabled), CURRENT = 8.
- buntOS patch 0220: the low 6 bits of LEVEL (+0x5f0) = OPP number (counted from the highest). An INIT call to TF-A (SMC 0xC2000506, x1 = 0) enables the block and holds the highest step (OPP2: 800 mV / 8533). START is not sent. buntOS recorded that the voltage was 0.725 V before INIT.
- **In our XNU, not a single line has yet been recorded about whether this block is INITed or which OPP it is at.** v56 prints `K-mem` 3.5 s after boot and every 10 s.
- Clue: the blit is 43 MB (21.6 read + 21.6 write) in 2.9 ms = about 15 GB/s. For LPDDR5X at 8533 Mbit/s the theoretical value is about 68 GB/s, and even at 5500 Mbit/s about 44 GB/s. 15 GB/s is close to the value when DRAM is stuck at a low OPP (for example 1600-2133 Mbit/s). It also fits the time not changing from GPU 502 -> 1142 MHz.
- DRAMC/EMI clock meters were not added: fmeter needs a register write to start, so a read alone cannot measure it. The DVFSRC LEVEL looked up in the table stands in for the DRAM data rate (Android's `dram_data_rate` is also the value from this table).

## 2. GPU MEMATTR 0x4c4c4c4c8c4c8f4c (decoded with Panthor's `mair_to_memattr` definition)
1 byte = 1 slot (INNER_OUTER: bit7:6, shared: bit5:4, INNER_ALLOC: bit3:0).
| Slot | Value | Meaning |
|---|---|---|
| 0 | 0x4c | INNER_OUTER_NC (non-cached), SH_MIDGARD_INNER, ALLOC_EXPL (none) = non-cached |
| 1 | 0x8f | INNER_OUTER_WB (write-back), ALLOC_EXPL (allocate on both write and read) = **cached, non-coherent** |
| 2 | 0x4c | non-cached |
| 3 | 0x8c | write-back, no allocation (ALLOC_EXPL(false,false)) |
| 4-7 | 0x4c | non-cached |
- How the driver uses them: a client BO uses slot 0 (NC) if `MALI_BIND_UNCACHED`, otherwise slot 1 (0x8f, WB).
- Measured (logs of v55r/v55w): "client mappings so far: about 134,000 pages cached, only 28 pages uncached". **Almost all GPU-side render targets, textures and buffers are write-back cached.** MEMATTR is not the cause.
- COHERENCY_ENABLE = 0 (DT system-coherency = 0), and the GPU is non-coherent. Data written by the CPU is flushed on the CPU side before handing it over (existing behavior).

## 3. The ~0.3 ms per draw: where it is not
- **It is not a submit per draw**: a K line is 1 command buffer = 1 submit, and `rp1 dr41` is 41 draws inside one render pass. The kernel's GROUP_SUBMIT is 1212 calls totaling 57 ms (about 47 µs each). Per submit the kernel just queues `FLUSH_CACHE2` (effective only when latest_flush changes) -> CALL of the user's stream -> WAIT -> SYNC_ADD64 (`groupSubmit` in Mali.cpp); there is no flush or fence per draw.
- **The tiler heap does not grow**: fixed at 5 chunks x 2 MiB (10 MiB). When it runs short it "does not return OOM" and so stalls, but it does not get slower (in practice it is not stalling).
- **VM_BIND/BO_CREATE calls** are 624/529 in 300 s, totaling 105 ms/242 ms (0.17/0.46 ms each). Not per frame.
- Remaining candidate: **the processing that stacks layers covering the whole screen (each composition layer has nearly full-screen area) is limited by DRAM texture bandwidth**. `kpx5290` (5.29 Mpx) on a K line is the area of one layer, and if 21 MB is read per layer, one layer at 0.33 ms = about 64 GB/s = close to the theoretical DRAM limit. That is, the 0.3 ms proportional to the draw count means **being close to the bandwidth limit even with DRAM at the highest OPP**. With DRAM at a low OPP it should be much slower. -> The quickest way is to measure the DRAM rate with K-mem and compare against v56d (highest OPP via INIT).

## 4. Likely cause of the 1-3 ms gaps between jobs (newly found)
- **Completion detection is by polling, and is late.** The kernel's Mali does not use job interrupts (`kJobIntMask = 0`, "polled"). The user side (Metal plugin) waits with `MALI_FENCE_WAIT`, and its body is `fenceWait`: **it spins with IODelay(10) for only 200 µs, after which it sleeps in 1 ms steps with `IOSleep(1)`**. If a job finishes after 200 µs, detection is delayed by up to 1 ms (in practice 1-2 ms because of timer granularity). The next submit depends on the completion notification (the `scheduled`/`completed` callbacks), so a gap of 1-3 ms opens between jobs. Twice per frame, for the render and the blit. The numbers fit exactly.
- v56f verifies this hypothesis with `mfs=20` (poll in 20 µs steps up to 20 ms, then sleep 1 ms). The default is without `mfs` (as before).
- v56 also includes a GPU trace (the unlock window, `mali: trace: submit g… as… q… seq … +µs`, `fence g… waited …µs`). The submit intervals and fence wait times become visible.
