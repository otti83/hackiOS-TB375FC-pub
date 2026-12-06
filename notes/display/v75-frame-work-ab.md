# v75 / v75c: less work per frame (2026-12-03)

Base v74 kernel (hgfix off: no FIX command in these images), new Metal plug-in (198a: addon `ccd0c818…`, plug-in cdhash `bb5b7489…`), owner trust bundle `843a778f…` (board.toml pin updated), gpu_files.inc unchanged (`b306b3cc`).

## boot-arg `mpl` is a bit mask (m8g paging repro, htsyn=150 htpg=20)
| bit | effect | image |
|---|---|---|
| 1 | pass log: one `pl:` line per render pass for uptime htsyn+10 .. htsyn+15 s (160..165 s), up to 500 lines (was 300) | v75, v75c |
| 2 | `M2V_METAL_COLOR_WRITES=1`: metal2vulkan's profile for PanVK takes `MetalColorWrites` (derive.rs), so the per-channel rounding emulation of float -> RGBA8Unorm writes (~35 instructions per channel) is not emitted | v75c (`mpl=3`) |
| 4 | `NATIVE_METAL_SKIP_PIPELINE=apply_apl_dimming./p3_clamp./luma_boost.`: draws with a pipeline whose label or fragment function name starts with those are left out (mpl=5 / 7, no image built; the menu takes `MPL=5`) | none |
Everything off without the bit; mpl absent = v74 behaviour.

## Log
`mlogoff=15` (new bit 8: the kernel drops every plug-in log line that does not start with `pl:`), so the 512 KiB ring holds K lines + pass lines only. 500 pass lines * ~210 B = ~105 KB.
A `pl:` line: render target size, attachment 0 size, pixel format, load/store action, resolve, depth/stencil load/store, draws-before (draws encoded so far in the command buffer). Blend state and pipeline names are NOT in it (they are in the `msg` rows that mlogoff drops); say if they are wanted per pass and a second line type can be added.

## Visual risks
- bit 2: with the property taken, the shader no longer rounds ties the way Metal does; Mali's float -> UNORM conversion decides ties, so a channel can differ by one code (1/255) near a tie. The same property also lets metal2vulkan take the premultiplied form of rotated blends (written for Apple's blend) and skips the half-float NaN handling: a blend at the last bit, not expected to be visible.
- bit 4: those passes read a source surface and write another one; leaving the draws out leaves the target as it was (cleared or stale): expect a black or wrong picture. It is only for measuring the GPU time.
