# The GPU pass floor (about 2.5 ms) and clock-independent render time: a read-only investigation

Subjects: logs/stage2b-v65h-run1, v65hk-run1, v30/v31/v32-run1, device-tb375fc-17/package/Mali/Mali.cpp, gpu-user (PanVK in mesa-build, MaliMetal/usertest/vk_bench.c). The tablet was not touched.

## 1. Number of shader cores in use: the mask is not a single core
- GPU registers (at boot): `SHADER_PRESENT 0x130012` (bits 1, 4, 16, 17, 20 = **5 cores**), TILER 0x1, L2 0x1, STACK 0x33, THREAD_MAX 2048, L2_CONFIG 0x130000 (L2 size log2 = 0x13 = 512 KiB), ASN_HASH 0. GPU_ID 0xb8a31030 (arch 11.8.10).
- GPUEB shared status (+0xd0): `shader_present 0x00130013` (bit 0 is also set = **6 cores**).
  - Core 0 is not visible in the GPU registers. The Mali side runs on 5 cores, and one core (about 17 %) of the real hardware (Dimensity 8300 is MC6) may be unused.
  - The cause (fuse or firmware handling) is unknown. `coreEnMask` (Mali.cpp:590) is 0x130012 from the GPU register side.
- Masks the kernel passes to the firmware:
  - Global: `coreEnMask = SHADER_PRESENT` (the same as panthor's `core_en_mask = shader_present`).
  - Group creation (`MALI_GROUP_CREATE`, Mali.cpp:2931 onward) puts the user-side values as they are into `CSG_ALLOW_COMPUTE/FRAGMENT/OTHER` and `CSG_EP_REQ` (Mali.cpp:1926-1929). The structure is the same as panthor's `csg_slot_prog_locked`.
  - User side (PanVK, panvk_vX_gpu_queue.c:665 onward): `compute_core_mask` and `fragment_core_mask` default to all bits (`UINT64_MAX & shader_present`), `max_compute_cores/max_fragment_cores` are its popcount = 5, `tiler_core_mask = 1`, `max_tiler_cores = 1`.
  - The kernel's built-in tests (gpu_test, m3b) use `max_*_cores = 4`, but this is not the UI path.
- Conclusion: **there is no place that sets the mask to 1 core or 0**. 5 cores are allowed.

## 2. Pass floor, and whether render time depends on the clock: it does not (multiple pieces of evidence)
- vk-bench (1072x1904 BGRA8, 2.04 Mpx, 6 passes in 1 command buffer, best of 5):

  | Run | GPU clock | Pass floor (0 fills) | 1 blend fill | First ALU fill (T1-T0) |
  |---|---|---|---|---|
  | v30/v31/v32 | no OPP command existed, the boot-time PLL (in the v65 log, active before COMMIT is 265 MHz) | 2.570 ms | 0.446-0.448 ms | 1.062-1.065 ms |
  | v65h/v65hk | 820 MHz (fmeter 820015) | 2.525 ms | 0.438-0.449 ms | 0.939 ms |

  - The clock is about 3.1 times higher (265 -> 820 MHz), yet all three items move by only 2 % or less (13 % for the first ALU fill only).
  - There is no direct log of the clock for v30-v32. But this is before the K-gpu OPP command was added (before v33), so the PLL is at the pre-COMMIT 265 MHz (or lower).
- The effective core clock can be back-calculated from the first ALU fill.
  - The shader (benchh1.frag) has about 48 dependent FMAs plus a little. With 5 cores x 2 engines x 16 lanes = 160 lane operations per clock, 2.04 Mpx in 0.94 ms = 2.17 Gpx/s gives f = 2.17e9 x N / 160. N = 48 gives about 650 MHz, N = 60 gives about 810 MHz.
  - If it had been running at 265 MHz, the first fill should have been 2.5-3 times longer, but in v30-v32 it is 1.13 times.
  - So it is highly likely that **the real shader-core clock is the same in v30-v32 and in v65 (equivalent to about 700-800 MHz) and does not follow the GPUEB OPP COMMIT (the PLL that fmeter looks at)**.
  - This is also consistent with other observations that "neither the clock nor DRAM changes anything": the UI render gpu time (dr70: 26.07/26.0/25.96 ms at 502/820/1142 MHz; dr41: 13.1-13.3 ms at 820/1142 MHz), and v56d with DRAM at OPP2.
- An oversight: `mali: clock probe … = 18 MHz` (v30-v65) is the **frequency of the GPU timestamp counter**, not the shader-core clock. The core clock has never been measured directly.
  - DEV_QUERY says `timestamp 13000000 Hz` while the probe says 18.6 MHz. This mismatch also needs checking (to be settled by comparison with CNTVCT).

## 3. The "pass floor of 2.5 ms" does not seem to be the UI's limiting factor
- UI measurements: K235 (v57l) `rp1 dr16 kpx5290`: gpu 2.8 ms. K60/K65 (v57l) `rp3 dr17 kpx10685`: gpu 6.0/6.1 ms (2.0 ms per pass).
  - If the bench floor (2.525 ms for 2.04 Mpx = 1.24 ms/Mpx) also applied to the UI, 5.29 Mpx would take 6.5 ms or more. In reality it is 2.8 ms. The UI's passes are lighter than the bench floor.
- The vk-bench floor **does not vary the number of passes** (always PASSES = 6). The screen size is also only one. So it cannot distinguish between:
  1. a fixed cost per pass
  2. a fixed cost per command buffer (6 passes = 15.15 ms)
  3. a tile write-back proportional to pixels (8.2 MB / 2.5 ms = 3.3 GB/s)
  - The bench time is wall-clock including submit and wait, and the kernel's fenceWait spins for 200 us and then sleeps in 1 ms steps with IOSleep(1).
- The UI's GPU time is **almost proportional to the number of draws** (measured on the K lines).

  | Pattern | gpu time | per draw |
  |---|---|---|
  | rp1 dr37 | 10.6 ms | 0.29 ms |
  | rp1 dr41 | 13.2 ms | 0.32 ms |
  | rp3 dr17 | 6.0 ms | 0.35 ms |
  | rp6 dr80 | 30.2 ms | 0.38 ms |
  | rp8 dr92 | 38.9 ms | 0.42 ms |
  | rp9 dr93 | 41.8 ms | 0.45 ms |

  - The bench's blend is 0.44 ms per fill (2.04 Mpx) (4.6 Gpx/s). Everything fits if one UI draw ≒ 0.3-0.45 ms ≒ one blend of about 1.5-2 Mpx.
  - In other words, the UI's GPU time is determined almost entirely by **"the speed of stacking large translucent layers with blending (4.6 Gpx/s)"**. It is not the pass floor.

## 4. A blend of 4.6 Gpx/s is far too slow (about 1.1 px/clock/core at 5 cores x 820 MHz)
- An opaque constant-color fill costs 0.000 ms each (it disappears through forward pixel kill). The second and later ALU fills are also small at 0.02-0.1 ms (FPK discards the previous fill). Only blends cost 0.45 ms for each overlapping fill and are not elided.
- Fixed-function blending on Valhall should reach several px/clock per core. 1.1 px/clock/core is close to the value when **running as a blend shader (programmable blend, tile-buffer readback + ALU)**.
  - A constant-color blend takes nearly half as long as the first ALU fill (48 FMAs) (0.45 vs 0.94 ms). Fixed function should be cheaper.
  - Suspicion: PanVK is emitting `source-over` (SRC_ALPHA/ONE_MINUS_SRC_ALPHA) as a blend shader. The reason may be the BGRA8 swizzle, a `transient/linear` target, or the blend-equation check. Unconfirmed (we need to look at the conditions under which Mesa's pan_blend chooses fixed function, and whether a blend shader is actually compiled).

## 5. Other factors that could cost a fixed ~2.5 ms per pass (what was looked at)
- `groupSubmit` (Mali.cpp:2037 onward) puts `FLUSH_CACHE2 clean_inv_all` (L2 3, LSC 3, others 2, flush id = the user's latest_flush) at the head of each submit. A submit is per command buffer, not per pass. It is skipped if the flush id matches. The L2 is 512 KiB, so clean + invalidate is small.
  - But if `latest_flush` is a Darwin-side substitute that does not always match, a full clean_inv runs on every submit. This does not affect the pass floor in the bench (6 passes in 1 submit), but does affect the UI (53 submits per frame). Needs checking.
- `mali-postflush` (default 0): off.
- FBD tile size, tile-buffer bits-per-pixel, CRC (transaction elimination), AFBC: these are decided by PanVK. They do not appear in the logs and could not be confirmed this time. Not asserting anything without looking at the source.
- Tiler heap: 5 chunks x 2 MiB, hierarchy mask at the PanVK default. Weak as an explanation for the bench's fixed cost (which does not depend on the pass contents).
- Tile write-back bandwidth (8.2 MB / 2.5 ms = 3.3 GB/s): the L2 is write-back and non-coherent (COHERENCY_ENABLE 0, memory attributes cached). Changing the DRAM rate changes nothing, so it may be a throttle outside DRAM, such as an EMI / GPU-master bandwidth limit (QoS). Not investigated.

## 6. Most likely cause and the cheapest experiments
**Most likely: the real clock of the GPU shader cores does not follow the OPP COMMIT (fixed at about 700-800 MHz equivalent). On top of that, the UI time is determined by the blend rate of 4.6 Gpx/s.** This consistently explains why changing the OPP moves nothing. Only a measurement of the real core clock is missing.

Experiments (cheapest first):
1. **Measure the real core clock** (a read-only diagnostic; one job). After `GPU_CMD CYCLE_COUNT_START`, read the GPU cycle counter (CYCLE_COUNT in GPU_CONTROL) before and after a job that runs for about 20 ms (such as vk-bench's empty loop), and derive the real clock from the ratio against CNTVCT. Measure at `hgpu-mhz` of 265/820/1142.
   - If the real clock is constant, the OPP has no effect on the cores. Look at the MFG clock tree (the mix of PLL and core clock, other clock knobs in GPUEB).
   - If the real clock follows the OPP, the cores should be fast, and something else is slow (blend, memory).
2. **Separate the vk-bench floor**: PASSES = 1/6/12, targets of 256x256 and 1072x1904, and an empty compute job. This settles whether the floor is per command buffer, per pass, or proportional to pixels.
3. **The blend path**: check with a shader dump whether PanVK uses a blend shader. If it does, steering the Metal->Vulkan translation side toward blend settings that can be written as fixed function (such as premultiplied-alpha ONE/ONE_MINUS_SRC_ALPHA) would directly shrink the UI's GPU time.
4. If there is spare capacity: can core 0 be enabled (GPUEB has 6 cores, the GPU registers 5)? Up to +17 %. The risk is the firmware's response.
