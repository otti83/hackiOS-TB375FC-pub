# FEASIBILITY — Porting feasibility and overall assessment

Method: parallel investigation along 6 tracks (A: HakiOS/XNU/loader, B: Lenovo/MT6897 hardware, C: BLU/boot chain, D: GPU/display, E: build environment, F: independent review).
F re-verified about 23 major claims against primary sources and resolved the contradictions (`notes/agent-F-review.md`).
The conclusions in this document are based on **host-side analysis only**; no boot test has been run on either the real device or QEMU.

## 1. Conclusion

| Goal | Verdict | Conditions and main uncertainties | Effort estimate (with device, one experienced person, estimated) |
|---|---|---|---|
| **XNU boots on MT6897 and initialization logs are captured** | **Technically possible** | BLU must work on the user's device and ROM. The log path (ramoops) and LK's handoff conditions (load address, EL, IOMMU) must be worked out on the real device | Host side 2 to 4 weeks + device iteration 2 to 6 weeks = **about 1 to 2.5 months** |
| iOS user space + GUI (software rendering) | Possible (large) | UFS driver, NT36532 touch, 2944x1840 / dual-pipe display, power key (SPMI) | **4 to 9 months** cumulative |
| GPU acceleration (Mali-G615 CSF) | Possible but the hardest | Working out GPUEB power control, a new CSF kernel driver, Mesa 25.2+ and a replacement for OSMesa | **9 to 18+ months** more after reaching the GUI (4 to 8 person-months just to reach GLES; fixing Metal is separate) |

MT6897 has the same "shape" as MT6768: PSCI/SMC, GICv3, 13 MHz Generic Timer, 8250-type UART, DRAM at 0x40000000, LK passes an FDT and leaves a video-mode framebuffer (strong circumstantial evidence).
**Most of the work up to first boot is parameterizing existing MediaTek implementations and fixing a few real bugs**; almost no original implementation is needed.

## 2. Biggest obstacles (ranked)

1. **BLU and the recovery path (a matter of device and information)**
   - The CN version of LK rejects `unlock_critical` with "SN auth error". A community SKU-specific patched LK is needed, and whether one exists that fits the user's `17.0.04.021` (old AVB key generation) is **unconfirmed**.
   - BROM rescue requires a signed `DA_BR.bin` + `da.auth` (MT6897 is the V6 generation, with no public exploit).
   - Without this nothing can be started, and a mistake bricks the device.
2. **Log path (device)**: The GKI kernel has RAM ramoops built in, but the static DT has no node, and whether LK injects one is unconfirmed. DRAM retention across a warm reset is also unconfirmed.
   - Alternatives exist (adding our own ramoops to the vendor_boot DTB, MTK `mboot_params`/`log_store`, framebuffer display, pogo-pin UART3) -> **a schedule risk, not a fatal one**.
3. **LK handoff conditions (device)**: mismatch between the kernel load address and the position-dependent loader, entry EL (GenieZone may hold EL2), and display IOMMU (`L0_ADDR` may be an IOVA).
   - All of these **fail silently with a black screen**, so observe them first with fbdiag.
4. **UART hardcoded in the kernel (code, fixable right now)**: `GenericARMPE.cpp` accesses 0x11002000 (uart1 on MT6897) on every character -> a hang at the first `kprintf`, or an effective hang at 10 to 100 ms per character.
5. **Storage is UFS (not needed for first boot)**: A RAM disk fits in the 64 MiB boot partition. However, the real root FS and the GUI need a new UFSHCI + UniPro driver.
6. **GPU (later)**: Valhall CSF + GPUEB. Existing JM/panfrost-type code cannot be used.

## 3. What is needed up to first boot

**What can be done now on the host** (no device needed):
- Create `soc/mt6897.toml` from the static DT (GIC 0x0c400000/0x0c440000, uart0 0x11001000, TOPRGU 0x1c00a000, OVL 0x14402000, DSI, io window 0x0c000000-0x20000000, cores=8 / core_shift=8 / big=[4..7]).
- Loader fixes: take the GIC redist size from the TOML, the UART from the board, and `psci` / `core_shift` from the TOML; remove the pitch limit; isolate the MSDC/SPI code with `#if`; make it position independent or self-relocating; complete the EL2 handoff.
- Kernel fixes: the UART in `GenericARMPE.cpp` (disabled by default), and removal of the `MT6768_*` constants in `BCM2837.h`.
- Boot header v4 support in `chainboot.py` (64 MiB limit).
- MT6897 node-name support in `tools/devicetree.py`.
- Toolchain setup on WSL2, `-fsyntax-only` and driver tests for the loader (not yet run), and the XNU build (the author has not verified the mtk-helio Linux path recently).
- Regression of the generic parts on QEMU `virt` (GICv3, ARMv9-equivalent with `-cpu max`).

**What is needed on the device**:
- Phase 0 read-only dumps: `/sys/firmware/fdt`, `/proc/iomem`, `/sys/fs/pstore`, `/sys/module/ramoops/parameters/*`, `fastboot getvar all`, the partition list, and backups.
- Checking BLU and the BROM rescue path connection.
- Observing with fbdiag: entry EL, SCTLR, CNTFRQ, GICR_TYPER, OVL state, and DRAM retention after a warm reset.
- Checking whether `fastboot boot` works (if it does, iteration without writing becomes possible).

## 4. What is needed up to the iOS GUI

