# MSDC1 (microSD) driver for XNU: survey of code we can reuse (2026-11-30)

This survey only reads code. No device or adb was touched.
Tags: **[V]** verified (file:line, commit or URL); **[I]** inferred.
Paths: `UFC` = `third_party/ufs-compare`. `VND` = the vendor tree `mt6897-devs/android_kernel_device_modules_6.1` @ `12b6f0bb` (2026-11-19). It is a blobless clone, so files were read with `git show HEAD:<path>`.

## 0. Conclusion

- **No MSDC1/SD driver exists for XNU on this device or SoC.** UniXNU has none, and neither do the HakiOS forks or UniXNU-tb375fc.
- **The closest reusable code is first-party (HakiOS, MT6768).** Three pieces:
  - `hakios.mtk_emmc.c`: an XNU MSDC0 PIO block driver, read only. It assumes LK already set up the card.
  - `msdc.h`: the loader's register layer.
  - `msdc1_probe`: the CMD0/CMD8 probe in our loader.
- **The best permissively licensed SD protocol layer is OpenBSD `sys/dev/sdmmc`** (ISC). It has already been ported to IOKit once, in Sinetek-rtsx.
- **The MSDC host logic exists only under GPL**: Linux mtk-sd/mtk-mmc and U-Boot mtk-sd. We use it as reference for the register sequence only.
- **The genuinely new work** is the MT6368 VMCH/VMC regulators over SPMI. Nothing in our tree speaks SPMI.

## 1. Inventory

