# v57: investigation of the gaps between jobs and the time per draw (from the v56 trace and K lines)

2026-12-02. Data: `logs/stage2b-v56-run1` (the kernel's submit trace `mali: trace:`, the plugin's K lines).

## 1. Where the gap is: where the GPU switches (not a CPU wait)
- GPU timeline of a steady unlock (K259-K266) (commit time on the K line + st = GPU start, + gpu = end):
  | Job | commit | GPU start | GPU end | Gap from the previous job |
  |---|---|---|---|---|
  | K259 render (dr41) | 242.5100 | 242.5285 | 242.5415 | |
  | K260 blit | 242.5290 | 242.5422 | 242.5454 | **0.7 ms** |
  | K261 render (dr41) | 242.5300 | 242.5482 | 242.5613 | **2.9 ms** |
  | K262 blit | 242.5490 | 242.5622 | 242.5653 | **0.9 ms** |
  | K263 render (dr37) | 242.5500 | 242.5685 | 242.5790 | **3.2 ms** |
- Every next job was committed long before the previous job ended (the commit of K261 is before the GPU start of K260). **What is waiting is the GPU side, not the CPU.** 1 frame = render 13.1 + blit 3.1 + gap about 3.6 ms ≒ 19.8 ms.
- Trace (v56): the blit and the render are in **different groups** (g1 and g2) with the **same address space** (as1). The render side is 9 per frame (3 queues x 3 streams), the blit side also 9. The stream sizes are about 11 KB on the render side and about 2.9 KB on the blit side (which is which is judged by size). The submit interval is about 60 µs (per queue), so the kernel-side submit itself is not slow.
- It is not an address-space switch but a **CSF group switch** (the firmware prepares to start a different group (a different slot)). The render side uses three endpoints (tiler, fragment, compute), so the blit -> render switch is long at 3 ms, and render -> blit is short at 0.7 ms.

## 2. Making it a single group (v57q)
- The Metal -> Vulkan bridge (the metal2vulkan runtime) assigns MTLCommandQueues to VkQueues **round-robin** (`MAX_QUEUES = 4`, shared if the family has too few queues). In PanVK one VkQueue = one CSF group. The render server's (backboardd) queue and the queue the presenter creates were separate VkQueues.
- The v57 build-time patch: the runtime's `queue_plan()` reads the environment variable `M2V_MAX_QUEUES` (1-4, default 4 = as before). The plugin constructor sets `M2V_MAX_QUEUES=1` only when the boot argument is `mq=1`. Then **all Metal command queues sit on a single VkQueue** (serialized by a Mutex in the runtime), and the render and the blit are in the **same group**. The switching gap (about 3.6 ms per frame) should disappear.
- Caution: with a single queue, orderings that wait on the GPU for the completion of another command queue (the use of submitting an event wait before its signal) can deadlock. The presenter's blit waits for the render's completion on the CPU side (`NBWaitInFlight`), so this path does not apply. Even so, the default is off (enabled only in v57q, which has `mq`).
- Expectation: about 3-4 ms/frame shorter (20 ms -> 16-17 ms, approaching about 60 fps).

## 3. The ~0.3 ms per draw
- **The render pass is not split per draw**: a K line is `rp1 dr41` (1 command buffer = 1 render pass, 41 draws). Load/store is once per pass. The kernel submit is also 1 command buffer = 1 time (for 3 queues), with no flush or fence per draw (v56 analysis). Even heavy frames are around `rp6 dr80`, so the pass count is not proportional to the draw count.
- No form that "pass merging" or "fixing loadOp" would fix was found. To confirm this, v57l prints **one line per pass** (`pl: …`): in the unlock window (htsyn+0.8-3.0 s, up to 300 lines), the command buffer number, render target size, load and store of colour/depth/stencil, presence of resolve, and the number of draws before that pass. When load is Load (1) rather than clear/don't-care (2/0), an extra full-screen read is included. In addition, the existing `mali-dump=…` (`mali-dump-drawtex` and others) prints even the per-draw texture.
- DRAM (v56d) changes it by only 4 % and the GPU clock changes nothing, so it is **a fixed time that depends on neither the clock nor DRAM** (full-screen blending + texture fetch per layer, tiler or command-stream processing). If 1 draw ≒ 1 full-screen layer (5.3 Mpx), 0.33 ms is 16 Gpix/s, an upper bound close to the G615 MC4 theoretical value (about 13 Gpix/s @ 820 MHz), but the fact that it does not move with the clock does not fit: it is seen as an L2 or memory bandwidth limit, or a firmware limit. The next measurements are the area per draw (scissor) and the texture size.
- **v57m (a fixed version) was not built**: no safe and obvious fix has been found yet.

## 4. What was built
- v57: the default stays as in v56 (sched-wait=1, hperf=7, no DRAM). Only the plugin is new (`mq`, `mpl` are off).
- v57q: `mq=1` (a single group).
- v57l: `mpl=1` (per-pass log).
