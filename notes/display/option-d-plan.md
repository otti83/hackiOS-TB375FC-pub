# Option D: plan for the GPU to copy and flip the OVL (research and design only)

2026-12-02. Read-only work. No build, no device. No repository files were changed.
Notation: [Confirmed] is a file:line that was inspected, [Estimate] is inference, [Unconfirmed] is something that can only be learned by reading it on the device.
Update to the license policy (user instruction): since there will be no release, GPL is not a concern. Code from buntOS and Linux (mediatek-drm, mtk_iommu) **may be ported as is**. Copying is preferred over rewriting.

## 0. Conclusions (first)
1. **Most of option D is already implemented.** The "GPU hand-off" (boot-arg `sheng-fb-gpu=1`) has been in since v40 [Confirmed].
   - Kernel side: `drivers/GopFramebuffer/NativeGOPPresenter.cpp` (hands frames one at a time to a privileged client), `NativeLegacyDisplay.cpp:898` (`native_legacy_gpu_offer`), and `MALI_GOP` and `MALI_MAP_SCANOUT` of Mali (`package/Mali/Mali.cpp:2254, 2273`).
   - User side: the `presenterThread` of MaliMetal (`NativeMaliMetalPlugin.mm:1684-1800`). It shows the received frame to the GPU with `newBufferWithBytesNoCopy`, wraps the writable scanout map also with `newBufferWithBytesNoCopy`, copies with `MTLBlitCommandEncoder copyFromBuffer`, and after `waitUntilCompleted` retires the swap with COMPLETE. The copy becomes PanVK's vkCmdCopyBuffer (a compute shader built into Mesa).
   - **But it has never been enabled on the device.** The logs of v40 to v42 say `gop: no GPU hand-off ... the CPU copies its frames`, because the argument is absent by default (`logs/stage2b-v40-run1` and others). So neither its operation nor its speed has been verified.
   - The current implementation **has no flip** (it writes directly into the live scanout). It stays single-buffered, so tearing remains.
2. Therefore stage 1 is to run the existing path once **without writing code** (or only adding diagnostics). This reveals at once (1) whether the GPU can write to the LK buffer, (2) the GPU copy time of one frame, and (3) whether the picture is correct.
3. In stage 2, add double buffering into the second LK surface plus an OVL `L0_ADDR` flip (about 200 lines, porting the procedure of buntOS 0197).
4. **Do D before M4U.** The effort is about 1/3 to 1/4, the risk is lower, and stage 1 alone produces numbers. The gain from zero copy (the few ms of the GPU copy) is expected to be small because it is hidden behind the client's 25 ms of drawing (section 5).

## 1. Can the GPU reach the physical pages of the LK buffer?
- **It can** [Confirmed + Estimate]. The Mali GPU page table (`ptMap(pt, va, pa, leaf)`) accepts any physical address. A buffer object (`Bo`) only holds `pages[]` (an array of PAs, one per 4 KiB), and `boCreateHost` (`Mali.cpp:1096-1136`) lists the PAs (< 2^40) obtained with `getPhysicalSegment` as they are. `ctxMapBo` (1236-) builds PTEs from `pages[]`. The GPU PA is 40 bits (it should be MMU_FEATURES 0x2830 [Estimate]), and the LK buffer at 0xfc16f000 and above is below 4 GiB, so it is in range.
- **The GPU has no IOMMU (M4U/SMMU)** (the mali node has no `iommus`, `notes/gpu/mali-reuse-analysis.md` section 4.3). The GPU has only its own MMU, so the scattered physical pages of the 2 surfaces are not a problem. The 4,380 segments of the render server also look to the GPU like an ordinary host BO (`MALI_BO_CREATE_HOST`, the existing flow that imports an IOSurface with `newBufferWithBytesNoCopy`).
- **memattr**: since v30 the default is the non-coherent value `0x4c4c4c4c8c4c8f4c` (index 0 = 0x4c NC, index 1 = 0x8f WB non-coherent) [Confirmed: v30-build.md]. `ctxMapBo` uses index 0 (NC) with `MALI_BIND_UNCACHED`, and index 1 (0x8f) without it (`kLeafData` / `kLeafCached`).
  - **It is safer to allocate the destination (scanout) as NC (UNCACHED).** The panel reads DRAM directly, so with WB (0x8f) the lines remaining in the GPU L2 would have to be pushed out with `mali_clean_caches` (`Mali.cpp:3031`) or a CSF FLUSH. With NC, what was written goes straight to DRAM (write efficiency drops, but since it is a continuous full-frame write the effect is expected to be small [Estimate]).
  - The read source (IOSurface) can stay at the default 0x8f (same as the current import).
