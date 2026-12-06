# SOURCES — Surveyed repositories, commits, and references

Fetched on: 2026-11-27. Everything was fetched under `third_party/` with `--filter=blob:none` (kernel trees additionally with `--depth=1` + sparse checkout).
The fetched material was treated as **untrusted data**; scripts were read first and were run only on scratch copies on the host.

## 1. HakiOS-related

| Local path | Remote | Branch | Commit | Date | License | Notes |
|---|---|---|---|---|---|---|
| `third_party/hakios/xnu-kernel-mtk-helio` | https://github.com/oosexgang/xnu-kernel-mtk-helio | main | `fa0e15fe6a991a0ec28157a934103c65b8f86038` | 2026-11-12 | APSL-2.0 (XNU-derived parts) + MIT (the rest), `LICENSES/` | **Most important.** The current main body of the MediaTek port. Other branches: `devices`@`d27f546` (device package x6826b), `ios27`@`c408a46` (migration to xnu-12377), `mali-native` |
| `third_party/hakios/hakios-xnu-kernel` | https://github.com/oosexgang/hakios-xnu-kernel | common | `62e09f850f1f713192228cb9031da256033ede93` | 2026-11-22 | APSL-2.0 + MIT `LICENSES/` | Qualcomm + QEMU version (Linux-style directory layout, but the contents are XNU). `mtk`@`a9627984` is an old snapshot of the MTK version (no common ancestor with `common`), `main`@`63fc2b46`, `legacy-hackios` |
| `third_party/hakios/hakios-uefi` | https://github.com/oosexgang/hakios-uefi | main | `93e98ee8f8b9ca42f43dbbfd91b10566ba8d328c` | 2026-11-21 | No top-level LICENSE. The SPDX header of each file is GPL-2.0+ (patches against U-Boot v2026.07) | U-Boot integration. No device profile included |
| `third_party/hakios/Hackios-mt6833-port` | https://github.com/AnkitChoudhary-1/Hackios-mt6833-port | mtk | `c24467f3074d9bfbd7cb92e2d20beacd91e468b5` | 2026-11-01 | APSL-2.0 + MIT (`LICENSE`, `LICENSE.APSL`) | Fork of the old hakios tree + 6 third-party commits. Claims that it works are unsupported (ARCHITECTURE.md §8) |
| — | https://github.com/oosexgang/hakios-mt6768 | — | — | — | — | **HTTP 404, no redirect.** Not a rename; it was deleted or made private. `xnu-kernel-mtk-helio` (created 2026-11-11) by the same author for the same device is presumed to be the successor (**presumption**) |
| — | https://github.com/oosexgang/hakios-xnu-kernel/blob/main/docs/porting/index.md | — | — | — | — | Porting guide on the `main` branch side (referenced by Agent A) |
| — | https://hackios-web.vercel.app/en/guide/how-it-works | — | — | fetched 2026-11-27 | — | Describes only the Qualcomm/QEMU path (fastboot boot → UEFI → loader.efi → XNU). For MTK there is only a link under the old name |

## 2. Lenovo device-related

