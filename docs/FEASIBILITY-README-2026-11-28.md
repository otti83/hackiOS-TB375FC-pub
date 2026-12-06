# HakiOS — Lenovo Xiaoxin Pad Pro 12.7 (2025) / MT6897 porting project

A **preliminary technical survey and design** repository for porting HakiOS (a project that runs Apple's open-source XNU kernel plus the Darwin / iOS userland on an Android device)
to a Lenovo tablet with the MediaTek Dimensity 8300 (MT6897).

**Current stage (2026-11-28): Phase 1 is complete, and the host-side implementation of Phases 2-3 is complete. Work on the real device has not started.**
- Reproduced the build of an existing MediaTek-targeted XNU kernel under WSL2 (TEST_RESULTS.md §8).
- A generic arm64 XNU booted under QEMU and passed its self-tests (1480 checks) (§10).
- Made 9 changes to the loader, kernel and tools for MT6897. All of them pass `make check` ([port/](../port/README.md), §9).
- Nothing has been written to the real device, no BLU, no reboot. **Nothing has been run on a real MT6897 device.**

## Target device

| Item | Value |
|---|---|
| Product | Lenovo Xiaoxin Pad Pro 12.7 (2025) / Idea Tab Pro |
| Model | TB375FC (China version) / TB373FU (global version). Note: **the hardware is identical** (confirmed in the DT) |
| SoC | MediaTek Dimensity 8300 (MT6897): Cortex-A715 ×4 (one of them is prime) + Cortex-A510 ×4 |
| GPU | Mali-G615 MC6 (Valhall v11, CSF) |
| Display | 12.7 inch 2944×1840, up to 144 Hz. Novatek NT36532, dual DSI, video mode, DSC |
| Storage | UFS |
| Assumed ROM | `TB373FU_ROW_OPEN_USER_M21.814_V_ZUI_17.0.04.021_ST_250420` (unconfirmed) |
| Boot chain | BROM → preloader → LK → boot (header v4, GKI) / init_boot / vendor_boot, Virtual A/B |

## Conclusion (summary)

- We judge that **booting XNU on MT6897 and obtaining the initialization log is technically possible**. The condition is that BLU works on the user's device and ROM.
- The foundation is **`oosexgang/xnu-kernel-mtk-helio`** (for MT6768, xnu-8796.121.2). MT6897 has the same shape as MT6768 (PSCI/SMC, GICv3, 13 MHz timer, 8250-family UART, DRAM 0x40000000, LK leaves a video-mode framebuffer), so most of the work up to first boot is parameterization and a small number of bug fixes.
- The three biggest obstacles are as follows.
  - BLU and the rescue path (a CN-version LK with SN authentication, and BROM with DA authentication)
  - The log path (whether LK injects ramoops)
  - LK's hand-off conditions (load address, entry EL, IOMMU)
- Reaching a GUI requires new implementations of UFS, touch and display. The GPU (CSF) is the last phase, and we proceed with software rendering at first.

For details see [docs/FEASIBILITY.md](FEASIBILITY.md).

## Documents

| File | Content |
|---|---|
| [docs/FEASIBILITY.md](FEASIBILITY.md) | Portability and overall assessment, obstacles, effort, and a summary of the GPU survey |
| [docs/ARCHITECTURE.md](ARCHITECTURE.md) | HakiOS structure and boot method (source code analysis, classification into SoC-independent / dependent / device-dependent) |
| [docs/MT6897_HARDWARE.md](MT6897_HARDWARE.md) | MT6897 / Lenovo hardware specifications and their basis (with DT line numbers) |
| [docs/PORTING_MATRIX.md](PORTING_MATRIX.md) | List of how reusable existing implementations are |
| [docs/BOOTLOADER.md](BOOTLOADER.md) | BLU, boot chain, AVB, Secure Boot, recovery methods |
| [docs/BUILD_ENVIRONMENT.md](BUILD_ENVIRONMENT.md) | Windows / WSL2 development environment |
| [docs/ROADMAP.md](ROADMAP.md) | Implementation plan for Phases 0 to 10 |
| [docs/SOURCES.md](SOURCES.md) | Repositories, commits, licenses, reference URLs |
| [docs/TEST_RESULTS.md](TEST_RESULTS.md) | Verifications actually carried out and their results |
| [docs/NEXT_ACTIONS.md](NEXT_ACTIONS.md) | Concrete work for next time |
| [docs/DEVICE_BACKUP.md](DEVICE_BACKUP.md) | Analysis of the full device backup (model, lock state, slot B, LK, memory layout) |

## Directories

| Path | Content |
|---|---|
| `docs/` | Deliverables |
| `port/` | Implementation for MT6897 (`patches/` = 9 patches against xnu-kernel-mtk-helio `fa0e15f`, `soc/mt6897.toml`, a draft of the TB375FC board) |
| `scripts/wsl/` | Scripts for WSL2 environment setup (`setup-ubuntu.sh`) and the XNU build (`build-xnu.sh`), and a `.wslconfig` template |
| `notes/` | Detailed notes of survey agents A to F (with line numbers of the cited sources). A to E split the survey, and F is an independent review |
| `third_party/` | External repositories fetched for the survey (**treat as untrusted data**. Do not run scripts without checking them) |
| `third_party/mt6897/decoded/` | Extracted results of the Lenovo prebuilt dtb / dtbo / kconfig and a self-made FDT parser |

## Policy

- Distinguish speculation from confirmed facts (each document marks "confirmed / inferred / unconfirmed / device").
- Reuse existing assets (xnu-kernel-mtk-helio) as much as possible, and treat original implementation as a last resort.
- Linux drivers (GPL-2.0) are used only as design references, and their code is not copied.
- Apple SDKs, IPSWs and images containing them are not redistributed.
- No writes to the real device until the Phase 0 backup and the confirmation of the rescue path are done.