- **How to create the scanout BO**
  - Current state: the presenter wraps the user map of the scanout (`MALI_MAP_SCANOUT`, WC) with `newBufferWithBytesNoCopy`. This is the path in which `boCreateHost` **pins the user map** with `IOMemoryDescriptor::withAddressRange(task)`. It works for IOSurface, but **whether it works for a map of device memory (the LK reserved region) is unconfirmed** (`prepare()` or `getPhysicalSegment` may fail). Stage 1 will tell.
  - Fallback if it fails (stage 1b, about 40 to 60 lines): add to Mali an internal function that creates a "physical range BO" (`boCreatePhys(pa, size)`: list the PAs in `pages[]`, leave `md` / `host` empty), and allow `MALI_BO_CREATE_PHYS` (or the flags of the existing BO_CREATE) only for the scanout range. A single flag (`phys`) makes `boFree` skip it, so that it does not apply `pmap_set_cache_attributes(...0x2)` to pages it does not manage.
- **Unconfirmed risk**: whether the **EMI MPU (the bus memory protection) rejects** writes from the GPU, as another bus master, to the LK reserved region. Masters such as the camera do not write into the LK region, so there is no precedent [Unconfirmed]. If the GPU cannot write, it may be a bus error (SLVERR) rather than a GPU MMU fault. -> The first GPU copy of stage 1 will show this. Even if it hangs, the run ends by itself through the WDT (0x2200007D).

## 2. Who issues the GPU copy
| Method | Content | Decision |
|---|---|---|
| **User side (existing)** | Metal blit in presenterThread (-> PanVK copy shader). No shader or CS job needs to be written | **Adopted.** Already implemented. Each frame pays the cost of import (`newBufferWithBytesNoCopy`), encode, commit, `waitUntilCompleted`, and release (the code logs each item) |
| Job on the kernel side | There is precedent in m3 / m3b of issuing `KIN(a, MALI_VM_BIND...)` and a hand-built CS job from the kernel (`Mali.cpp:2706-2773`). But the only shader used was `shader/store.asm` (2 words of Valhall store) | **Not adopted.** Copying 21 MB needs a load/store loop shader, descriptors, and thread partitioning. It would mean hand-rebuilding what PanVK already has |
| Copy with CS instructions | CSF has no DMA copy that avoids shaders. The CS `LOAD_MULTIPLE` / `STORE_MULTIPLE` move about 64 bytes at a time through the MCU [Estimate] | **Not adopted.** With the MCU moving 21.7 MB it should be slower than the CPU |

- **GPU fence**:
  - On the presenter side, "COMPLETE after the GPU work has finished" is handled by `waitUntilCompleted` (completion of the copy itself).
  - **What is needed separately is the ordering "the copy reads only after the render server (backboardd) has finished drawing".** The compositor issues the swap "when it is scheduled" (`notes/gpu/metal-stage-plan.md:116`). The presenter's MTLCommandQueue is separate from backboardd's GPU queue, so the order is not guaranteed.
  - Use the existing `mali_fence_take` / `mali_fence_done` (`Mali.cpp:2959-2985`, which looks only at backboardd's queue). Take in the validate of `NativeLegacyDisplay`, and wait for done in `waitSwap` (just before handing the frame to the client) (in 300 us steps, limit 250 ms, same as EVB10). The CPU copy path already has a similar check (K-disp's `render-server GPU work at copy end: pending 0`), so first check in the stage 1 log **whether that value also stays 0 on the GPU path**.
  - **Cache**: no dirty CPU lines may remain in the IOSurface that the GPU reads (if the render server drew the surface with the CPU, the GPU would read stale DRAM). The "11 ms flush on the source side" in the current CPU path corresponds to this. For a GPU-composited surface (m8g) the GPU has written it, so this should not be needed [Estimate]. Check with the picture in stage 1.

