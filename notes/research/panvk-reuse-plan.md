# PanVK reuse plan: reducing the roughly 13 GPU-ms per home-screen frame (2026-12-03, read-only)

What was examined (all read-only; nothing was built and the real device was not touched):
- zenithblue-oss/panvk-kbase-android (`git clone --depth 1` into a temporary directory; no scripts were run, only the documents and patch bodies were read; treated as data). README, docs/PERF-PROGRESS.md, docs/PERF-OPTIMIZATION-PLAN.md, docs/universal/README.md, docs/RUNTIME-FEATURES.md, and all patch headings under patches/csf-v11.
- Collabora "Re-thinking framebuffers in PanVK" (2026-03-23) and "PanVK now uses AFBC by default".
- Our Mesa: `/root/stage2/gpu-user/mesa-src-patched` (VERSION 26.3.1, with HakiOS patches 0001-0013 applied). metal2vulkan: `/root/stage2/gpu-user/metal2vulkan`. Plugin: `/root/stage2/gpu-user/MaliMetal/metal-plugin/NativeMaliMetalPlugin.mm`.

## 0. Conclusions first

1. **Most of zenithblue's results do not affect the home-screen frame cost.** Their performance work is mostly aimed at DXVK/Wine (BC decompression, geometry/tessellation emulation, CPU-side waits on the tiler heap, submit threads). The only new things that could be added on the fragment side (tiles, loads, blending, AFBC) are patch 061 (INTERSECT preload for ZS) and 019 (CRC bug fix). Neither looks likely to help our home screen.
2. **Collabora's framebuffer rework and AFBC-by-default are already in our 26.3.1** (`lib/pan_fb.c`, render_area/tiling_area in `pan_fb_layout`, `PANVK_DEBUG=noafbc` and `wsi_no_afbc`). We do not disable them with our own environment variables either.
3. **The real target is outside PanVK.** The screen-sized surfaces are **LINEAR images** made by wrapping an IOSurface (host pages) with `VK_EXT_external_memory_host`, so they get neither AFBC nor CRC. Every pass reads and writes a linear surface made of scattered 4 KiB pages. This is a problem specific to us; neither zenithblue nor Collabora has it.
4. GPU_ID is `0xb8a31030` (arch 11). **Ours is also v11, the same ID as their G615 MC6.** The note "MC5 is v10" is wrong (`PAN_PROD_ID(11,8,3)`, model name G615).

## 1. zenithblue-oss/panvk-kbase-android: list of G615/CSF performance changes

- Base: Mesa 26.3.0-devel (git-795ca7ff3e). Patches are `patches/csf-v11/NNN-*.patch` (NNN is the reference number). Performance records are in docs/PERF-PROGRESS.md, the candidate table in docs/PERF-OPTIMIZATION-PLAN.md.
- Note: "Tested GPU" in the patch headings is G615 MC6 (Poco X6 Pro, `0xb8a31030`). Patches taken from upstream Mesa commits have the hash in the heading.