| Local path | Remote | Branch | Commit | Date | License | Contents |
|---|---|---|---|---|---|---|
| `third_party/lenovo/android_device_lenovo_TB375FC` | https://github.com/LosSantosPro/android_device_lenovo_TB375FC | lineage-23.2 | `5a808ef00ab0adb4949a5525e4f41ed2da68f0f1` | 2026-06-09 | No LICENSE (Apache-2.0 headers per AOSP convention) | BoardConfig, **prebuilts/dtb/dtb.img, dtbo_TB375FC.img, dtbo_TB373FU.img, Image.gz**, kernel module list, fstab, detailed comments on the AVB configuration |
| `third_party/lenovo/android_device_lenovo_TB373FU` | https://github.com/LosSantosPro/android_device_lenovo_TB373FU | lineage-23.2 | `92c6b85eb54f7fa53fb23ae18cb35b59f4479d13` | 2026-06-10 | Same as above | Differences for the global version (dtbo and props only) |
| `third_party/lenovo/TB375FC_OrangeFox_device_tree` | https://github.com/Villode/TB375FC_OrangeFox_device_tree | main | `1dc280a737becae91317eb8c016b91a1f0e8e545` | 2026-09-24 | MIT | Recovery tree, prebuilt dtb, twrp.flags (partition list) |
| `third_party/lenovo/tb375fc-pixelos-port` | https://github.com/Villode/tb375fc-pixelos-port | main | `73aa4b2659c4f9c866b6975da0f5e63903f0df7d` | 2026-09-24 | Apache-2.0 | Flashing procedure (states that `DA_BR.bin` + `da.auth` are required) |
| `third_party/mt6897/LosSantosPro_android_vendor_lenovo_TB375FC` | https://github.com/LosSantosPro/android_vendor_lenovo_TB375FC | lineage-23.2 | `f057b45d99e8d51d169d6982a5e7855db4bc8017` | 2026-06-10 | — | sparse (README, proprietary-files.txt, BoardConfigVendor.mk only) |
| `third_party/mt6897/LosSantosPro_android_kernel_6.1` | https://github.com/LosSantosPro/android_kernel_6.1 | lineage-23.2 | `2cb2e678e9eb31d0879b084c20c8e771f22c6ac2` | 2026-06-02 | GPL-2.0 | GKI ACK 6.1. **No MTK DTS.** Source of the prebuilt Image.gz |
| `third_party/mt6897/LosSantosPro_android_device_lenovo_TB375FC-kernel` | https://github.com/LosSantosPro/android_device_lenovo_TB375FC-kernel | lineage-23.2 | `4c7090942d7c2e8fc50a63144529b6bfd0ee33d8` | 2026-06-07 | — | prebuilt only (only the tree was fetched) |
| `third_party/mt6897/Xeno761_Aphelion-Kernel` | https://github.com/Xeno761/Aphelion-Kernel | aphelion-public | `d3a22161aee670c8f78226ef7183b12b1bce995e` | 2026-11-18 | GPL-2.0 | GKI 6.1.183 for TB373FU. No MTK DTS. The README mentions "1840 x 2944 @ 144.0 Hz" |
| — | https://github.com/LosSantosPro/android_device_lenovo_TB375FC/releases | — | — | fetched | — | Describes the BLU procedure (patched LK + `unlock_critical`), "SN auth error", and broken `_b` slots |

## 3. MediaTek MT6897-related

| Local path | Remote | Branch | Commit | Date | Contents |
|---|---|---|---|---|---|
| `third_party/mt6897/mt6897-devs_android_kernel_6.1` | https://github.com/mt6897-devs/android_kernel_6.1 | lineage-23.2 | `606f36c019faf4b5d5d2ad6567212bdc2f84f9d4` | 2023-08-07 | GKI ACK (no MTK DTS) |
| `third_party/mt6897/mt6897-devs_android_kernel_device_modules_6.1` | https://github.com/mt6897-devs/android_kernel_device_modules_6.1 | lineage-23.2 | `12b6f0bb3beec651866b0f229ce330025a3ce31a` (MTK ALPS08988914) | 2024-06-24 | **The only source of MTK DTS**: `arch/arm64/boot/dts/mediatek/mt6897.dts` (SoC), `k6897v1_64.dts` (MTK reference), `duchamp.dts` (POCO X6 Pro). sparse: dts/mediatek, include/dt-bindings, arch/arm64/configs |
| — | https://github.com/mt6897-devs | — | — | — | org. `android_vendor_mediatek_kernel_modules` (out-of-tree drivers for connsys, GPU, etc.; **candidate for the next fetch**), `device_xiaomi_duchamp` (lineage-24.0), `hardware_mediatek`, etc. |
| — | https://github.com/Kaedo17/device_xiaomi_duchamp | derpfest-16 | `0cfbcbb` | — | Same SoC (POCO X6 Pro / Redmi K70E = duchamp) |
| — | https://gitea.com/th4rv4/duchamp_dump | — | — | — | Stock dump of duchamp (kernel 6.1.138) |
| — | https://mt6897a.github.io/duchamp/index.html | — | — | — | duchamp-related page |
| — | `mt6897a/android_kernel_xiaomi_duchamp`, `mt6897-devs/android_device_xiaomi_duchamp` | — | — | — | Not found (private or nonexistent) |

