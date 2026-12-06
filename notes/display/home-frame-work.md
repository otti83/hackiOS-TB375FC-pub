# GPU work per home-screen frame: is Metal→Vulkan doing more than CoreAnimation intends? (read-only)

## 0. Caveat first: no log contains the per-pass (`pl:`) lines
- v57l had `mpl=1` (per-pass logging), but the window was only "+0.8 to +3.0 s of the first synthetic swipe (240 s)". v57l was frozen at that point, no render pass ran, and there were 0 `pl:` lines.
- v57q, v59, v61b, v64p and v70 have no `pl:` lines either (from v61b on, `mlogoff=7` removes the plugin's logging entirely).
- Therefore the "per-pass target size, load/store, draw count, blend" cannot be **confirmed directly**. What follows is inferred from the K-line ring (rp / dr / kpx / gpu), pipeline names in messages, and buffer-allocation logs.

## 1. Typical home-screen frame structure (inferred)
`kpx` in a K line is the sum of the target areas of all render passes in that frame (pixels>>10). One screen (2944×1840) is 5290 kpx.

| Frame | rp | dr | kpx (vs. screen) | gpu | per draw |
|---|---|---|---|---|---|
| Steady state after unlock | 1 | 37-47 | 5290 (1.00) | 10.6-13.3 ms | 0.29-0.32 ms |
| Page swipe (flat part) | 6 | 80-87 | 10612 (2.01) | 30-31 ms | 0.36-0.38 ms |
| Page swipe (heavy) | 8-9 | 92-93 | 16753-17605 (3.17-3.33) | 38.7-41.8 ms | 0.42-0.45 ms |
| Small passes (reference) | 3 | 17 | 10685 (2.02) | 6.0 ms | 0.35 ms |

- The kpx of the flat part (rp6) is 2.006 screens. **Two screen-sized passes (5290 × 2 = 10580), and the remaining 4 passes total 32 kpx** (0.6 % of a screen, almost a point).
  - rp8-9 (3.2-3.3 screens) is three screen-sized passes plus small passes.
- 7-8 new screen-sized surfaces are allocated per swipe (backboardd buffers of 22.6-23.6 MB; a screen-sized BGRA8 is 21.7 MB, close to that). So **during a page swipe there are 2-3 screen-sized offscreen surfaces, each with about 40 draws**.
- Pipelines in use (from message logs; state = vertex, fragment):
  - `fixed_vert_lph_spc / fixed_frag_lph_cph`: layer fill (the main one).
  - `downsample_blur_vert_lph / downsample_4_frag_lph`, `variable_blur_downsample_frag_lph`: shrink to a quarter.
  - `narrow_blur_11_frag_lph`, `narrow_blur_15_frag_lph`, `single_pass_blur_3_lph`: small blurs after shrinking.
  - `alpha_threshold_lph`, `luma_boost_lph`, `p3_clamp_lph`, `apply_apl_dimming_lph`: full-screen post-processing.
  - `path_blit_vert_lph / attachment_clear_frag_lph`: clears show up as "draws".

## 2. What 0.3-0.45 ms per draw means
- Bench (265 MHz): a full-surface (2.04 Mpx) source-over blend takes 0.55 ms = 3.7 Gpx/s. For a screen (5.42 Mpx) that is 1.46 ms.
- 30 ms in the flat part = about 20 screen blends. That is, **about 10 full-screen blends per screen-sized pass**.
- The real CA content should mainly be icons (about 120 px square), labels, the dock and widgets, i.e. one opaque wallpaper with a few full-screen translucent layers on top. 10 is a lot.
  - 80 draws in the flat part / 2 surfaces = 40 draws per surface. That implies an average draw area of 0.25 screen (1.4 Mpx), but an icon or label draw is under 0.01 screen.
  - Narrowing down: a few large draws exist and time is concentrated in them. Indeed, the same rp3 takes 6.0 ms with dr17 and 35.7 ms with dr28 (K58 and K63 of v57l); the difference of 11 draws is 30 ms. **A few heavy draws of 2-3 ms each** (a large blur, a full-screen post-process, a shader with an expensive conversion) are mixed in.
- **Conclusion: the GPU work per frame appears larger than what CA intends (about 10 screen blends × 2-3 surfaces). However, there is no evidence (per-pass logging) identifying which draw is heavy.**

## 3. Suspects, examined (with strength of evidence)
| Suspect | Verdict | Basis and estimated saving |
|---|---|---|
| Blur at full resolution | **Rejected (strong)** | The 4 blur passes total 32 kpx. They are small surfaces after shrinking by `downsample_4` / `narrow_blur`. The blur itself costs almost no pixels (the read source is one screen-sized texture). |
| Full-resolution LOAD (CLEAR / DONT_CARE would do) | **Leaning rejected (medium)** | The notice `degrade-dont-care-load-tiles` exists = Metal's DontCare load is mapped to Vulkan's `LOAD_OP_DONT_CARE`. Clears also appear as `attachment_clear_frag` draws. The saving is small (about 1-2 ms for one screen's write plus read). There is no per-pass load-op log, so this cannot be confirmed. |
| STORE of intermediate results (could be memoryless) | **Unknown, possible** | There are 2-3 screen-sized offscreen surfaces, 7-8 allocated per swipe (22-23 MB allocated and freed in several batches). Store = 21.7 MB written back. The bench's "empty pass 0.048 ms" and "constant full-surface fill 0.068 ms" are small, so **the write-back itself is cheap**. The saving lies more in the CPU cost of allocation and bind (about 86 ms per swipe) than in bandwidth. |
| Extra passes from encoder splitting | **Leaning rejected (medium)** | rp is 6.6, of which 2 are screen-sized and the rest are points. If splitting added screen-sized passes, they would be some of the 2-3. An empty pass is cheap at 0.048 ms. |
| MSAA resolve | **Not confirmed** | No mention of MSAA in the logs. The kpx being close to integer multiples of the screen (2.006, 3.17) is consistent with MSAA not being used. |
| Wallpaper cache miss (redrawn every frame) | **Unknown** | The wallpaper should be opaque, and a constant-color opaque fill costs 0.068 ms (eliminated by FPK). But reading one texture (21 MB) takes about 1-3 ms. Without the pl log this cannot be decided. The upper bound of the saving is 1-3 ms. |
| Full-screen post-processing runs every frame | **Suspicious (medium)** | `apply_apl_dimming` (APL = dims brightness by average picture level, for OLED/EDR), `p3_clamp` and `luma_boost` are built as pipelines. They read and write the full screen (K's `rp1 dr2 kpx5290` takes 4.4 ms = one full-screen copy). APL should be unnecessary on this LCD; if they run every frame, they cost 1.5-4.4 ms each. |
| **Color-conversion emulation in shaders** | **Strongest additional cost (needs A/B)** | Detailed below. |

### Color-conversion emulation in shaders (metal2vulkan `shader-color-conversion`)
- Log (v57l, v59): `the device's conversion of a float to the format of color attachment(s) [1] is not Metal's near a tie between two codes; the fragment function rounds each such channel to the code Metal stores before it writes it: about 35 more instructions per normalized or half-float channel, and about 70 and one read of a 4 KiB table per sRGB channel`.
- According to the test (color_writes.rs:894), **this rounding is inserted into every fragment function that writes a float4 to RGBA8Unorm** (everything except MoltenVK; only MoltenVK has the "same as Metal" profile of `MetalColorWrites`, driver_facts.rs:403-407). The notice is emitted only once per kind, so even if it appears only once in the log, it affects every write to the UI's BGRA8.
- About 140 extra instructions per pixel across 4 channels. CA's fill is a light shader of roughly 0.7 cycles by Mesa's estimate, so relatively this is an order of magnitude more.
- The bench's blend / fill (`benchb.frag` uses a constant color) can be folded at compile time so the conversion disappears, so it may be cheap unlike UI shaders. This is consistent with why the bench's 3.7 Gpx/s and the UI's "10 screen blends" disagree.
- If Mali's UNORM conversion matches Metal's rounding (or differs by less than the least significant bit), the emulation can be turned off. The visible difference is one code near a tie, practically invisible.

## 4. Estimated saving per fix (current clock = about 265 MHz. **Estimates**, not per-pass measurements)
| Fix | Expected saving | Confidence | Risk |
|---|---|---|---|
| Enable `MetalColorWrites` in the PanVK profile (turn off rounding emulation) | 0-50 % of 30 ms (0-15 ms). Large if UI shaders are ALU-bound. | Low to medium (needs A/B) | Low (a difference of one code near a tie) |
| Turn off post-processing passes (`apl_dimming`, `p3_clamp`, `luma_boost`) | 1.5-6 ms if they run every frame | Low | Medium (color appearance; low if disabled via a CA-side flag) |
| Eliminate wallpaper redraw | 1-3 ms | Low (no evidence the wallpaper is redrawn) | Medium |
| Reduce offscreen-surface store / allocation (memoryless equivalent) | A few ms GPU, about 86 ms CPU per swipe | Low to medium | Medium |
| Remove one screen-sized intermediate surface with Reduce Transparency (earlier analysis) | About 13-15 ms | Medium | Low (appearance changes) |

## 5. Next step (measure what is inside the passes)
1. **Re-capture per-pass logs**: align the `mpl=1` window ("+0.8 to +3.0 s of the synthetic swipe") to 160-165 s of the page swipe, and keep only the `pl:` lines of the plugin log. v57l froze and could not capture, and from v61b on `mlogoff=7` removed everything. This yields per-pass target size, load/store, draw count, blend and pipeline names (about one device run).
2. In the same run, replace the per-command-buffer GPU time (K line) with per-pass GPU timestamps (`vkCmdWriteTimestamp` before and after each pass). This identifies the heavy draw and pass.
3. A/B (build only, payload): enable `MetalColorWrites` for PanVK and see whether the K line's gpu (rp6 dr80, about 30 ms) moves. If it does, that is the cheapest large improvement.

---
# Addendum: actual per-pass log (v75b / v75cb, 820 MHz, 330 `pl:` lines)

## 6. load / store values are Metal values (not Vulkan numbers)
- The plugin's `pl:` lines print `c0.loadAction` and `c0.storeAction` **as raw Metal enum values** (the v57 patch's snprintf: `load%lu store%lu`; `f%lu` is `pixelFormat`).
  - `MTLLoadAction`: 0 = DontCare, **1 = Load**, **2 = Clear**.
  - `MTLStoreAction`: 0 = DontCare, **1 = Store**.
  - `f80` = `MTLPixelFormatBGRA8Unorm`. In `depth l9 s9` / `stencil l9 s9`, 9 means "no such attachment" (a mark on the log side).
- Therefore "load1 = CLEAR" in RESULT.md and in the request is a **mix-up**. Correctly:
  - The full-screen passes (pass1, pass6) are **load1 = Load (read in the previous contents)** and store1 = Store. They are not clears.
  - `load2` in small passes is **Clear**. `load1` in some small passes (192×64, 187×43, etc.) is Load.
- Breakdown of the 330 lines: load1 is 170-173, load2 is 157-160, all stores are store1 (DontCare stores are 0). Full-screen passes (2944×1840) are 107 lines, **all load1 / store1**.

## 7. Composition of one frame (command buffer): statistics
v75cb has 51 cbs and 330 passes (average 6.5 passes per cb). v75b (with rounding) has the same shape.
- Number of full-screen passes: 1 in 13 cbs, **2 in 28 cbs**, 3 in 2 cbs, **4 in 8 cbs**. Average 2.14 per cb.
- The area of small (non-full-screen) passes averages 0.16 screen per cb. Even all together they do not reach 20 % of a screen.
- Distribution of small pass sizes (v75cb): 192×64 (32), 187×43 (19), 64×35 / 64×33 (16 each), **1474×922 (16, half the screen resolution)**, 64×29 (12), 63×27 (8), ...
- Examples (v75cb):
  - cb372 (6 passes): p1 full-screen (from draw 0) → p2 192×64 → p3 64×33 (Clear) → p4 64×35 (Clear) → p5 192×64 → p6 full-screen (from draw 45).
  - cb404 (11 passes): p1 full-screen → p2-p5 (1474×922, 389×251, 391×253, 1474×922) → p6 full-screen → p7-p10 (187×43, 63×27, 64×29, 187×43) → p11 full-screen.
  - cb390 (15 passes): 4 full-screen (p1, p6, p10, p15) and 3 blur chains (186×202, 1215×760, 179×43).
  - There are also single-pass cbs (cb422, cb432, cb440, ...) (one full-screen pass).

## 8. (1) What are the 2 full-screen passes
- Shape: [full-screen pass A (Load)] → [blur chain: several downsample passes] → [full-screen pass B (Load)] → (if needed) [next chain] → [full-screen pass C (Load)].
- This structure reads as **the standard pass split for backdrop materials (blur of the dock and folders)**.
  - Draw what lies under the material → close the pass (Metal cannot read the target being drawn into as a texture within the same pass) → downsample and blur that result → open a new pass and **Load the same target and continue drawing** (overlay the blur result, draw the layers above it).
  - The full-screen passes are all Load because they "continue drawing from the previous contents". The Load of the first pass (pass1) is likely CA's incremental drawing that carries over the contents of the previous frame (or the previous swap).
  - The small Clear passes (load2) are the blur's intermediate surfaces (recreated each time).
- Same image or different images: **the log has no texture identifier, so this cannot be determined**. Circumstantial evidence:
  - p1 and p6 match in size, format and even load1 / store1. If they were different images, the Load target would have to be a surface that already holds content, and "continuation of the final surface" is the most natural reading.
  - On the other hand, backboardd holds two kinds of screen-sized surfaces: 21,667,840 B (= 2944×1840×4; the IOSurface host BO, refs 2-3) and surfaces of 22,596 / 23,400 / 23,576 KiB (7-8 allocated per swipe). The latter are Metal textures, not IOSurfaces, and may be intermediate surfaces (why the size is larger than 4 B per pixel is unknown).
  - Conclusion: **the possibility remains that p1 is an intermediate (a surface with only the background drawn) and p6 is the final surface**. To establish image identity, the texture handle and IOSurface ID must be added to the `pl:` lines.
- Whether pass6 (the last full-screen pass) is the final display surface: the last full-screen pass should be handed to the presenter. But the log has no surface identifier, so this cannot be confirmed either.

## 9. (2) CA's backdrop downscale factor: this path does not pin it to 1.0
- The pass size records Metal's `renderTargetWidth / Height` (the value CA itself decided) as is. We have not changed it.
- The scale factor appears in the pipeline names and pass sizes.
  - Small materials such as the dock: `downsample_4_frag_lph` (**a quarter**). After the 193×64 and 187×43 surfaces come 64×33 and 64×29 (further shrunken blur).
  - Large materials (folders, App Library, etc.): **1474×922 (1/2 of the screen)**, and from there 389×251 (about 1/7.5).
- In other words CA builds chains at 1/2 to 1/8 scale per material, and the blur itself covers only 0.16 screen of area. This is the same design as a real iPad. **The cause of the 2× inflation is not that we ignore the downscale**.
- The `CABackdropLayer` `scale` property cannot be confirmed directly in the log (private API; the result visible from pass names and sizes is as above).

## 10. Cost per full-screen pass (estimate)
- The target is a **LINEAR host BO** (IOSurface, with neither AFBC nor CRC; notes/research/panvk-reuse-plan.md). Therefore each full-screen pass does a Load of 21.7 MB read and a Store of 21.7 MB written every time.
- Measured guide: a blit (21.7 MB read + 21.7 MB write) takes about 2.9 ms = about 15 GB/s. A full-screen pass's load + store is the same amount, so **about 3 ms per pass (upper bound) to 1.5 ms (if the bandwidth doubles)**.
  - Average 2.14 per cb = **about 3.2-6.4 ms**. That is about 23-45 % of v75cb's hand→done median of 14.07 ms.
  - A cb with 4 full-screen passes (8 of 50 = 16 %) takes 6-12 ms.
- The bench's "empty pass 0.048 ms" is for the case where the unchanged tiles' writes could be skipped (CRC / transfer elision), which does not work for a LINEAR host BO. For this reason the bench value does not apply to the UI.
- Split of draws (cb453 example): pass1 has 23 draws, pass6 about 10 draws. The total number of draws in one cb is 40-93.

## 11. (3) Cheapest improvements (with evidence)
Reducing the number of full-screen passes is hard (the pass split comes from Metal's constraint of reading a backdrop as a texture, and is the same on a real device). **What can be reduced is the "load + store cost per pass"**.

1. **Change the full-screen render target from LINEAR to AFBC (the main candidate; medium cost).**
   - Make the screen-sized draw target a private AFBC image created by metal2vulkan, and finally decompress-copy it to the linear IOSurface / scanout buffer with the presenter's blit. The blit already exists today (3 ms, reading and writing 21.7 MB), so just switching it to read from AFBC adds no extra copy.
   - Expected effect: the load + store transfer volume drops 30-50 % for UI content (the wallpaper compresses poorly, but there are many blank and flat regions). 1-1.5 ms per full-screen pass, so with an average of 2.14 passes **about 2-3 ms (15-20 % of v75cb's 14 ms)**. If CRC works, writes of unchanged tiles can also be skipped.
   - Risk: if another process (such as SpringBoard snapshots) reads the IOSurface, AFBC cannot be read. A path is needed that limits AFBC to the display surface and decompresses when required.
2. **Make the Load of the first pass (pass1) DontCare (cheap but conditional).**
   - During a page swipe, where the entire screen is repainted every frame, reading the previous frame is wasted. Only when the first draw of pass1 is an opaque full-screen draw (the wallpaper) covering the whole screen.
   - Expected effect: about 1.5 ms per cb (the 21.7 MB read). However the Load of the second and later full-screen passes is required (to overlay the blur result).
   - Risk: the plugin must determine whether the first draw covers the whole surface, and getting it wrong corrupts the image.
3. **Add diagnostics first (logging only).** Cheapest, one device run.
   - Add to the `pl:` line the target's texture handle, IOSurface ID, whether it is AFBC (image modifier), and that pass's GPU time (start and end timestamps).
   - This settles (a) whether p1 and p6 are the same image, (b) the measured cost of one full-screen pass (the load + store part), and (c) which pass is heavy. This measurement replaces the estimates for 1 and 2 (2-3 ms and 1.5 ms above).

## 12. Summary
- The 2 full-screen passes are CA's incremental-drawing continuation with a pass split inserted for backdrop materials (blur). This split is the same on a real device.
- The blur downscale is set by CA (1/2 to 1/8); this path is not pinning it to 1.0 and doubling the work.
- The cost of the extra full-screen passes is not only the draws but the **load + store (about 43 MB)** to the LINEAR host BO. At 1.5-3 ms per pass and an average of 2 passes, it appears to take 3-6 ms of a 14 ms frame.
- Next step: add one run of diagnostics (surface identifiers and per-pass GPU time), then consider AFBC (about 2-3 ms) and DontCare for pass1 (about 1.5 ms, conditional).

---
# Addendum: v78 per-pass GPU time and draw list (820 MHz, `pl: gt` / `pl: dd` / `pl: img`, 53 passes)

## 13. Premise: how to read the image log (`pl: img`)
- Format: `<name> WxHxD L<layers> M<mip> S<samples> f<VkFormat> u<usage in hex> F<flags> t<tiling> h<host import> ...`.
  - `f44` = B8G8R8A8_UNORM, `f37` = R8G8B8A8_UNORM, `f1000470001` = A8_UNORM (label glyph mask), `f8` = A1R5G5B5 family.
  - usage: 0x1 SRC, 0x2 DST, **0x4 SAMPLED**, 0x8 STORAGE, **0x10 COLOR**, 0x40 TRANSIENT, 0x80 INPUT. `u97` = SRC|DST|SAMPLED|COLOR|INPUT, `u9f` is that plus STORAGE, `ud0` = COLOR|TRANSIENT|INPUT, `u7` = SRC|DST|SAMPLED.
  - `tO` = OPTIMAL, `tL` = LINEAR, `tD` = DRM modifier. `h1` = host memory import (IOSurface), `e80` = external memory type HOST_ALLOCATION. `F8` is MUTABLE_FORMAT.
- Of 97 lines in total (not reaching the limit of 120), the only large images are 2944×1840 BGRA8.
  - `u9f F8 tL h1` (LINEAR, host import): the display surfaces' IOSurface bodies (3 surfaces).
  - `u97 F0 tO h0 a1` (OPTIMAL): the AFBC shadows of those (4 surfaces). `pl: imgm ... rq 23138304/4096 lin 21667840 not linear-sized (compressed/tiled)` = allocated as AFBC.
  - `ud0 F0 tO h0` (TRANSIENT): 3 surfaces.
  - The only imported LINEAR sampled images are small ones: 600×600 (BGRA8, several), 128×128 (RGBA8), 58×58, 531×55 and 309×200 (A8 glyph masks).
- **There is no large LINEAR texture such as a wallpaper anywhere in the log** (the only LINEAR image over 2 Mpx is the display surface itself). There are also no images created after the pass window (from 160 s) began (the last `pl: img` is at line 2586, before the window start). Samplers and filters are not recorded, since there are 0 `pl: samp` lines.

## 14. (1) The draws that make up the 7.4 ms pass
- The GPU time of a large pass (full-screen target, load + store) is almost independent of the draw count.

  | Pass | Draws | GPU time |
  |---|---|---|
  | q1 | 40 | 7.47 ms |
  | q35 | 7 (o6 ×6 + b48) | 6.75 ms |
  | q39 | 6 | 6.65 ms |
  | q43 | 8 | 6.71 ms |
  | q46 | 8 | 7.00 ms |

  - 33 more draws add only +0.7 ms. **The cost is concentrated in the first set of "several full-screen o6 plus b48".**
- The large pass's time is proportional to "the scissor width as the page slides away" (4 draws, o6 / b48, shrink the width from 2944 to 1856).

  | q | scissor width | GPU time |
  |---|---|---|
  | 5 | 2912 | 7.42 ms |
  | 7 | 2784 | 7.10 ms |
  | 11 | 2624 | 6.65 ms |
  | 15 | 2464 | 6.20 ms |
  | 19 | 2272 | 5.70 ms |
  | 23 | 2112 | 5.24 ms |
  | 27 | 1952 | 4.88 ms |
  | 31 | 1856 | 4.67 ms |

  - The slope is about 2.8 us per 1 px of width. **The intercept is almost 0** (extrapolating to width 0 gives about -0.6 ms). So almost all of the pass time is proportional to the area of these 4 draws.
  - Per area it is about 1.5 ns/px. If each of the 4 fills the scissor, that is about 1.7 ms per draw = **about 3.2 Gpx/s**. That is between the bench's blend (4.5 Gpx/s) and an ALU-heavy shader (2.2 Gpx/s).
  - Draws with small scissors (520×240, 520×520, 240×240) and the small quads with the remaining full-screen scissor total only about 0.7 ms (the scissor is a clipping rectangle, not the size of the quad itself).
- Only one fragment function is used: `fixed_frag_lph_cph` (`pl: fn 14`). In the pipeline-creation log, the module is a large shader of 1239-2105 words (CA's generic layer fill, including color processing).
- **The hypothesis that sampling a LINEAR texture is slow does not fit the evidence**.
  - The only large images sampled in this window are AFBC shadows (OPTIMAL) and TRANSIENT ones; no large LINEAR texture exists.
  - The load + store of a full-screen pass itself is also 0.75-0.8 ms or less once the AFBC shadow is used (q2, q4, ... are full-screen targets containing 31 draws). The roughly 3 ms of LINEAR has disappeared.
- Actual candidates (strongest first):
  1. **The shader is ALU-heavy (the color processing of `fixed_frag_lph_cph`).** About 3 Gpx/s ≈ 30-50 instructions per pixel (5 cores × 820 MHz × 32 lanes ÷ 3.2 Gpx/s ≈ 41 instructions). The same order as the ALU initial fill (48 FMA, 2.2 Gpx/s). That turning off rounding emulation gave an 11 % reduction (v75cb) is also consistent with being ALU-bound.
  2. **half (FP16) is executed in full-precision float.** Mali (Valhall) does FP16 arithmetic at 2× speed. The shader names `lph` / `cph` look like half variants, but I could not confirm in the source whether metal2vulkan lowers half to float32 (unconfirmed).
  3. The cost of sampling an AFBC texture (extra decompression cost). Rather than the LINEAR hypothesis, this is the more likely one. But it is small (AFBC is usually fast to sample).

## 15. (2) The gap until the next frame's large pass (5.6-9.5 ms)
- The frame period at the start is about 16-17 ms (q1 start 160.055 → q3 start 160.071 → q5 160.087 ...). The breakdown is: large pass 7.4 + small passes (gap 1.3-1.4 ms) + 2nd full-screen pass 0.8 + gap 5.6-9.5 ms.
- What is in this gap (including work not captured by GPU timestamps):
  1. **The presenter's copy** (`copyFromTexture:toBuffer:`, AFBC shadow → scanout buffer): about 3 ms (a value measured with a LINEAR→LINEAR blit; it varies since this reads from AFBC).
  2. **Shadow update of A8 labels (about 35 kinds)**: a LINEAR host texture is copied to OPTIMAL each time it is used (`degrade-shadowed-texture`). Small transfers, but many in one frame. **Unmeasured**.
  3. **Waiting for CPU replay and submit (time the GPU idles)**. The frame chain has depth 1 (next offer = previous hand→done + 0.3 ms), so the next frame's commit goes out only after the blit finishes. After that the GPU does nothing until the CPU-side replay / submit (st = 5.9-6.6 ms in v55r) finishes.
- The gap varies at 5.6-9.5 ms as a gap in a GPU-busy frame (q5 is 5.6, q19 is 9.5 ms). The 3 ms copy alone cannot explain it; **the remaining 2.5-6 ms is regarded as the CPU side (replay + submit) plus the sum of small transfers**.
- This is outside the range where timestamps were put in, so it is not conclusive. To settle it, the copy command, the commit time and the GPU start time (st) must go in the same log.

## 16. (3) Cheapest improvements
The proposal to copy a static texture from LINEAR to OPTIMAL only once (the request's proposal) finds no target in this log: no large LINEAR texture is sampled. It is already implemented as shadows, and the effect is contained within 0.7 ms.
Priorities:
1. **Add diagnostics (logging only, cheap).** Determine what the 4 draws that account for 7.4 ms are.
   - For each draw, add to `pl: dd` the vertex bounding rectangle (clip space → pixels), the bound textures (image ID, size, tiling, whether AFBC) and the sampler (filter, address).
   - Also add an experimental boot-arg to execute only the first k draws of a pass / skip the k-th draw (built like the existing `NATIVE_METAL_SKIP_PIPELINE`). Measuring GPU time while varying k gives the cost of each draw.
   - Furthermore, an experiment replacing `fixed_frag` with a shader that only fetches one texture decides whether it is ALU-bound or texture-bound (if the time falls to 1/5 or less, it is ALU).
2. **If confirmed ALU-bound, make the shader lighter (expected: 3-5 ms for the 4 draws).**
   - Fold branches decided by function constants (vertex buffer → fewer live instructions), and skip the color processing when it is an identity transform.
   - Execute half as FP16 (`shaderFloat16`, `RelaxedPrecision`). Mali is 2× faster.
   - Review the remaining precision emulation (`native-division`, `native-transcendentals`, etc.).
3. **Cache the static lower layers (large effect but heavy design).** During a swipe, the 4 lower-layer draws probably only translate with unchanged content. If the draw sequence and the texture seed numbers are the same as the previous frame, leave the result drawn once in an AFBC image and re-paste it with one quad. Expected 5-6 ms per frame. The risk is a wrong determination of identical CA drawing content.
4. Shortening the gap (CPU): overlapping replay / submit with the presenter copy, and batching A8 shadow updates. Expected 2-4 ms.

## 17. Summary
- The identity of the 7.4 ms: several large layers that make up the page (`fixed_frag_lph_cph`, proportional to the scissor, about 3.2 Gpx/s). Not LINEAR texture sampling; the view that **the shader's ALU dominates** fits best. With AFBC, the full-screen pass's load / store dropped to 0.8 ms or less.
- The 5.6-9.5 ms gap is the presenter copy of about 3 ms plus CPU replay / submit and small transfers. GPU utilization is 60 % or less.
- The cheapest next step is diagnostics: add the identity of the 4 draws (bounding rectangle and textures) to the log, and replace `fixed_frag` to decide between ALU and texture.

---
# Addendum: v88b hitching frames (820 MHz, with the v81c fix, 50-54 fps)

## 18. Range of usable data (first)
- The `pl:` pass lines cover 160.051-161.468 s (about 1.4 s, up to partway into swipes 0 and 1; limit 477 lines), `pl: gt` (GPU time) goes up to 80 passes over 160.055-160.665 s, the `K-flip:` frame lines cover 60 frames over 160.07-161.26 s, and `K-tl:` has 200 lines over 160.06-161.82 s.
- The per-second `K-flip: sec` exists for all of 160-180 s (max gap 60-98 ms, max offer→done 44-62 ms). But the 44-62 ms frames themselves lie outside the detailed log range (up to 161.26 s) (the maximum within the detailed range is 16 ms).
- In the statements below, the parts about "later swipes" are inferred from the first 1.4 s.

## 19. (1) What the hitching frames are: two kinds
**A. The producer side stalls (the GPU is idle).** 3 times in the first 1.4 s.
| Time | Gap | hand→done | Context |
|---|---|---|---|
| 160.331 → 160.447 | 108.8 ms | 13.0 ms | `pl: gt q35`: 102.9 ms since the previous pass ended, nothing reaching the GPU (cb423's p6 at 160.323, cb425's p1 at 160.389) |
| 160.940 → 160.998 | 55.8 ms | 5.5 ms | cb481 (160.934) → cb483 (160.968, 1 draw) → cb484 (160.985) → cb486 (161.051). 66 ms in between with no commit |
| 160.998 → 161.063 | 64.9 ms | 5.4 ms | Same as above (new swipe's touch at 161.000) |
- Since offer→done is small at 5-13 ms, **the GPU is not heavy; the CPU side up to presenting the frame (SpringBoard / backboardd rendering preparation) is stalled for 50-116 ms**.
- Phase: the first two are at +0.33-0.45 s after the swipe start, and the third is at the next swipe's touch (+1.0 s). That is, **twice per swipe**, a producer stall occurs at the end of the finger motion (scrolling enters inertia) and at the start of a new touch.

**B. Heavy frames after a stall (the GPU is actually heavy).** Right after a stall, cbs larger than usual (1 pass, or 6 passes, GPU about 3 ms) follow.
- Swipe 0 (160.385-160.68 s, cb425-cb447): 14-15 passes. 4 full-screen passes (p1, p6, p9 / p10, p14 / p15), 2 chains (dock: 186×96 / 180, 64×44, 177×43, etc.), and **a medium-sized chain: 1185×741 → 1209×757 → 1251×783 → 1293×809 (about 0.16-0.2 screen)**. This chain's size grows a little every frame (the material's expanding animation).
  - GPU time of one cb measured with `pl: gt`: cb425 = 2.91 + 0.81 + 1.66 + 0.65 = 6.0 ms, cb427 = 6.2 ms, cb429 = 7.3 ms, cb431 = 7.2 ms. About 2× a usual cb (cb423: 2.14 + 0.77 = 2.9 ms). hand→done is 13 ms (6 ms usually). **Thanks to the v81c fix, the large pass that took 7.4 ms is now 2.1-3 ms**.
- Swipe 1 (161.35-161.47 s, cb518-cb526): **a large full-screen blur**.
  - 11 passes, with **passes of 2946×1842 (2 px larger than the screen) at p2 and p5** (`l2` = Clear, draws 3 and 2; the full-screen version of variable blur's downsample and upsample), between them 372×234 / 374×236 (1/8 shrink), and the last full-screen pass (p11) has **draw 43, blend 26**. cb520, cb522 and cb524 have this shape (5 full-screen-sized passes in total).
  - The GPU time of one cb is unmeasured (the `pl: gt` window ended at 160.665 s). A usual cb is about 3 ms, there are 5 full-screen passes, and the last has draw 43, so I estimate **tens of ms (consistent with K-flip's per-second maximum hand→done of 44-62 ms)**.
- Swipe 0's chain (about 0.2 screen) and swipe 1's chain (the whole screen) are completely different. The per-second maximum hand→done of 44-62 ms shows up every second (one swipe per second), so the full-screen blur happens every swipe or every other swipe, but the log window is too short to confirm 3 or more occurrences.
- Periodicity: the pair of stall (A) → heavy cb (B) appears 1-2 times per swipe. So far at +0.3-0.5 s of each swipe and at the boundary +1.0 s.

## 20. (2) The 8 MiB BO and the cache not working: there is a misreading
- The `K-tl:` format is `t=... <operation> <size KiB> <flag> dur <us>`. **Flag 1 means "cache hit (dur 1 us)"**. Of 49 create lines, 21 have flag 1.
  - There are 42 creations of 8 MiB (8192 KiB). Of these, **20 are hits** (1 us) and 22 are misses (2.3 ms in total, about 0.1 ms each). Creating 8 MiB is cheap and is not the cause of the hitching.
  - Final K-z5: `bo cache: 160 hits, 187 parked, 5 dropped, 264 deferred, 234 MiB held`. It is not that "there are no hits"; the cache is working.
- What the 8 MiB is: the 8 MiB blocks from which Metal's intermediate textures (blur downsample targets) are carved (`backboardd makes buffer ... of 8192 KiB`). The medium chain (1185×741 etc.; 3.5-4.2 MB each) is carved out of a block. Creations come in runs of about 20 in frames where the chain appears, happening almost simultaneously with frees. It is not a rasterization cache.
- The BOs that actually hitch: **6 creations of 23576 KiB, all misses, 47.5 ms in total**.

  | Time | Duration |
  |---|---|
  | 161.376 | 22.3 ms |
  | 161.394 | 12.6 ms |
  | 161.632 | 11.9 ms |
  | The other 3 | up to a few ms |

  - 23576 KiB is the allocation size of a 2946×1842 BGRA8 AFBC image (22596 KiB = 2944×1840 AFBC = `imgm rq 23138304`, one step larger than that). This corresponds to the **targets of the full-screen blur's p2 / p5**.
  - Location: between cb518's p2 (161.354 s) and p3 (161.400 s) there is a 46 ms gap. In between are creations of 23576 KiB taking 22.3 ms and 12.6 ms. **BO allocation (zeroing and map) is stalling encoding for 35 ms**.
  - There are also 5 destroys (matching `dropped 5`): **the freed 23 MiB BOs are being discarded instead of being kept in the cache**.
- Why it does not work (`Mali.cpp:1145-1168`, `boCacheTake` 1200-1206):
  1. The condition for parking is `gBoCacheBytes + bo->size <= mbcap (256 MiB)`. Measured held amounts are 27 MiB at 152 s and **234 MiB** at 182 s. 8 MiB blocks accumulate first, leaving no room (22 MiB) for 23-24 MiB BOs, which are discarded (`dropped`).
  2. Taking requires **an exact size match and an owner match** (excluded by `bo->size != size`). 23576 KiB, 22596 KiB and 21160 KiB cannot be reused for one another.
  3. A limit of 32 slots (`kBoCache = 32`).

## 21. (3) Cheapest fixes (with precedent in existing code)
1. **Raise `mbcap` from 256 to 512 MiB (boot-arg only, payload).** The precedent is v64's BO cache, the same mechanism.
   - Effect: 23 MiB BOs are no longer discarded and are reused (already zeroed) in 1 us. The encoding stall of the full-screen blur frame (22 + 12.6 = about 35 ms) disappears.
   - Risk: held memory up to +256 MiB. Mem avail is about 850k pages, so there is headroom.
   - Additional improvement (code change): "reuse a larger BO for a smaller request" (allowed even if the size does not match, if it is at least the request and within 1.25×), and a priority to discard 8 MiB blocks first.
2. **Find the identity of the A stall (CPU 50-116 ms).** This is the largest hitch, twice per swipe (+0.3-0.5 s and the touch boundary), and it is not a BO problem.
   - Using the same mechanism as the existing K-freeze, when the frame gap exceeds 40 ms, print the thread states of SpringBoard and backboardd once (RUN-state threads and pc / lr). That shows which thread is running (layout, image decoding, icon rasterization).
   - Logging only. The expectation is to identify the cause of the 50-116 ms stalls, twice per swipe.
3. Full-screen blur (swipe 1 of B): the two full-resolution 2946×1842 passes are CA's decision (variable blur). A proposal to shrink them on our side changes the image, so be careful. First, shift the `pl: gt` window to a later swipe (start `mpl` at 161 s or later) and measure the GPU time of one cb.

## 22. Summary
- There are two kinds of hitching: (A) producer-side stalls of 50-116 ms (GPU idle, twice per swipe), (B) heavy cbs of the full-screen blur (tens of ms of GPU, and a 35 ms encoding stall from 23 MiB BO allocation).
- "The BO cache never hits" was a misreading. The 8 MiB blocks hit. Only the 23 MiB images keep being discarded because the cache is full (234 / 256 MiB), and miss every time.
- The cheapest fix is `mbcap=512`. The A stall is separate, and thread diagnostics come first.

---
# Addendum: v89 / v89q (BO cache 512 MiB, stall dump, gt window 161-166 s)

## 23. Premise
- v89 and v89q give the same result (51.5-51.6 fps, worst gap 103-105 ms), so the amount of logging is not the cause.
- The v89 log has no per-frame `K-flip:` lines (only the per-second aggregate `K-flip: sec` and the final `shot`). Therefore which swipe and what second each stall dump was taken at can be told only from the line-number order (all 3 after K-tl), and the times are unknown.
- `K-tl:` has 200 lines over 160.06-161.67 s, `pl: gt` has 80 passes over 161.07-161.56 s, and the `pl:` pass lines cover 161.07-162.27 s. The window is short, about one and a half swipes.

## 24. (1) The 3 stall dumps: nothing is "blocked", the CPU is running
The dump condition is "the previous frame came 16 ms after the one before it, and no frame has come for 49-50 ms since". That is, at a steady 60 fps, production suddenly stops for 50 ms or more.

How to read: state `st 0x1` = waiting, `0x4` = running (RUN), `0x41` = waiting in ulock etc. block_hint 2 = waiting to receive in mach_msg, 4 = waiting to send on a port, 6 = semaphore, 10 = ulock, 14 = condvar, 15 = workqueue park. pc `0x...cb58` is the entry of mach_msg in libsystem_kernel, `0x...21a4` is psynch's cond wait, `0x...2394` is a semaphore, `0x...28e8` is workq_kernreturn (the common waiting appearance).

| Dump | SpringBoard main thread (tid 484) | backboardd |
|---|---|---|
| 1 (49 ms) | **RUN (0x4)**, pc 0x...cc48 (one of libsystem_kernel's traps), lr 0x192fc9f58 (app-side framework) | tid 815 (pri 55, normally waiting to receive in mach_msg) is **RUN**, pc 0x...1910, lr 0x...de3b4 (inside libsystem_pthread) |
| 2 (49 ms) | **Waiting (0x1, hint 2)**. Waiting to receive in mach_msg = a normal run-loop wait | tid 846 (pri 37) is **RUN**, pc 0x...3648, lr 0x...e5478 (inside libsystem_pthread) |
| 3 (50 ms) | **RUN (0x4)**, pc 0x1950fb15c, lr 0x1950e4e04 (**in the middle of user-space computation**, not inside a system call) | tid 824 (normally waiting to receive in mach_msg) is **RUN**, pri **93** (boosted high), pc 0x...cb58 (right after returning from mach_msg) |

- Common to all 3: backboardd tid 793 (`0x41`, hint 10, ulock wait, pc 0x...2bdc, lr 0x19a6433ec). SpringBoard also has one similar ulock wait (tid 3156 in dump 1). However this is a **habitual waiting thread** that was also in the v59 freeze dump as tid 787 in the same form (just waiting for a lock owner), and is not the cause of the stall.
- The remaining threads (about 25 in SpringBoard, about 35 in backboardd) are all ordinary waits: hint 2 (waiting to receive in mach_msg), hint 14 (condvar: metal2vulkan's worker group), hint 15 (parked workqueue), hint 6 (semaphore).
- **There is not a single thread waiting to send on a port (hint 4)**. In the v59 freeze the SpringBoard main thread was stopped at hint 4, but not this time. No thread is stopped waiting on a lock, a fence or an XPC reply either.
- Conclusion: in 2 of the 3 samples the SpringBoard main thread is **running** (once inside a `mach_msg`-family trap, once in pure user-space computation), and in 1 it is waiting while a backboardd worker runs. **The stall is not a deadlock or a wait but time during which the CPU is doing work (SpringBoard's rendering preparation and backboardd's handoff)**. With only 3 samples, this cannot be asserted.
- Note: in dump 2, SpringBoard is waiting (doing nothing) and a backboardd thread is running. In this case it is either "a backboardd worker (replay / submit) is taking about 50 ms" or "SpringBoard finished its work and is waiting for the next timer / display-link signal (the signal is late)", and the two cannot be distinguished.

## 25. (2) K-tl: the 23 MiB misses remain only "for the first time". No other long BO creations
- Of 52 creations over 160.06-161.67 s: 23 hits, 29 misses. For 8 MiB, 22 of 45 creations are hits (equivalent to v88b's 20), and the 23 misses are also cheap at about 0.1 ms each.
- **There are 6 creations of 23576 KiB, all misses, with 3 taking 1 ms or more**: 15.2 ms at 161.368 s, 12.4 ms at 161.386 s, 11.9 ms at 161.633 s (v88b: 22.3, 12.6, 11.9 ms). Nearly the same.
  - Cause: **these are the first 23 MiB allocations in that run** (the cache's held amount at this point is 4 MiB; 356 MiB at the end). The first time the cache is empty so a miss is natural, and even raising `mbcap` to 512 cannot avoid the initial zeroing and map (about 12-15 ms).
  - Effect of the fix: K-z5's final value is `232 hits, 271 parked, 7 dropped, 356 MiB held` (v88b: 160 hits, 5 dropped, 234 MiB held). From the second time on they should be reused, but since the K-tl window ends at 161.67 s, the log cannot confirm whether misses disappeared in the later swipes.
- Others of 1 ms or more: vm_unmap 3.0 ms and bo_destroy 5.6 ms at 160.063 s (21160 KiB = freeing the display surface after unlock; once per run), vm_map of 21160 KiB at 2.6-2.8 ms (160.97 s, 160.99 s), vm_unmap at 3.2 ms (161.446 s), vm_map of 23576 KiB at 3.2-3.4 ms (3 times).
- Conclusion: **the initial allocation stall happens only once per run (about 40 ms in total)**. It is not the cause of the per-second hitching (worst 103 ms).

## 26. (3) GPU time of the full-screen blur cb (`pl: gt`, 161.07-161.56 s)
- Usual cbs (cb471-cb499): 2 large passes with GPU about 1.2 + 0.6 = **about 1.8 ms** (v88b's cb423 was 2.9 ms; lighter still).
- Timestamped passes of the full-screen blur cbs (cb501 on) (5 passes: three of 2944×1840 and two of 2946×1842):

  | cb | p1 | p2 / p6 | p7 | p10 | p11 | Total (timestamped) |
  |---|---|---|---|---|---|---|
  | cb503 | 2.87 | 0.63 | 1.20 | 0.74 | 2.47 | about 7.9 ms (8.5 with p16's 0.56) |
  | cb505 | 3.00 | 0.79 | 1.16 | 0.72 | 2.37 | 8.0 ms |
  | cb507 | 2.97 | 0.81 | 1.15 | 0.73 | 2.78 | 8.4 ms |
  | cb509 | 3.78 | 0.87 | 1.15 | 0.69 | 2.21 | 8.7 ms |
  | cb519 | 2.96 | 1.10 | 1.15 | 1.26 | - | - |

  - Adding the gaps between passes (0.1-1.7 ms, including small downsample passes and chain passes) gives about **11-12 ms** per cb. One 2946×1842 pass is 0.7-1.4 ms, so **the full-screen blur itself is not heavy**. What is heavy is p1 (about 3 ms, the full-screen base) and p11 (about 2.2-2.8 ms, the final composite of D31-43).
  - The cb interval is about 16.5-17 ms (cb505-cb519: 161.436, 161.454, 161.470, 161.487, 161.503, 161.520 ...), and 11-12 ms of GPU makes it in time (about 5 ms to spare).
- In other words, **the earlier estimate that the full-screen blur cb uses 44-62 ms of GPU was wrong**. The measurement is 11-12 ms. The per-second `max offer→done 44-62 ms` is probably not a GPU-heavy frame but something else, such as the first frame after a stall (the time the presenter waited for the previous frame). This window does not contain such a frame, so it cannot be confirmed.
- Check around the stall: `q31` (cb501's p1) has a **101.3 ms gap** since the previous pass ended (161.305 → 161.378), with nothing reaching the GPU. During that time the GPU is completely idle.

## 27. (4) Next fixes
The stall (producer side 50-110 ms, twice per swipe) is not the GPU, a BO or a lock, but **time during which the CPU (the SpringBoard main thread, or backboardd's handoff) is running**. GPU-side improvements will not shorten it.
1. **Increase samples during the stall and take the same threads' pc / lr many times (diagnostics, cheapest).** The current dump is only one point in the stall. When a stall is detected, take the pc / lr of the SpringBoard main thread and backboardd's RUN threads about 10 times at 5-10 ms intervals. If the same lr persists, that is the heavy spot.
   - Symbolication: the dyld shared cache of iPadOS 17.7.11 (21H461) is not extracted here (it is inside the SystemOS cryptex DMG). Using `ipsw dyld a2s` on the user's Mac (the slide can be derived from v89's mach_msg pc `0x1d683cb58` and the standard offset) gives function names. It is enough to hand the pc / lr list to the Mac.
2. **CPU A/B (boot-arg only).** The SpringBoard main thread is in the RUN state. So raise the CPU clock and see whether the worst gap shrinks (`hperf` from 7 to 15 puts the prime core at 100 %. In v56d the maximum was 80.6 °C, short of the 85 °C guard).
   - If the worst gap shrinks in proportion to the CPU clock, it is purely CPU-bound. If it does not shrink, it is a delay in a timer or signal (a pattern with SpringBoard waiting, as in dump 2).
3. The initial 23 MiB allocation (about 40 ms, once per run) can be eliminated by creating 3 spares at display handover. But it is separate from the per-second hitching, and low priority.
