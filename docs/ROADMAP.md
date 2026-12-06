# ROADMAP — Phased implementation plan

Difficulty: ★ (easy) to ★★★★★ (hardest). Durations are estimates for one experienced person with the physical device.
Common principles: build on the existing `xnu-kernel-mtk-helio` and treat writing our own implementation as a last resort. In every phase, confirm that we can return to Android. Do not count a success in QEMU as a success on real hardware.

---

## Phase 0: Confirm device configuration, stock ROM, and BLU feasibility
- **Status (2026-11-28): not started** (needs the user and the physical device; procedure in BOOTLOADER.md §8)
- **Work**: read-only survey (BOOTLOADER.md §8). `getprop` (model, ROM, lock state, slot), `fastboot getvar all`, a listing of `/dev/block/by-name`. If root is available, collect `/sys/firmware/fdt`, `/proc/iomem`, `/proc/cmdline`, `/sys/fs/pstore`, and `/sys/module/ramoops/parameters/*`. Read-only backup of all partitions. Initial check of the XDA threads. Confirm that BROM/Preloader mode can be detected (without writing).
- **Prerequisites**: none (`getprop` and `fastboot getvar` work even while locked).
- **Depends on**: none.
- **Difficulty**: ★ (survey), ★★★ (items that need root come after BLU).
- **Verification**: save the collected data under `devices/tb375fc/phase0/` and decode it on the host (our own `fdt2dts.py`).
- **Done when**: the SKU, ROM, and lock state are known. We can judge whether the BLU procedure applies to our ROM. A backup exists that includes `lk_a/lk_b`, `seccfg`, `proinfo`, `nvram`, `nvdata`, and `persist`. We know whether a signed DA + auth can be obtained.

## Phase 1: Reproduce the build of the existing MediaTek HakiOS
- **Status: done.** Reproduced make check, verify.sh, and the XNU build (281 s) on WSL2. hakios-xnu-kernel booted in QEMU and passed the 1480 POST checks (TEST_RESULTS.md §7–8, §10)
- **Work**: set up WSL2 Ubuntu 24.04, `make check` (including the C parts), `kernel/verify.sh`, install theos and the SDK, build XNU with `kernel/build.sh -j4 -k` (x6826b package), build the loader. Run `make qemu` on the hakios-xnu-kernel side and confirm that generic arm64 XNU boots in QEMU. Record the theos and SDK commits and hashes.
- **Prerequisites**: the user's approval to install WSL. A decision on obtaining the Apple SDK and IPSW.
- **Depends on**: none (can run in parallel with Phase 0).
- **Difficulty**: ★★ (the author has not verified the Linux path recently, so host-tool bugs may need fixing).
- **Verification**: `make check` passes in full. A Mach-O kernel for x6826b is produced. QEMU reaches launchd.
- **Done when**: there is a build that can be reproduced by following the written procedure, and the hashes of the artifacts are recorded.