| # | Implementation | License | Commit | Maturity | Card init | UHS/tuning | DMA | IRQ | Block layer |
|---|---|---|---|---|---|---|---|---|---|
| P1 | UniXNU org (20 repos listed: ShengUfs, RamBlock, VirtioMmioBlock, …) | – | api.github.com/orgs/UniXNU/repos, 2026-11-30 | **No SD/MMC/MSDC repo** [V]; the list was truncated after ~20 repos, so absence is [I] for the rest | – | – | – | – | – |
| P1 | `UFC/UniXNU-tb375fc` @ cc4da0e | – | – | grep msdc/mmc: nothing [V] | – | – | – | – | – |
| P1 | Our `mtkloader.c` `msdc1_probe` / `msdc_self_test` (`notes/review-autoreturn/src/mtkloader.c:2607-2766`) | ours | – | Diagnostic only. Written for **MT6768**: MSDC0 is eMMC and the comment names the MT6358 PMIC (2607-2611) [V]. It is under `#if MSDC_TEST`, default 0 (102-104) [V]. **No TB375FC run log found** [V grep]. `HAKIOS_SOC_MSDC0` is undefined on TB375FC, so there is no eMMC path (135-141, `port/soc/mt6897.toml:36` "There is NO msdc0") [V] | MSDC1 does only CMD0 and CMD8 (2634-2645), with no clocks, power or pinmux | no | no (PIO) | poll | – |
| P2/3 | HakiOS `hakios.mtk_emmc.c` (`UFC/Hackios-mt6833-port/mtk/mt6768/drivers/storage/`, 478 lines) @ c24467f | APSL-2.0 per LICENSE "drivers/" clause [I: the path sits under mtk/] / MIT (loader `msdc.h`) | c24467f | Built and used as the root on X6826B. Measured at 11 MB/s in PIO (header comment, lines 1-20) [V] | **None**: LK leaves the card in TRAN (line 11) [V] | no | PIO only | poll | cdevsw/bdevsw `buf` strategy, **read only** (17-18, 296) [V]. Not IOKit |
| P2/3 | HakiOS loader `msdc.h` (196 lines) | MIT | same | Register map from Linux mtk-sd; defines `MSDC1_BASE 0x11240000` [V `msdc.h:18-19`] | CMD17/18/12 | no | PIO | poll | – |
| P3 | Sinetek-rtsx (github.com/cholonam/Sinetek-rtsx) | No LICENSE file [V]. Embedded OpenBSD `sdmmc*.c` is ISC; the rtsx glue is [I] | HEAD 2026 | Experimental; "High-Speed mode only" [V README] | OpenBSD sdmmc | no | rtsx | IOKit work loop | `SDDisk.cpp` (IOBlockStorageDevice [I by name]) |
| P3 | RealtekCardReader (0xFireWolf) | BSD-3-Clause [V README] | v0.9.8 beta | Beta; written "from scratch" against Linux 5.11 [V] | own SD stack, SDSC/HC/XC | UHS-I SDR12…104/DDR50 [V] | PCIe/USB Realtek | IOKit | IOBlockStorageDevice [I] |
| P3 | Apple AppleSDXC / VoodooSDHC | proprietary / old | – | SDHCI/PCI only. Not applicable to MSDC [I] | – | – | – | – | – |
| P4 | Linux mainline `drivers/mmc/host/mtk-sd.c` (`UFC/tb375fc-linux`, v7.2, 3406 lines) | GPL-2.0 | a887fcc | Mature. **No mt6897 compatible.** Closest are mt8189/mt8196 (`mtk-sd.c:678-728`) [V] | mmc core | full | GPD/BD DMA | yes | mmc core |
| P4 | VND `drivers/mmc/host/mtk-mmc.c` (3628) + `.h` (572); CONFIG_MMC_MTK_PRO | GPL-2.0-only [V :1, :3627] | 12b6f0bb | **Production driver for this SoC**: `mt6897_compat` (334-355) and the `mediatek,mt6897-mmc` match (396) [V]. VND `mtk-sd.c` has no mt6897 [V] | mmc core | tuning, `new_tx/rx_ver V1`, `enhance_rx` | GPD/BD, `support_64g` | yes | mmc core |
| P4 | VND `cust_mt6897_msdc.dtsi` | GPL-2.0 | 12b6f0bb | Board template [V] | | | | | |
| P4 | tb375fc-linux DT | – | a887fcc | `mt6897-lenovo-tb375fc.dts` and `mt6897.dtsi` have **no mmc node** [V grep]. SPMI PMIF has `mediatek,mt6897-spmi` (`spmi-mtk-pmif.c:890`) and `mt6368-regulator.c` exists [V] | – | – | – | – | – |
| P5 | U-Boot `drivers/mmc/mtk-sd.c` (Weijie Gao, MediaTek 2018) | GPL-2.0 [V raw.githubusercontent u-boot master] | master | Mature for mt7620…mt8516/8189. No mt6897 [V] | U-Boot mmc core | `execute_tuning` behind MMC_SUPPORTS_TUNING. **No voltage switch: 3.3 V only** [V] | PIO, or DMA on mt8183/8189 [V] | poll | blk uclass |
| P5 | EDK II / Mu | – | – | **No MediaTek MSDC Dxe found** [V web search]. A generic `MdeModulePkg/Bus/Sd/SdDxe` (BSD-2-Clause-Patent) and `DwMmcHcDxe` exist [I license] | | | | | |
| P5 | OpenBSD `sys/dev/sdmmc` (`sdmmc.c`, `sdmmc_mem.c` ~1100 lines) | **ISC** [V header, Uwe Stuehler 2006] | master | Mature, host-agnostic `sdmmc_chip_functions` | full SD/MMC init, CSD/CID/SCR decode, CMD6 [V] | 1.8 V switch (`sdmmc_mem_signal_voltage`) and tuning [V] | host-defined | host | `sdmmc_mem_read/write_block` (CMD17/18/24/25) [V] |
| P5 | FreeBSD / NetBSD / OpenBSD MediaTek host | – | – | **None found**. FreeBSD has only a copy of the `mtk-sd.yaml` binding, and an unmerged MT7620 patch from 2021 [V web search] | | | | | |
| P5 | hakios-uefi (U-Boot overlay, @93e98ee) | – | – | No board profile and no mtk-sd source in the tree [V `README.md`] | | | | | |

## 2. MT6897 MSDC1 specifics

Unless noted, everything below comes from `third_party/mt6897/decoded/TB375FC_dtb.dts`.

### Node (`:7522-7549`) [V]

- `reg`: MSDC at 0x11240000 (+0x1000); `top_base` at 0x11e00000 (+0x1000).
- IRQ: GIC SPI 0xa6 (166), level-high.
- Bus: `bus-width 4`, `max-frequency 200 MHz`, `ocr-voltage 0x70000`, `no-mmc`, `no-sdio`.
- Speed modes: HS, SDR12/25/50/104, DDR50.
- Card detect: `cd-gpios = <&pio 33 0>`.
  - Board DT flag 0 means active-high. The VND dtsi says `GPIO_ACTIVE_LOW` [V `cust_mt6897_msdc.dtsi`].
  - So the polarity must be checked on the device [I].

### Clocks [V]

The DT `clocks` (`:7526`) and the VND clk sources agree:

