# v51 build (short version)

2026-12-02. Stage 1 of plan D (enabling the GPU hand-off) and a fix to the K-m4u power check. The device was not touched.

- Artifact: `stage2b-out\loader-payload-boot_a-full-v51.bin` sha256 `bce7fa27…b047`. verify_candidate ALL PASSED (72). Inflated kernel field 53,319,408 B.
- device repo `4f83ce7` (next after v50's 0c42344), `patches/v51-patch.py`, `scripts/v51-menu.sh`. The kernel tree is v44 3438ab6, built with the `--local-module` method (`/root/stage2/v51-kbuild.sh`, log 171-kernel-v51). `mk-v51.sh`, `126-candidate-v51.sh`.
- Default m8g = v50's arguments + ` sheng-fb-gpu=1` (966 B), 300 s. The other entries (m8v and so on) have the same arguments as v50.

## Changes
1. **Hook up the GPU hand-off presenter** (`package/LegacyDisplayProbe.cpp` `hakiosAttachGpuPresenter`). Cause of the v50d failure: this board uses phase 4, which runs the display driver, while `NativeGOPPresenter` is only created in phase 3 (no display), and nobody set `gpuHandoffPresenter` (offers were always refused, and the Mali `gop` call returned NotReady/0xe00002d8 without gHandoff).
   - With `sheng-fb-gpu=1`, right after the display starts successfully, a second nub that holds the framebuffer range (`NativeGOPHandoffFramebuffer`, hung off the resource service = separate from the display node) is created, a presenter is created on top of it, and `native_gop_presenter_set_source` → `start` are called. On success `gpuHandoffPresenter` is set.
   - Logs: `TB375FC DISPLAY: GPU hand-off presenter attached (sheng-fb-gpu=1)`; on failure `... NOT attached (step …)` (which step). On failure it cleans up and stays on the CPU copy (as before).
   - Reference: this simply uses the existing `NativeGOPPresenter.cpp` (set_source, gHandoff, offer) as is; it does not copy the style of other boards (the copies for other boards had no place that sets it either).
2. **K-m4u**: the power booter only records the raw value (v50 gave 0x80000000, so the expected value 0x80000079 was wrong). OVL (readable since v49) is always read. larb / IOMMU / SMI are skipped by default because the clock/power state of each block cannot be confirmed (stated explicitly in the log). Forced with boot-arg `hm4u=1` (not put in the menu). Read only.

## Notes (what to look at on the device)
- The presenter maps the same framebuffer a second time with `mapDeviceMemoryWithIndex(0, kIOMapInhibitCache)` (a different VA from the display driver's WC map; an attribute mismatch is possible in theory, but it is the same procedure as phase 3).
- On success, look at "GPU wait" and "scanout mapped" in `gop:` and the gpu path in K-disp2 (`gpu swaps`). If the GPU cannot write to LK's region, the bus error is expected to end with the WDT (option-d-plan.md §1, §5).
