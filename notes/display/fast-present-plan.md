# Plan to speed up display (eliminate or speed up the full-frame CPU copy)

2026-12-02. Research and planning only; no code was changed. The real device was not touched.

## 1. What is happening now (v39 run 1, `logs/stage2b-v39-run1`)
- All display output goes through the **CPU copy path** of GopFramebuffer. The full 2944×1840 frame is copied once per swap.
- In K-dtr (the time series for the unlock interval), the flow of one frame was nearly constant.
  - From C (end of copy) to the next A (entry of validateSwap): **about 25 ms**. This is the client (backboardd) rendering, and includes waiting that happens before the validateSwap entry.
  - A→Q (transfer start): about 0.3 ms.
  - Q→P (the point where the CPU copy was chosen): about 0.01 ms.
  - P→C (end of copy): **about 34 ms**. Of this, the copy itself as measured by K-disp is 23.6 ms. The remaining ~10 ms is spent mapping the source surface cacheable and running `flush_dcache64` over the whole 21.7 MB (`NativeLegacyDisplay.cpp:679-683`).
  - Total about 60 ms ≒ 16 fps.
- **Rendering and copying are serialized.** In the CPU path, the swap is retired only after the copy finishes (`finishTransfer`, `NLD:732-736`). The client waits for the retire before drawing the next frame. Early retire (`sheng-early-retire`) exists only in the GPU path (`NLD:666-673`).
- **The destination is uncached.** `bootMapping` uses `kIOMapInhibitCache` (`NLD:893`), so every store is a write to the device. The copy loop is single-threaded scalar code (four 64-bit stores for 8 pixels, `NativeLegacyRequest.h:115-145`) and does not use NEON.
- **No vsync ticks arrive** (`arm 0 tick 0`). No vsync client registers at all (selector 72). The cause is `sheng-vsync=60`: `registerService` only publishes IOMFBDisplayRefresh when `hz>60` (`NLD:543`). As the code's own comment (int-209, `NLD:547`) says, the render server runs on its own 1/60 s timer. **This is not the cause of the ~60 ms.**

## 2. Options

### (i) Direct scanout (zero-copy flip)
**What it is**
- Show the surface the GPU drew directly on the panel.
- On every swap, rewrite the display controller's read start address to point at the surface.
- Wait for GPU completion before flipping.

**What EVB10 (RK3588) did** (`third_party/gpu-compare/UniXNU-evb10/package/Evb10Display/NativeLegacyDisplay.cpp:43-59, 130-226`, `package/LegacyDisplayProbe.cpp:681-815`)
- Made a VOP2 window (Esmart3) read the surface directly.
- Mapped the surface pages into the VOP-dedicated IOMMU (2 banks) as four 16 MiB slots. The procedure followed Linux `rk_iommu_enable`.
- Wrote `WIN_MST` = IOVA and `WIN_VIR` = stride, then `CFG_DONE`. Read back `WIN_MST`, and if it held the new IOVA, treated it as "latched" and retired.
- Fences are `mali_fence_take` / `mali_fence_done`. The pending sequence number of backboardd's Mali queue was recorded at validate time, and the flip was delayed until it finished (poll every 300 µs, 250 ms cap).
- These two functions are already in our own `package/Mali/Mali.cpp:2955-2985`.
- GopFramebuffer's existing direct scanout (`NLD:256-405`) is **dedicated to the Qualcomm SM8550 DPU** (MDP 0xae01000). It cannot be used on this board.

**MT6897 display path**
- OVL (4 layers) → RDMA etc. → DSC → DSI, **dual DSI, video mode** (NT36532, 2944×1840, `notes/agent-D.md` §6.1).
- The left half is `disp_ovl0@0x14402000` → DSI0; the right half is `disp1_ovl0@0x14602000` → DSI1.
- Current values (`docs/uefi-first-menu-tb375fc-2026-11-28.log:12-16`):
  - OVL0 `L0_ADDR` = 0xfc16f000, pitch 0x2e00
  - OVL1 `L0_ADDR` = 0xfc1706d4 (the right half of the same buffer)
  - **`L0_ADDR` is the physical address itself, so the display IOMMU (DISP_IOMMU 0x1e802000) appears to be in bypass.**
- UEFI uses the OVL/DSI configuration left by LK as is; it only turns off per-pixel alpha and sets DISP_MUTEX0 to RUN (`stage1d-out/fd/sources/PlatformSec.c:9-41`).

