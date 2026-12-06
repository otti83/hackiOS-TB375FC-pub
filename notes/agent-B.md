# Agent B: MT6897 / Lenovo TB375FC-TB373FU hardware facts (host-side only)

Scope: Lenovo Xiaoxin Pad Pro 12.7 2025 (TB375FC PRC) / Idea Tab Pro (TB373FU ROW), MediaTek Dimensity 8300 = MT6897.
Goal: give XNU what it needs to start on MT6897 and leave an init log.
Tags: **C** = CONFIRMED (source cited). **I** = INFERRED. **L** = Lenovo-specific. **S** = SoC-common.

## 0. Sources (repo, branch, commit)

| Local path (third_party/...) | Remote | Branch | Commit | What it holds |
|---|---|---|---|---|
| lenovo/android_device_lenovo_TB375FC | LosSantosPro/android_device_lenovo_TB375FC | lineage-23.2 | 5a808ef | BoardConfig, **prebuilts/dtb/dtb.img, dtbo_TB375FC.img, dtbo_TB373FU.img, Image.gz**, modules |
| lenovo/android_device_lenovo_TB373FU | LosSantosPro/... | lineage-23.2 | 92c6b85 | thin variant; only the dtbo and the props differ |
| lenovo/TB375FC_OrangeFox_device_tree | (fork of kquieter-debug/TB375FC_TWRP_device_tree) | - | 1dc280a | prebuilt/dtb (same as dtb.img except the PMU compatible), recovery fstab, 6.1 modules |
| mt6897/LosSantosPro_android_vendor_lenovo_TB375FC | LosSantosPro/android_vendor_lenovo_TB375FC | lineage-23.2 | f057b45 | proprietary-files.txt (sparse: README, proprietary-files.txt, BoardConfigVendor.mk) |
| mt6897/LosSantosPro_android_kernel_6.1 | LosSantosPro/android_kernel_6.1 | lineage-23.2 | 2cb2e678 | GKI ACK 6.1 only, **no MTK DTS**; this commit produced the prebuilt Image.gz |
| mt6897/LosSantosPro_android_device_lenovo_TB375FC-kernel | LosSantosPro/android_device_lenovo_TB375FC-kernel | lineage-23.2 | 4c70909 | Image.gz + modules + uapi (prebuilts only) |
| mt6897/Xeno761_Aphelion-Kernel | Xeno761/Aphelion-Kernel | aphelion-public | d3a22161 | GKI 6.1.183 for TB373FU; README says "1840 x 2944 @ 144.0 Hz", 473 vendor modules; **no MTK DTS** |
| mt6897/mt6897-devs_android_kernel_6.1 | mt6897-devs/android_kernel_6.1 | lineage-23.2 | 606f36c0 | GKI ACK, no MTK DTS |
| mt6897/mt6897-devs_android_kernel_device_modules_6.1 | mt6897-devs/android_kernel_device_modules_6.1 | lineage-23.2 | 12b6f0bb (MTK ALPS08988914, 2024-06-24) | **MTK vendor tree: arch/arm64/boot/dts/mediatek/mt6897.dts (SoC), k6897v1_64.dts (MTK reference board), duchamp.dts + duchamp-mt6897-common.dtsi (POCO X6 Pro)**, mt6897 drivers. Sparse checkout: dts/mediatek, include/dt-bindings, arch/arm64/configs |

Clones are all `--filter=blob:none --depth=1`. Only the device_modules repo (DTS + dt-bindings) and the vendor repo (3 files) are checked out. Everything else is tree-only.

mt6897-devs org repos (GitHub API): device_xiaomi_duchamp-kernel, device_xiaomi_duchamp (lineage-24.0), vendor_xiaomi_duchamp, **android_vendor_mediatek_kernel_modules** (connectivity, GPU and other MTK out-of-tree drivers; a useful next clone), kernel_manifest, hardware_mediatek, and others. Same-SoC duchamp trees: Kaedo17/device_xiaomi_duchamp (derpfest-16, 0cfbcbb), and gitea th4rv4/duchamp_dump (a stock dump with a 6.1.138 kernel). Not found: `mt6897a/android_kernel_xiaomi_duchamp` and `mt6897-devs/android_device_xiaomi_duchamp` (they are private or do not exist). The mt6897a user hosts a manifest and OTA repos only.

