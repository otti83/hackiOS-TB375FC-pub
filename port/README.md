# port/ — implementation for MT6897 (Lenovo TB375FC / TB373FU)

Changes against `oosexgang/xnu-kernel-mtk-helio` @ `fa0e15f`.
The working tree is branch `mt6897` of `~/hakios/xnu-kernel-mtk-helio` in WSL (local only, not pushed).

| Path | Contents |
|---|---|
| `patches/` | Output of `git format-patch fa0e15f..mt6897` (9 patches). Reproducible with `git am port/patches/*.patch` |
| `soc/mt6897.toml` | The MT6897 SoC file (identical to `soc/mt6897.toml` on the branch) |
| `devices/tb375fc/board.toml` | Updated with values from the device backup (LK log). 4 TODOs remain (marker survival across warm reset, ramoops console location, fbdiag marker, android_device) |

## Patch list

| # | Contents | Verification |
|---|---|---|
| 0001 | `soc/mt6897.toml`. Added the new blocks (disp1_ovl0, dsi0/1, ufshci, gpueb, spmi_pmif, disp_iommu) and `gic_redist_size` to the schema. The loader now builds for a chip without MSDC0 (eMMC) (eMMC reads fail with "no eMMC"; the root is a RAM disk). The debug_core0 probe is made optional | The loader builds for both the TB375FC draft and x6826b |
| 0002 | **Position independence** of the loader (LK may place it anywhere other than kernel_load, and it relocates itself). **Complete EL2 hand-over** (CNTHCTL/CNTVOFF/CPTR/HSTR/MDCR/VTTBR/VPIDR/VMPIDR/ICC_SRE_EL2/SCTLR_EL1). The Apple DT's psci-method, core number shift and GIC redist size are taken from the SoC file. Pitch limit 4096 → 16384. Alpha / LK overlay handling for the second display pipe | Linked at two base addresses; `tests/run.sh` checks that applying the relocation table to one reproduces the other byte for byte |
| 0003 | The kernel's UART is taken from the `mtkuart=` boot argument (no UART if absent). The loader passes it according to the SoC file's `uart_console` (default true, false for MT6897). Added the new blocks to the kernel's board table. Regenerated `docs/boot-args.md` | Kernel rebuild succeeded; confirmed 0x11002000 is gone from the binary |
| 0004 | `chainboot.py` supports boot header **v3/v4 (GKI)**. The v4 boot signature is discarded, gzip / uncompressed is kept, LZ4 is rejected, partition limits v2=32 MiB / v4=64 MiB | `tests/chainboot_test.py` (5 tests). Matches AOSP mkbootimg/unpack_bootimg and the real TB375FC GKI `Image.gz` |
| 0005 | MT6897 probes in fbdiag (ID_AA64PFR0, HCR_EL2/ICC_SRE_EL2 if at EL2, GICD PIDR2/TYPER, VLPIS in GICR0 TYPER = frame width, OVL of the second pipe). fbdiag is also made position independent | Builds on both boards, v4 image generated |
| 0006 | `tools/devicetree.py` (`boards.py new --dtb`) can read the newer-generation DT (under `/soc`, `-`-separated names, UFS, 3-level CPU) | A new-format test in `tests/tools_test.py`. Values generated automatically from the stock TB375FC DTB match the hand-written `mt6897.toml` in every item |
| 0007 | Restores file modes that changed when editing over the WSL share | Zero mode difference from upstream |
| 0009 | `chainboot.py` unpacks an LZ4 kernel (the stock boot_a) with lz4 and writes it back as gzip | Test with synthetic LZ4, plus confirmation on the real boot_a that the stock Image is placed intact behind the loader |
| 0008 | The loader / fbdiag screen font is generated from a Linux console font (Lat15-Fixed16, X11 misc-fixed) (`tools/mkfont8x16_psf.py`). Previously the on-screen text was blank without macOS (CoreText). On the early device, with no UART and no log, the screen is the first means of observation | Glyphs checked by eye, builds on both boards, `make check` passes |

At every stage `make check` (lint, board check, tool tests, loader compile, 9 driver tests) passes.

## Open before the device

The TODOs in `devices/tb375fc/board.toml` (load address, free DRAM, marker, ramoops, framebuffer, orientation).
They are to be filled from `/sys/firmware/fdt`, `/proc/iomem` and `/sys/module/ramoops/parameters/*` of a rooted device and from the fbdiag result (docs/NEXT_ACTIONS.md).
