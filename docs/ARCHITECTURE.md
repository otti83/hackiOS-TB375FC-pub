# ARCHITECTURE — HakiOS structure and boot method (source code analysis)

Main target: `third_party/hakios/xnu-kernel-mtk-helio` @ `fa0e15f` (hereafter `MTKH`).
Notation: **[confirmed]** = confirmed by file, line and commit; **[inferred]** = reasoning. Detailed line numbers are in `notes/agent-A.md`.

## 1. Repository lineage

| Repository / branch | What it is | Basis |
|---|---|---|
| `xnu-kernel-mtk-helio` main | **The current main line of the MediaTek version.** xnu-8796.121.2 + 7 patches + overlay. A data-driven design in which the SoC and device are described in TOML. 17 commits (2026-11-11 to 12) | [confirmed] `CHANGELOG.md:3-4`: it comes from the `mtk` branch `a9627984` of hakios-xnu-kernel |
| same, `devices` | Device packages. Currently only `x6826b` (Infinix Hot 20 / MT6768) | [confirmed] |
| same, `ios27` | Moving the base to xnu-12377.121.6 (+52 commits) | [confirmed] |
| `hakios-xnu-kernel` `common` | **Qualcomm (POCO X5 Pro / SM7325) + QEMU version.** Linux-style layout (`arch/`, `Kconfig`, `build.config.*`) but the content is XNU (xnu-12377.121.6) | [confirmed] `kernel/UPSTREAM`, `README.md` |
| same, `mtk` | Old-layout snapshot of the MTK work (7 commits, no common ancestor with `common`) | [confirmed] `git merge-base` → none |
| `hakios-uefi` | U-Boot v2026.07 integration (starts `loader.efi` with `bootefi`). No device profile, no LICENSE | [confirmed] |
| `Hackios-mt6833-port` | A fork of the old hakios tree + 6 commits by a third party for MT6833 | [confirmed] §8 |
| `hakios-mt6768` | 404 (deleted / made private). `xnu-kernel-mtk-helio` is the successor | [inferred] |

## 2. XNU base and what was changed

- **Base**: `xnu-8796.121.2` (Darwin 22.5 / iOS 16.5 generation), commit `c54f35ca767986246321eb901baf8f5ff7923f6a` (`kernel/UPSTREAM`). `kernel/assemble.sh` rejects any commit other than this one.
- **Build configuration**: `DEVELOPMENT_ARM64_BCM2837` (`kernel/build.sh:32`). The Raspberry Pi 3 configuration that XNU publishes is reused as "generic arm64".
- **7 patches / 77 Apple files / 3408 lines** (`kernel/patches/series`):

| Patch | Files | Lines | Content |
|---|---|---|---|
| 0001-build | 17 | 433 | Makefile, `config/MASTER*`, overlay registration |
| 0002-platform-arm64 | 14 | 987 | `start.s` (initial exception vectors → loader, `loader_stub_slot` "XNULDRST", PSCI reset vector, `LOADER_CHECKPOINT`), `arm_init.c` (checkpoints 10-44), `machine_routines.c` (`halt_all_cpus` → `loader_return()`, small-core topology), `pmap.c` (PPNs above 4 GB), `pe_fiq.c` (→ GICv3), `pe_kprintf.c` (→ loader log + MTK UART), `BCM2837.h` (enabling GICv3/PSCI, **MT6768 constants**), `board_config.h` (MAX_CPUS 4→8) |
| 0003-iokit | 6 | 240 | No sleep, no IOStorageFamily, md0/md1 root |
| 0004-mach | 12 | 405 | A scheduler that handles slow secondary CPUs, panic → loader log, AMFI/Sandbox replacement |
| 0005-vm | 1 | 24 | Shared region from the cryptex |
| 0006-bsd-process | 13 | 771 | `kern.exec_inject`, library validation disabled, entitlement responses, jetsam |
| 0007-vfs | 14 | 548 | apfs and ramfs registration, RAM disk or eMMC root |