Decoded blobs, written by my own FDT parser (`third_party/mt6897/decoded/fdt2dts.py`, pure Python, run with `python -I`):
- `decoded/TB375FC_dtb.dts`: from the Android DT-table image (magic d7b7ab1e). It holds 1 entry, FDT v17, 411816 B. **Line numbers below, written dtb:NNNN, refer to this file.**
- `decoded/TB375FC_dtbo.dts` and `decoded/TB373FU_dtbo.dts`: overlays with 69 fragments. Cited as dtbo:NNNN.
- `decoded/TB375FC_Image_kconfig.txt`: the IKCONFIG of the prebuilt Image.gz.
- Vendor source is cited as `mt6897.dts:NNNN` (device_modules repo, arch/arm64/boot/dts/mediatek/).

The Lenovo base DTB is MediaTek's stock `mt6897.dts` compiled (model "MT6897", compatible "mediatek,MT6897"; values match mt6897.dts line for line). Lenovo's board data is all in the dtbo.

## 1. Boot chain / images (L, C)

| Item | Value | Source |
|---|---|---|
| Stock kernel | **6.1.138-android14-11-gfdf3de8ccf1b** (vermagic of the stock .ko) | panel-nt36532-dsi-vdo-boe.ko modinfo |
| Lineage prebuilt kernel | 6.1.173-android14-11-g2cb2e678e9eb, clang 17.0.2 r487747c. 4K pages, VA_BITS=39, NR_CPUS=32, HZ=250, PSTORE_RAM=y, SERIAL_8250=y, EARLYCON=y, GIC_V3_ITS=y | Image.gz banner + IKCONFIG |
| Image header | text_offset 0x0, image_size 0x22b0000, flags 0xa (LE, 4K, anywhere) | Image.gz bytes 8..24 |
| Boot header | **v4**: boot / vendor_boot / init_boot split, A/B, virtual A/B | TB375FC BoardConfig.mk |
| mkbootimg | base 0x40000000, kernel_offset 0, ramdisk_offset 0x26f00000, tags/dtb_offset 0x07c80000, pagesize 4096. OrangeFox uses base 0x3fff8000 + 0x8000 (same 0x40000000) | BoardConfig.mk (both) |
| Cmdline | `bootopt=64S3,32N2,64N2 firmware_class.path=/vendor/firmware` (vendor cmdline). The DTB /chosen/bootargs adds `console=tty0 ... 8250.nr_uarts=4 androidboot.hardware=mt6897 vmalloc=400M swiotlb=noforce`. **No `console=ttyS*` / earlycon in production.** | BoardConfig; dtb:128; mt6897.dts:166 |
| DTB location | DTB in vendor_boot (`TARGET_PREBUILT_DTB`); separate dtbo partition (8 MiB) | BoardConfig |
| Partition sizes | boot 64 MiB, vendor_boot 64 MiB, init_boot 8 MiB, dtbo 8 MiB, super 9663676416 (Lineage) / 9126805504 (OrangeFox) | BoardConfig |
| Filesystems | erofs on super sub-partitions, f2fs on /data and /metadata | fstab.mt6897 |
| Storage | **UFS** (no eMMC in use) | fstab, dtb ufshci okay |
| TEE | beanpod / Microtrust (isee-ffa.ko, `utos` microtrust,real-drv=1 dtbo fragment 36), plus mobicore/trusty nodes. FF-A enabled (`memory-ffa-enabled`) | README, dtb:1218, 1324-1334 |

By-name partitions seen in the fstabs and scripts: preloader_{ufs,emmc,raw}_{a,b}, **lk / lk1**, bootloader2, tee1/2, gz1/2, sspm1/2, mcupm1/2, scp1/2, spmfw, dpm1/2, gpueb, vcp, ccu, apusys1/2, mvpu_algo1/2, audio_dsp, connsys_bt/wifi/gnss, md1img/md1dsp/md3img/modem (not used: `md_disable`), boot, vendor_boot, init_boot, dtbo, odmdtbo, vbmeta(_system,_vendor), super, userdata, metadata, misc, para, boot_para, expdb, **mrdump**, **pstore**, proinfo, nvram/nvdata/nvcfg, persist, protect1/2, seccfg, frp, otp, logo, lenovocust, lenovoraw, pvmfw, rescue, mcf_ota.

## 2. TB375FC vs TB373FU (C)