| DT name | Clock | Register |
|---|---|---|
| `source` | topckgen (0x10000000) id 24 = `CLK_TOP_MSDC30_1_SEL` (`mt6897-clk.h:35`) | `CLK_CFG_6` 0x70 (SET 0x74 / CLR 0x78), mux bits [2:0], pdn bit 7, update `CLK_CFG_UPDATE` 0x04 bit 24 (`clk-mt6897.c:56-58, 152, 2773-2777`). Parents: 26M, univpll_d6_d2, mainpll_d6_d2, univpll_d6_d4, msdcpll_d2 (`:1612-1618`) |
| `source_cg` / `axi_cg` / `hclk` | pericfg_ao (0x11036000) ids 22/23/24 = `PERAOP_MSDC1`, `_FCLK`, `_HCLK` | bits 10/11/12. Gate SET 0x2C, CLR 0x30, STA 0x14 (`clk-mt6897-peri.c:116-120, 213-218`) |

The topckgen node has `hw-voter-regmap` (`:1948`). Whether a direct CLR write is honoured, or a HW voter must be used, is [I] and should be tested.

### Regulators [V]

- `vmmc-supply` = `mt6368_vmch_eint_low` (phandle 0x103, `:6382-6390`). The VND dtsi uses `_eint_high`, so this is a board change.
- `vqmmc-supply` = `mt6368_vmc` (0x104, `:6319-6326`). Range 1.2–3.5 V.
- MT6368 registers (tb375fc-linux `include/linux/regulator/mt6368-regulator.h:155,159,213,217,248`):
  - VMCH_EN 0x1c95
  - VMCH_EINT 0x1ca3 bit 0
  - VMC_EN 0x1ca4
  - VMCH_VOSEL 0x1da9
  - VMC_VOSEL 0x1dad
  - The enable sequence is in `mt6368-regulator.c:317-337`.
- Access is **over SPMI PMIF 0x1cc04000** (`port/soc/mt6897.toml:51`) [V].
- **No SPMI code exists in our tree** [V grep: only base-address defines].

### Pinctrl [V]

`:5072-5098` and `pinctrl-mt6897.c`:
- GPIO72 = CLK; GPIO73 = CMD; GPIO74-77 = DAT0-3. All func 1.
- Mode register: GPIO base 0x10005000 + 0x390, 4 bits per pin (`:44`).
- Pad registers are in `iocfg_lt` 0x11eb0000 (base index 7):
  - IES 0x20 (`:172`)
  - SMT 0x90 (`:407`)
  - PUPD 0x30 / R0 0x40 / R1 0x50 (`:980/1021/1062`)
  - DRV 0x00, 3 bits per pin (`:1159`)
- Settings: drive 3; CMD/DAT pull-up R1R0=01; CLK pull-down R1R0=10.
- The `default` and `state_uhs` pin states are identical (`:5072-5098`) [V].
- CD pin GPIO33 is in `iocfg_bm` 0x11d40000 (`:133, 368`).

### What LK leaves configured

- **Unknown on TB375FC.** On MT6768 our loader comment says "LK never touches it" (`mtkloader.c:2607`). That was for a different SoC and was not measured on this device [I].
- Android boots with the card working (`PLACEMENT.md`), but XNU is entered from LK, before Android. Assume the controller is gated and VMCH/VMC are off [I].
- **The first step should be a read-only loader probe**, a TB375FC version of `msdc1_probe`. It should report:
  - the pericfg_ao STA bits 10-12;
  - the `CLK_CFG_6` mux;
  - the MSDC1 CFG/PS registers;
  - the GPIO33 level;
  - the CMD8 result.
- Per the memory rules this is a payload-only change.

### What XNU must do (minimal mode, all from mainline or VND sequences)

1. Ungate the clocks: the topckgen mux at 26 MHz or univpll_d6_d2 (~208 MHz) [I value], plus the three pericfg gates.
2. Set the pinmux and pads.
3. Power the card over SPMI: VMCH 3.3 V enable, then VMC 3.3 V.
4. Reset MSDC (`MSDC_CFG` RST), select SD mode, set PIO, clear the FIFO, and leave `top_base` defaults.
5. Run the card at 400 kHz for identification.
6. Send CMD0 → CMD8 → ACMD41 (HCS, **S18R=0**) → CMD2 → CMD3 → CMD9 → CMD7 → ACMD6 (4-bit) → CMD6 (HS).
7. Switch to 25 or 50 MHz, then use CMD17/18/24/25 + CMD12.

### Simpler mode first: yes [I, well-founded]

