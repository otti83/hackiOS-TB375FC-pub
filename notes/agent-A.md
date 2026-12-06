# Agent A — HakiOS / XNU / MediaTek loader: source-level analysis for an MT6897 (TB375FC) port

Host-side only. No device, adb, fastboot or network-flash commands were run. The cloned repos were treated as untrusted data, and I read each script before running it.
Labels: **[C]** = CONFIRMED (file:line / function / commit). **[I]** = INFERRED (reasoning or general MediaTek knowledge; verify on the device).
Repos and commits examined:
- `xnu-kernel-mtk-helio` @ `fa0e15f` (main). Other branches: `devices` @ `d27f546`, `ios27` @ `c408a46`, `mali-native`.
- `hakios-xnu-kernel` @ `62e09f85` (branch `common`). Other branches: `mtk` @ `a9627984`, `main` @ `63fc2b46`, `legacy-hackios`.
- `hakios-uefi` @ `93e98ee`.
- `Hackios-mt6833-port` @ `c24467f`.

---

## 0. Repository genealogy (who is what)

| Repo / branch | What it is | Evidence |
|---|---|---|
| `xnu-kernel-mtk-helio` main | The **MediaTek port in its current layout**. xnu-8796.121.2 + 7 topic patches + overlay. Data-driven board/SoC TOML. 17 commits, all by wryzzew, 2026-11-11..12. | [C] `git log`. Commit `d420f79` reads "brought over from branch x6826b (6076bc1f) into the layout of xnu-kernel-qcom". `CHANGELOG.md:3-4` says the source was "branch `mtk` of hakios-xnu-kernel at `a9627984`". |
| `xnu-kernel-mtk-helio` `ios27` | +52 commits that move the base to **xnu-12377.121.6** (`ac9718fb…`) | [C] `git show origin/ios27:kernel/UPSTREAM` |
| `xnu-kernel-mtk-helio` `devices` | The only device package: `x6826b` (Infinix Hot 20, MT6768) | [C] `git ls-tree origin/devices` |
| `hakios-xnu-kernel` `common` (HEAD) | The **Qualcomm + QEMU** tree by shimoku74 (POCO X5 Pro "redwood", SC7280/SM7325). Based on xnu-12377.121.6 (Darwin 26/27). It is not Linux, despite the Linux-like layout (`arch/`, `drivers/`, `Kconfig`, `build.config.*`). `build.config.darwin27` only selects the IPSW (24B119) and the image options. | [C] `kernel/UPSTREAM`, `README.md`, `build.config.common`, `build.config.darwin27:1-20` |
| `hakios-xnu-kernel` `mtk` | A 7-commit snapshot (wryzzew, 2026-11-06..10) of the MTK tree in the old layout (`mtkloader/`, `xnu/`, `ios165/`, `xnuloader/`, `qemu/`). It has **no merge-base** with `common`. | [C] `git merge-base origin/mtk origin/common` → none |
| `hakios-xnu-kernel` `main` / `legacy-hackios` | The older common tree (1039 and 632 commits): `xnuloader/`, `socs/`, `xnu/hakios.patch` | [C] `git ls-tree origin/main` |
| `hakios-uefi` | U-Boot (v2026.07 @ `ece349ad…`) profile integration. It runs `loader.efi` through `bootefi`. It has no device profiles yet. | [C] `README.md`, `u-boot/BASE*` |
| `Hackios-mt6833-port` | A **fork of the old hakios tree** (`main` up to `db08f63`, which includes wryzzew's `mtk/` at `ad868a7`/`a23a93e`), plus 6 commits by Ankit Choudhary Phalswal (2026-11-01) for POCO M4 5G (MT6833) | [C] `git log`, `git diff --stat db08f63 HEAD` |
| `oosexgang/hakios-mt6768` | Returns HTTP **404 with no redirect**. A GitHub rename would redirect, so the repo was deleted or made private. It is still listed on hackios-web as "experimental MediaTek port (Infinix Hot 20)… its own loader". The org page (fetched today) lists 6 repos, including `xnu-kernel-mtk-helio` and not `hakios-mt6768`. [I] It was **replaced by `xnu-kernel-mtk-helio`**: same author, same phone, created 2026-11-11 from the same tree. | WebFetch of github.com/oosexgang/hakios-mt6768 (404) and github.com/oosexgang |

The how-it-works page (https://hackios-web.vercel.app/en/guide/how-it-works, fetched 2026-11-27) describes only the Qualcomm/QEMU path:
- `fastboot boot` from RAM, then Mu-Silicium UEFI or U-Boot, then a shim copies the payload to 0xF0000000, then `loader.efi` (xnuloader), then XNU, then launchd.
- Logs go to the `logdump` partition. A `.config` is turned into boot-args. The command line is limited to 607 chars.
- MediaTek appears only as the `hakios-mt6768` link. LK and mtkloader are not described there.

---

## 1. XNU base and the nature of the changes

- **[C] Base:** `kernel/UPSTREAM`: `xnu-8796.121.2` (Darwin 22.5.0 / iOS 16.5 era), commit `c54f35ca767986246321eb901baf8f5ff7923f6a`. `kernel/assemble.sh` fetches exactly that commit and rejects anything else.
- **[C] Build configuration:** `DEVELOPMENT_ARM64_BCM2837` (`kernel/build.sh:32`, `MACHINE_CONFIGS=${MACHINE:-BCM2837}`). XNU's open Raspberry Pi 3 configuration is reused as a "generic arm64" target. Toolchain: upstream clang via `kernel/deps/host/bin/xnu-clang` (`-target arm64-apple-ios16.5`), cctools/ld64 or LLVM, the iPhoneOS16.5 SDK (theos), and an `iig` stand-in (`kernel/deps/iig-impl`).
- **[C] Patches:** 7 patches, **77 Apple files**, 3408 lines in total (`kernel/patches/series`, `kernel/patches/README.md`):

| Patch | Files | Lines | Topic |
|---|---|---|---|
| 0001-build | 17 | 433 | Makefiles, `config/MASTER*`, `conf/files*` (adds the overlay), `OSData.h`, `kalloc.h`, lldbmacros |
| 0002-platform-arm64 | 14 | 987 | `start.s` (early-exception vectors → loader, `loader_stub_slot` "XNULDRST", PSCI reset vector, `LOADER_CHECKPOINT`), `arm_init.c` (checkpoints 10–44), `machine_routines.c` (`halt_all_cpus` → `loader_return()`, the `small-core` topology, `small_cores=`), `cpu.c`, `pmap.c/.h` (ppnum widening above 4 GB, `BOOTSTRAP_TABLE_SIZE`), `pe_fiq.c` (→ `gic_v3_irq_cpu_init`), `pe_kprintf.c` (→ `loader_log_putc` + `mt6577_uart_putc`), `BCM2837.h` (GENERIC_GIC_V3_IRQ, GENERIC_PSCI_SMP, PAN, **MT6768 constants**), `board_config.h` (MAX_CPUS 4→8), `video_console.c`, `km.c` |
| 0003-iokit | 6 | 240 | Never sleeps, no IOStorageFamily, md0/md1 roots, platform UUID |
| 0004-mach | 12 | 405 | Scheduler with slow secondaries, per-CPU data, panic → loader log, AMFI/Sandbox stand-ins |
| 0005-vm | 1 | 24 | Shared region from a mounted cryptex |
| 0006-bsd-process | 13 | 771 | `kern.exec_inject`, no library validation, entitlements answered, jetsam thresholds, diagnostics |
| 0007-vfs | 14 | 548 | apfs and ramfs registered, root on RAM disk or eMMC, mockfs/NFS/quota made to compile |

- **[C] Overlay:** 124 files under `kernel/overlay/` (`git ls-files kernel/overlay | wc`):
  - Platform: `osfmk/arm64/{gic_v3_irq.c, psci_smp.c/.h, loader_return.c, generic_arm64_support.c, kpc.c, user_exception_trace.c, tunables/tunables.s, ppl/sart.h, ppl/uat.h}`
  - Stand-ins for Apple kexts: `iokit/Kernel/{GenericARMPE, MiniIOMobileFramebuffer, MiniIOSurface, MiniAppleKeyStore, MiniFairPlay, MiniIONetworkStack, HakiosMali/WLAN/Bluetooth/Battery}.cpp`, `libkern/amfi/miniamfi*`, `osfmk/minicrypto/*`
  - File systems: `bsd/miscfs/apfs/*` (own APFS, libdeflate MIT, libzbitmap), `bsd/miscfs/ramfs`
  - Drivers: `bsd/dev/mtk_*.c` (emmc, keys, battery, mali, connsys, wifi, btsk, bt_skel, scp, tcm, camera, camera_skel) and `bsd/dev/hakios_*.c` (board table, input, net, sta, wpa, audio, sparse, guard, fbgrab, virtio_*)

## 2. How Apple-specific hardware dependencies are replaced

| Apple piece | Replacement | Where [C] |
|---|---|---|
| AIC (interrupt controller, FIQ timer) | **GICv3, Group-1 IRQs through the ICC_* system registers.** Virtual timer on PPI 27. SGI 0 = `cpu_signal`, SGI 1 = stop. SPIs via `gic_v3_spi_attach()`. | `overlay/osfmk/arm64/gic_v3_irq.c` (`gic_v3_irq_cpu_init` :425-528, `gic_find_redistributor` :405-422; MT6768 fallback addresses :82-89, :437-454). `pe_fiq.c` hook in 0002. `BCM2837.h`: `GENERIC_GIC_V3_IRQ` |
| Apple timers / FIQ timer | ARM generic timer (`ARM_ARCH_TIMER` already in the BCM2837 config). The virtual timer is forced in `_enable_virtual_timer` (0002, `machine_routines.c` hunk @2237). The RPi `BCM2837_CORE_TIMER_ROUTING` block in start.s is disabled (0002 `start.s` hunk @686). | 0002 |
| Cluster bring-up (pmgr / cpu_start via Apple drivers) | **PSCI** CPU_ON/CPU_OFF/AFFINITY_INFO through SMC or HVC, selected by `/chosen/psci-method`. Starting a core cleans the caches to PoC first. `psci_smp_stop_others()` runs before returning to the loader. | `overlay/osfmk/arm64/psci_smp.c` (:52-130), start.s PSCI reset path (0002), `GenericARMPE.cpp` (GenericARMCPU::startCPU) |
| pmgr / power management | None. `IOPMrootDomain` is patched to never sleep. Clocks and power domains are poked directly by each driver (no clock framework). | 0003, `docs/porting.md` "The kernel's side" |
| DART / SART / UAT (IOMMUs) | **None.** `ppl/sart.h` is an empty `sart_bootstrap()` and `ppl/uat.h` a stub. Drivers DMA with physical addresses. PPL is off (`ml_enable_monitor` is empty in `generic_arm64_support.c`). | `overlay/osfmk/arm64/ppl/sart.h:1-11`, `generic_arm64_support.c` |
| Apple UART / serial | Two paths:<br>(a) `mt6577_uart_putc` in `GenericARMPE.cpp:47-103`. **It hard-codes MT6768_UART_PADDR 0x11002000** and is called on every character from `loader_log_putc` (`loader_return.c:75-87`) and from `pe_kprintf.c`.<br>(b) The kernel's own PL011 (`VMAPPLE_UART`) is **binary-patched by the loader** to be no-ops, with tx redirected to `loader_log_putc`: `mtkloader.c:2274-2300`. | as listed |
| Platform expert (AppleARMPlatform) | `GenericARMPE` (an IODTPlatformExpert subclass) and `GenericARMCPU`. They publish DT nubs and start CPUs. | `overlay/iokit/Kernel/GenericARMPE.cpp:137-481` |
| SEP / AppleKeyStore, FairPlay, AMFI, corecrypto | `MiniAppleKeyStore.cpp`, `MiniFairPlay.cpp`, `libkern/amfi/miniamfi*.c`, `osfmk/minicrypto/*` | overlay |
| Display (AppleCLCD/DCP) | `MiniIOMobileFramebuffer.cpp`: draws into LK's framebuffer from boot_args.video. It reports the reference phone's 1125×2436 and has `fbscale`/`fbfit` boot-args. Optional OVL0 page flip (`fb_flip=1`). | overlay; mtkloader `display_alpha_off` |
| NVRAM | An empty CHRP image in `/chosen/nvram-proxy-data`, built by the loader | `mtkloader.c:853-890` |
| Panic region | DT `/pram` plus `/chosen/embedded-panic-log-size`. The fixed RPi `PLATFORM_PANIC_LOG_PADDR` is removed. | 0002 `BCM2837.h`; `mtkloader.c:988-992` |
| Storage (ANS/NVMe) | RAM disks md0/md1 from DT `memory-map/RAMDisk*`, or `mtk_emmc.c` (`emmc_root=1`, MSDC0 PIO, read-only) | 0003, 0007, `bsd/dev/mtk_emmc.c` |
| PAC / arm64e | Not used. The BCM2837 configuration has no `HAS_APPLE_PAC`; `__ARM_PAN_AVAILABLE__` is added. Userland is arm64 (iPhone X / t8015, A11), not arm64e. | 0002 `BCM2837.h` hunk |

## 3. Android boot image and how the loader is wrapped

**[C] `loader/chainboot.py`:**
- It requires an Android boot image **header v2**: `assert hver == 2` (`chainboot.py:30`).
- It reads `kernel_size`, `ramdisk_size`, `second_size`, `page_size`, `recovery_dtbo_size` (@1632) and `dtb_size` (@1648).
- It decompresses the kernel if it is gzip and checks for an arm64 `ARM\x64` Image.
- The new **kernel field** is `gzip(mtkloader.bin ‖ zero-pad to CHAIN_OFFSET=0x40000 ‖ Android's Image ‖ pad16 ‖ "XNUP" payload)`.
- The loader's own arm64 Image header is patched: `image_size` (0x10) set to the total rounded to 1 MB, **`res2` (0x28) = Android Image length**, **`res3` (0x30) = payload offset**.
- Ramdisk, second stage, recovery_dtbo, **dtb** and cmdline are copied unchanged. The SHA1 id is recomputed.
- It refuses anything larger than 32 MiB (`BOOT_PARTITION`, the x6826b value).

The payload layout comes from `loader/mkpayload.py`:
- Header: `"XNUP"` magic, `u32 size`.
- Entries: `{char name[16]; u32 size; u32 rsvd}` followed by data padded to 16 bytes, in this order: `kernel` (Mach-O), `ramdisk`, optional `cmdline`/`physbase`/`rdres`/`usb`/`checkpoint`.
- The list ends with an entry whose name is empty.
- The loader only consumes `kernel` and `ramdisk` (`mtkloader.c:543-571`).

Alternative: with `HAKIOS_PAYLOAD=flash`, the payload sits in the last 96 MiB of the system partition. Its header is `"HKPL"` v1, size, Fletcher-64. The loader reads it over MSDC to `xnu_base+xnu_size-256MB` (`mtkloader.c:474-541`). `build_flashed.py` packs `backup/boot_a_magisk.img` into `build/boot_a.img`.

How LK starts it ([C] start.S header :19-29 and comments): LK loads boot_a, gunzips the kernel, and enters at `kernel_load` (0x40080000 on x6826b; `text_offset` 0x80000 is hard-coded in `start.S:22`, flags 0x0a), with **MMU and caches off and x0 = LK's FDT**. Every run **flashes boot_a**. `fastboot boot` was "not made to work" (`docs/porting.md`, "The boot chain").

**MT6897 implication [I]:** the TB375FC ships Android 14/15 with GKI. That means a boot header **v4** (no dtb or page_size in boot.img; dtb in `vendor_boot`/`dtb`), and the kernel may be raw/LZ4/gz. Therefore:
- `chainboot.py` needs a v4 path: header fields at 8/12/16/20/40, page fixed at 4096, signature size @1580, and no dtb.
- LK's load address and its compression support must be read on the device.
- GKI Images have `text_offset=0` and need a 2 MB-aligned base. The loader header's fixed `text_offset 0x80000` / `KERNEL_LOAD` and the place `chain_android` copies the Image to (`KERNEL_PA`) must match what LK does for the stock Image.

## 4. Qualcomm vs MediaTek boot approach

| | Qualcomm (hakios-xnu-kernel `common`, hakios-uefi) | MediaTek (xnu-kernel-mtk-helio) |
|---|---|---|
| Firmware above the loader | ABL `fastboot boot` (RAM only). Then Mu-Silicium UEFI or U-Boot (`bootefi`). | Stock **LK**, untouched. boot_a is **flashed**. |
| Loader | `arch/arm64/boot/loader.c` (+`src/*.c`): a UEFI application. Stays resident and takes commands over USB fastboot. Memory window from the **UEFI memory map** (`src/window.c`). UFS through a loader service (`src/ufs_block.c`). | `loader/mtkloader.c`: bare metal, MMU off, **compiled per board**: every address is a `#define` from `hakios_platform.h`. Single-shot. |
| Payload | `mkpayload.py` "XNUP" + `mkboot.py` (UEFI FD + payload in a boot image) | The same "XNUP" format, appended inside the gzip'd kernel field (chainboot) or at the system partition tail |
| Board description | DTS-style `arch/arm64/boot/dts/NAME/board.dts` + `soc.dtsi` → `platforms.h` | TOML `soc/*.toml` + `devices/NAME/board.toml` → `hakios_platform.h` / `hakios_board_table.h` (`tools/boards.py`) |
| Log out | Loader keeps it in RAM and USB, or a `logdump` partition | Kernel returns to the loader. Log into Android **ramoops** console/pmsg, warm reset, `/sys/fs/pstore` |
| XNU selection | Always XNU (RAM boot) | Android by default. XNU only when `HAKIOS:BOOT-XNU` is found in the pmsg zone. |
| QEMU | Yes: `tools/qemu-kernel.sh`, `make qemu`, `Documentation/qemu.md` (virt, cortex-a76, GICv3, edk2) | Not carried over (`docs/migrating.md` "What was not carried over": qemu/xl/mkxnuimg). Only leftovers remain (`mkpayload.py --rdres` "(QEMU)"). |

The kernel-side primitives are shared and descend from the Qualcomm port: `loader_return.c`'s header comment still talks about UEFI (`loader_return.c:1-12`), and `psci_smp.c:19-22` mentions "Qualcomm's hypervisor".

## 5. mtkloader structure

**Entry: `start.S:_start`/`primary_entry` (:19-58) [C]**
- Masks DAIF.
- Saves x0 (the FDT) and reads CurrentEL. **It accepts EL2 or EL1** and sets `VBAR_EL2` or `VBAR_EL1` to `mtk_vectors`.
- Stack is `_start - 0x8000`. Clears BSS, then calls `mtkloader_main(dtb)`.
- The watcher stack is `_start-0x18000` and the fault stack `_start-0x10000`, so free DRAM is assumed below the load address.

**`mtkloader_main` (`mtkloader.c:3471-3548`) [C]**
1. `wdt_disable()`; `display_find()` (reads OVL0 L0_ADDR/PITCH, falls back to the board's fb values; `:412-423`); `fbcon_init`.
2. Checks the DRAM marker (3 copies at `marker`; `:393-404`):
   - `NXDN`: start Android.
   - `NXRN`: `rescue_log()` (copy XNU's `loader_log` and msgbuf out of DRAM through its symbols), then Android.
3. `plog_reset()`. Optional probes (TOUCH/GPU/CAM/MSDC_TEST compile flags; GPU and CAM are also gated by pmsg flags).
4. **`boot_choice()` (:3105-3125)** = `MENU_DEFAULT_XNU || pmsg_take("HAKIOS:BOOT-XNU")`.
   - `pmsg_take` (:3075-3098) checks the ramoops header sig `DBGC` (0x43474244) at `RAMOOPS_PMSG`, scans the zone and overwrites the flag with `-`, so the request is one-shot.
   - The flag is written by `tools/boot-xnu.sh` to `/dev/pmsg0`.
5. Optional `connsys_dt_report(dtb)`, then `run_xnu()`.

**`run_xnu` (:2214-2496) [C]**
- `parse_payload`. Copies each Mach-O `LC_SEGMENT_64` to `kva_to_pa(vmaddr)`:
  - `XNU_SLIDE = xnu_base - 0xfffffff004000000` (:44-45), so the kernel's text lands about 48 MB above `xnu_base`.
  - The entry comes from `LC_UNIXTHREAD` pc (`regs[32]`).
- `find_syms` reads the kernel's LC_SYMTAB for about 31 symbols (:573-616).
- **Binary patches to the kernel image:**
  - `vc_colors` get alpha 0xff.
  - `vmapple_uart_transmit_ready` → `mov w0,#1; ret`, `transmit_data` → `b loader_log_putc`, `receive_ready` → `mov w0,#0; ret` (:2274-2300).
  - In `gic_v3_irq_cpu_init` the instruction `msr ICC_BPR1_EL1,xzr` (0xd518cc7f) is rewritten to `msr ICC_CTLR_EL1,xzr` (0xd518cc9f), so that every core clears **EOImode**, which ATF/GenieZone leaves set (:2338-2350).
  - `loader_stub_slot` ("XNULDRST"): slot[1] = PA of `xnu_return_stub`, slot[2] = checkpoint, slot[3] = slide (:2353-2363).
- **Memory layout** (:2365-2380): kernel → ramdisk (16 K aligned) → [system image if `XNU_ROOT_EMMC=0`] → Apple DT → boot_args page. `topOfKernelData` is the end of the boot_args page.
- **boot_args** (struct :168-189; `static_assert` offsets 8/16/40/96/108/720):
  - `revision=2`, `version=2`, `virtBase=0xfffffff004000000`, `physBase=xnu_base`, `memSize=memSizeActual=xnu_size`, `topOfKernelData`.
  - `deviceTreeP = dt_pa - slide` (a virtual address), `deviceTreeLength`.
  - `video{base=fb_base, display=!XNU_VERBOSE, rowBytes=fb_pitch, width, height, depth=32}`.
  - `commandLine` (608 bytes) = `"debug=0x8 serial=3 rd=md0 emmc_root=1 cpus=1 loader_return_after=0"` (:141-144). `machineType` and `bootFlags` = 0.
- `display_alpha_off()` clears per-pixel alpha on OVL0 L0 and disables LK's other layers (:426-450).
- Optional TOPRGU watchdog with marker `NXRN` (:2419-2430).
- Logs CNTPCT/CNTVCT/CNTFRQ/CNTKCTL/EL2 (:2433-2451) and `cpu_mhz()` from PMCCNTR.
- `gic_fix_eoimode()` on the boot core (:1726-1741). `watcher_start()` = PSCI CPU_ON of `core_order[XNU_CORES]` into `watcher_entry` (:2004-2019).
- Optional touch firmware upload and big-core PLL change (`big_cores_clock` :2195-2211).
- Clears the framebuffer and cleans it to PoC by VA (`dc cvac`), then `jump_to_kernel(entry_pa, ba_pa)`.

**MMU and cache state at the XNU jump [C]**
- `jump_to_kernel` (`start.S:63-90`):
  - At EL2: `HCR_EL2 = RW` only, `SPSR=0x3c5` (EL1h, DAIF masked), `eret`.
  - At EL1: clears SCTLR M/C/I, `ic iallu`, then `br`.
- The loader itself never turns its MMU on. Only the watcher core does (`mmu_on`, `start.S:227-244`): a 4 K granule, T0SZ=25 (39-bit), one L1 table of 1 GB blocks. Index 0 is device, **indices 1–7 are normal WB**, i.e. DRAM is assumed to be 0x40000000–0x1_FFFFFFFF (`mtkloader.c:1836-1846`).
- Cache handling: device-memory semantics throughout (`-mgeneral-regs-only -mstrict-align -fno-builtin`, `loader/build.sh`). Explicit `dc cvac` on the framebuffer, `dcache_clean_range`, and set/way `dcache_clean_all` on return.

**Return path [C]**
- On panic, halt, `loader_return_after`, an early exception or a checkpoint, the kernel (`loader_return.c`) linearises its log (256 KB head + 1 MB ring), stops the other cores, maps the stub 1:1 through a private TTBR0 L1/L2 (`loader_return.c:235-301`) and jumps to `xnu_return_stub` (`start.S:113-157`).
  - The registers carry: x0 = log PA, x1 = length, x2 = reason (0 end / 1 early exception / 2 checkpoint), x3 = ESR, x4 = ELR, x5 = FAR.
- `xnu_return_stub` cleans by set/way, turns off M/C/I, `tlbi vmalle1`, restores the loader's vectors, stashes FP/LR/TCR/TTBR1 in `xnu_fp`, and calls `xnu_returned`.
- `xnu_returned` (:1520-1575): marker `NXDN`, `read_screen`, the panic string and a backtrace by symbols.
- `save_log` (:1110-1139) appends the log to the **ramoops console zone**: the head and the tail if it does not fit.
- `save_host_keep` (:1146) writes the kernel's `kern.hakios.host_keep` into the **pmsg zone**.
- Then `reset_board()` = PSCI SYSTEM_RESET (0x84000009), falling back to a TOPRGU SWRST (warm reset, DRAM kept).
- Next boot: `NXDN` → `chain_android()` (:1057-1083). It copies `chain_stub` to `chain_stub` PA, moves Android's Image to `KERNEL_PA` and enters it with x0 = LK's DTB.
- Android then shows `/sys/fs/pstore/console-ramoops-0` and `pmsg-ramoops-0`.
- Loader faults are printed in red, followed by `chain_android` (:1085-1099).

## 6. CPU, MMU, memory, IRQ, timer, DT, boot_args, framebuffer, logs, userland, QEMU

**CPU and exception levels [C]**
- The loader runs at whatever EL LK used. XNU is entered at **EL1h**.
- No HCR/CPTR/CNTHCTL/CNTVOFF/VTTBR set-up is done beyond `HCR_EL2.RW`. That is risky if LK enters at EL2 on MT6897 [I].
- The loader only prints the CNTPCT−CNTVCT delta.
- XNU (BCM2837 configuration) enables its own MMU in `start.s` (`SCTLR_EL1_DEFAULT`, checkpoints 4/5).

**Physical memory [C]**
- The kernel sees **one contiguous range**: `boot_args.physBase/memSize` = the board's `[loader] xnu_base/xnu_size` (x6826b: 0xc0000000 + 0xfe000000, up to 0x1_BE000000).
- The same values go to `/chosen/dram-base` and `dram-size` (:922-923). Nothing is read from LK's FDT for the memory map. LK's FDT is only used by the CONNSYS report.
- The pmap was patched for PPNs above 4 GB (0002 `pmap.c` @6877).
- The kernel uses a 4 K granule and 39-bit kernel VAs (`rescue_state` comment :1577-1581).

**Interrupts and timer [C]**
- GICv3 at `/arm-io/gic` `reg = <dist-io_base, 0x10000, redist-io_base, 0x100000>` (:1024-1029), relative to `/arm-io ranges = {0, io_base, io_size}` (:1017-1022). The kernel adds the SoC base when `reg < 0x01000000` (`gic_v3_irq.c:445-451`).
- Redistributor frames are assumed to be **0x20000 each** (`GICR_FRAME_SIZE`, :57). The walk compares `GICR_TYPER[63:32]` with the MPIDR affinity and stops at `TYPER.Last`.
- Timer: EL1 virtual timer, **PPI 27** (`GIC_INTID_VTIMER`).
- SGIs use `ICC_SGI1R_EL1` with a target list, so Aff0 must be below 16 (`gic_v3_irq.c:156-160`).

**Apple DT vs Linux DT [C]**
- The loader builds the Apple-format DT itself (`build_device_tree` :897-1043). Nodes and properties:
  - Root: identity from `identity.h` (the reference phone iPhone10,3/t8015), `platform-name t8015`, serial (placeholder `HAKIOS0000000000`), model MQAC2/A1865.
  - `chosen`: darwin-board, random-seed, dram-base/size, `display-scale 2`, `psci-method "smc"` (hard-coded), chip-id 0x8015, board-id 6, MAC addresses, nvram-proxy-data, `memory-map/RAMDisk` and `RAMDisk1`.
  - `defaults`, `product` (+haptics), `options`, `pram`.
  - `cpus/cpuN`: `reg = core<<8` (hard-coded shift), cpu-id, timebase/fixed-frequency = CNTFRQ, clock-frequency **1.8 GHz constant**, `small-core` when `core < FIRST_BIG_CORE`.
  - `arm-io` with `gic` and `uart0` (mediatek,mt6577-uart).
- The Linux DT is used **only on the host**: `tools/devicetree.py` `from_dtb()` maps top-level Linux nodes (interrupt-controller, `/serial@`, `/cpus`, `/psci`, `cpu_dbgapb`, the `BLOCKS` table :62-72 with names such as `topckgen`, `sleep`, `toprgu`, `kp`, `mmc`, `disp_ovl0`, `consys`…, plus reserved-memory pstore/framebuffer) to SoC and board TOML through `tools/boards.py new --dtb`.
  - It expects **MT6768-era top-level node names**. Newer MTK GKI trees (for example MT6897) probably use different names or nesting [I], so the mapping table will need extending.

**Framebuffer [C]**
- Discovery: `[display] fb_base/size/pitch` (from reserved-memory "framebuffer" plus fbdiag), cross-checked against the live OVL0 `L0_ADDR` (+0xf40) and `L0_PITCH` (+0x044) registers (`mtkdbg.h:40-53`, `display_find`).
- The OVL0 layer-0 address is read as **u32**, and the pitch must be ≤ 4096 bytes. Otherwise the loader silently keeps the board value.
- The kernel console and the system draw straight into it. A video-mode panel is assumed; command mode is "not met" (`docs/porting.md` step 9).

**Kernel log capture [C]**
- `loader_log` (1.5 MB) in the kernel. The PL011 output is redirected to it. Then the return to the loader, ramoops, Android pstore.
- Plus the `mt6577_uart_putc` output to the physical UART (no reachable UART on x6826b).
- On a hang: the watcher core (needs `-DXNU_WATCH_SECONDS`) or the TOPRGU watchdog (`-DXNU_WDT_SECONDS`), then `rescue_log` on the next boot, read through the kernel symbols, `cpu_ttep` and msgbufp.
- Bring-up bisection: `-DXNU_CHECKPOINT=n` returns at the nth `LOADER_CHECKPOINT` (start.s 3/4/5…, arm_init 10–44).

**Userland [C]**
- Root `rd=md0`. `RAMDisk1` = the small `root.apfs` from the payload (md1). The system image (iOS 16.5, **20F66, iPhone10,3**, fetched by `system/fetch.sh`) sits in the `xnusys` partition and is read by `mtk_emmc.c` when `emmc_root=1`.
- `userland/src/init.c`/`stage0.c` act as pid 1: they mount `/private/var` as ramfs, run checks, then `exec /sbin/launchd.system`. Next come backboardd, then SpringBoard. Libraries are injected via `kern.exec_inject` (0006).

**QEMU [C]:** none in mtk-helio. It exists in hakios-xnu-kernel `common` (`tools/qemu-kernel.sh`, `workbench/qemu_boot_test.sh`, `make qemu`; virt + edk2 + loader.efi). The mtk-helio host tests are `tests/fakekernel` driver unit tests (C, need `cc`).

## 7. Classification of the MT6768 implementation

**SoC-independent (reusable as-is) [C]**
- Kernel: patches 0001–0007; `gic_v3_irq.c` (except its fallback constants), `psci_smp.c`, `loader_return.c` (except its UART call), `generic_arm64_support.c`.
- Stand-ins and file systems: `GenericARMPE.cpp` (except the UART), `Mini*.cpp`, miniamfi, minicrypto, apfs, ramfs.
- Board-agnostic drivers: `hakios_board.c`, `hakios_input/net/sta/wpa/audio/sparse/guard/fbgrab/virtio_*`.
- Loader pieces: payload parsing, `find_syms`, `build_device_tree`, boot_args, `run_xnu`'s patches, the return/rescue path, the watcher, `chainboot.py` (v2 only), `mkpayload.py`, `tools/boards.py`, `minitoml.py`.
- Userland.

**SoC-dependent (MediaTek-family register layouts, addresses from soc TOML)**
- `mtkdbg.h`: TOPRGU offsets and keys (MODE/LENGTH/RESTART/SWRST, keys 0x22000000/0x1971/0x1209), OVL register offsets, DISP_MUTEX EN/RUN +0x20/+0x24, the ramoops header layout.
- `msdc.h`: MSDC PIO.
- `mtkpwrap.h` (MT6358 via pwrap), `mtkmali.h` (Mali-G52, MFG and SPM domains), `mtkcam.h`, `mtkconnsys.h`.
- `big_cores_clock` (ARMPLL_CON1 encoding, 26 MHz reference).
- Kernel `mtk_emmc.c`, `mtk_keys.c` (MT6358, keypad, clocks), `mtk_battery.c` (MT6358 gauge), `mtk_mali.c` (G52, Bifrost/panfrost), `mtk_scp.c`, `mtk_connsys/wifi/btsk.c` (MT6631, mt6768 CONSYS sequences), `mtk_camera.c`.
- **Hard-coded MT6768 values, not taken from TOML:**
  - `GenericARMPE.cpp:51-55,64,271`: UART 0x11002000.
  - `BCM2837.h` in 0002: `MT6768_UART_PADDR`/`GICD`/`GICR`/`DRAM_PADDR`, `MT6577_UART`.
  - `gic_v3_irq.c:86-89`: fallback only.
  - `mtkloader.c`: `psci-method "smc"` (:927), `reg = core<<8` (:1002) and `WATCH_CORE<<8` (:2010) ignoring `core_shift`, `clock-frequency` 1.8 GHz (:1006), GIC dist and redist sizes 0x10000/0x100000 (:1027), uart compatible mt6577.
  - `start.S`: PSCI always `smc`; `text_offset` 0x80000; `image_size` 0x02000000.
  - Watcher L1 map: DRAM ≤ 8 GB physical span (:1836-1846).
  - `display_find` pitch ≤ 4096.
  - `PAYLOAD_TAIL` 96 MB, `SYSTEM_PA = xnu_base + 128 MB`, `_Static_assert(xnu_size > 512 MB)`.
  - `XNU_CORES ≤ cores-1` (:69).

**Device-dependent (board.toml or per-part drivers)**
- `[loader]`/`[ramoops]`/`[display]`/`[fbdiag]`/`[battery]`/`[connsys]`/`[boot]` values.
- Part drivers: TD4160 touch on SPI2 pins 25–28 (`mtkspi.h` GPIO_MODE3 pin muxing, `tcm.h`, `mtk_tcm.c`), S5KJN1 camera on I2C4, MT6631 radio.
- Identity: iPhone X, panel subtype 2436 (`dt_identity` :828-851).
- The boot image (Magisk boot_a).

**Compile coupling [I, from reading; not compiled because no clang]**
- `mtkloader.c` includes `msdc.h`, `mtkspi.h` and `tcm.h` unconditionally, and non-`#if` functions use `MSDC0_BASE`, `SPI2_BASE`, `INFRACFG_BASE`, `TOPCKGEN_BASE` and `GPIO_BASE` (for example `gpt_find`/`msdc_read` and `touch_bring_up_once` :2077-2151).
- So the loader will probably **fail to compile unless soc TOML defines `msdc0`, `msdc1`, `spi2`, `infracfg_ao`, `topckgen`, `gpio`**, plus `toprgu`, `disp_ovl0` and `disp_mutex0` (`mtkdbg.h`). `boards.py` marks all `[blocks]` as optional, so `check` passes while the build fails.

**Fields of `soc/mt6768.toml` [C]** (schema in `tools/boards.py:66-77`):
- Top level: `name`, `description`.
- `[platform]`: `io_base`=0x0c000000, `io_size`=0x14000000, `gic_dist`=0x0c000000, `gic_redist`=0x0c040000, `uart0`=0x11002000, `cores`=8, `core_shift`=8, `big_cores`=[6,7], `psci`="smc", `debug_core0`=0x0e010000 (optional).
- `[blocks]` (36 keys, all optional): topckgen 0x10000000, infracfg_ao 0x10001000, gpio 0x10005000, spm 0x10006000, toprgu 0x10007000, apmixed 0x1000c000, pwrap 0x1000d000, keypad 0x10010000, scp_sram 0x10500000, scp_cfg 0x105c0000, scp_clkctrl 0x105c4000, ap_dma_btif_tx 0x11000b80, i2c2 0x11009000, btif 0x1100c000, i2c4 0x11011000, spi2 0x11012000, msdc0 0x11230000, msdc1 0x11240000, mipi_rx 0x11c10000, mfgcfg 0x13000000, mali 0x13040000, mmsys 0x14000000, disp_mutex0 0x14001000, smi_common 0x14002000, disp_ovl0 0x1400b000, conn 0x18000000, conn_mcu 0x18002000, conn_hif_on 0x18007000, conn_top_misc_off 0x180b1000, conn_wbg 0x180b3000, conn_misc_on 0x180c0000, camsys 0x1a000000, smi_larb3 0x1a002000, seninf 0x1a040000, camsv0 0x1a050000, camsv1 0x1a051000.
- `[cpufreq]`: `armpll_big_con1`=0x20c, `big_mhz`=1176.

**Fields of `devices/_template/board.toml` [C]** (schema `boards.py:78-88`; R = required within its section):
- Top level: `name` R, `description` R, `soc` R, `features` R (emmc-msdc, keys-mt6358, gpu-mali-g52, scp-sensors, battery-mt6358, display-ovl-flip, touch-td4160, connsys-mt6631, camera-s5kjn1).
- `[loader]`: kernel_load, chain_stub, xnu_base, xnu_size, marker, panic_log, panic_log_size, scratch, test_buffer, core_order, system_partition (all R); big_cores_clock (optional).
- `[ramoops]`: console, console_size, pmsg, pmsg_size.
- `[display]`: fb_base, fb_size, fb_pitch, width, height.
- `[fbdiag]`: marker, probes; dump (optional).
- `[battery]`: design_uah.
- `[connsys]`: emi, emi_size, wifi_dma, wifi_dma_size.
- `[boot]` (optional): android_device, cpus, seconds, bootargs.
- `devices/_template/soc.toml` repeats the SoC keys.
- Consistency checks in `boards.py load()`:
  - blocks lie inside the io window;
  - core_order is a permutation that starts with 0;
  - no overlap between xnu range, marker (4 K), panic_log, scratch (2 MB), test_buffer (4 MB), chain_stub (4 K), ramoops console/pmsg and the framebuffer;
  - pitch ≥ 4×width and pitch×height ≤ fb_size;
  - `[boot] cpus` < cores.

## 8. `make check` — what it is and what ran

**[C]** `Makefile`: `check: lint boards-check test`.
- `lint` = `tools/lint.sh`: `bash -n` on every `*.sh`; `ast.parse` on every `*.py`; shellcheck if present; `tools/components.py check`; `tools/check-publishable.sh`.
- `boards-check` = `tools/boards.py check`.
- `test` = `tests/run.sh`: `tests/tools_test.py`, `tests/bootargs_test.py`, `boards.py --alone gen` into mktemp, `clang -fsyntax-only` of the loader (if clang exists), then 9 driver tests compiled with `$CC` against `tests/fakekernel`.

Everything I read writes only to mktemp or the repo. No network, no devices.

Host: there is no `make`, `cc`, `clang` or `shellcheck`, and `python3` is the WindowsApps stub. I ran the steps by hand with a scratch `python3` shim pointing at Python 3.13 and `PYTHONUTF8=1`.

**Exact results:**
- **lint** (`bash tools/lint.sh`) → exit 1:
  ```
  lint: no shellcheck on this machine: only the syntax was checked
  components: 13 pinned, each as its script fetches it
  home path: fw-wifi
  old name: fw-wifi
  ```
  - Cause: the tracked symlink `fw-wifi` (mode 120000) points to `/Users/wryzzew/darwin-redwood/fw-wifi`, the author's home directory under the old project name. With `core.symlinks=false` on Windows it is checked out as a text file and grep matches it. On Linux it is a dangling link and would not match. So this is a Windows artifact, but the leak itself is real upstream.
  - Without `PYTHONUTF8=1` the AST step also fails with a cp932 `UnicodeDecodeError` (host locale).
- **boards-check** → `boards: 0 board(s) and 1 SoC file(s), all consistent`, exit 0.
- **tests/tools_test.py** → `Ran 10 tests … OK`.
- **tests/bootargs_test.py** → `Ran 7 tests, FAILED (failures=1, errors=1)` (`KeyError: 'bsd/dev/mtk_battery.c'`, and the boot-args.md mismatch).
  - Cause: `tools/bootargs.py:82` uses `str(path.relative_to(...))`, which gives backslashes on Windows.
  - Re-check with keys normalised to `/` (scratch script `bootargs_posix.py`, run with `python -I`): `docs/boot-args.md matches render(): True`. So this is a Windows artifact only.
- `tests/run.sh` stops there (`set -e`). Run by hand:
  - `boards.py --alone --devices tests/devices --soc-dir tests/soc gen` → OK. It writes `hakios_board_table.h` and `phone-a/hakios_platform.h` to scratch. The generated header was inspected: all `HAKIOS_SOC_*`, `HAKIOS_LOADER_*`, `HAKIOS_RAMOOPS_*` and `HAKIOS_DISPLAY_*` constants, plus `HAKIOS_SOC_FIRST_BIG_CORE`.
  - The loader syntax check and the 9 C driver tests (input_queue, station, apple80211, sparse_driver, guard, audio_device, battery_driver, keys_driver, example_pwrkey) were **not run**: no clang and no cc.

**Licenses [C]**
- **mtk-helio:** `LICENSES/APSL-2.0.txt` (patches and XNU-derived overlay) and `LICENSES/MIT.txt` (everything else; "Copyright (c) 2026 the hakios-arm64e-renoir contributors"). libdeflate is MIT (`NOTICE.md`).
- **hakios-xnu-kernel:** `LICENSES/other/APSL-2.0`, `LICENSES/preferred/MIT`. `NOTICE.md` also notes libzbitmap GPL-2.0+ OR MIT, taken under MIT.
- **hakios-uefi:** **no LICENSE file**. It patches U-Boot v2026.07, which is GPL-2.0+ upstream.
- **Hackios-mt6833-port:** `LICENSE` (APSL-2.0 for xnu/ and drivers/, MIT for the rest; "the HakiOS authors") and `LICENSE.APSL`.

## 9. MT6897 / TB375FC: what is needed and where the code must change

### 9.1 `soc/mt6897.toml`
Every value must be read from the TB375FC's live `/sys/firmware/fdt` (as root); none are known yet. Bracketed values are my [I] guesses from other recent MTK SoCs and must be verified.

| Key | Status |
|---|---|
| `name="mt6897"`, `description` | known |
| `io_base`/`io_size` | derive from blocks; probably 0x0c000000..0x20000000 or wider [I] |
| `gic_dist`/`gic_redist` | [I] 0x0c000000 / 0x0c040000 (GIC-600 style). **Verify `GICR_TYPER.VLPIS`**: if the redistributor stride is 0x40000 (GICv4), `GICR_FRAME_SIZE` 0x20000 in `gic_v3_irq.c:57` and the loader's `TIMER_PROBE` `GICR_SGI` math break. |
| `uart0` | unknown; [I] possibly 0x11001000 on post-MT6983 chips. The UART is probably unreachable on a tablet anyway. |
| `cores`=8, `core_shift`=8 [I] (DynamIQ: MPIDR Aff1=core), `big_cores` | 1× A715 3.35 GHz + 3× A715 + 4× A510 (public spec). The DT order (little first?) is unknown, so `big_cores=[4..7]` [I]. |
| `psci` | probably "smc" [I] |
| `debug_core0` | optional |
| `[blocks]` minimum for the loader to compile and run | `toprgu` ([I] it moved to 0x1c00a000-ish on newer SoCs), `disp_ovl0` (+ **verify that the OVL register layout matches**: L0_CON 0x030, L0_PITCH 0x044, L0_ADDR 0xf40, SRC_CON 0x02c), `disp_mutex0` (EN/RUN offsets), plus placeholders or code guards for `msdc0`/`msdc1`/`spi2`/`infracfg_ao`/`topckgen`/`gpio` |
| `[cpufreq]` | omit; do not set `big_cores_clock` |

### 9.2 `devices/tb375fc/board.toml`

| Key | Status |
|---|---|
| `soc="mt6897"`, `features=[]` | known. No feature fits: UFS instead of eMMC, the PMIC is not an MT6358, Mali-G615 is Valhall CSF (needs panthor, not panfrost), the touch controller is unknown. |
| `[loader] kernel_load` | unknown: `/proc/iomem` "Kernel code" plus LK behaviour for the boot v4 Image. Must be 2 MB-aligned for GKI. |
| `[loader] chain_stub`, `scratch`, `test_buffer`, `xnu_base`, `xnu_size` | unknown: read reserved-memory and `/proc/iomem`. RAM is 8/12 GB. Keep the XNU window in one contiguous free range below 0x2_0000_0000 (the watcher map limit) or extend the watcher. |
| `[loader] marker`, `panic_log` | unknown: needs fbdiag phase 2, which checks whether DRAM survives a warm reset |
| `[loader] core_order` | known after the DT read: [0, big…, small…] |
| `[loader] system_partition` | unknown; probably unused for the first goal |
| `[ramoops] console`, `console_size`, `pmsg`, `pmsg_size` | unknown. Read the reserved-memory ramoops/pstore node and Android's dmesg zone layout. **Verify ramoops has no ECC** and that the header is still `{sig 'DBGC', start, size}`. |
| `[display] fb_base`, `fb_size`, `fb_pitch` | unknown |
| `[display] width`, `height` | 2944×1840 vs 1840×2944: is LK portrait? Unknown. A pitch above 4096 B is rejected by `display_find` (fix that). |
| `[fbdiag] marker`, `probes` | unknown |
| `[boot] android_device` | the TB375FC/TB373FU codename, unknown |

### 9.3 Code that must change for MT6897 (concrete)

1. **`loader/chainboot.py`**: add boot header **v4** (and v3) support with vendor_boot-separated dtb. Raise `BOOT_PARTITION` to the real boot_a size. Possibly use LZ4 instead of gzip, depending on what MT6897 LK decompresses [I].
2. **`loader/start.S` header**: `text_offset` 0x80000 and `image_size` must suit MT6897 LK and a GKI Image. Check whether LK uses `text_offset` or ignores it.
3. **`jump_to_kernel` at EL2** (`start.S:63-90`): if LK or GenieZone enters at EL2, also set `CNTHCTL_EL2` (EL1PCEN/EL1PCTEN), `CNTVOFF_EL2=0`, `CPTR_EL2`, `HCR_EL2` (no traps, E2H=0) and `SCTLR_EL1`. Today only `HCR_EL2.RW` is set. Use fbdiag to learn the entry EL first.
4. **`build_device_tree`**: use `HAKIOS_SOC_PSCI` instead of `"smc"`, `HAKIOS_SOC_CORE_SHIFT` instead of `<<8` (also in `watcher_start`), the redistributor size from the SoC file (0x100000 assumes 8 × 128 KB), a real clock-frequency, and maybe an iPad identity for a 2944×1840 panel (the system otherwise thinks it is an iPhone X; `MiniIOMobileFramebuffer` fakes 1125×2436).
5. **Kernel UART**: `GenericARMPE.cpp` `mt6577_uart_*` maps **0x11002000 unconditionally** from every `loader_log_putc`. On MT6897 that address may be another block: a bus hang or a wasted 100000-iteration spin per character. Take `uart0` from `/arm-io/uart0` or `hakios_board()`, or disable it with a boot-arg. Also drop or replace the `MT6768_*` defines in the `BCM2837.h` hunk of 0002 and the GIC fallbacks.
6. **GIC**: verify the EOImode issue is the same under MT6897 ATF/GZ (the loader's instruction-patch path in `run_xnu` still applies). Verify `GICR_TYPER` stride.
7. **Storage**: MT6897 boards use **UFS**. `msdc.h` is unusable, so guard `gpt_find`, `load_system_image` and `payload_from_flash`. Keep the payload inside boot_a and the root in RAM (`rd=md0` with `RAMDisk`). Note that the default `XNU_ROOT_EMMC=1` puts the small root at RAMDisk1, and `XNU_ROOT_EMMC=0` calls `load_system_image` → MSDC.
   - **For the first goal, build with `XNU_ROOT_EMMC=0` after stubbing `load_system_image`**, or accept that the kernel stops at root mount, which is enough for an init log.
   - A UFS driver comes later. The mt6833 fork's `hakios.mt6833_ufs.c` is untested and comes with only a QEMU log, so it is not evidence.
8. **The `boards.py` schema** should mark the loader's mandatory blocks as required, or the loader should `#if`-guard the probe code. `tools/devicetree.py` `BLOCKS` names must be extended for MT6897 DT node names [I].
9. **Watcher MMU map** (`mtkloader.c:1836-1846`): covers PA < 8 GB only. A 12 GB device's DRAM reaches 0x3_4000_0000. Fine if the XNU window and marker stay below 0x2_0000_0000.
10. **32-bit assumptions**: OVL `L0_ADDR` is read as u32 (`display_find`). The framebuffer must be below 4 GB (it usually is on MTK [I]). Everything else uses u64.
11. **DRAM base 0x40000000**: assumed by the watcher L1 layout (index 0 = device) and by `MT6768_DRAM_PADDR` (defined, apparently unused). [I] MT6897 DRAM is also 0x40000000.
12. **pstore address**: board data only. No hard-coded address in the new layout. The old hakios `mtk/loader/mtkdbg.h` hard-codes 0x4d09f000 and 0x4d0e0000.
13. **Cortex-A715/A510 (ARMv9)**: there is no AArch32, which XNU does not need. Untested with XNU-8796 BCM2837 (only A55/A75 on real hardware, cortex-a76 in QEMU): SVE trap defaults, PAN/PAC, and the `cpu_mhz` PMU access [I].

### 9.4 Suggested first steps (consistent with `docs/porting.md` steps 1–5)
1. Root Android on the tablet. Dump `/sys/firmware/fdt`, `/proc/iomem`, `cat /proc/cmdline`, the boot header version, the boot_a size, the ramoops zones (dmesg), and the CPU part numbers. Check that a BROM/mtkclient rescue path exists for MT6897 before any flash (V6 BROM/DA restrictions [I]).
2. Port `chainboot.py` to v4. Run `fbdiag` (prints EL, SCTLR, MPIDR, CNTFRQ and the OVL scanout) into ramoops.
3. Run the loader with `MSDC_TEST` replaced by a no-storage build, then `TIMER_PROBE`.
4. Then XNU with `cpus=1` and `XNU_CHECKPOINT` bisection.

## Uncertainties / not verified
- Nothing was compiled: no clang/zig/cc on the host, so the loader compile and driver tests are unverified. Kernel build: not attempted.
- All MT6897 addresses above are [I] and must come from the device DT.
- `hakios-mt6768`: 404 confirmed. "Replaced by xnu-kernel-mtk-helio" is inferred.
- **Hackios-mt6833-port:**
  - Its `mtk/loader` is wryzzew's unmodified MT6768 loader with hard-coded MT6768 addresses (`mtkloader.c:32-33,140-144,331`; `mtkdbg.h:21-48`). It was never adapted for MT6833.
  - Its `devices/light/boot.log` is a **QEMU virt** run ("platform qemu-virt", ubuntu edk2, MIDR 0x414fd0b1). The MT6833 drivers there read 0xffffffff, and the log ends in a panic or garbage.
  - `xnu-env.sh` hard-codes `/home/ankit/...` paths.
  - The README's "works" claims for UFS, LTE, GPU etc. are **unsupported by any device evidence**.
