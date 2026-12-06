# v66: measure the GPU's real clock and cores directly (log only)

## What was added
- **K-gclk** (boot-arg `mclk=1`, in both m8g and entry g): one line every 5 s. It compares the GPU's cycle counter (0x90/0x94) with CNTVCT 40 times (about 1 ms each). It reports the overall MHz, the MHz of the best 1 ms, the MHz of **only the intervals in which GPU_STATUS.ACTIVE was set at both ends** (this is the prime indicator of the core's real clock), the number of busy intervals, GPU_STATUS, the shader cores' PRESENT / READY / PWRTRANS / PWRACTIVE (lo:hi), and the tiler, L2 and stack READY. It issues `GPU_COMMAND 0x103` (TIME_ENABLE) every time (idempotent).
  - The existing boot-time clock probe (`18 MHz`) measured 20 ms while the GPU was idle. The counter may be slow while idle. Taking only the busy intervals during the bench should make a difference.
- The `mali: shader cores:` line at boot also prints READY / PWRTRANS / PWRACTIVE.
- **v66a / b / c**: entry g (gpu-test + vk-bench as init, the same SMP environment as m8g, 300 s) with `hgpu-mhz=265 / 820 / 1142`. The three runs give the clock curve (line up K-gclk's busy-interval MHz with vk-bench's ms).
- **v66d**: v66b plus `mcore0=0x130013` (pass a mask with core 0 added to the firmware and userland).
- Additions to vk-bench:
  - Sweep: number of passes 1 / 6 / 12 × target 256×256 / 1072×1904. At each point, it reports the floor (no drawing), constant color 8 times, blend 1 time and blend 8 times, in ms/pass and ms/command buffer. → This shows whether the lower bound is a fixed cost per command buffer, a fixed cost per pass, or proportional to pixels.
  - Three blend equations (source-over, additive ONE/ONE, premultiplied ONE/ONE_MINUS_SRC_ALPHA) are measured with the same 1/8 fill. If the equation makes no difference, the blend unit's throughput is the limit, not the choice of blend shader.

## Why core 0 is not visible (as far as examined)
- The GPUEB shared status's `shader_present` is 0x130013 (6 cores, G615 MC6). The GPU register SHADER_PRESENT is 0x130012 (no core 0).
- In buntOS (mainline panthor) on MT6897, **the shader core mask is taken from the GPUEB's shared memory and passed to panthor as the nvmem cell `shader-present`** (wireless/buntos-TB375FC/kernel/tb375fc/patches/0073: `mtk_mfg_mt6897_core_masks` = 0x130013, 0x030013, 0x010013, 0x000013, 0x000003, 0x000001, 6 kinds, is the vendor driver's core mask table. The binding in 0074 also says "the mask of working shader cores comes from the power domain (GPUEB)"). That is, the authoritative core mask belongs to the GPUEB and is not the value of the GPU register.
- The MFG power is owned by the GPUEB (`power-domains = <&gpueb>`). Whether we need to add per-core domains could not be confirmed from the GPUEB log (K-gpu's shared status). Our path has MFG0 and the firmware, so **we do not take the idea of poking the domains individually, and only try the mask override with `mcore0`** (it does not touch voltage, clock or power registers).
- How to read the result: if in v66d bit 0 is set in `shader ready` of `K-gclk`, vk-bench passes and gets faster → core 0 is usable. If it does not appear in ready, or jobs time out → core 0 is not usable (recovery is just reverting the mask, and returns with the 300 s STOP and the WDT).

## Blend shader or fixed function (checked in Mesa's source)
- The conditions under which PanVK (`blend_needs_shader` in Mesa 26.3's panvk_vX_blend.c) chooses a blend shader: logic op, alpha-to-one, a format not supported by HW blend, `pan_blend_can_fixed_function` false, blend constants differing between RTs, and so on.
- vk-bench's source-over (SRC_ALPHA / ONE_MINUS_SRC_ALPHA, alpha ONE / ONE_MINUS_SRC_ALPHA, BGRA8_UNORM) is an equation that arch 11's fixed function can express, and BGRA8 is supported by HW blend. **Under these conditions it should not become a blend shader** (as far as the code was read. No PanVK runtime log was added, because that needs a rebuild of the ICD). Runtime confirmation will come from the blend-equation comparison of v66 (above).
- The UI's pipeline uses equations after the Metal→Vulkan translation and needs separate confirmation (premultiplied or dual-source and the like could become blend shaders). Next candidate: log the blend equations on the translation side.