- U-Boot's mtk-sd runs 3.3 V-only with PIO on most SoCs [V].
- HakiOS eMMC ran PIO at 11 MB/s [V].
- HS at 50 MHz on a 4-bit bus gives ≤25 MB/s in theory.
- UHS (the 1.8 V switch via VMC, plus `PAD_TUNE0` / `top_base` tuning) and GPD DMA can come later.

## 3. Reuse plan

### Split

| Layer | Source | License | Action |
|---|---|---|---|
| SD protocol (init state machine, CSD/CID/SCR decode, CMD6, block read/write) | OpenBSD `sdmmc.c` + `sdmmc_mem.c` (SD paths only), as Sinetek-rtsx did with its `compat/openbsd` shim | ISC | **Port** (strip the MMC/SDIO/hibernate paths). The alternative is a ~300-line hand state machine following the SD Physical Layer Simplified Spec |
| MSDC host: registers, cmd/resp encoding, PIO FIFO, wait/int bits | HakiOS `msdc.h` + `hakios.mtk_emmc.c` (`wait_int`, `read_blocks`, `stop`) | MIT / APSL-2.0 | **Port directly**. Add the write path (TXDATA) and the clock-divider / bus-width setters, with Linux mtk-sd/VND mtk-mmc as **reference only** (GPL) for `msdc_set_mclk` (12-bit div, `clk_div_bits=12`) and `msdc_init_hw` |
| Clocks, pinmux, CD GPIO | register facts in §2 | facts | own small code (~100 lines) |
| PMIC (VMCH/VMC) | SPMI PMIF write protocol; Linux `spmi-mtk-pmif.c` / `mt6368-regulator.c` as reference | GPL → reference only | **New**: a minimal polled SPMI ext_register_writel (~150 lines) [I]. Before writing it, check whether ShengUfs/billyham07 or UniXNU-sheng have an SPMI/PMIC helper (Qualcomm SPMI differs) [I] |
| IOKit | `stage2-out/device-tb375fc-17/package/Mt6897Ufs/Mt6897UfsBlock.cpp` (late-registered IOBlockStorageDevice, `doAsyncReadWrite`), `Mt6897Ufs.cpp:129,192` (`armcpu_spi_attach`) | BSD-2 (ShengUfs) / ours | **Clone as `Mt6897SdBlock`**: swap the transport calls for `sd_read/sd_write(lba, n, buf)`. Use the IRQ SPI 166 later; poll first |

### Adapter

The adapter is a `sdmmc_chip_functions`-style struct with these callbacks:
- `host_reset`
- `bus_power(ocr)`: SPMI VMCH/VMC
- `bus_clock(kHz)`: MSDC_CFG divider
- `bus_width`
- `exec_command(cmd)`: SDC_CMD/ARG/RESP0-3, then PIO via RXDATA/TXDATA
- `card_detect`: GPIO33

The block class calls `sdmmc_mem_read_block` / `write_block` under one IOLock. We run on one core, so polling is fine.

### Safety

- The card holds only the user's empty exFAT. Restrict writes to an allow-list of LBA ranges, like the UFS S3 plan.
- Nothing on the SD path touches UFS or Android, so there is no boot-chain risk. The PMIC writes affect only VMCH/VMC [I].

## 4. Effort and risk vs option B

| | D: microSD (this plan) | B: shrink userdata |
|---|---|---|
| New code | SPMI write (~150), clocks/pins (~100), MSDC host (~500, mostly ported), SD protocol (~600 ported ISC, or ~300 own), IOKit block (~300 cloned) [I] | ~0: the UFS driver exists. Needs the write path (S3) plus a GPT edit |
| Effort | Probe 0.5 d; PIO 3.3 V read/write working 4-7 d; IOKit and root mount 2-3 d; DMA/UHS optional +1-2 wk [I] | ~1 d, plus the user present once [I] |
| Main risks | SPMI/PMIC unknowns (the eint_low VMCH variant, the HW voter on topckgen); CD polarity; PIO speed (~10-20 MB/s) for an iPadOS root; the card's endurance and latency under APFS [I] | **Wipes userdata** (Android data, Magisk, adb authorization); LK may reject the GPT edit (BROM restore exists); UFS write bugs could hit live partitions [V `PLACEMENT.md`] |
| Android impact | none [I] | destructive, once |
| Performance | low (PIO HS); good after DMA + SDR104 | UFS-class |

**Recommendation [I]:** run the read-only MSDC1 probe in the loader first. It costs about half a day and tells us whether LK leaves power and clocks on. If the PMIC/SPMI step stalls for more than about a week, fall back to B.
