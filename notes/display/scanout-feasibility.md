# Feasibility of direct scanout (pointing the OVL L0_ADDR at the GPU surface) (MT6897, short version)

2026-12-02. Research only; no code was changed.
What v46f showed: even with WC + NEON, the CPU copy takes 32 ms and is no faster. The bottleneck is reading on the source side, or memory bandwidth. Unless the copy itself is eliminated, the frame time stays at about 55 ms.

## What to do
- Send the surface the GPU drew straight to the panel. On every swap, rewrite the read start address of OVL layer 0 to point at that surface.
  - The left half is L0_ADDR (+0xF40) of `disp_ovl0@0x14402000`, which outputs to DSI0.
  - The right half is L0_ADDR of `disp1_ovl0@0x14602000`, which outputs to DSI1.
  - The pitch (+0x044) is also written.
- The current L0_ADDR is a plain physical address (0xfc16f000). The display IOMMU (M4U) is not in use; it appears to be bypassed.

## What is needed (reuse sources)
| Part | Content | Reuse source | Approval |
|---|---|---|---|
| Flip | Write L0_ADDR and pitch; apply at DISP_MUTEX boundaries | `fb_flip` in `MiniIOMobileFramebuffer.cpp` of the MT6833 HakiOS (precedent for rewriting L0_ADDR). Registers from mediatek-drm (GPL, read only) | Small own code. It changes the display path, so a safety review is needed |
| Latch check | Read back the written value, or wait for vsync | VOP flip on EVB10 (RK3588) (read back `WIN_MST` to retire) | — |
| GPU synchronization | Flip only after drawing has finished | `mali_fence_take` / `mali_fence_done` (already in `package/Mali/Mali.cpp`). The method used on EVB10 | — |
| **Physically contiguous memory** (option A) | Because the IOMMU is bypassed, the surface must be physically contiguous. The IOSurface in backboardd is not contiguous (this can be confirmed from the segments of `native_legacy_surfaces`) | There is no mechanism yet to allocate a contiguous region and use it as the backing of an IOSurface | **Large**: it would change how IOSurface allocates |
| **M4U** (option B) | Enable the IOMMU for the display larb and build a page table that lists the surface's pages | Linux `mtk_iommu` (GPL, read only), the rk_iommu procedure on EVB10 | **New driver**: approval under DRIVER_POLICY is required. On failure the screen stays black (the run ends by itself) |
| Intermediate option (option C) | If the LK reserved region (the vram of atag,videolfb) has room for 2 buffers, a double-buffer flip is possible. The copy remains, but tearing goes away | `fb_flip` of MT6833 (2nd buffer of the vram) | The size of the vram is not yet confirmed |

## What to check next (only needs reads on the device)
- The size of the LK vram (atag,videolfb).
- The number of physical segments of the backboardd surface (`native_legacy_surfaces[3]`). If there is just 1, option A becomes much easier.
- How the OVL shadow registers and DISP_MUTEX are applied at SOF.

## Outlook
- Option B (M4U) is the main candidate. But since it is a new driver, it needs approval and staged testing (first only reads, then a single flip).
- If the surface happens to be contiguous, option A can be tried without M4U.