- **124 overlay files**: the platform (`gic_v3_irq.c`, `psci_smp.c`, `loader_return.c`, `generic_arm64_support.c`), replacements for Apple kexts (`GenericARMPE`, `MiniIOMobileFramebuffer`, `MiniIOSurface`, `MiniAppleKeyStore`, `MiniFairPlay`, `HakiosMali` and others), `miniamfi`, `minicrypto`, our own APFS / ramfs, and drivers (`bsd/dev/mtk_*.c`, `bsd/dev/hakios_*.c`).

## 3. Replacing Apple-specific hardware

| Apple part | Replacement | Location [confirmed] |
|---|---|---|
| AIC (interrupts, FIQ timer) | **GICv3** (ICC_* system registers, Group-1 IRQ). Virtual timer PPI 27, SGI 0 = cpu_signal, SGI 1 = stop | `overlay/osfmk/arm64/gic_v3_irq.c` (`gic_v3_irq_cpu_init` :425-528, `gic_find_redistributor` :405-422) |
| Apple timer | ARM Generic Timer (`ARM_ARCH_TIMER` of the BCM2837 configuration), virtual timer forced | 0002 |
| Cluster start (pmgr) | **PSCI** CPU_ON/OFF/AFFINITY_INFO (SMC/HVC from `/chosen/psci-method`) | `overlay/osfmk/arm64/psci_smp.c:52-130` |
| Power management | None. Each driver manipulates clock/power domains directly | 0003 |
| DART / SART / UAT (IOMMU) | **None** (empty stubs). Drivers DMA with physical addresses. PPL disabled | `ppl/sart.h`, `generic_arm64_support.c` |
| Apple UART | (a) `mt6577_uart_putc` in `GenericARMPE.cpp:47-103` — **hard-codes 0x11002000** and is called for every log character. (b) The loader disables the in-kernel PL011 functions with a binary patch and redirects them to `loader_log_putc` | `GenericARMPE.cpp`, `mtkloader.c:2274-2300` |
| AppleARMPlatform | `GenericARMPE` (derived from IODTPlatformExpert) + `GenericARMCPU` | `GenericARMPE.cpp:137-481` |
| SEP / KeyStore / FairPlay / AMFI / corecrypto | The `Mini*` stubs, `miniamfi`, `minicrypto` | overlay |
| Display (DCP / AppleCLCD) | `MiniIOMobileFramebuffer.cpp`: draws into LK's framebuffer (`boot_args.video`). Claims to be 1125×2436 | overlay |
| NVRAM | The loader prepares an empty CHRP image at `/chosen/nvram-proxy-data` | `mtkloader.c:853-890` |
| Storage (ANS/NVMe) | RAM disks md0/md1, or `mtk_emmc.c` (MSDC0 PIO, read only) | 0003, 0007 |
| PAC / arm64e | Not used. The userland is arm64 (iPhone X / t8015), not arm64e | 0002 |

## 4. Embedding the loader into the Android boot image

`loader/chainboot.py` [confirmed]:
- **boot header v2 only** (`chainboot.py:30` `assert hver == 2`). 32 MiB limit (the value for x6826b).
- New kernel field = `gzip( mtkloader.bin ‖ zero padding (up to CHAIN_OFFSET=0x40000) ‖ Android's Image ‖ 16-byte boundary ‖ "XNUP" payload )`.
- The loader's own arm64 Image header is rewritten: `image_size` (0x10), **`res2` (0x28) = Android Image length**, **`res3` (0x30) = payload offset**.
- ramdisk / second / recovery_dtbo / dtb / cmdline are copied as is. The SHA1 ID is recomputed.

Payload (`loader/mkpayload.py`): `"XNUP"` + u32 size, entries `{char name[16]; u32 size; u32 rsvd}` + data on 16-byte boundaries (`kernel` (Mach-O), `ramdisk`, and optionally `cmdline`/`physbase`/`rdres`/`usb`/`checkpoint`), terminated by an entry with an empty name.
As an alternative, with `HAKIOS_PAYLOAD=flash` it is read via MSDC from the last 96 MiB of the system partition ("HKPL" v1 + Fletcher-64).

**How LK enters it**: LK reads `boot_a`, gunzips the kernel, and jumps to `kernel_load` (0x40080000 on x6826b, with `text_offset` 0x80000 fixed in `start.S:22`) **with the MMU and caches off, and x0 = LK's FDT**. **`boot_a` is written every time** (booting from RAM has not succeeded, `docs/porting.md`).