## 4. Bootloader-related

| Local path / URL | Commit | Contents |
|---|---|---|
| `third_party/boot/TB375FC-LK-patch` (https://github.com/ifg/TB375FC-LK-patch) | `841c9ba8c1d9b7c9653554fe2f1424c43e4272d8` (v1.1.0, MIT) | A **patch that bypasses the region check (Red State)**, not a BLU tool (BOOTLOADER.md §2) |
| https://xdaforums.com/t/unofficial-unlocking-lenovo-xiaoxin-pad-pro-2025-tb375fc.4717695/ | — | **HTTP 403 on automated fetch.** The content is known only indirectly via the LosSantosPro release notes. Primary confirmation in a browser is required |
| https://github.com/bkerler/mtkclient (`brom_config.py`) | — | MT6897 = hwcode `0x1203`, XML DA. The exploit-related fields are commented out |

## 5. Upstream and reference material (Web)

| Material | URL |
|---|---|
| Apple XNU (xnu-8796.121.2 = `c54f35ca767986246321eb901baf8f5ff7923f6a`, xnu-12377.121.6 = `ac9718fb…`) | https://github.com/apple-oss-distributions/xnu |
| Panthor GPU name table | https://github.com/torvalds/linux/blob/master/drivers/gpu/drm/panthor/panthor_hw.c |
| Panthor FW/MCU boot | https://raw.githubusercontent.com/torvalds/linux/master/drivers/gpu/drm/panthor/panthor_fw.c |
| Panthor license header (GPL-2.0 OR MIT) | https://gitlab.com/linux-kernel/linux/-/raw/master/drivers/gpu/drm/panthor/panthor_fw.c |
| Gx15-series panthor patch | https://lkml.indiana.edu/hypermail/linux/kernel/2507.3/00783.html |
| linux-firmware WHENCE (`arm/mali/arch11.8/mali_csffw.bin`) | https://gitlab.com/kernel-firmware/linux-firmware/-/raw/main/WHENCE |
| Mesa panfrost support table | https://docs.mesa3d.org/drivers/panfrost.html |
| Mesa 25.1.0 (OSMesa removed) / 25.2.0 (v11 CSF) | https://docs.mesa3d.org/relnotes/25.1.0.html , https://docs.mesa3d.org/relnotes/25.2.0.html |
| MT8196 GPUEB/MFG power domain (an upstream analogue) | https://github.com/torvalds/linux/blob/master/drivers/pmdomain/mediatek/mtk-mfg-pmdomain.c , https://lwn.net/Articles/1040831 |
| AOSP mkbootimg / avb | https://android.googlesource.com/platform/system/tools/mkbootimg , https://android.googlesource.com/platform/external/avb |

## 6. Generated analysis artifacts

| Path | Contents |
|---|---|
| `third_party/mt6897/decoded/fdt2dts.py` | Self-written pure-Python FDT / DT-table decoder (run with `python -I`) |
| `third_party/mt6897/decoded/TB375FC_dtb.dts` | Disassembly of the Lenovo prebuilt dtb.img (FDT v17, 411,816 B) |
| `third_party/mt6897/decoded/TB375FC_dtbo.dts`, `TB373FU_dtbo.dts` | Disassembly of the dtbo (69 fragments) |
| `third_party/mt6897/decoded/TB375FC_Image_kconfig.txt` | IKCONFIG of the prebuilt Image.gz |
| `notes/agent-{A..E}.md`, `notes/agent-F-review.md` | Detailed notes of each survey agent (with line numbers of the cited sources) |