- The base DTB is identical. The dtbo files differ **only** in `product_region { region/magic = "PRC" | "ROW" }` (dtbo:95-96, `diff` of decoded files), and in the AVB salt of the ROW dtbo (TB373FU BoardConfig).
- Neither variant has a modem: dtbo fragment 7 `mddriver { ref-args = "md_disable" }`. The SIM hot-plug EINT fragments exist, but no cellular hardware is shipped (README: "no cellular").
- RAM / storage: 8/128, 8/256, 12/256 GB (README, not in the DT; LK patches /memory at runtime). Moto Pad 60 Pro (XT2571-1) is the same hardware (README TB373FU).
- Firmware: TB375FC runs ZUXOS 1.5.10.060; TB373FU runs ZUI 17.5.10.043. The ROW bootloader verifies the dtbo AVB hash.
- `/firmware/android/hardware` is overridden to **"mt8792"** in the dtbo (fragment 4, both variants). This is the tablet marketing ID of this die (I). `androidboot.hardware=mt6897` stays in bootargs.
- One small difference between the two DTBs: the Lineage dtb.img has `pmu-a715` compatible "arm,cortex-a710-pmu", while the OrangeFox dtb has "arm,armv8-pmuv3" (dtb:1044). This does not matter.

## 3. SoC facts table

Column legend:
- "Reuse" = reusable from the MT6768/MT6833 HakiOS port.
- "1st boot" = needed for XNU's first boot plus the init log.
- Linux references are GPL-2.0: read them for register semantics only, never copy code into APSL/XNU.

