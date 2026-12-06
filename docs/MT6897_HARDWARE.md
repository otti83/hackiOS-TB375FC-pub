# MT6897_HARDWARE — Hardware specifications and their basis

Abbreviations of sources:
- `dtb:N` = line N of `third_party/mt6897/decoded/TB375FC_dtb.dts` (the Lenovo prebuilt dtb.img expanded with a self-made parser. Values match MTK's standard `mt6897.dts`)
- `dtbo:N` = `decoded/TB375FC_dtbo.dts`
- `mt6897.dts:N` = `third_party/mt6897/mt6897-devs_android_kernel_device_modules_6.1/arch/arm64/boot/dts/mediatek/mt6897.dts`
- `kcfg:N` = `decoded/TB375FC_Image_kconfig.txt` (Lineage prebuilt)
- `LEN` = `third_party/lenovo/android_device_lenovo_TB375FC`

Classes: **[S]** = common to the SoC (for MT6897 also common with the POCO X6 Pro / Redmi K70E = duchamp), **[L]** = Lenovo-specific.
Confidence: **confirmed** = confirmed by DT, source or binary, **inferred** = reasoning, **device** = can only be decided on a real device.

## 1. Overview

- **Lenovo's base DTB is MediaTek's standard `mt6897.dts` itself** (model "MT6897"). All Lenovo-specific information is in the dtbo (69 fragments) → **the separation of the SoC layer and the device layer is already clear at the DT stage**. HakiOS's `soc/mt6897.toml` is made from MTK's SoC DTS, and `devices/tb375fc/board.toml` from the dtbo and the real device's run-time FDT.
- **TB375FC and TB373FU are the same hardware** (the dtbo differs only in `product_region`).
- **Things not in the static DT that LK injects at run time**: ramoops, the framebuffer, ATF/TEE/GenieZone, reserved regions for SCP/SSPM/GPUEB and so on, and the real memory size (the DT has a provisional 1 GiB). → **Obtaining `/sys/firmware/fdt` and `/proc/iomem` on a rooted Android is the most important task of Phase 0.**

## 2. Items needed for the first boot (XNU initialization log)

| Block | MT6897 value | Basis | MT6768 (reference) | Notes |
|---|---|---|---|---|
| CPU [S] | 8 cores. cpu0-3 Cortex-A510 (MPIDR 0x000-0x300), cpu4-6 A715 (0x400-0x600), cpu7 A715 prime (0x700). All Aff2=0, `core_shift=8` | dtb:138-200 | Same scheme, big=[6,7] | Node names (`cpu@100` etc.) do not match reg, so **use reg**. ARMv9.0 (SVE2/BTI/PAC/MTE optional, the A715 has no EL1 AArch32) |
| PSCI / SMCCC [S] | `arm,psci-1.0`, method `smc`, all CPUs `enable-method="psci"` | dtb:427-430, mt6897.dts:541 | Same | The existing CPU_ON path can be used as is |
| ATF (TF-A) [S] | Only an `atf-logger` node. **No reserved region in the static DT** | dtb:392 | — | Device (`/proc/iomem`) |
| GIC [S] | **GICv3** `arm,gic-v3`, #interrupt-cells=**4** (PPI partitions). GICD **0x0c400000** (0x40000), GICR **0x0c440000** (0x200000, one region, stride not stated). No ITS node. maint IRQ PPI 9 | dtb:431-452, mt6897.dts:547-556 | dist 0x0c000000 / redist 0x0c040000 | **Both dist and redist moved by +0x400000.** Whether it is a GIC-600 (0x20000 frames) or a GIC-700 (0x40000, v4.1) is **device** (`GICR_TYPER.VLPIS`). Fix the loader's fixed redist size of 0x100000 (ARCHITECTURE.md §7) |
| Generic Timer [S] | `arm,armv8-timer`, PPI 13 (Sec Phys) / 14 (NS Phys) / **11 (Virt = INTID 27)** / 10 (Hyp), **13 MHz** | dtb:1370-1376 | 13 MHz | The loader reads `CNTFRQ_EL0` and passes it as the timebase, so the difference from Apple's 24 MHz is already absorbed (`mtkloader.c:901,1004-1005`) |
| DRAM [S/L] | Base **0x40000000**. The DT has a provisional 1 GiB (rewritten by LK). 8 GB / 12 GB (SKU) | dtb:1066 | 0x40000000 | With 12 GB the top is 0x3_4000_0000. Note the watcher's L1 map (≤ 8 GB) |
| Static reserved memory [S] | Only ccci-dpmaif (cached 0x190000 / uncached 0x50000), ssmr CMA 0x10000000, and mkp 0x10000 | dtb:1171-1204 | — | Everything else is injected at run time → **device** |
| UART [S] | 4 `mediatek,mt6577-uart`: **uart0 0x11001000** (SPI 250), uart1 0x11002000, uart2 0x11003000, uart3 0x11004000. APDMA 0x11300b80 | dtb:4680-4735 | uart0 0x11002000 | **No `console=ttyS*` in production.** The HakiOS kernel writes every character to 0x11002000 (**uart1** on MT6897, probably with its clock stopped) → **a cause of hangs, needs fixing** |
| UART reachability [L] | **UART3 on the keyboard pogo pins** (tx GPIO181 / rx GPIO180, pinmux func 2 = UTXD3/URXD3). tx-en GPIO71, power GPIO61 | dtbo:7-60, `mt6897-pinfunc.h:1148` | (x6826b is unreachable) | **Inferred**: a candidate debug UART. Voltage and pin order unknown (**device**, hardware work) |
| pstore / ramoops [S/L] | **No ramoops node in the static DT.** The kernel has `PSTORE=y`, `PSTORE_RAM=y`, `PSTORE_CONSOLE=y`, `PSTORE_PMSG=y`, no `PSTORE_BLK` (gki_defconfig:649-652, kcfg:6816-6830). No pstore_blk module. There are `pstore`, `expdb`, `mrdump` and `logstore` partitions. MTK's `mrdump.ko` (`mboot_params`), `log_store.ko` (SRAM header 0x11DF00) | Agent F §3.1 | Board TOML `[ramoops]` | **Whether LK injects a ramoops node must be confirmed on the device** (§4 below) |
| Watchdog / reset [S] | **TOPRGU 0x1c00a000** (`mediatek,mt6897-wdt`, compatible with `mt6589-wdt`). reboot-mode offset 0x24 (recovery=2, bootloader=3, **ddr-reserve=6**) | dtb:4736-4752 | 0x10007000 | Only the address changes and the register layout is compatible with mt6589 (inferred). Whether `ddr-reserve` is needed for a DRAM-keeping warm reset is **device** |
| SPM / power [S] | SPM and scpsys **0x1c001000** (`mediatek,mt6897-scpsys`), HW voter 0x10320000, GPU-side `mt6897-gpusys` 0x13f91000 | dtb:2193, mt6897.dts:1523, 13895 | 0x10006000 | The first boot depends on the state LK left, and we do not touch it |
| CPU frequency [S] | `mediatek-cpufreq-hw` (via MCUPM 0x0c070000) | dtb | Direct ARMPLL control | **MT6768's `big_cores_clock` must not be used.** Run with the clocks as LK left them |
| GenieZone / EL [S] | `gz1/gz2` partitions, `gz_*_mod.ko`, `gzvm.ko`, `hypervisor { compatible="mediatek,geniezone-hyp"; status="disabled" }` (dtb:12523-12527, presumed enabled by LK at run time). Counter-evidence: `kvm-arm.mode=protected` in the GKI's built-in cmdline (kcfg:536), and a `pvmfw` partition | Agent F §3.3 | (There are cases where ATF/GZ leaves EOImode set) | **The entry EL is device** (show CurrentEL in fbdiag). EL1 + GZ is the likely case (inferred) |
| Framebuffer [L] | `mtkfb` has no reg. From LK to the kernel it is **`atag,videolfb`** in `/chosen` (a string in `mediatek-drm.ko`). The reserved region is at run time | dtb:5439, .ko strings | Reads OVL0 L0 | Screen orientation and pitch are **device** (§3) |

## 3. Display and touch

| Item | Value | Basis |
|---|---|---|
| Display system [S] | dispsys0 0x14000000, mmsys1 0x14200000, ovlsys0 0x14400000, ovlsys1 0x14600000. OVL: **disp-ovl0-3 0x14402000-0x14405000**, **disp1-ovl0-3 0x14602000-0x14605000**. DSI0 **0x1400d000**, DSI1 **0x1420d000**. DSC wrap0 0x1400c000, wrap1 0x1420c000. MIPI-TX 0x11e50000 / 0x11e60000. disp_pwm0 0x1100e000. disp IOMMU 0x1e802000 | dtb:2082-2105, 8428-8551 |
| Panel [L] | Novatek **NT36532** (TDDI), **video mode**, **dual DSI** (dsi0 master / dsi1 `mediatek,dual-dsi-slave`), DSC wrap1 enabled (dtbo fragment@16), `is-tablet`. 3 SKUs: `boe,nt36532,dsi,vdo` / `tianma,nt36532,dsi,vdo` / `tianma,paper,nt36532,dsi,vdo`. 30/60/120/144 Hz. Reset GPIO41 and others | dtbo:300-420, `panel-nt36532-dsi-vdo-*.ko` |
| Screen orientation | **Unresolved.** OrangeFox treats it as a "2944×1840 landscape panel" and rotates the recovery UI by 270° (`fox_tb375fc.mk:24-43`), while the Aphelion README says "1840 x 2944", and the raw touch coordinates are X=18400 (short side) / Y=29440 (long side). Whether LK's scanout is 1840 wide (portrait) or 2944 wide (landscape) is to be **confirmed on the device** from `atag,videolfb` and the OVL registers. If portrait, the iPhone portrait UI can be placed without rotation | Each file |
| Backlight [L] | `mtk_leds` PWM (disp_pwm0, 12 bit, max 4095) + I2C backlight ICs `sgm37604a` ×2 | dtbo fragment@9 |
| Touch [L] | **NT36532 touch, SPI2** (`novatek,NVT-ts-spi`, 9.6 MHz), IRQ GPIO9, reset GPIO60, pen support. FW `novatek_ts_fw_{boe,tm}.bin` (flashless, presumed to require download from the host) | dtbo fragment@43, `proprietary-files.txt:1154-1157` |
| IOMMU and scanout | `iommus` is specified on `disp-ovl0@14402000` (dtb:8453-8460) → if LK has enabled the M4U, **`L0_ADDR` is an IOVA, not a physical address**. This affects the loader's range check in `display_find` and `fb_flip` | Agent F §3.5 |

## 4. Candidate log-capture paths (including when there is no ramoops)

| Rank | Path | Premise | Status |
|---|---|---|---|
| 0 | **ramoops injected by LK** (HakiOS's existing method as is) | `/sys/fs/pstore/console-ramoops-0` and `/sys/module/ramoops/parameters/*` exist, and the contents survive a warm reset | **Awaiting device confirmation** |
| 1 | **Add our own `reserved-memory/ramoops` to the vendor_boot DTB** | As with Lineage, replace vendor_boot + vbmeta flags 3. Do not touch the dtbo | Designable. The existing design of the pmsg flag and console log can be kept |
| 2 | Append to MTK's `mboot_params` / `log_store` regions | The format has been read (below). The real addresses are in the device's `/chosen` | Designable |
| 3 | A fixed DRAM marker + recovering the log with a self-made kernel module | `MODULE_SIG_FORCE` disabled (kcfg:803), `/dev/mem` disabled (kcfg:2942) | Requires DRAM retention across a warm reset |
| 4 | **Framebuffer display only** (the loader's fbcon / `read_screen`, recorded with photos) | LK leaves the scanout | Minimal dependencies. **The first fbdiag can be this** |
| 5 | Writing from the loader to `expdb` / `misc` / `para` | A UFS driver in the loader | Too heavy. Postponed |
| 6 | UART3 on the pogo pins | Hardware work (levels, wiring) | Optional |

### Format of MediaTek's own log regions (confirmed by reading the GPL source. The code is not reused)

Source: `drivers/misc/mediatek/aee/mrdump/mboot_params.c`, `mrdump_private.h`, `log_store/log_store.c`, `log_store_kernel.h` of `mt6897-devs/android_kernel_device_modules_6.1` @ `12b6f0bb`.

| Region | How to find the location | Header | Meaning |
|---|---|---|---|
| `mboot_params` (the old ram_console, "SYS_LAST_KMSG") | The **`ram_console`** property that LK puts in `/chosen` (`struct mem_desc_t {start, size, def_type, offset}`, `mboot_params.c:399`). Sometimes `dram_addr`/`dram_size` (magic "addr"/"size") for the DRAM side are at the `offset` position in SRAM. As another path, a reserved-memory `compatible = "mediatek,aee_debug_kinfo"` (`mrdump_private.h:19`) | `struct mboot_params_buffer { u32 sig = 0x43474244; off_pl, off_lpl, sz_pl, off_lk, off_llk, sz_lk, padding[3], sz_buffer, off_linux, filling[4] }` (`mboot_params.c:104-119`) | Records of the immediately preceding boot of preloader, LK and Linux. **Designed to survive a warm reset.** The signature value is 0x43474244, the same as ramoops' "DBGC" (beware of the coincidence: the loader's `pmsg_take` judges by the position of the ramoops header, so do not confuse them) |
| `log_store` | **`atag,boot`** / `log_store` in `/chosen` (`log_store.c:324,463`), the SRAM header (MTK defconfig `CONFIG_MTK_DRAM_LOG_STORE_ADDR=0x0011DF00`) | SRAM `SRAM_HEADER_SIG 0xabcd1234`, DRAM `DRAM_HEADER_SIG 0x5678ef90`, log `LOG_STORE_SIG 0xcdab3412`, eMMC side `LOG_EMMC_SIG 0x785690ef` (`log_store_kernel.h:12-15`) | Keeps the preloader/LK log in DRAM, and Android reads it via `/proc` |

**Design idea (after device confirmation)**: if there is no ramoops, the loader writes the XNU log at the end of the DRAM-side buffer of `ram_console` (after `off_linux`), and after Android boots it is read via `/proc/aee` (or a self-made module). In every case this comes after obtaining the real values of `/proc/device-tree/chosen/ram_console` and `atag,boot` in Phase 0.

## 5. Items that can be postponed

| Block | MT6897 value [basis] | Relation to MT6768 | Design information on the Linux side (GPL-2.0, **reference only, no copying**) | Extent verifiable on the host |
|---|---|---|---|---|
| Clocks [S] | topckgen 0x10000000, infracfg_ao 0x10001000, apmixedsys 0x1000c000, pericfg_ao 0x11036000, vlp_cksys 0x1c013000, mfgpll 0x13fa0000, ufscfg_ao 0x112b8000 and so on [dtb:1940-2335] | Many base addresses are the same, but the mux/PLL registers all differ | `clk-mt6897*.c` (vendor), `include/dt-bindings/clock/mt6897-clk.h` | Addresses only |
| Resets [S] | `ti,syscon-reset` under ufscfg (UFS unipro/crypto/hci), TOPRGU | New | — | Addresses |
| PMIC / regulators [S/L] | **SPMI** (not pwrap): PMIF 0x1cc04000 / SPMI master 0x1cc01000. **MT6363** (main), **MT6368** (LDO + audio codec), **MT6685** (clock buffer, RTC). Charging **MT6375** (I2C 0x11f01000 @0x34) [dtb:5459] | MT6358 + pwrap **cannot be reused** | `spmi-mtk-pmif.c`, mt6363/mt6368 regulator | Partly |
| IOMMU [S] | MTK M4U-family multi-bank (**not SMMUv3**): disp 0x1e802000, mdp 0x1e810000, APU 0x19010000- | A newer generation | `mtk_iommu.c` | Partly |
| DMA [S] | GCE (CMDQ) 0x1e980000, cq-dma 0x10212000, uart-apdma 0x11300b80 | — | — | Addresses |
| UFS [S] | ufshci **0x112b0000** (`mediatek,mt8183-ufshci`), ufsphy 0x112a0000, MPHY 0x11fa0000-, MCQ queue SPI 177-184 [dtb:7969-8010] | **Code for eMMC (MSDC) cannot be reused** | `ufs-mediatek.c`, `drivers/ufs/core`. UFSHCI is a JEDEC standard, so it can be designed from the specification | Partly. If LK has already established the link, consider reusing the HCE state |
| USB [S] | SSUSB mtu3 **0x11201000**, xHCI 0x11200000, **XS-PHY** 0x11e40000 (u2) / 0x11e43400 (u3), Type-C is MT6375 TCPC, DP Alt (PS5170) [dtb:7334-7470] | mtu3 is the same family, the PHY changes from T-PHY to XS-PHY | `drivers/usb/mtu3`, `phy-mtk-xsphy.c` | Addresses |
| GPU [S] | **Mali-G615 MC6 (Valhall v11, CSF)** 0x13000000 (0x480000), IRQ JOB 586 / MMU 585 / GPU 584 / EVENT 587 / PWR 588. **GPUEB** (0x13c00000, mbox 0x13c62000, MFG_RPC 0x13f90000) handles power and DVFS. FW `mali_csffw.bin`, kbase r44p1 [dtb:8011-8340] | Code for the G52 (JM) **cannot be reused** | panthor (appears to be GPL-2.0 OR MIT), MT8196 `mtk-mfg-pmdomain.c` | None |
| Wi-Fi / BT [S/L] | CONNSYS **connac3 "soc7_0"** (0x18000000), gen4m driver, `soc7_0_ram_*` FW. The RF chip (MT6639 / MT6653?) is not in the DT [mt6897.dts:15595-15640] | Code for the MT6631 (gen2) cannot be reused | `mt6897-devs/android_vendor_mediatek_kernel_modules` (not yet fetched) | None |
| Audio [S/L] | AFE 0x11050000, codec MT6368, smart amplifiers Awinic AW883xx ×4 (i2c6), FSA4480, ADSP 0x1e000000 | Cannot be reused | `snd-soc-mt6897-afe` | None |
| Battery / charging [L] | MT6375 (charging, gauge, TCPC), charge pump UPM6720 or NU2115 (second source), gauge mm8013a, about 10200 mAh | Cannot be reused | Vendor .ko | Partly |
| Temperature [S/L] | LVTS 0x10315000, NTC on the MT6685 | New | lvts | Addresses |
| Keys [S/L] | keypad **0x1c00e000**, the power key goes via MT6363, 2 Hall sensors | Address change + via PMIC | mtk-kpd | Addresses |
| GPIO / pinctrl [S] | 0x10005000, `mt6897-pinfunc.h` | Same base, new pin table | pinctrl-mt6897 | Yes |
| I2C [S] | 14 buses (0x11d00000 and others) | New addresses | `i2c-mt65xx.c` | Yes |
| Coprocessors [S] | SCP 0x1c400000, SSPM 0x1c300000, MCUPM 0x0c070000, GPUEB, CCU, APU, ADSP | Already started by the time of LK. Do not touch | — | — |
| PCIe | 0x112f0000, **disabled** | Not used | — | — |

IRQ number conversion: the DT's SPI n → GIC INTID n+32 (uart0 = 282, UFS = 200, Mali GPU = 616). PPIs: timer INTIDs 29/30/27/26, GIC maint 25.

## 6. Values that can only be decided on the device (obtained in Phase 0)

1. LK's run-time FDT (`/sys/firmware/fdt`): ramoops (address, each zone size, ECC), `atag,videolfb` (fb base/size/pitch/orientation), ATF/TEE/GZ reservations, and the 8 GB / 12 GB memory banks.
2. `/proc/iomem`: the real kernel layout (LK's load address) and free DRAM.
3. CurrentEL at entry, the presence of GenieZone, and the trap settings of `HCR_EL2`.
4. `GICR_TYPER.VLPIS` and the frame width of the GICR.
5. Whether DRAM is retained after a warm reset (PSCI SYSTEM_RESET / TOPRGU).
6. The OVL register layout (whether L0_ADDR=0xf40 / L0_PITCH=0x044 hold), which layers of the 2 pipes LK uses, and the IOMMU state.
7. The individual unit's panel SKU (BOE / Tianma / Tianma paper) and the charge pump SKU.
8. The Wi-Fi RF chip.