## 3. Flip (OVL of MT6897)
The OVL registers follow the facts of buntOS 0197 and `m4u-plan.md` section 2.5 (`/root/stage2/wireless/buntos-TB375FC/kernel/tb375fc/patches/0197-*.patch`; GPL is not a concern: port as is).

- **The layer registers are double: shadow (writable) and working (read at the start of a frame).** If `L0_ADDR` (+0xF40) is written to the shadow, it is **applied automatically at the next SOF (start of frame)**. The conclusion confirmed on the real buntOS device is that CMDQ (GCE) cannot be used with 2 pipes, and the CPU writes both at commit time (writing from inside an interrupt loses the race with SOF).
- **Procedure (port source: `mtk_crtc_two_pipes_update`, `mtk_ovl_layers_latched`)**
  1. The GPU copy of surface k completes.
  2. Write OVL0 `L0_ADDR` = base_k and OVL1 `L0_ADDR` = base_k + 0x16d4 **back to back** (+ `dsb`). The pitch stays 0x2e00. Do not touch `SRC_CON` / `L0_CON`.
  3. Wait for latching: for each OVL, if the low 10 bits of `FLOW_CTRL_DBG` (+0x240) are IDLE (bit0) or WAIT_SOF (bit1), the new value applies at the next frame. Otherwise set bit20 (READ_WORK_REG) of `EN` (+0x00c) and read whether the working-side `L0_ADDR` matches the value written. Do not write to the old buffer (k^1) until both are done. There is no interrupt, so poll (limit 40 ms; if exceeded, give up and retry at the next swap).
  4. Run with only 2 surfaces. The copy destination is always "the surface not currently displayed".
- **Is it acceptable without a vertical-sync interrupt?** Yes.
  - Today the CPU writes into the live buffer for 34 ms, so it is **always torn**. The flip always improves this.
  - Remaining drawback: the SOFs of the left and right OVLs are not necessarily synchronized, and if the write falls exactly between the two SOFs, **the left and right updates are shifted by one frame** (tearing at the seam). The OVL0 and OVL1 register writes are within a few us of each other, so the probability is small. buntOS fixes the pink band on the real device with this method. If needed it can be reduced by writing when the FSM of OVL0 is WAIT_SOF (stage 3).
- **Initial state and exit**: the LK surface (surface 0, L0_ADDR = 0xfc16f000) is being displayed. The first copy goes to surface 1 (0xfd647000, which L1_ADDR already points to). At exit, return L0_ADDR to surface 0. Even if it is not returned, the run ends by WDT / PSCI and Android reinitializes the display (forgetting to restore does less harm than NONSEC_CON in the M4U option).
- **Whether surface 1 can really be used** [Unconfirmed, check in stage 0]:
  - Location: 0xfd647000 + 0x14aea00 (size of one surface, 21,667,840) = 0xfeb1.... It should be inside the vram of LK's `atag,videolfb` (LK has pointed L1_ADDR there: evidence of double allocation).
  - Log in stage 0 whether the **length** of the provider's `mapDeviceMemoryWithIndex(0)` is at least 2 surfaces. If not, add another `ml_io_map` for surface 1 (NativeLegacyDisplay already opens the MMIO with `ml_io_map`).
- **Ownership by the secure world (TEE/hypervisor)**: UEFI's PlatformSec rewrites the OVL `L0_CON` and `SRC_CON` at a stage before XNU, and the display stays normal (`docs/uefi-first-menu-tb375fc-2026-11-28.log:12-16`). In v49 the reads of OVL0/1 also go through. These 2 points confirm that **the OVL layer registers can be written from the NS side**. Whether the written values get reverted will be checked in stage 2 (confirm by reading back).

## 4. Staged plan

### Stage 0 (reads only; add to v50 if possible, about 30 lines)
- The physical range and length of the scanout provider (`mapping->getLength()`, PA). Read the first and last few words of surface 1 and check whether `0xfd647000` to +21.7 MB is in the same map.
- Poll `FLOW_CTRL_DBG` of OVL0/1 every 200 ms to get the ratio of states (IDLE / WAIT_SOF / other) and the WAIT_SOF period (= frame period). This gives an estimate of the flip wait time.
- Check with the K-fb thumbnail whether surface 1 holds something LK made (logo, black).