| Element | Content | Size (estimated) |
|---|---|---|
| Storage | UFSHCI + UniPro driver (starting with reads), or a huge RAM disk (which also needs a load path) | Large |
| System image | Reuse iOS 16.5 (20F66). Rewrite the GPT to cut `xnusys` out of userdata (UFS, high risk) | Medium |
| Display | 2944x1840 / 1840x2944, removal of the pitch limit, alpha/Orange State layer handling for 2 pipes, rotation depending on orientation, IOVA support | Medium |
| Touch | NT36532 (SPI2, GPIO9 IRQ, download of flashless FW), using `mtk_tcm.c` as a template | Medium |
| Input and power | Power key (MT6363 / SPMI), keypad 0x1c00e000 | Medium |
| Rendering | CoreAnimation software rendering + scaling in the kernel (existing). 2944x1840 is 4.6 times the pixels of MT6768 -> about 4 to 6 ms per frame on 3 to 4 A715 cores (estimated), roughly 15 to 30 fps animation | Small (tuning only) |
| Identity | Stay as iPhone X or present as an iPad (an iPad costs about 2 times the rendering) | Small |

## 5. Summary of the GPU-focused investigation

| Aspect | Helio G85 (Mali-G52) / Dimensity 700 (Mali-G57) | Dimensity 8300 (Mali-G615 MC6) |
|---|---|---|
| Architecture | Bifrost (G52) / Valhall v9 (G57), **Job Manager** | **Valhall v11 (4th generation), CSF** |
| Command submission | The host writes job chains into JS slots | An MCU inside the GPU (firmware) processes CSG/CS ring buffers, with doorbells |
| Firmware | Not needed | **`mali_csffw.bin` required** (present in the device's `/vendor/firmware`. linux-firmware has `arm/mali/arch11.8/mali_csffw.bin`, "Redistributable", license text not checked) |
| Memory management | LPAE-format page tables per AS | Same format. But there is an AS for the MCU + a VM per group, and faults can also arrive as events via FW |
| Linux driver | panfrost (GPL-2.0) | **panthor** (appears to be GPL-2.0 OR MIT, uAPI header is MIT) |
| Mesa | panfrost (Gallium) | The v10+ path of panfrost (`pan_csf`) + panvk. G615/G715 are listed in the support table. v11 was put in order in 25.1 to 25.2, and **OSMesa was removed in 25.1** |
| MTK-specific | Directly operates the SPM power domain (`mtkmali.h`) | **GPUEB** (a dedicated GPU MCU) handles power and DVFS. Via IPI / MFG_RPC. `IPI_ID_GPUMPU` may provide GPU memory protection |

- **HakiOS's current GPU implementation**: the kernel has `mtk_mali.c` (JM, polled completion, shared AS0) + `HakiosMali.cpp` (imitates the panfrost uAPI over IOKit). The user space is Mesa 25.0.7 panfrost + OSMesa + our own `EAGLContext`. **Metal is HakiOS's own implementation** (`hakiosmetal.m` + `src/metal` + an AIR->NIR frontend of about 27,500 lines -> Gallium). It is neither MoltenVK nor upstream Mesa. It is fast on G52 but renders correctly only in synchronous mode (`origin/mtk:docs/metal-x6826b-plan.md`).
- **What must be rebuilt for CSF**: the whole kernel driver, panfrost uAPI -> panthor uAPI (VM_BIND, GROUP_SUBMIT, syncobj), the Mesa patch set, and a replacement for OSMesa. **Everything above Gallium (AIR/Metal/EAGL) can be reused.**
- **The claim that the MT6833 version has "GPU working" has no basis** (the register offsets are wrong and the log is from QEMU). G57 is also JM, so it is no reference for CSF.
- **Software rendering as an alternative**: already implemented (`userland/src/inject.c:199,1809-1853`). There is no llvmpipe (Mesa is built with LLVM disabled), but CoreAnimation's own software renderer is enough. **The GPU can be removed from the requirements for first boot and the first GUI.**
- **Screen output on the existing framebuffer**: expected to be possible. The panel is in video mode (no frame-transfer trigger needed), DSC is transparent to a framebuffer in memory, and since `mediatek-drm.ko` is designed to receive LK's `atag,videolfb`, LK appears to leave scanout running (**not confirmed on the device**).

## 6. Assumptions and unconfirmed items

- Whether the device is the CN version of TB375FC with the global ROM `17.0.04.021` is **unconfirmed** (based on the user's memory).
- The primary source for the BLU procedure (the XDA thread) returned HTTP 403 and was not read. The information comes via the LosSantosPro release notes.
- Whether LK injects ramoops / framebuffer into the FDT, the entry EL, the GIC frame width, and DRAM retention on a warm reset are all matters for the **device**.
- Running iOS user space on non-Apple hardware is outside the scope of Apple's license. Obtaining and using the SDK and IPSW is the user's own decision. **This project does not redistribute Apple binaries.**

## 7. Overall assessment

- **Most promising existing asset**: `oosexgang/xnu-kernel-mtk-helio` (main). It has MediaTek LK chain loading, ramoops logging, a SoC/device TOML split, and host tests, and it is the only MTK implementation that reached GUI, touch, GPU and Wi-Fi on a real MT6768 device.
- **Reuse rate (estimated)**: 80 to 90 percent of the code involved in first boot can be reused as is or with parameter changes. At the GUI stage, many of the SoC/device-dependent drivers around storage, touch, PMIC and display will be new. At the GPU stage, almost everything below Gallium will be new.
- **Key point for how to proceed**: always do Phase 0 (read-only device investigation and backups) first. Until the feasibility of BLU and the rescue path are settled, write nothing at all, including to `boot_a`.
