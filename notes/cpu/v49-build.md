# v49 build (short version)

2026-12-02. Diagnostics only (read-only). The goal is material for deciding "can we scan out directly without M4U". The real device was not touched.

- Artifacts: `stage2b-out\loader-payload-boot_a-full-v49.bin` sha256 `2f14c648…fd01`, payload.img `bb5324b7…`, kernel `6fee6a37…`.
- verify_candidate: ALL PASSED (72). Inflated kernel field 53,314,640 B (under the limit of 54,231,360).
- device repo `4ee5bd9` (next after v48's f3be75b). The kernel tree stays at v44 3438ab6. Rebuilt with `--local-module driver:ArmCpu / driver:GopFramebuffer` (same procedure as v48).
- Scripts: `/root/stage2/v49-kbuild.sh` (log 169-kernel-v49), `stage2-out\payload-v49\mk-v49.sh`, `stage2b-out\fd\sources\124-candidate-v49.sh`, `patches/v49-patch.py` and `scripts/v49-menu.sh` in the device repo.
- Menu: all entries have the same arguments as v48 (only the title of m8g is v49). Default m8g (820 MHz, 300 s). No new boot-arg (always on, at most 2 times).

## What was added (K-scan lines)
1. `GopFramebuffer/NativeLegacyDisplay.cpp` `noteSurface` (the first 4 distinct surfaces the render server swaps): in addition to the existing size / segments / largest, it records in `native_legacy_surf2[]` the PA and length of the first segment, the number of contiguous ranges (runs) made by joining physically adjacent segments, and the number of bytes walked (`getPhysicalSegment(…, kIOMemoryMapperNone)`, the same way of walking as the existing one).
2. `package/LegacyDisplayProbe.cpp` `hakios_scan_report` (called from the K-disp2 shot; only the first 2 times a surface is seen):
   - `K-scan: shot N render-server surfaces seen … swaps` (also shows LK's scanout 0xfc16f000 2944x1840 stride 11776)
   - `K-scan: shot N surface k size … segments … runs … first PA … largest … walked … one-contiguous-range YES/NO` (per surface, up to 4 lines)
   - `K-scan: shot N OVL0 @0x14402000 STA EN ROI DATAPATH SRC_CON (layers) L0_CON L0_SRC_SIZE L0_OFFSET L0_PITCH L0_ADDR L1_ADDR`, and the same for OVL1 (0x14602000).
   - Register offsets are from Linux `drivers/gpu/drm/mediatek/mtk_disp_ovl.c`: STA 0x000, EN 0x00c, ROI_SIZE 0x020, DATAPATH_CON 0x024, SRC_CON 0x02c, L0_CON 0x030, L0_SRC_SIZE 0x038, L0_OFFSET 0x03c, L0_PITCH 0x044, L0_ADDR 0xf40 (layer n is +0x20×n, so L1_ADDR = 0xf60).
   - The bases (0x14402000 / 0x14602000) are not in the DTS; they come from `port/soc/mt6897.toml` (from the vendor DTB, notes/agent-B.md) and mtkdbg.h.
   - One page at a time with `ml_io_map(phys, 0x1000)`. Only 32-bit reads, no writes (and only registers whose reads do not clear state).

## What could not be done
- The RDMA and DSI state were not included (the bases are not in the DTS / ADT and the clock state is unconfirmed; we avoided the risk of a hang). Whether the L0_ADDR the OVL sees is a PA or an IOVA can be told from this readout (the iommus concern in notes/agent-F-review.md).
- The latch behavior of DISP_MUTEX has not been investigated (next stage).
- The real device was not touched (safety review before the run).