**Can it be rewritten safely from XNU?**
- The registers to write are `L0_ADDR` (+0xF40) and `L0_PITCH` (+0x044). For these alone there is a precedent in HakiOS on MT6833: `fb_flip` in `MiniIOMobileFramebuffer.cpp:507-560` rewrote OVL0 `L0_ADDR` between two buffers inside LK's reserved area.
- However, there are three problems.
  1. **Physically contiguous memory:** because the IOMMU is in bypass, the surface must be physically contiguous. backboardd's IOSurface (a GPU allocation) is not contiguous. Enabling M4U (MTK's IOMMU) for the display larb and building page tables is large and risky (on failure the screen stays black; the run ends by itself but the screen cannot be observed).
  2. **Two pipes at the same time:** the left and right `L0_ADDR` must be written aligned to the DISP_MUTEX frame boundary, or the halves will be out of step. How the OVL shadow registers take effect is unconfirmed.
  3. **Synchronization with the GPU:** `mali_fence_take` / `done` can be reused.
- As an intermediate plan, if LK's reserved area (the vram of atag,videolfb) holds two frames, a **double-buffered flip** is possible: the CPU (or GPU) writes to the back buffer, then `L0_ADDR` is switched. Tearing disappears, but the copy remains. The size of the vram is unconfirmed.

**Sources to reuse**
- Design: EVB10's VOP flip and fences
- Registers: the OVL flip in MT6833's `MiniIOMobileFramebuffer`
- Reference only: Linux `mtk_iommu` / `mediatek-drm` (GPL)

**Risk: high.** The amount of work is also large, and if M4U is required it becomes a new driver (requires DRIVER_POLICY approval).

### (ii) Copy only the changed area (damage rect)
- `validateSwap` requires both rectangles (`kRequestRect0/1`) to be the whole screen, and does not accept partial updates (`NLD:820-827`). The request carries no "changed area" information.
- Differential copy against the previous screen (`sheng-fb-diff=1`, per 64 B block, compared with a cached shadow) already exists. But it reads the entire source every time, so it does not get faster, and it was also related to the lock screen stall (int-005) (`NLD:711-715`).
- The unlock animation changes almost the whole screen.
- **Effect: small. Risk: medium.** Not recommended.

### (iii) Copy faster with NEON and multiple cores, and make the destination write-combining
1. **Make the destination write-combining (Normal-NC).** Replace `kIOMapInhibitCache` with `kIOMapWriteCombineCache`. Stores to the uncached device get combined into bursts. HakiOS on MT6833 also mapped the framebuffer with `ml_io_map_wcomb`. It is expected to help the most, and the change is small (one place in the board copy, plus a `dsb` after the copy).
2. **NEON** copy (`ldp/stp q`, 64 B at a time).
3. **Split across multiple cores:** divide the rows into 4–8 bands, copy them simultaneously with one thread per core, and wait for all to finish. The precedent is `fb_threads=N` in MT6833 (`MiniIOMobileFramebuffer.cpp:217-221, 842, 934`). Eight cores are running now.
4. **Early retire in the CPU path** (optional, later): retire once the copy has started, so the client's next rendering overlaps the copy. This requires confirming that the source surface is not redrawn during the copy (the GPU path has this reasoning, `NLD:664-673`).

- Expected: copy (P→C) 34 ms → a few ms. One frame ≈ 25 ms (client) + a few ms ≈ around 30 ms (about 30 fps). With early retire included, the client's ~25 ms is the upper bound.
- **Sources to reuse:** the wcomb map and `fb_threads` from MT6833 HakiOS (`third_party/hakios/Hackios-mt6833-port`). The license follows its NOTICE. The NEON copy would be a short piece of our own code.
- **Risk: low to medium.** The display mechanism is unchanged; only the contents of the copy change. With WC, the order between the K-fb thumbnail (`ml_phys_read`) and the copy can be protected with `dsb`.

### (iv) Why no vsync ticks arrive
- As above, with `sheng-vsync=60` IOMFBDisplayRefresh is not published, so no vsync client registers. As a result armVsync never arms.
- With 61 or higher it should register, but in int-209 frames arrived every 16.7 ms even without registration. **It is not the cause of the current 60 ms, and fixing it will not make things faster.**
- It will be handled again when direct scanout returns the "latched = displayed" time to the client.
- Whether the offset `kLegacyVsyncClients=5592` is correct for this family's build cannot be confirmed from source alone.

## 3. Recommendation
**Do (iii) first, in v41.** Three things: make the destination write-combining, NEON copy, and splitting across 4–8 cores (introduced in this order). It is closed within the board copy of GopFramebuffer and does not change the display mechanism. K-disp / K-dtr can directly measure how P→C and C→A change.

Direct scanout (i) will be investigated separately as the next stage. Three things to investigate:
- The size of LK's vram (whether a double-buffered flip is possible)
- How the OVL shadow and DISP_MUTEX take effect
- Whether M4U is needed

If M4U is needed, proceed only after getting approval as a new driver.

## 4. Unconfirmed
- The size of LK's `atag,videolfb` vram (whether a second frame fits in the reserved area)
- The MT6897 OVL shadow registers, and how DISP_MUTEX applies them at SOF
- The effect on other readers (`PE_current_console`, boot-time drawing) of a framebuffer mapped write-combining
- The offset of `kLegacyVsyncClients`