| Category | Patch / reference | Content | Our 26.3.1 | Relevance to home screen |
|---|---|---|---|---|
| AFBC | csf-v11/030 (upstream 6c89f9d2b7e), 033 (upstream 50bda0b8978), 029-037 | AFBC X-component formats, WSI images in AFBC by default, modifier capability queries, image_compression_control | Present (26.3 mainline feature; `pan_mod.c`, `panvk_image.c`) | Low (surfaces that are not WSI are out of scope) |
| CRC | csf-v11/019 | Also disable CRC on the initial load for CLEAR/DONT_CARE (bug on G615 where IDVS CASE 2 and later read 0; disappears with `PANVK_DEBUG=no_crc`) | **Not present** (`invalidate_initial_attachment_crcs` handles only PREINITIALIZED; csf/panvk_vX_cmd_draw.c:3822) | Low. CRC is almost never enabled for us (see (b) below). But it is a candidate cause of the "reads black" bug on a surface where it does become enabled |
| CRC | csf-v11/038 | In CRC initialization, `os_munmap` breaks kbase's GPU mapping (kbase-specific) | Not needed (panthor-style kmod; ours is our own CSF driver) | None |
| preload | csf-v11/061 (`PANVK_ZS_PRELOAD_ALWAYS`) | Changes v11 ZS preload from EARLY_ZS_ALWAYS to INTERSECT. Uses the ALWAYS variants only when always_load | **Not present** (frame_shaders.c:824 fixes `PAN_ARCH >= 9` to EARLY_ZS_ALWAYS) | Low (CA passes are almost color-only; few passes LOAD depth) |
| FPK / depth bounds | csf-v11/116, 092, 194 | Keep FPK and early-ZS in the FS emulation of depth bounds | Not applicable (depthBounds is not used) | None |
| FPK | docs PERF plan 0149 (`PANVK_LOGICOP_FPK`) | Keep FPK for logic ops that do not read the destination | Not applicable (logic ops are not used) | None |
| blend | csf-v11/188 | Set `maxFragmentDualSrcAttachments` to 1 | Not applicable | None |
| blend | PERF plan "Blend shader fallbacks" | **Not started** ("first count the draws using blend shaders"). They have no prior implementation either | - | The counting work is useful (4 (d)) |
| tiler/heap | csf-v11/043, 098, 102, 104, 107, 192, 224 | Update the kbase heap without stalling the GPU, create the next heap on a separate thread, move disposal to a separate thread, smaller heaps | Out of scope. Ours is our own CSF driver, and heap handling differs (on the XNU side, not Mesa's `panvk_vX_gpu_queue.c`) | To check: whether our driver is in the form where the CPU waits on heap updates every frame. It is not about GPU time (13 ms) |
| scheduling | csf-v11/103 (GPU-side wait on a semaphore of the same queue), 059 | Stop waiting on the CPU | Not applicable (metal2vulkan builds its own submit) | CPU side |
| compiler | csf-v11/152-154, 160-164 (register allocation, spill, skipping needless NIR repeats) | Shorter shader compile time (host time). Output is identical | Not present | No effect on run time. Compile time only (first pipeline creation) |
| compiler | csf-v11/170 | Shader disk cache on by default on Android | Not applicable | Startup only |
| memory | csf-v11/205, 220, 221, 226, 227, 230 | Lazy arena allocation, smaller command pools | Not applicable | None |
| BC/ASTC decompression | csf-v11/022, 039, 040, 150, 151, 180, 185, 197-218 | BC decompression for DXVK | Not applicable | None |
| GS/tessellation/XFB | csf-v11/042-048, 065-066, 094, 096 and many more | Emulation on compute shaders | Not applicable | None |
| measurement | csf-v11/233 (`PANVK_FPS_LOG`), `PANVK_GPU_STATS` in docs, `PANVK_DEBUG=mem` | fps / load output | Not applicable | For reference |

The measurements shown in their PERF-PROGRESS (-18 % and so on) are PanProbe total times, all for DXVK loads. It states that fragment-bound scenes (PanPlay) barely moved ("PanPlay: within noise ...").

## 2. The two Collabora articles

- **Re-thinking framebuffers in PanVK** (Mesa MR !39759, 2026-03-23):
  - `pan_fb_layout` separated the "tiling area" from the "render area". Previously, if the render area was not aligned to tiles, the whole area was LOADed and then cleared in a shader (a wasted LOAD). Now only the border is LOADed and the inside is cleared.
  - A clear can be done as a direct clear of tile memory, without LOAD.
  - load/store/resolve can be directed to separate views. Incremental rendering (spill) when memory is exceeded.
  - The numbers (MediaTek Chromebook, MSAA) are mainly about MSAA LOAD/resolve and do not affect the non-MSAA home screen.
- **PanVK now uses AFBC by default** (Mesa 25.3): AFBC by default. Disabled with `PANVK_DEBUG=noafbc`. The article does not list exclusion conditions (the conditions are organized from the code in 4 (a)).

## 3. Comparison with our Mesa 26.3.1

| Item | Our state | Evidence (relative path in `mesa-src-patched`) |
|---|---|---|
| Collabora's framebuffer rework | **Present** | `src/panfrost/lib/pan_fb.c`, `pan_fb.h` (`render_area_px`, `tiling_area_px`, `spill`, `border_load`) |
| AFBC by default | **Present** | `src/panfrost/vulkan/panvk_image.c:182`, `panvk_physical_device.c:1656`, `lib/pan_format.h:26` (`PAN_SUPPORTED_MODIFIERS`) |
| `noafbc`/`no_crc`/`wsi_no_afbc` | Present | `panvk_instance.c:42,50,56` |
| Whether we disable them | **We do not disable them** | The plugin sets `PANVK_DEBUG` only when the boot-arg `mali-panvk-debug=…` is present (NativeMaliMetalPlugin.mm:659-662). No usage example in notes or scripts. `PAN_MESA_DEBUG`/`nocrc` are never set (`noafbc`/`nocrc` exist in the source only in the form `no_crc`) |
| FPK relaxation (can kill even with unwritten attachments) | Present (on by default) | `mesa-patches-26.3/0011-…` (`PANVK_FPK=bound` for the old rule). Their docs have no description of the same idea. Verified only on G610. Not verified on G615 |
| Treat a write-mask-only RT as "not written" | Present | `0008-panvk-masked-rt-not-written` |
| color preload mode | INTERSECT (only tiles that were passed). `load.always` only for CLEAR | `panvk_vX_cmd_frame_shaders.c:886`, `panvk_vX_cmd_draw.c:195` |
| `PANVK_PRELOAD_ALWAYS` (diagnostic) | Present (preloads all tiles when set) | `panvk_vX_cmd_frame_shaders.c:782`. Never set anywhere |

## 4. Answers to the individual questions

### (a) Is the render target AFBC or linear?
**What can be determined from the code**:
- The image modifier is chosen in 2 stages by `panvk_image_get_mod_from_list`. First only the "optimal" ones, then "non-optimal" ones are also allowed. Conditions under which AFBC is not returned (`panvk_image.c`): `PANVK_DEBUG=noafbc`, compression disabled by request, **STORAGE or HOST_TRANSFER usage**, tiling LINEAR or 1D, YUV multi-plane, ZS interleave (when `separateDepthStencilLayouts` is enabled). **MUTABLE_FORMAT does not prevent AFBC on v8 and later** (the restriction is arch <= 7).
- For an RT, AFBC becomes "optimal" under the SPARSE condition (`pan_mod.c:pan_mod_afbc_test_props`). For formats that can use YTR (RGBA8/BGRA8), 16x16, SC, TILED, SPARSE, YTR is chosen first. Small surfaces (width or height less than half a tile) are "non-optimal" and go to U-interleaved.
- **Surfaces from IOSurface/host are always LINEAR.** Patch 0009 (`host-allocation-external-image`) states that an external image tied to host pages is "linear 2D only". metal2vulkan also builds images over IOSurface/host `buffer` as a "linear image over the buffer's bytes" (`linear_attachment.rs`, the `tiling != OPTIMAL` check in `texture/wrapped.rs:404`). A PanVK LINEAR image uses neither AFBC nor CRC (CRC applies to linear only for WSI; `panvk_image.c:405-`).
- Non-host Metal textures (private surfaces) are OPTIMAL. However, **if the metal2vulkan plan adds STORAGE, AFBC is dropped**. If the Metal usage is `Unknown`, it is treated as ShaderRead|ShaderWrite|RenderTarget|PixelFormatView (`texture_descriptor.rs:160`), and ShaderWrite → STORAGE. A color texture with `allowGPUOptimizedContents=false` is treated as PixelFormatView (MUTABLE_FORMAT).
- The plan for RGBA8/BGRA8 adds MUTABLE_FORMAT with a format list that includes the sRGB twin (the top of `image_plan.rs`, tests near `image_plan.rs:1170`). This does not prevent AFBC, but **CRC is dropped** (`panvk_should_checksum` is false for MUTABLE_FORMAT).

**About CA's intermediate surfaces (estimate)**: from "screen-sized offscreen surfaces, buffers 22.6-23.6 MB" in `home-frame-work.md` and "screen-sized surfaces are host BOs (IOSurface user pages), scattered in 4 KiB pieces" in §29 of `frame-24ms-analysis.md`, **the intermediate surfaces CA allocates as IOSurface are likely LINEAR (host pages)**. However, these two points are estimates from dimensions in the logs, and the modifier/usage at image creation is **recorded nowhere** (unconfirmed). Confirming it only needs one line logging usage, flags, and modifier at image creation (build only; the "next step" in 4).

### (b) Is CRC (transaction elimination) enabled?
- PanVK has it (`panvk_image.c:380-`, `should_checksum`). But the conditions are strict: arch >= 10, 2D, 1 layer, COLOR_ATTACHMENT, no MUTABLE_FORMAT, no STORAGE/HOST_TRANSFER, 4 bytes per pixel or less, and "linear only for WSI".
- The CRC region is attached to U-interleaved/linear layers (`pan_layout.c:48,132`). AFBC layers do not have it. **A surface that can choose AFBC has no CRC.**
- Our RTs: IOSurface-derived ones are LINEAR non-WSI (no CRC); private ones are AFBC (no CRC) or MUTABLE_FORMAT (no CRC). We conclude that **in effect CRC is not enabled for any RT**. This is by design, not a bug. Even if enabled, all it gives is "do not write when the tile is unchanged", which barely helps CA's screen that is redrawn every frame. It can be treated as **out of scope**.

### (c) Does PanVK do unnecessary preloads?
- **color is INTERSECT**: only tiles that were passed are loaded (`panvk_vX_cmd_frame_shaders.c:886`). `load.always` is set only when `loadOp == CLEAR` (`panvk_vX_cmd_draw.c:195`). DONT_CARE means no load.
- **Dangerous corner**: the combination `loadOp = DONT_CARE` and `storeOp = NONE` is forced to an IMAGE load (`panvk_vX_cmd_draw.c:44`). metal2vulkan **emits neither** `STORE_OP_NONE` nor `LOAD_OP_NONE` (only STORE and DONT_CARE; `render_target.rs:313-440`), so this corner is not hit.
- However, metal2vulkan turns some cases into "STORE": a `DontCare` store becomes **STORE** unless the driver has a fact such as "same answer as Metal" (`DriverFact::DontCareStoreIsMetals` and so on) (`render_target.rs:360-`). It is unconfirmed whether PanVK's driver facts include this. If not, it may be **writing back all intermediate results that could be discarded** (the same suspicion as "STORE of intermediate results" in §3 of `home-frame-work.md`).
- With multiple passes, the second and later instances are always LOAD (`load_at`). If CA's structure splits one Metal pass into several, those are read by PanVK's preload (INTERSECT).
- Therefore **nothing extra was found in PanVK's preload**. What to check is, on the metal2vulkan side, "the surfaces whose store is turned into STORE" (the fact above) and the read/write volume of LINEAR surfaces.

### (d) Which blends become blend shaders (`panvk_vX_blend.c:210-`, `lib/pan_blend.c:30-`)
Those that can be done in fixed function: ADD/SUBTRACT/REVERSE_SUBTRACT where the src and dst factors are "the same (inverted is treated as the same)" or either is ZERO/ONE. That is:
- Premultiplied source-over (ONE, ONE_MINUS_SRC_ALPHA): **FF**.
- Normal source-over (SRC_ALPHA, ONE_MINUS_SRC_ALPHA): **FF**.
- Additive (ONE, ONE), (SRC_ALPHA, ONE): **FF**.

Those that become blend shaders:
- Logic ops enabled, alphaToOne, MIN/MAX.
- SRC_ALPHA_SATURATE, SRC1_* (dual source).
- src and dst factors that differ and neither is ZERO/ONE (for example SRC_ALPHA with INV_SRC_COLOR, DST_ALPHA with INV_SRC_ALPHA). DST_COLOR x SRC_COLOR is FF only on v7 and later.
- **Floating-point RTs (RGBA16F and so on)**: FF factors are limited to ZERO/ONE/SRC_ALPHA/INV_SRC_ALPHA (anything else is a blend shader).
- Formats that cannot be HW-blended.
- Blend constants that differ per RT, or color-component constants that are not uniform.
- A blend shader that reads the destination sets `any_dest_read` and **turns FPK off**.

Whether metal2vulkan emits `source-over` through a blend shader (the suspicion in `gpu-pass-floor.md`) should be **FF** according to this table. However, the blend factor pairs are decided by metal2vulkan, so it cannot be confirmed until the actual pairs are counted per draw.

### (e) GPU_ID and arch
- Real device: `GPU_ID 0xb8a31030` (`notes/display/gpu-pass-floor.md:6`; the `gpu-test` log shows the same value). This is `PAN_PROD_ID(11, 8, 3)` = G615 (`model/pan_model.c:116`, tile buffer 32768/16384). It is the **same ID** as their G615 MC6 (the core count does not affect the ID).
- So it is **v11**. The build goes through the `PAN_ARCH == 11` branches (such as `separated_dependency_tracking` at `csf/panvk_vX_cmd_draw.c:2317`).
- Remaining check: CORE_FEATURES pointed out in `mesa-26.3-rebase.md:93` (if it is not 4, "Unknown gpu_id"). The gpu-test from v27 onward passes, so normally this is not a problem.

## 5. Order of value for implementation (port/patch proposals)

"Effect" is the expectation against the home screen (about 13 GPU-ms per frame). **Where the basis for an estimate is weak, that is stated.**

| Rank | Change | Source | Effect (expected) | Effort |
|---|---|---|---|---|
| 1 | **Log usage/flags/modifier once per image creation** (one mesa_logi line in PanVK's `panvk_image_init_layouts`, or a log on the plugin side). This settles (a) | Original | Decision input. Without it, 2-4 are guesswork | Small (build only, one device run) |
| 2 | **Keep intermediate surfaces as OPTIMAL (AFBC) images instead of IOSurface host pages.** Only intermediate surfaces the CPU does not touch. Keep LINEAR only for the final scanout surface (or place them beforehand in a 2 MiB contiguous BO) | Original + Mesa AFBC (`pan_mod.c`). The TLB hypothesis in `frame-24ms-analysis.md` §29 | The **largest** expectation. Screen-sized surfaces that are LINEAR and scattered in 4 KiB pieces are read and written every pass (2.4-2.9 ms/Mpx, proportional to area = moves with neither clock nor DRAM). AFBC can cut bandwidth by 30-60 % for 32bpp UI (Arm's nominal figure, not measured here). The upper bound is measured by the A/B in 1 below | Large (detecting CPU reads is needed to preserve IOSurface semantics). **First measure the upper bound with the A/B in §29 of 2 MiB contiguous vs 4 KiB scattered (possible with gpu-test): small to medium** |
| 3 | Put `MetalColorWrites` into PanVK's driver facts and turn off the color-conversion rounding emulation (about 35 instructions per channel) | Original (`driver_facts.rs:403-407`). `home-frame-work.md` §3 | The most likely extra cost (0-50 %). Not about PanVK mainline, and not reuse but a way of "stopping waste". Confirm by A/B that Mali's UNORM conversion matches Metal | Small (payload only. A/B) |
| 4 | **Make the store for `DontCare` be DONT_CARE** (add the PanVK driver fact `DontCareStoreIsOneOfMetals`). Check whether write-back is running on surfaces that can be discarded (memoryless, no store needed) | Original (`render_target.rs:360-`). The "no store" section of the Collabora article | Medium. Write-back of intermediate surfaces is 21.7 MB per surface. If they stay LINEAR the effect is even larger (fewer writes to 4 KiB pages) | Small to medium (an A/B for equivalence with Metal is needed: check the meaning of `DontCareStoreIsMetals`) |
| 5 | Count blend-shader draws per pass (the same approach as PERF plan C10) | Their PERF-OPTIMIZATION-PLAN "Blend shader fallbacks" (not started), `panvk_vX_blend.c:210` | Decision input. Should be FF (4 (d)). If blend shaders do appear, FPK is also off, so it would be large | Small (add the blend kind to the `mpl=1` log) |
| 6 | Re-take the "per-pass log" and GPU timestamps (`home-frame-work.md` §5) | Original, `PANVK_FPS_LOG`/`MESA_GPU_TRACES` (already wired) | Decision input. Sets the priority of 2-5 | Small to medium |
| 7 | Port patch 061 (v11 ZS preload as INTERSECT) | zenithblue csf-v11/061 (8 lines in `panvk_vX_cmd_frame_shaders.c`). The heading of the source says "Purpose: TBD" | Low. CA passes do not LOAD depth. If a pass with depth exists, it only saves reading one surface | Minimal |
| 8 | Port patch 019 (disable CRC for CLEAR/DONT_CARE) | zenithblue csf-v11/019 | Correctness, not performance. If there is a surface where CRC actually becomes enabled (a non-MUTABLE private RT of 4 Bpp or less), it prevents the "0 after the first draw" bug | Minimal |
| 9 | Check that the FPK relaxation (0011) is correct on G615 (verified only on G610) | Original (an A/B with `PANVK_FPK=always` already exists) | Confirmation that there is no negative effect. If it is incorrect, the result is visible dropouts | Small |
| - | Not taken in: tiler heap updates (043/102/104/107/192/224), BC decompression, GS/tessellation, register allocation (152-164), semaphores, lazy memory allocation | zenithblue | Do not affect home-screen GPU time. For the tiler heap, only check that **our own CSF driver has no CPU waits** | - |

## 6. Cautions and unconfirmed items

- (a) to (e) above are **from reading source only**. There is no device log of image creation (usage, flags, modifier), so whether CA's intermediate surfaces are LINEAR or AFBC is an **estimate**.
- Their README and PERF-PROGRESS are mostly PanProbe/PanPlay numbers for DXVK. There are no measurements about **screen-sized fragment-bound** work on G615, and no numbers showing the effect of AFBC, CRC, or preload. We have to measure that ourselves.
- Their docs/RUNTIME-FEATURES.md is a feature table, not a list of environment variables. Environment variables (`no_crc`, `wsi_no_afbc`, `PANVK_LOGICOP_FPK`, and so on) are in docs/RUN-PC-GAMES-ON-MALI.md §6 and PERF-OPTIMIZATION-PLAN.
- Their patch headings (those with Purpose: TBD) have no statement of purpose.
- The policy is not to worry about licenses (memory). Their patches are LLM-generated (`Generated-by: LLM`) and the base commit differs, so porting means re-applying by hand.