| Block | MT6897 facts (C unless marked) | MT6768 port value (soc/mt6768.toml) | Reuse? / change | Linux design ref | Verifiable w/o device | 1st boot |
|---|---|---|---|---|---|---|
| CPUs | 8 cores. cpu0-3 Cortex-A510 MPIDR 0x000-0x300 (cluster0). cpu4-6 A715 0x400-0x600 (cluster1). cpu7 A715 0x700 (cluster2, prime). Node names cpu@100.. do not match the reg; **use reg**. `core_shift=8` (Aff1), all in one Aff2 domain. ARMv9.0. (dtb:138-200; mt6897.dts cpus) | 8 cores, Aff1, big=[6,7] | Same scheme. big_cores=[4..7], prime=7. New cores: A510/A715 (FEAT_SVE2, BTI, PAC, MTE optional, no AArch32 at EL1 on A715; allow_mismatched_32bit_el0) | arch/arm64 | Yes (DT). The CPU feature IDs need the device | **Yes** |
| Enable method | `enable-method="psci"`, `/psci compatible "arm,psci-1.0", method "smc"` (dtb:427-430; mt6897.dts:541). Idle states via PSCI suspend params 0x10000 / 0x1010001 / 0x2010007 / 0x201000f.. (dtb:270+) | psci smc | **Same**. SMCCC conduit = SMC. PSCI 1.0 lets CPU_ON reuse the existing path | drivers/firmware/psci | Yes | **Yes** |
| ATF / TF-A | node `atf-logger` "mediatek,tfa_debug" (dtb:392). **No static ATF reserved region in the DT.** LK/ATF inject reserved-memory at runtime (the base DT has only 4 regions, see §4) | from loader | Must read /proc/iomem or LK's runtime FDT | - | **No** (device) | Yes (avoid) |
| GIC | **GICv3** "arm,gic-v3", #interrupt-cells=**4** (4th cell = PPI partition), GICD **0x0c400000** (0x40000), GICR **0x0c440000** (size 0x200000 = 0x40000 per CPU for 8 CPUs, i.e. 4x64K frames per CPU, so GICv4-style VLPI frames are likely; I), 1 redist region, maint IRQ PPI 9. PPI partitions: cluster0 = cpu0-3, cluster1 = cpu4-7. **No ITS / msi-controller node.** Other blocks: "mediatek,gic500" at 0x0c000000 (0x400000) and "mediatek,gic_cpu" 0x0c400000 (mt6897.dts:6546-6554) (dtb:431-452; mt6897.dts:547-556, "TODO: please check interrupt controller again") | gic_dist 0x0c000000, redist 0x0c040000 | **Change addresses** (dist and redist both move by +0x400000). If XNU's GICv3 code assumes a 0x20000 redist stride, it must walk GICR_TYPER.Last instead | drivers/irqchip/irq-gic-v3.c | Partly. Frame stride and GICR_TYPER need the device | **Yes** |
| Arch timer | "arm,armv8-timer", PPIs **13 (sec phys), 14 (NS phys), 11 (virt), 10 (hyp)**, level-high, **clock-frequency 13 MHz** (0xc65d40) (dtb:1370-1376; mt6897.dts:1122-1128) | (13 MHz on MT6768 too; I) | Same | - | Yes | **Yes** |
| DRAM | Base **0x40000000** (memory node + BOARD_KERNEL_BASE). The DT carries a placeholder `reg=<0 0x40000000 0 0x40000000>` (1 GiB) that LK rewrites (dtb:1066; mt6897.dts:820-822). Real size 8 GB or 12 GB per SKU (README). 8 GB maps to 0x40000000-0x23fffffff (I) | base 0x40000000 | Same base. More than 4 GB, so XNU needs >32-bit PA handling and multiple banks (I) | - | Base yes, sizes and holes no | **Yes** |
| Reserved memory (static) | ccci-dpmaif-cache 0x190000, ccci-dpmaif-nocache 0x50000 no-map (both alloc in 0x40000000+0xf0000000), ssmr CMA 0x10000000 reusable (align 16M), mkp 0x10000 in 0x40000000..+0x10000 (dtb:1171-1204; mt6897.dts:892-925) | - | All dynamic. The rest (TEE, GZ, SCP "mediatek,reserve-memory-scp_share" dtb:11548, SSPM, MCUPM, GPUEB, connsys EMI, framebuffer, ATF, ramoops) is **injected by LK at runtime** | - | **No** | Yes (must avoid) |
| pstore / ramoops | **Not in any static DT** (no ramoops in dtb, dtbo or vendor dts). CONFIG_PSTORE_RAM=y is built into GKI, so LK must add a `ramoops` reserved-memory node at boot (I). A `pstore` partition exists too. Address, size, record/console/pmsg sizes: **unknown, read on device** (/proc/iomem, /sys/module/ramoops/parameters/*, /sys/firmware/fdt) | template [ramoops] keys | Same mechanism as the MT6768 template | fs/pstore/ram.c | **No** | **Yes (log path)** |
| Framebuffer | `mtkfb` "mediatek,mtkfb" with no reg (dtb:5439). LK framebuffer is a runtime reserved region (I). Panel 1840x2944 portrait (Aphelion README "1840 x 2944"). OrangeFox TW_THEME portrait + touch swap XY | fb_base from LK | Must read on device. **Dual-DSI: LK's fb may be split between 2 OVL/DSI pipes** (I) | drivers/gpu/drm/mediatek (vendor) | No | Optional (fb log) |
| UART | 4x "mediatek,mt6577-uart" (8250-compatible, 16550 + MTK extensions): **uart0 0x11001000** SPI 250, uart1 0x11002000 SPI 251, uart2 0x11003000 SPI 252, uart3 0x11004000 SPI 253 (`uart3-def-enable`, `uart3-def-addr=0x11036050` = a pericfg_ao register). APDMA "mediatek,mt6985-uart-dma" 0x11300b80.. SPI 219-226 (dtb:4680-4735; mt6897.dts:5156-5199). None is disabled, but **no console= in production** | uart0 0x11002000 | **Change base** to 0x11001000 (uart0). Register layout is the same 8250 with 4-byte regs (I) | drivers/tty/serial/8250/8250_mtk.c | Yes (DT) | Useful if reachable |
| UART reachability | **The pogo keyboard connector carries UART3**: tn_keyboard uart-tx GPIO181 / rx GPIO180 with pinmux func 2 = UTXD3/URXD3 (dtbo:7-60; mt6897-pinfunc.h:1148). Also tx-en GPIO71, power-en GPIO61, plug GPIO26. This is a possible debug UART through the keyboard pogo pins, but voltage, level shifting and pin order are unknown (I) | - | New: consider UART3 at 0x11004000 as the log path if pogo pins can be probed | - | No | Optional |
| Watchdog / reset | **TOPRGU 0x1c00a000** (size 0x100) "mediatek,mt6897-wdt","mediatek,mt6589-wdt". reboot-mode at offset 0x24, mask 0xf (recovery=2, bootloader=3, ddr-reserve=6...) (dtb:4736-4752; mt6897.dts:5200) | toprgu 0x10007000 | **Change address** (moved into the VLP domain). Register layout is mt6589-compatible (I). ddr-reserve mode matters for keeping DRAM across a WDT reset | drivers/watchdog/mtk_wdt.c | Yes | **Yes** (reset / kick) |
| SPM / power | SPM "mediatek,sleep" **0x1c001000** (SPI 320) (mt6897.dts:13895). **scpsys "mediatek,mt6897-scpsys" 0x1c001000** #power-domain-cells=1, with ifr/nemi/semi bus regmaps and an HW voter 0x10320000 (dtb:2193; mt6897.dts:1523). GPU domains: separate "mediatek,mt6897-gpusys" 0x13f91000 (dtb:2059) | spm 0x10006000 | **Change**. MT6897 adds a hardware voter (hwv) and VLP; bus-protect differs | mtk-scpsys-mt6897.ko (vendor), drivers/pmdomain/mediatek | Partly | Defer (if LK leaves the domains on) |
| Clocks | topckgen **0x10000000**, infracfg_ao **0x10001000**, apmixedsys **0x1000c000**, pericfg_ao 0x11036000, vlp_cksys **0x1c013000**, vlpcfg_bus 0x1c00c000, hwv 0x10320000, ifr_bus 0x1002c000, mfgpll 0x13fa0000, mfgscpll 0x13fa0c00, mminfra_config 0x1e800000, ufscfg_ao 0x112b8000, ufscfg_pdn 0x112bb000 (dtb:1940-2335). Fixed: clk26m, clk13m, clk32k, ulposc | topckgen / infracfg / apmixed same addresses | Bases mostly the same. Muxes and PLL registers all differ (clk-mt6897*.ko). The MT6768 cpufreq ARMPLL poke **must not** be reused: MT6897 uses `mediatek-cpufreq-hw` (cpuhvfs@114400, MCUPM 0x0c070000) | clk-mt6897*.c (vendor), include/dt-bindings/clock/mt6897-clk.h | Yes (addresses) | Defer |
| Resets | ti,syscon-reset under ufscfg_ao/pdn (UFS unipro/crypto/hci). TOPRGU for SoC reset | - | New | - | Yes | Defer |
| PMIC | **SPMI, not pwrap**: "mediatek,mt6897-spmi" PMIF **0x1cc04000** / SPMI-master 0x1cc01000, PMIF-P 0x1cc06000 / master-P 0x1cc00000 (dtb:5459). Devices: **MT6363** (pmic@4, main buck/LDO, pinctrl, auxadc, consys), **MT6368** (second_pmic@5, LDOs + audio codec mt6368-sound + accdet), **MT6685** (clkbuf + RTC + TIA NTC thermal, "mt6685_mfd"), MT6315 (regulator module present, buck for CPU/GPU; I). Charger **MT6375** on I2C 0x11f01000 @0x34 (charger, gauge, TCPC, ADC). The pwrap-partition-* nodes at 0x10400000.. are legacy aliases only (dtb:7132). `logstore pmic-register 0xa0d` (dtb:457) | pwrap 0x1000d000 + MT6358 | **New driver needed** (SPMI/PMIF). Not needed for first boot if LK leaves the rails on. Power-key and RTC go through MT6363/MT6685 | spmi-mtk-pmif.c (GPL), mt6363/mt6368 regulator drivers | Partly | Defer (needed for power key and battery) |
| Regulators | mt6363 vbuck2 always-on, vsram_modem; mt6368 vtp 2.8-3.3V boot-on (dtbo fragments 34, 35, 44); rt5133/rt6160 present (modules) | - | - | vendor | - | Defer |
| IOMMU | MediaTek M4U-style IOMMUs, **not SMMUv3**: disp-iommu "mediatek,mt6897-disp-iommu" **0x1e802000** SPI 442 (dtb ~11020), mdp-iommu 0x1e810000, APU iommus 0x19010000-0x19019000, banks at 0x1e803000.. Each has power-domain plus larbs. SMI common/larbs feed them | MT6768 m4u (if used) | New generation (multi-bank, mminfra domain). Display scanout from LK runs with the IOMMU off or in a secure bypass (I) | drivers/iommu/mtk_iommu.c (+vendor mtk_iommu.ko) | Partly | Defer |
| DMA | GCE (CMDQ) "mediatek,mt6897-gce" 0x1e980000 (dtb ~7627), cq-dma 0x10212000, uart-apdma 0x11300b80 | - | - | - | Yes | Defer |
| Storage | **UFS**: ufshci "mediatek,mt8183-ufshci" **0x112b0000** (0x3000), SPIs 168, 177-184 (MCQ queues). ufsphy "mediatek,mt8183-ufsphy" 0x112a0000. UFS MPHY regs 0x11fa0000-0x11fab000. Clocks ufs_sel / ufs_fde / unipro; resets unipro/crypto/hci; quirks: pmc-via-fastauto, broken-rtc, rtff-mtcmos (dtb:7969-8010; mt6897.dts:7473-7482). msdc mmc@11240000 "mediatek,mt6897-mmc" (SD) okay, 0x11242000 disabled | msdc0 0x11230000 **eMMC** | **Not reusable**: needs a UFSHCI (JEDEC standard, so XNU's generic AHCI/NVMe paths do not apply; write a UFSHCI + UniPro driver). LK has the link up, so reuse the HCE state if possible (I) | drivers/ufs/host/ufs-mediatek.c, drivers/ufs/core | Partly | Defer (root FS stage) |
| USB | SSUSB "mediatek,mtu3" **0x11201000** (+0x11203e00 ippc) SPI 160, xHCI "mediatek,mtk-xhci" 0x11200000 SPI 161, XS-PHY "mediatek,mt6897-xsphy" 0x11e40000 (u2) / 0x11e43400 (u3). Type-C via MT6375 TCPC; PS5170 DP redriver plus usb-dp-selector (DP alt mode) (dtb:7334-7470) | (MT6768 musb/mtu3?) | MTU3 is the same family; PHY changes from T-PHY to **XS-PHY** | drivers/usb/mtu3, drivers/phy/mediatek/phy-mtk-xsphy.c | Yes | Defer (a USB-gadget log would be nice) |
| PCIe | pcie@112f0000 "mediatek,mt6897-pcie" **disabled** | - | not used | - | - | No |
| Display | dispsys0_config **0x14000000**, mmsys1 0x14200000, ovlsys0 0x14400000, ovlsys1 0x14600000. OVL: disp-ovl0-3 0x14402000-0x14405000, disp1-ovl0-3 0x14602000-0x14605000. **DSI0 0x1400d000** SPI 368, **DSI1 0x1420d000**. DSC wrap0 0x1400c000, wrap1 0x1420c000. MIPI-TX 0x11e50000 / 0x11e60000. disp_pwm0 0x1100e000 (dtb:2082-2105, 8428-8551, 11202) | mmsys 0x14000000, ovl0 0x1400b000 | **OVL moved to ovlsys** (0x14402000). "display-ovl-flip" must be redone for two pipes | drivers/gpu/drm/mediatek (vendor mediatek-drm.ko) | Partly | Optional |
| Panel (L) | Novatek **NT36532** (TDDI: display + touch), DSI **video mode**, **dual-DSI** (dsi0 master; dsi1 `mediatek,dual-dsi-slave`), DSC wrap1 enabled, `is-tablet`. 3 panel SKUs: "boe,nt36532,dsi,vdo", "tianma,nt36532,dsi,vdo", "tianma,paper,nt36532,dsi,vdo" (matte "paper" version). Modes: 30/60/120/144 Hz. Driver "boe wqxga2944 Panel Driver" (MediaTek author, GPL). 2944x1840 (1840 wide in portrait). GPIOs: reset 41, vddio 63, led_en 64, bias_p 187, bias_n 186. Gate IC on i2c@11280000 @0x11 ("mediatek,gate-ic-i2c") (dtbo:300-420; panel-nt36532-dsi-vdo-{boe,tianma,tianma-paper}.ko) | single panel | New | panel .ko (binary), mediatek-drm-panel-drv | DSC parameters are in the binary .ko only | Optional |
| Backlight (L) | `mtk_leds` "mediatek,pwm-leds": lcd-backlight via disp_pwm0, max 4095 (12-bit), led-mode 5 (dtbo fragment 9). `i2c_lcd_backlight@36` nodes on i2c 0x11cc3000 / 0x11f00000 also exist (dtb:537, 1038) | - | New | leds-mtk-pwm | Partly | Optional (LK leaves it on) |
| Touch / pen (L) | **Novatek NT36532 over SPI2** ("novatek,NVT-ts-spi", 9.6 MHz SPI), irq GPIO9, reset GPIO60, pen support (Lenovo Tab Pen Plus). Firmware novatek_ts_fw_{boe,tm}.bin. 18x36 channels. Stock nt36532.ko patched by LosSantosPro | MT6768 touch-td4160 | New | nt36532.ko (binary) | No | Defer |
| GPU | **Mali-G615 MC6 (Valhall, CSF)** "mediatek,mali","arm,mali-valhall" **0x13000000** size 0x480000. IRQs JOB SPI 586, MMU 585, GPU 584, EVENT 587, PWR 588. system-coherency 0. Protected-memory allocator via GPUEB 0x13c2f000. **GPUEB** (GPU embedded MCU, "mediatek,gpueb" 0x13c00000) does power/DVFS; the mali node has no power-domains. gpufreq 0x13fbf000. Top OPP 0x53724e00 = 1.40 GHz @ 0.93 V. Firmware **mali_csffw.bin** (/vendor/firmware). kbase **r44** (mali_kbase_mt6897_r44.ko) (dtb:8011-8340) | mali 0x13040000 (G52, JM) | **Not reusable**: CSF needs firmware load, MCU, GPUEB IPC | kbase r44 (GPL) | No | Defer |
| Wi-Fi / BT (S/L) | Integrated CONNSYS **connac3 "soc7_0"**: wifi "mediatek,wifi" 0x18000000 (0x700000), SPIs 889 / 613, EMI 0x1400000 (≤0xc0000000). consys "mediatek,mt6897-consys-atf" (regs 0x18000000-0x18070000, +SPM, +TOPRGU). conn_scp. EMI 0xc00000 (bt 0x2e0000, gps 0xa0000, wifi 0x300000). connfem lists FEM combos. Firmware soc7_0_ram_{mcu,bt}_{1,1a,1b}_1_hdr.bin, wfnv soc70. Drivers wlan_drv_gen4m_6897.ko, bt_drv_6897.ko, conninfra. A-die / RF chip **not named in the DT** (MT6639 vs MT6653 is an open question) (mt6897.dts:15595-15640; vendor proprietary-files.txt) | connsys-mt6631 (gen2) | **Not reusable** (gen4m / connac3) | android_vendor_mediatek_kernel_modules (mt6897-devs) | No | Defer |
| Audio | AFE "mediatek,mt6897-sound" 0x11050000, codec **MT6368** (SPMI), 4x **Awinic AW883xx** smart-PA on i2c6 (aw883xx @0x34-0x37; rt5512 disabled), FSA4480 USB-C audio switch on i2c7 @0x43, ADSP 0x1e000000 (dtbo fragments 27, 29) | MT6358 codec | New | snd-soc-mt6897-afe | - | No |
| Battery / charger (L) | MT6375 (charger + gauge + TCPC) on i2c5 0x11f01000@0x34. Dual charge pumps: UPM6720 (master 0x65 / slave 0x66) **or** NU2115 (0x6d / 0x6e) on i2c10 0x11b72000 (dtbo 67, 68; second-source parts). Gauge **mm8013a** (mm8013a_gauge.ko). ~10200 mAh | MT6358 gauge | New | mt6375-*.ko | Partly | No |
| Thermal | LVTS "mediatek,mt6897-lvts" 0x10315000. MT6685 TIA NTC thermistors (1cc03554..). Thermal zones in dtbo fragment 54 | - | New | lvts | - | No |
| Keys | keypad "mediatek,kp" **0x1c00e000** SPI 138 (edge). Power key via PMIC MT6363. Hall sensors hall_1/hall_2 (dtbo 58/62) | kp 0x10010000 | Change address | mtk-kpd | Yes | Defer |
| GPIO / pinctrl | gpio/pinctrl 0x10005000 (+IOCFG banks), "mediatek,mt6897-pinctrl". Pin functions in include/dt-bindings/pinctrl/mt6897-pinfunc.h | gpio 0x10005000 | Same base, new pin table | pinctrl-mt6897 (vendor) | Yes | Defer |
| I2C | 14 controllers "mediatek,mt6897-i2c": 0x11d00000, 11d01000, 11b70000, 11f00000, 11b71000, 11f01000, 11280000, 11d02000, 11cc0000, 11cc1000, 11b72000, 11b73000, 11cc2000, 11cc3000 (i2c0-13, dtb:9-23) | - | New addresses | i2c-mt65xx.c | Yes | No |
| Co-processors | SCP 0x1c400000 (2 MiB SRAM) + cfg 0x1cb21000, firmware remoteproc_scp. SSPM 0x1c300000. MCUPM 0x0c070000. GPUEB 0x13c00000. CCU 0x1b080000. APU/MDLA 0x19xxxxxx. ADSP 0x1e000000. VCP (partition). SCMI over mbox to SSPM / tinysys (dtb:1139-1168) | scp 0x10500000 | New | - | Yes | No (they are already running from LK) |
| DRAMC / EMI | dramc 0x10230000.. (4 channels), EMI 0x10219000, emi-mpu. DRAM reservation through EMI-MPU is set by ATF / LK | - | - | - | - | No |
| Timer (SoC) | timer-mediatek.ko present (the CPUXGPT / sys-timer at 13 MHz) | - | arch timer is enough | - | - | No |

IRQ note: DT SPI n means GIC INTID n+32 (e.g. uart0 = INTID 282, UFS = 200, Mali GPU = 616). PPIs: timer INTIDs 29/30/27/26, GIC maint 25.

## 4. Memory map summary (for loader.toml)

- DRAM: 0x40000000 upward. Size comes from LK (8 or 12 GB). Expect banks above 4 GB (the alloc-ranges mention up to 0x1_3000_0000). **I**
- Static reserved: see the table. Everything else is runtime. For HakiOS `[loader] kernel_load / xnu_base / scratch / [ramoops] / [display]`, **every value must be read on the device** from `/proc/iomem`, `/sys/firmware/fdt` (the LK-patched FDT, which is the best source: it contains the ramoops, framebuffer, ATF and TEE nodes) and `/sys/module/ramoops/parameters`.
- I/O window: peripherals span 0x0c000000 (GIC / MCUSYS) to 0x1f8xxxxx (MDP/MML 0x1f800000). This is wider than MT6768's 0x0c000000+0x14000000 (which ends at 0x20000000), so a single 0x0c000000..0x20000000 window still covers everything in this DT (C, highest node 0x1f816000).

## 5. What can be reused from the MT6768 port (summary)

- Same: PSCI/SMC boot, GICv3 (new addresses), arch timer at 13 MHz, 8250-style MTK UART (new base), DRAM base 0x40000000, LK hands over an FDT, the topckgen/infracfg/apmixed/gpio base addresses.
- Different and needed early: GIC addresses (+0x400000), UART0 base 0x11001000, TOPRGU 0x1c00a000, keypad 0x1c00e000, SPM 0x1c001000, and the 4-cell GIC interrupt specifiers (#interrupt-cells=4) in XNU's DT parser.
- Different and deferrable: storage (UFS, not eMMC), PMIC over SPMI (not pwrap), GPU (CSF G615 + GPUEB), display (dual-DSI + DSC, OVL in ovlsys), connsys gen4m, cpufreq-hw (no ARMPLL poke).

## 6. Open questions (need the device or more sources)

1. LK runtime FDT: the ramoops base, size, record/console/ftrace/pmsg sizes; the framebuffer base/size/pitch; ATF/TEE/GZ regions; the real /memory banks per 8 GB / 12 GB SKU. Dump `/sys/firmware/fdt` and `/proc/iomem` as root.
2. Is any UART reachable? Production has no console. Candidates: **UART3 via the pogo keyboard pins** (GPIO180/181), or test pads for UART0. Pin order and voltage are unknown.
3. GIC redistributor stride: 0x40000 per core suggests GIC-600 with GICv4 / VLPI frames (or simply an oversized range). Check GICR_TYPER / GICD_PIDR2 on the device.
4. Does LK leave DSI/OVL scanning a framebuffer that XNU can write to, given that the dual pipe is split? LK logo partition behavior.
5. CONNSYS A-die part number (MT6639 / MT6653?). Check android_vendor_mediatek_kernel_modules plus the boot log.
6. Which `ddr-reserve` / WDT mode keeps DRAM across a watchdog reset on MT6897 (needed for the fbdiag marker approach).
7. Whether the Kompanio / "mt8792" firmware ID changes LK behavior versus phone MT6897 (duchamp).
8. Which charge-pump second source (UPM6720 vs NU2115) and which panel SKU (BOE / Tianma / Tianma-paper) a given unit has. LK cmdline / `lcm` info on the device.