## Phase 2: Design the MT6897 SoC layer and the Lenovo device layer
- **Status: SoC layer done, device layer in draft.** `soc/mt6897.toml` and MT6897 support in the DT importer are finished. `board.toml` is a draft with TODOs (waiting for the real device's FDT)
- **Work**:
  - Create `soc/mt6897.toml` from the static DT.
  - Create `devices/tb375fc/board.toml` from the real device FDT of Phase 0.
  - Make `tools/devicetree.py` / `fdtfind.py` handle the MT6897 node names.
  - In `boards.py`, make the blocks the loader needs mandatory.
  - Organize the features (initially empty).
  - Decide the identity policy (whether to remain an iPhone).
- **Prerequisites**: the FDT from Phase 0 (board values). The SoC values can be created right away.
- **Depends on**: Phase 1 (an environment where the build works).
- **Difficulty**: ★★.
- **Verification**: `boards.py check` / `gen` pass. Compare the values in the generated header against the DT. Auto-generate from the Lenovo dtb with `tools/devicetree.py` and compare with the hand-written version.
- **Done when**: `hakios_platform.h` for MT6897 / TB375FC is generated, and the loader and kernel build without errors.

## Phase 3: Port the existing loader to MT6897
- **Status: host side done, real-device verification not yet done.** port/patches 0002–0005 added the following.
  - Position independence
  - EL2 handoff
  - v4 boot image support
  - UART switching
  - Second display pipe
  - MT6897 version of fbdiag
- Relocation and v4 support were verified with host tests
- **Work**:
  - Add a v4 path to `chainboot.py` and set the size limit to 64 MiB.
  - Rework `start.S` to be position independent or self-relocating, and revisit `text_offset`.
  - Complete the EL2 path of `jump_to_kernel`.
  - Remove hard-coded values from `build_device_tree` (psci, core_shift, GIC redistributor size, clock-frequency, UART).
  - Rework `display_find` (pitch upper limit, ovlsys, two pipes, IOVA detection).
  - Isolate MSDC/SPI/touch/camera with `#if`.
  - Extend the watcher's L1 map.
  - Add MT6897 probes to fbdiag (CurrentEL, SCTLR, HCR_EL2 readability, MPIDR, CNTFRQ, GICR_TYPER, both OVL pipes, DRAM markers).
  - Set up the log path. Use ramoops if present; otherwise add our own ramoops to the vendor_boot DTB.
- **Prerequisites**: Phase 2. Phase 0 must have shown that BLU is possible.
- **Depends on**: Phase 2.
- **Difficulty**: ★★★.
- **Verification**:
  - Host: rebuild the stock boot.img (v4) with `chainboot.py` and verify the round trip with `unpack_bootimg`. Dump the generated Apple DT and inspect it visually. Check the EL2 entry path with QEMU `virt,virtualization=on`.
  - Device: first confirm that Android boots normally with a **loader that chains only the Android Image (no XNU)**. Then check the fbdiag display and logs.
- **Done when**: Android boots normally from boot_a with the loader in between. The fbdiag results (EL, GIC, display, DRAM retention) can be obtained. We can restore the stock boot_a.

## Phase 4: Initial XNU boot and log capture
- **Work**:
  - Remove the hard-coded UART from the kernel (disabled by default).
  - Boot with `cpus=1` and `rd=md0` (a small RAM disk inside boot_a).
  - Use `-DXNU_CHECKPOINT=n` to bisect from start.s to arm_init.
  - Set up rescue by the watcher / TOPRGU.
  - Check whether the EOImode problem exists.
  - Return to Android in a planned way with `loader_return_after`.
- **Prerequisites**: the Phase 3 log path works.
- **Depends on**: Phase 3.
- **Difficulty**: ★★★★ (a stage with few means of observation).
- **Verification**: after returning to Android, read the XNU log from `/sys/fs/pstore/console-ramoops-0` (or an alternative path). Watch how far the checkpoint number advances.
- **Done when**: **the XNU initialization log (from `arm_init` onward, through `kernel_bootstrap`, IOKit startup, and the root mount attempt) can be obtained from the real device**. The procedure is reproducible and we can return to Android every time.

## Phase 5: Stabilize interrupts, timers, CPUs, and memory
- **Work**:
  - Verify the GICv3 SPI path.
  - Verify the virtual timer (PPI 27) and `CNTVOFF` under GZ.
  - Bring up the A510/A715 cores in sequence via PSCI (`cpus=2..8`, `core_order`, small-core topology).
  - Handle the GICR frame width.
  - Handle multi-bank DRAM (8/12 GB). XNU assumes a single contiguous region, so use the largest contiguous region.
  - Check ARMv9-specific traps (SVE, MTE, etc.).
  - Handle the watchdog.
- **Prerequisites**: Phase 4.
- **Depends on**: Phase 4.
- **Difficulty**: ★★★.
- **Verification**: run the XNU POST tests (`kernPOST=1`) on the real device. Apply SMP stress. Verify with long-running operation.
- **Done when**: POST passes on 8 cores and the system runs for a sustained period without random hangs.

## Phase 6: Display and touch support
- **Work**:
  - Make `MiniIOMobileFramebuffer` support 2944×1840 / 1840×2944. Add rotation depending on orientation.
  - Implement synchronized `fb_flip` for the two pipes (only within the IOVA range).
  - Keep the backlight in the state LK left it.
  - Implement `mtk_nt36532.c` (SPI2, GPIO9, FW download, coordinate transform).
  - The pen is optional.
- **Prerequisites**: Phase 5. The orientation and pitch from Phase 0.
- **Depends on**: Phase 5.
- **Difficulty**: ★★★ (the touch FW download procedure requires analyzing the .ko).
- **Verification**: show a test pattern. Dump the events from `/dev/hakios-touch`.
- **Done when**: drawing is correct across the full screen and touch coordinates match the UI.

## Phase 7: Bring up iOS user space
- **Work**:
  - Move the root step by step from a minimal RAM disk to the iOS 16.5 system image.
  - First try a large RAM disk. Because it exceeds the 64 MiB limit of boot_a, secure a loading path.
  - Start launchd, backboardd, and SpringBoard in that order.
  - Run with CoreAnimation software rendering.
- **Prerequisites**: Phase 6, and the Phase 8 storage (read).
- **Depends on**: Phase 6, Phase 8 (UFS read).
- **Difficulty**: ★★★★.
- **Verification**: SpringBoard is displayed and apps can be launched.
- **Done when**: the home screen can be operated by touch.

## Phase 8: Storage, USB, Wi-Fi, and audio support
- **Work**:
  - Implement **UFS** (UFSHCI + UniPro), starting read-only. Verify whether the link state established by LK can be reused.
  - Create the `xnusys` partition (rewrite the GPT; backup required).
  - Make gadget logging and networking usable over USB (mtu3 + XS-PHY).
  - Support the SPMI PMIC (power key, RTC) and the battery (MT6375 / mm8013a).
  - Support Wi-Fi/BT (connac3 gen4m) and audio (MT6368 + AW883xx).
- **Prerequisites**: Phase 5.
- **Depends on**: UFS reads are needed before Phase 7. The rest come after Phase 7.
- **Difficulty**: UFS ★★★★, USB ★★★, PMIC ★★★, Wi-Fi ★★★★★, audio ★★★★.
- **Verification**: hashes of block reads match those taken from the Android side. Check that each device works on its own.
- **Done when**: the system image can boot from UFS. USB, the power key, and battery display work.

## Phase 9: GPU acceleration
- **Work**:
  - Power on the GPU via GPUEB / MFG_RPC. First observe the state at LK handoff and read GPU_ID safely.
  - Implement the CSF kernel core. This covers FW parsing and placement, the VM for the MCU, the global interface, 1 CSG x 1–2 CS, doorbells, IRQ, the tiler heap, and fault handling.
  - Build a user client compatible with the panthor uAPI.
  - Update to Mesa 25.2 or later, replace OSMesa, and reapply the 9 patches.
  - Reconnect the AIR/Metal layer.
- **Prerequisites**: Phase 7. The GPL sources of `mt6897` gpufreq v2 / gpueb must be obtained.
- **Depends on**: Phase 7.
- **Difficulty**: ★★★★★.
- **Verification**: read GPU_ID. Start the FW (ACK on the GLB interface). Run a simple compute / clear job. Pass the GLES tests. Finally, render CoreAnimation on the GPU.
- **Done when**: CoreAnimation renders correctly through the GL ES path. Metal is a later goal.

## Phase 10: Stabilization and coexistence with Android
- **Work**:
  - If `fastboot boot` is possible, use it so that booting needs no writes.
  - Set up an operation where XNU is launched from Android with one tap and can return (the existing pmsg flag method).
  - Sort out slot A/B handling (beware of corrupting `_b`).
  - Summarize cautions for OTA updates.
  - Do power management (cpufreq-hw for the CPU, idle).
  - Consider submitting the device package upstream (the `devices` branch).
- **Prerequisites**: Phase 7 or later.
- **Depends on**: —
- **Difficulty**: ★★★.
- **Verification**: repeat boot and return 100 times. Confirm that we can reinstall after an Android OTA.
- **Done when**: we can switch between Android and HakiOS in daily use, and the recovery procedure is documented.

---

## Dependencies (summary)

```
Phase 0 ──┬─> Phase 2 ─> Phase 3 ─> Phase 4 ─> Phase 5 ─┬─> Phase 6 ─┐
Phase 1 ──┘                                             ├─> Phase 8 (UFS read) ─> Phase 7 ─> Phase 9
                                                        │                              └──> Phase 10
                                                        └─> Phase 8 (USB/PMIC/wireless/audio)
```

## Milestones

| Milestone | Phase reached | Estimated cumulative time |
|---|---|---|
| M1: the loader and kernel for MT6897 build on the host | 1–2 | 2–4 weeks |
| M2: Android boots through the loader and fbdiag results can be read | 3 | +2–4 weeks |
| M3: **XNU initialization log obtained from the real device** | 4 | total 1–2.5 months |
| M4: 8 cores, POST passes | 5 | +1 month |
| M5: SpringBoard (software rendering, touch) | 6–8 | total 4–9 months |
| M6: CoreAnimation on the GPU | 9 | +9–18 months or more |
