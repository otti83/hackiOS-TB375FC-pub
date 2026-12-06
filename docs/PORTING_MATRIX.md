# PORTING_MATRIX — reusability of existing implementations

Reference implementation: `xnu-kernel-mtk-helio` @ `fa0e15f` (MT6768 / x6826b). The MT6833 fork has no evidence from real hardware and is not adopted as a reuse source (ARCHITECTURE.md §9).

Legend:
- **Reuse**: ◎ as is / ○ parameter changes only / △ partly rewritten / × new implementation
- **First boot**: whether it is needed to get the XNU initialization log (required / optional / later)
- **Host verification**: how far it can be verified without the device (build / QEMU / unit test / not possible)

## 1. Loader (`loader/`)

| Component | File / function | Reuse | Changes needed for MT6897 | First boot | Host verification |
|---|---|---|---|---|---|
| Boot image assembly | `chainboot.py` | △ | **Add a v4 path** (boot holds only the kernel; no need to keep ramdisk/dtb). Raise the limit from 32 to 64 MiB. Match the compression format (gzip / LZ4 / raw) to LK's behavior | required | ◎ Pure Python. Round-trip test possible with the stock image |
| Payload | `mkpayload.py`, `parse_payload` | ◎ | None | required | ◎ |
| Entry | `start.S` (`_start`, `primary_entry`) | △ | Revisit `text_offset` 0x80000 / `image_size`; **make it position independent or self-relocating** (LK's load address is unknown) | required | build only |
| EL2 hand-off | `start.S:jump_to_kernel` | △ | When entered at EL2, set `CNTHCTL_EL2` / `CNTVOFF_EL2=0` / `CPTR_EL2` / `MDCR_EL2` / `HCR_EL2` / `SCTLR_EL1` | required (depends on the EL) | QEMU `virtualization=on` |
| Boot selection | `boot_choice`, `pmsg_take` | ◎ | The ramoops address comes from the board TOML | required | can be made a unit test |
| Apple DT generation | `build_device_tree` | ○ | `psci-method` from the SoC TOML, `core<<8` from `core_shift`, GIC redistributor size (0x100000 → 0x200000) from the TOML, clock-frequency, UART at uart0 0x11001000 (or disabled) | required | build + dump of the generated DT |
| boot_args | `run_xnu` | ◎ | None | required | — |
| Binary patches to the kernel | `run_xnu` (PL011 → loader_log, EOImode) | ◎ | Confirm on the device whether the EOImode problem is the same with MT6897's ATF/GZ | required | — |
| Watcher core | `watcher_start`, `mmu_on` | ○ | `WATCH_CORE<<8` from `core_shift`. The L1 map covers DRAM ≤ 8 GB → on the 12 GB model, place the XNU region below 0x2_0000_0000 or extend it | optional | — |
| Return and log saving | `xnu_return_stub`, `xnu_returned`, `save_log`, `save_host_keep`, `rescue_log` | ◎ | If there is no ramoops, use an alternative path (MT6897_HARDWARE.md §4) | required | can be made a unit test |
| Reset | `reset_board` (PSCI SYSTEM_RESET → TOPRGU SWRST) | ○ | TOPRGU 0x1c00a000, whether `ddr-reserve` is needed | required | — |
| Chain to Android | `chain_android` | ○ | Match the placement of the Android Image (`KERNEL_PA`) to LK's actual placement | required | — |
| Display detection | `display_find`, `display_alpha_off` | △ | OVL 0x14402000 (ovlsys), **2 pipes**, remove the pitch ≤ 4096 limit, L0_ADDR may be an IOVA | optional (needed for on-screen log) | — |
| Framebuffer text display | `fbcon_*`, `read_screen` | ◎ | Font (generated on macOS only) → provide a substitute font | optional | ○ |
| fbdiag | `fbdiag.c`, `build_fbdiag.sh` | ○ | Probe items for MT6897 (EL, SCTLR, MPIDR, CNTFRQ, GICR_TYPER, both OVL pipes) | **used first** | build only |
| Timer probe | `TIMER_PROBE` | ◎ | (The GICR_SGI calculation is correct for both strides, Agent F) | optional | — |
| eMMC / payload read from flash | `msdc.h`, `gpt_find`, `msdc_read`, `load_system_image`, `payload_from_flash` | × | **Unusable because the storage is UFS.** Disable with `#if`; the payload lives inside boot_a | not needed (must be disabled) | build |
| PMIC (pwrap / MT6358) | `mtkpwrap.h` | × | SPMI / MT6363 | not needed | — |
| GPU probe | `mtkmali.h` | × | Via GPUEB / MFG_RPC. Reading GPU_ID before MFG power-on may hang | not needed | — |
| Touch FW upload | `tcm.h`, `mtkspi.h` | △ | Rewrite for NT36532, SPI2 pin setup | not needed | — |
| CONNSYS | `mtkconnsys.h`, `connsys_dt_report` | × | gen4m / connac3 | not needed | — |
| CPU clock | `big_cores_clock` | × | **Must not be used** (cpufreq-hw) | not needed | — |

## 2. Kernel (`kernel/patches`, `kernel/overlay`)

| Component | File | Reuse | Changes | First boot | Host verification |
|---|---|---|---|---|---|
| Build / configuration | 0001-build | ◎ | — | required | build |
| Platform | 0002-platform-arm64 | ○ | Remove or replace the `MT6768_*` constants in `BCM2837.h` | required | build, QEMU |
| IOKit / Mach / VM / BSD / VFS | 0003–0007 | ◎ | — | required | build, QEMU |
| GICv3 | `gic_v3_irq.c` | ○ | Remove the fallback constants (:86-89), confirm that reading reserved offsets is safe | required | QEMU (GICv3) |
| PSCI SMP | `psci_smp.c` | ◎ | — | optional (start from `cpus=1`) | QEMU |
| Loader return | `loader_return.c` | ○ | Make UART calls come from the board | required | QEMU |
| Platform expert | `GenericARMPE.cpp` | △ | **Remove the hard-coded 0x11002000 in `mt6577_uart_putc`** (take it from `/arm-io/uart0`, disabled by default) | **required (top priority)** | build |
| Apple kext substitutes | `Mini*.cpp`, miniamfi, minicrypto | ◎ | — | required | QEMU |
| File systems | apfs, ramfs | ◎ | — | required | QEMU, host |
| Framebuffer | `MiniIOMobileFramebuffer.cpp` | △ | 2944×1840 / 1840×2944, rotation (depending on orientation), `fb_flip` supporting 2 pipes, IOVA | optional | QEMU (ramfb) |
| Generic drivers | `hakios_board/input/net/sta/wpa/audio/sparse/guard/fbgrab/virtio_*` | ◎ | — | optional | unit test (fakekernel) |
| eMMC | `mtk_emmc.c` | × | Write a new UFS driver (UFSHCI + UniPro) | later | not possible (device) |
| Keys | `mtk_keys.c` | △ | keypad 0x1c00e000, the power key is on MT6363 (SPMI) | later | — |
| Battery | `mtk_battery.c` | × | MT6375 / mm8013a | later | — |
| GPU | `mtk_mali.c`, `HakiosMali.cpp` | × | CSF core + panthor-style uAPI | later | — |
| SCP | `mtk_scp.c` | × | — | later | — |
| Wi-Fi / BT | `mtk_connsys/wifi/btsk.c` | × | gen4m | later | — |
| Touch | `mtk_tcm.c` | △ (template) | Write `mtk_nt36532.c` anew (SPI2, GPIO9 IRQ, FW download) | later | can be made a unit test |
| Camera | `mtk_camera.c` | × | — | out of scope | — |

## 3. Tools and data (`tools/`, `soc/`, `devices/`)

| Component | Reuse | Changes | Host verification |
|---|---|---|---|
| `tools/boards.py`, `minitoml.py` | ◎ | Treat the `[blocks]` that the loader actually needs as required (currently the build fails even when the check passes) | ◎ |
| `tools/devicetree.py`, `fdtfind.py` | △ | Add MT6897's nested nodes (`/soc/serial@...` etc.) and the new block names to `BLOCKS` | ◎ (can be verified with the Lenovo dtb) |
| `soc/mt6897.toml` | new | Can be created from the static DT (MT6897_HARDWARE.md §2) | ◎ |
| `devices/tb375fc/board.toml` | new | Mostly values from the real device (Phase 0) | format check only |
| `tools/xnu-cycle.sh`, `boot-xnu.sh`, `system-flash.sh` | ○ | Reinterpret for the init_boot (Magisk) premise, slot check | reading only (not run, since they involve device operations) |
| `tools/apfs/*` | ◎ | — | ◎ |

## 4. Userland (`userland/`, `system/`)

| Component | Reuse | Changes | First boot |
|---|---|---|---|
| init / stage0 / launchd integration | ◎ | — | not needed (for the initialization log alone, a minimal root on a RAM disk is enough) |
| CoreAnimation software rendering path | ◎ | Screen size and identity (stay iPhone, or iPad) | not needed |
| EAGL / OSMesa / Mesa 25.0.7 | △ | G615 needs Mesa 25.2+; 25.1 removed OSMesa → replace it | not needed |
| Metal (`hakiosmetal.m`, `src/metal`, `tools/mesa/air`) | ○ | Everything above Gallium can be reused | not needed |
| System image (20F66 iPhone10,3) | ◎ | Needs a storage path (UFS) | not needed |

## 5. Summary

- **Of the components needed for first boot (the XNU initialization log), those that can be used as is or with parameter changes**: most of the loader, 7 kernel patches, the generic parts of the overlay, and the userland.
- **Those that must be rewritten for first boot**: `chainboot.py` (v4), `start.S` (load address, EL2), the hard-coded values in `build_device_tree`, the UART in `GenericARMPE.cpp`, `display_find`, disabling the MSDC parts, `soc/mt6897.toml` / `board.toml`. Each is on the order of a few hundred lines (estimate).
- **Those that need new implementation (GUI and later)**: UFS, NT36532 touch, SPMI PMIC (power key, battery), dual-pipe display, CSF GPU, gen4m wireless, audio.
- **Existing Linux drivers are GPL-2.0, so they cannot be copied into XNU (APSL) / HakiOS (MIT) code**. They are limited to use as a reference for reading register meanings. The exceptions are the GPL-2.0 OR MIT dual-licensed parts (apparently panthor; the original must be checked) and the MIT uAPI header (`panthor_drm.h`).