## 5. Differences in boot method between the Qualcomm and MediaTek versions

| | Qualcomm (hakios-xnu-kernel `common`, hakios-uefi) | MediaTek (xnu-kernel-mtk-helio) |
|---|---|---|
| Firmware above the loader | ABL's `fastboot boot` (RAM only) → Mu-Silicium UEFI or U-Boot | Uses the stock **LK** as is. **Writes** `boot_a` |
| Loader | `arch/arm64/boot/loader.c`: a UEFI application. Stays resident and takes commands over USB fastboot. Memory comes from the **UEFI memory map** | `loader/mtkloader.c`: bare metal, MMU off, **compiled per board** (all addresses are `#define`s in `hakios_platform.h`). One-shot boot |
| Board description | DTS-style `board.dts` + `soc.dtsi` → `platforms.h` | TOML `soc/*.toml` + `devices/NAME/board.toml` → `hakios_platform.h` / `hakios_board_table.h` (`tools/boards.py`) |
| Log | The loader keeps it in RAM and over USB, or in a `logdump` partition | kernel → return to the loader → Android's **ramoops** (console/pmsg) → warm reset → `/sys/fs/pstore` |
| Choosing XNU | Always XNU (RAM boot) | Android by default. XNU only when `HAKIOS:BOOT-XNU` is in pmsg |
| QEMU | Yes (`make qemu`: virt + cortex-a76 + GICv3 + edk2) | No (moved to the hxk side, `docs/migrating.md`) |

The kernel-side foundation (`loader_return.c`, `psci_smp.c`) comes from the Qualcomm version and is shared (the comment at `loader_return.c:1-12` mentions UEFI).

**What this means for MT6897**: The UEFI path of the Qualcomm version assumes ABL's `fastboot boot` and probably cannot be used with MTK LK. **MT6897 should be built on the MediaTek version (LK chain-loading) approach.** However, the Qualcomm version's **UFS support** (`src/ufs_block.c`) and its **UEFI-memory-map-like design of "reading the real memory from the FDT"** are worth referring to.

## 6. Structure of mtkloader and the control transfer

### Entry (`start.S:_start` / `primary_entry` :19-58) [confirmed]
Mask DAIF → save x0 (FDT) → read CurrentEL and **accept both EL2 and EL1**, set `mtk_vectors` in `VBAR_EL2` or `VBAR_EL1` → the stack is `_start - 0x8000` (assumes free DRAM below the load address) → clear BSS → `mtkloader_main(dtb)`.