### Stage 1 (safe experiment, no code): enable the existing GPU hand-off once
- Add `sheng-fb-gpu=1` to the boot-arg (a new menu item `m8gp`; the rest stays as m8g. **A payload-only change** that does not touch the boot chain).
- What to do: 300 s, ends automatically. Collect the K-fb / K-disp / `gop:` logs. Look at the picture through thumbnails (`tools/fbshot.py`, synthetic swipe from `htsyn`).
- Safety measures (already in the current code):
  - If the offer is declined or the copy fails, the display driver falls back to the CPU copy (`native_legacy_gpu_offer` returns 0, `native_legacy_gpu_complete(status != 0)`).
  - If the presenter dies, it returns to the CPU through `abandonSwap`.
  - Even if the GPU hangs, the run ends by the STOP time / WDT. The only recovery entry is the restore of Android (no chained writes).
  - The GPU writes only to the LK buffer (the scanout BO). The GPU MMU cannot reach other physical memory.
- Judgment:
  | What to look at | Expected | If it deviates |
  |---|---|---|
  | `gop: scanout mapped`, `gop: ... GPU wait` | Appear. GPU wait is a few to 10 ms | "not mappable", "no GPU buffer" -> stage 1b |
  | P->C of K-dtr (or the copy interval) | 34 ms -> ~10 ms | If slower, look at the breakdown of `import` / `encode` / `commit` to see which part is heavy |
  | Picture in the thumbnail | Same as with the CPU copy | Stale picture or stripes -> fence and cache (section 2) |
  | `failed` counter | 0 | Bus error / MPU -> the premise of option D collapses. Stop here and go to the M4U option |
- Tearing remains at this stage (direct writes). The purpose is **that the GPU can write to the LK physical pages**, **the time per frame**, and **the correctness of the picture**.

### Stage 1b (only when needed): physical-range BO
- The `boCreatePhys` of section 1. About 50 lines in Mali.cpp. On the plugin side the BO is `MALI_VM_BIND`-ed (UNCACHED) and passed to Vulkan (instead of a host pointer) = a user-side change is also needed [scale depends on the result of stage 1].

### Stage 2: double buffering + flip of the 2 OVLs (about 200 lines)
- Show 2 surfaces' worth with `MALI_MAP_SCANOUT`. Add "destination surface (0 or 1)" to `NGPSwap` (`reserved` is used for the cache ID, so add a separate field; update the `static_assert` size. Do `mali_gop_swap` in Mali and `mali_gop_swap` in the plugin at the same time).
- The presenter (kernel) chooses the "surface not displayed" and puts it in the return of `MALI_GOP_WAIT`. The plugin blits at that offset.
- On COMPLETE (status 0), run steps 2 and 3 of section 3, then `native_legacy_gpu_complete` (retire). Once the copy has finished, the source-side surface is no longer read, so **it may retire without waiting for the flip to latch** (waiting is needed only "before the next copy writes to the same surface").
- If the latch cannot be confirmed within 40 ms, skip a frame (do not write to the old surface) instead of sending the next copy to the CPU copy (existing path).
- Fix one line so that ml_phys_read in K-fb reads "the surface currently displayed".
- At exit return L0_ADDR to surface 0 (in `stop` / `free`).

### Stage 3: finishing (if needed)
- Reduce the tearing at the seam (write after waiting for WAIT_SOF of OVL0).
- Put the fence (`mali_fence_take/done`) into `waitSwap` (if an ordering problem shows up in stage 1, bring this forward).
- Early retire: whether it can retire at the same time the GPU copy starts (needs a guarantee that the source surface is not rewritten) is deferred.

