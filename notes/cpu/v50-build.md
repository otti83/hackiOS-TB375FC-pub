# v50 build (short version)

2026-12-02. Stage 1 of m4u-plan.md (read-only diagnostics). The device was not touched. No writes, no SMC.

- Artifacts: `stage2b-out\loader-payload-boot_a-full-v50.bin` sha256 `75aed9ce…4187`. verify_candidate ALL PASSED (72). Inflated kernel field 53,317,744 B (below the limit).
- device repo: 0c42344 (after v49's 4ee5bd9). `patches/v50-patch.py`, `scripts/v50-menu.sh`. The kernel tree is still v44 3438ab6, using the `--local-module` method (`/root/stage2/v50-kbuild.sh`, log 170-kernel-v50).
- Scripts: `stage2-out\payload-v50\mk-v50.sh`, `stage2b-out\fd\sources\125-candidate-v50.sh`. The menu has the same arguments as v49 (only the m8g title differs). Default m8g (820 MHz, 300 s). No added boot-args.

## K-m4u line (`hakios_m4u_report`, only once, at the first shot where the surface is visible)
1. PA of the end of the surface's largest segment (is it above 4 GiB?). `native_legacy_surf_maxpa` was added to `noteSurface`.
2. Power: read `0x10321410` first. If not all bits of `0x80000079` are set, print "NOT on" and read nothing afterwards.
3. larb0 0x1440c000 / larb1 0x1440d000 / larb20 0x1460c000 / larb21 0x1460d000: `+0x380..+0x39c` (NONSEC_CON 0–7).
4. disp IOMMU 0x1e802000 / mdp IOMMU 0x1e810000: PT_BASE +0x000, +0x020, +0x02c, MISC +0x048, DCM +0x050, +0x054, CTRL +0x110, IVRP +0x114, +0x118, interrupts +0x120/+0x124, FAULT_ST1 +0x134, fault VA/PA/ID +0x13c/+0x140/+0x150, and +0x000 and +0x120 of bank1 (0x1e803000 / 0x1e811000).
5. SMI common 0x1e801000 / 0x1e80f000: +0x100, +0x220, +0x300..+0x30c.
6. OVL0 / OVL1: EN +0x00c, L0_CON +0x030, FLOW_CTRL_DBG +0x240.
- A `reading …` line is printed before each block's reads, so if it hangs, the ring shows where.
- Sources (numbers only): m4u-plan.md sections 2.1 / 6. buntOS-TB375FC patches 0211 / 0213 / 0216, tb375fc-linux's mtk_iommu.c / mtk-smi.c, the vendor DTS. The policy is not to worry about licenses (user instruction), but here it is only read addresses.

## Caution
- The larb / IOMMU clocks cannot be known from the power-controller check (if a larb's own clock gate is closed, a read may hang). Even if it hangs, the WDT (0x2200007D) is expected to end the run by itself.