### `mtkloader_main` (`mtkloader.c:3471-3548`) [confirmed]
1. `wdt_disable()`, `display_find()` (reads OVL0 L0_ADDR/PITCH and checks them against the board values :412-423), `fbcon_init`.
2. Check the DRAM marker (triplicated): `NXDN` → boot Android, `NXRN` → `rescue_log()` (recover XNU's log and message buffer via symbols) → Android.
3. `boot_choice()` (:3105-3125) = `MENU_DEFAULT_XNU || pmsg_take("HAKIOS:BOOT-XNU")`. `pmsg_take` (:3075-3098) checks the ramoops header signature `DBGC` (0x43474244) of `RAMOOPS_PMSG`, scans the zone, and overwrites the flag it found with `-` (one shot). The flag is written to `/dev/pmsg0` on Android by `tools/boot-xnu.sh`.
4. `run_xnu()`.

### `run_xnu` (:2214-2496) [confirmed]
- Copies the `LC_SEGMENT_64`s of the Mach-O to `kva_to_pa(vmaddr)` (`XNU_SLIDE = xnu_base - 0xfffffff004000000`). The entry is the pc of `LC_UNIXTHREAD`.
- `find_syms` resolves about 31 symbols.
- **Binary patches to the kernel image**: the alpha of `vc_colors`, `vmapple_uart_*` (PL011) → `loader_log_putc`, and rewriting `msr ICC_BPR1_EL1,xzr` inside `gic_v3_irq_cpu_init` to `msr ICC_CTLR_EL1,xzr` (clearing the **EOImode** that ATF/GenieZone leaves), and `loader_stub_slot` (PA of the return stub, checkpoint, slide).
- Memory layout: kernel → ramdisk → [system image] → Apple DT → boot_args page.
- **boot_args** (revision 2, version 2): `virtBase=0xfffffff004000000`, `physBase=xnu_base`, `memSize=xnu_size`, `topOfKernelData`, `deviceTreeP` (a virtual address), `video{base, rowBytes, width, height, depth=32}`, `commandLine` (608 bytes, default `"debug=0x8 serial=3 rd=md0 emmc_root=1 cpus=1 loader_return_after=0"`).
- `display_alpha_off()` (clears the per-pixel alpha of OVL0 L0 and disables LK's other layers = the Orange State warning and so on), optionally the TOPRGU watchdog, logging of timer values, `gic_fix_eoimode()`, starting the watcher core (PSCI CPU_ON), and cleaning the framebuffer (`dc cvac`).
- `jump_to_kernel` (`start.S:63-90`): at EL2 it sets **only** `HCR_EL2 = RW` and does `eret` with `SPSR=0x3c5` (EL1h). At EL1 it clears M/C/I of SCTLR and does `br`.

### MMU and caches
The loader itself stays with the MMU off (treated as device memory, `-mstrict-align`). Only the watcher core uses an L1 of 4K/39-bit/1 GB blocks: index 0 = device, **1-7 = normal memory** → it assumes DRAM at 0x40000000-0x1_FFFFFFFF (8 GB worth) (`mtkloader.c:1836-1846`).

### Return path
The kernel (`loader_return.c`) linearizes the log (first 256 KB + 1 MB ring) at panic / halt / `loader_return_after` / an early exception / a checkpoint → stops the other CPUs → maps the return stub 1:1 → `xnu_return_stub` (`start.S:113-157`; x0 = log PA, x1 = length, x2 = reason, x3-5 = ESR/ELR/FAR) → `xnu_returned` (marker `NXDN`, screen reading, the panic string and a symbolized backtrace) → `save_log` (**appends to the ramoops console zone**, :1110-1139) → `save_host_keep` (to pmsg) → PSCI SYSTEM_RESET (TOPRGU SWRST on failure, a warm reset that keeps DRAM) → at the next boot `NXDN` → `chain_android()` → shown on Android at `/sys/fs/pstore/console-ramoops-0`.

## 7. Each subsystem

| Item | MT6768 implementation [confirmed] | Issues for MT6897 |
|---|---|---|
| CPU exception level | The loader stays at LK's EL. XNU starts at EL1h. At EL2 nothing other than `HCR_EL2.RW` is set | The EL at which LK/GenieZone hands off is unknown. If it is EL2, CNTHCTL/CNTVOFF/CPTR/HCR must be set up (extending `jump_to_kernel`) |
| Physical memory | **One contiguous region** (`xnu_base/xnu_size` in the board TOML, x6826b: 0xc0000000 + 0xfe000000) is passed to boot_args and `/chosen/dram-*`. It does **not read** the memory information in LK's FDT | 8/12 GB, and LK injects reserved regions at run time → the free contiguous region must be decided from the real device's FDT |
| Page tables | XNU's own pmap (4K, 39-bit VA). Patched for PPNs above 4 GB | As is |
| Interrupts | GICv3, `/arm-io/gic` reg = dist 0x10000 / redist **0x100000 (hard-coded at `mtkloader.c:1027`)**. The kernel steps in 0x20000 increments, compares `GICR_TYPER[63:32]` of each frame against the MPIDR, and scans up to `Last` (`gic_v3_irq.c:57,405-422`) | MT6897's GICR region is 0x0c440000 + 0x200000 (stride not stated). Even with GICv4-style 0x40000 frames, **the kernel scan works** (odd steps are RES0, do not match, and move on. Verified by Agent F, on the premise that reading a reserved region does not raise an SError). **The real bug is the loader's 0x100000**: with stride 0x40000, the frames of CPU4-7 (all the A715s) fall outside the range and it panics with "no redistributor". It does not show up on a `cpus=1` first boot → fix it to take the size from the SoC TOML |
| Timer | EL1 virtual timer PPI 27, the frequency is CNTFRQ as is in the DT timebase | MT6897 is also 13 MHz, PPI 11 (= INTID 27) → the same |
| Apple DT ↔ Linux DT | The loader **generates** the Apple-format DT itself (`build_device_tree` :897-1043, claims to be iPhone10,3/t8015). The Linux DT is used **only on the host side** by `tools/devicetree.py` to make the TOML | The `BLOCKS` table of `devicetree.py` assumes MT6768-generation node names → extend for MT6897 |
| boot_args | §6 above | Same |
| Framebuffer | Checks the `[display]` values against OVL0 `L0_ADDR` (+0xf40) / `L0_PITCH` (+0x044). **L0_ADDR is u32, pitch ≤ 4096 B** | 7360 B for width 1840, 11776 B for width 2944 → the limit must be removed. The OVL moved to 0x14402000 (ovlsys), and there are **2 pipes because of dual DSI** |
| Kernel log | `loader_log` (1.5 MB) → ramoops. Physical UART (does not reach). On a hang, the watcher core / TOPRGU → `rescue_log` next time | The presence and retention of ramoops is the biggest premise (FEASIBILITY.md) |
| Userland connection | root `rd=md0`. RAMDisk1 = a small `root.apfs`. The main body is iOS 16.5 (20F66, iPhone10,3) read from the `xnusys` partition via `mtk_emmc.c`. `userland/src/init.c`/`stage0.c` is pid 1 → `/sbin/launchd.system` → backboardd → SpringBoard. Library injection is `kern.exec_inject` | RAM disk only while there is no UFS driver |
| QEMU | None in mtk-helio. hakios-xnu-kernel has `make qemu` (virt, cortex-a76, GICv3, PL011, edk2, about 30 POST test suites) | Useful for regression of the generic arm64 parts. MT6897's boot chain and SoC blocks cannot be verified |

## 8. Classification of the MT6768 implementation (SoC-independent / SoC-dependent / device-dependent)

### SoC-independent (reuse as is)
- Kernel: patches 0001-0007, `gic_v3_irq.c` (except the fallback constants and the frame width), `psci_smp.c`, `loader_return.c` (except the UART calls), `generic_arm64_support.c`.
- Replacement parts and FS: `GenericARMPE.cpp` (except UART), `Mini*.cpp`, `miniamfi`, `minicrypto`, `bsd/miscfs/apfs`, `ramfs`.
- Board-independent drivers: `hakios_board.c`, `hakios_input/net/sta/wpa/audio/sparse/guard/fbgrab/virtio_*`.
- Loader: payload parsing (`parse_payload`), `find_syms`, `build_device_tree`, boot_args generation, the patches in `run_xnu`, the return and rescue paths, the watcher, `mkpayload.py`, `tools/boards.py`, `minitoml.py`. `chainboot.py` (v2 only).
- The entire userland (`userland/`).

### SoC-dependent (MediaTek-family register layout, addresses come from the soc TOML)
- `loader/mtkdbg.h` (TOPRGU offsets and keys, OVL registers, DISP_MUTEX, ramoops header format), `msdc.h` (eMMC), `mtkpwrap.h` (MT6358 PMIC / pwrap), `mtkmali.h` (G52 SPM power), `mtkcam.h`, `mtkconnsys.h`, `big_cores_clock` (ARMPLL).
- Kernel: `mtk_emmc.c`, `mtk_keys.c` (MT6358), `mtk_battery.c`, `mtk_mali.c` (JM), `mtk_scp.c`, `mtk_connsys/wifi/btsk.c` (MT6631), `mtk_camera.c`.
- **MT6768 values hard-coded without going through the TOML** (need fixing):
  - `GenericARMPE.cpp:51-55,64,271` UART 0x11002000
  - `BCM2837.h` of 0002: `MT6768_UART_PADDR` / `GICD` / `GICR` / `DRAM_PADDR`
  - `gic_v3_irq.c:86-89` fallbacks, `:57` `GICR_FRAME_SIZE 0x20000`
  - `mtkloader.c`: `psci-method "smc"` (:927), `reg = core<<8` (:1002, :2010), `clock-frequency` 1.8 GHz (:1006), GIC size 0x10000/0x100000 (:1027)
  - `start.S`: PSCI is always smc, `text_offset` 0x80000, `image_size` 0x02000000
  - The watcher's L1 map (DRAM ≤ 8 GB), the pitch ≤ 4096 of `display_find`, `PAYLOAD_TAIL` 96 MB, `SYSTEM_PA = xnu_base + 128 MB`
- **Compile-time coupling** [inferred]: `mtkloader.c` includes `msdc.h`/`mtkspi.h`/`tcm.h` unconditionally and uses `MSDC0_BASE`, `SPI2_BASE`, `INFRACFG_BASE`, `TOPCKGEN_BASE` and `GPIO_BASE` without `#if` → if the soc TOML lacks these, the build will most likely fail, yet `boards.py check` passes (all `[blocks]` are treated as optional).

### Device-dependent (board.toml and component drivers)
- The values of `[loader]`, `[ramoops]`, `[display]`, `[fbdiag]`, `[battery]`, `[connsys]`, `[boot]`.
- Component drivers: TD4160 touch (SPI2, `mtk_tcm.c`), S5KJN1 camera, MT6631 wireless.
- Identification (iPhone X, panel 2436), the Magisk-patched boot_a.

### TOML schema
- `soc/mt6768.toml`: `[platform]` io_base, io_size, gic_dist, gic_redist, uart0, cores, core_shift, big_cores, psci, debug_core0 / `[blocks]` 36 keys (all optional) / `[cpufreq]` armpll_big_con1, big_mhz.
- `devices/_template/board.toml`: `name`, `description`, `soc`, `features` / `[loader]` kernel_load, chain_stub, xnu_base, xnu_size, marker, panic_log, panic_log_size, scratch, test_buffer, core_order, system_partition (required), big_cores_clock (optional) / `[ramoops]` console, console_size, pmsg, pmsg_size / `[display]` fb_base, fb_size, fb_pitch, width, height / `[fbdiag]` marker, probes, dump / `[battery]` design_uah / `[connsys]` emi, emi_size, wifi_dma, wifi_dma_size / `[boot]` android_device, cpus, seconds, bootargs.
- Consistency checks in `boards.py load()`: blocks are inside the io window, core_order is a 0-based permutation, regions do not overlap, `pitch ≥ 4×width`, `pitch×height ≤ fb_size`, `[boot] cpus < cores`.

## 9. Verification of the MT6833 port (Hackios-mt6833-port)

The README's working report is **not supported by evidence**:
- `mtk/loader` reuses the MT6768 loader **unmodified**, with MT6768 addresses still hard-coded (`mtkloader.c:32-33,140-144,331`, `mtkdbg.h:21-48`).
- The only boot log, `devices/light/boot.log`, is from **QEMU virt** ("platform qemu-virt", edk2, MIDR 0x414fd0b1). The MT6833 drivers read 0xffffffff, and after `MiniIOMobileFramebuffer: no usable boot framebuffer` it panics with "initproc failed to start".
- The register offsets of the Mali driver (`hakios.mt6833_mali.c`) do not match the real Mali layout (JS0 0x1080 ≠ 0x1800 and so on), there is no MMU setup, and `gpu_is_ready = true` is set unconditionally.
- `xnu-env.sh:20-30` hard-codes `/home/ankit`.
- **Conclusion: low value as reference material.** The UFS driver (`hakios.mt6833_ufs.c`) also has no evidence from a real device.

## 10. Recommended foundation

**Use `xnu-kernel-mtk-helio` (main, xnu-8796.121.2) as the foundation.** Reasons: it has the MTK LK chain-loading method, ramoops logging, a data-driven SoC/device separation and host tests, and it is the only MTK implementation that got as far as GUI, touch, GPU and Wi-Fi on a real MT6768 device.
Whether to move to the `ios27` branch (xnu-12377) will be decided by watching upstream (it is not needed for the first boot).
From hakios-xnu-kernel, refer to the QEMU harness, the design of the UFS block layer, and the LLVM `ld64.lld` path.