## 5. Outlook and risks
**Effect (expected)**
- Now: about 60 ms/frame (C->A about 25 ms + P->C about 34 ms).
- D: copy 34 ms -> GPU copy about 4 to 10 ms (43 MB read and write; a few ms on LPDDR5, plus Metal overhead [Estimate]) plus the removal of tearing. The cycle is 25 + 10 = about 35 ms (about 28 fps). If the client's drawing and the copy overlap, down to about 30 ms.
- The theoretical value of M4U (zero copy) is about 25 to 27 ms. The difference from D is 5 to 10 ms/frame (about 7 to 8 fps), and since **the client's 25 ms is the upper bound**, D captures most of the gain.
- Extra GPU load: +3 to 8 ms/frame [Estimate; measure with `GPU wait`]. The GPU is fixed at 820 MHz (OPP 36), and there is still headroom for the current composition [Estimate]. Copying with 2 surfaces adds only one DRAM round trip.

**Risks**
| Risk | Content | Countermeasure |
|---|---|---|
| EMI MPU / bus error | The write from the GPU to the LK region is rejected (section 1) | Known at the first copy of stage 1. The run ends by WDT. If it fails, go to the M4U option (which uses a master on the display side, unrelated to the GPU, so this item is a risk specific to D) |
| Picture black / broken | Wrong address on flip, or surface 1 is out of range | Confirm the range in stage 0. `L0_ADDR` takes only 2 fixed values (surface 0 / surface 1). The run ends at the time limit and finally returns to surface 0 |
| Pinning device memory | `newBufferWithBytesNoCopy` fails on the LK map, or the kernel hangs | Stage 1 falls back to the CPU on failure. If it hangs, it ends by WDT. Avoid with the physical BO of 1b |
| Ordering (fence) | The copy reads before backboardd's GPU drawing has finished | Section 2. Check `pending 0` in K-disp; use the fence if needed |
| One-frame shift at the seam | The SOFs of the 2 OVLs are asynchronous | Acceptable (better than now). Mitigated in stage 3 |
| GPU stall / timeout | Shares the same queue as the GPU composition of m8g | The presenter uses a separate queue, but a GPU stall stops both. On timeout status = 2 (existing) -> falls back to the CPU copy |

## 6. Comparison of option D and the M4U option
| | Option D (GPU copy + flip) | M4U (zero copy) |
|---|---|---|
| New code | Stage 1: 0 lines. Stage 2: about 200 lines (OVL writes 60, presenter 60, ABI 30, diagnostics 50). Adding 1b, under 300 lines | 800 to 1,200 lines (IOMMU initialization, v7s page table, larb, SMC, flip) |
| Port source | Already implemented (presenter, plugin) + buntOS 0197 (OVL) | buntOS 0211 to 0216 (IOMMU), mtk_iommu, mtk-smi. Porting is possible, but **the hypervisor's shadow table (SMC 0xbb00ffa7) is unverified** |
| Unknowns | 1: whether the GPU can write to the LK region (found in stage 1) | Many: which IOMMU larb20 belongs to, whether the SMC passes from EL1, precedent of the screen breaking at initialization during boot, the MMU bit of the larb, whether the OVL can read by IOVA |
| Safety | Even on failure only the picture breaks. Does not touch the bus-master settings of the display | Changes the display larb / IOMMU, so failure gives a fully black screen. Forgetting to restore does harm. Close to the boot chain, so review comes first |
| Until the first numbers | **1 run on the device** (payload only) | Diagnostic build (stage 1) + initialization (stage 2) + identity test (stage 3). Several builds |
| Speed | About 30 ms/frame (about 30 fps) expected | About 25 ms/frame. Small difference from D |
| Screen tearing | Removed (stage 2) | Removed |

**Recommendation: do D first.** The order is stage 0 (add diagnostics to v50 if possible) -> stage 1 (the existing GPU hand-off once) -> look at the result and go to 1b / 2. Start M4U only if stage 1 of D shows that "the GPU cannot write to the LK region" or "the GPU copy exceeds 20 ms". If the gain of M4U (5 to 10 ms) is needed after D, add it then.

## 7. Decisions needed
1. May stage 1 (running the new menu item m8gp with `sheng-fb-gpu=1` once) go into the next build? It is a payload-only change with no new kernel code.
2. Is there room to add the stage 0 diagnostics (reads only, about 30 lines) to v50? (Another agent is building v50, so it was not touched here.)
