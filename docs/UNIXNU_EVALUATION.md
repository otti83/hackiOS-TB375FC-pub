# Evaluation of UniXNU (an earlier port) and the decision to switch the development base (2026-11-28)

Scope: `billyham07/UniXNU-tb375fc` and its base, `UniXNU/UniXNU` (pinned revision `5dc00d2`). `liimagination/UniXNU-tb375fc` and `liimagination/tb375fc-ipados27-progress`, found during the investigation, are also covered.

Method:
- I cloned the 4 repositories read-only. I did not build, run any scripts, or run anything on the device.
- After reading them directly myself, I had 3 reviewer agents audit separate areas.

Detailed reports: [framework-report.md](../notes/unixnu-analysis/framework-report.md), [device-port-report.md](../notes/unixnu-analysis/device-port-report.md), [liimagination-report.md](../notes/unixnu-analysis/liimagination-report.md)

## Conclusions

1. **There is no earlier implementation we can use as-is.** The parts that are essential for running on the real device are all non-public.
   - billyham07: the UEFI for TB375FC, the boot and recovery scripts, keys, and device logs
   - liimagination: the tree that serves as the build base, and logs
2. **Even so, I judged that the development base should switch to UniXNU.** There are two reasons.
   - To run iPadOS, our final goal, we need a kernel with genuine Apple kexts (AMFI, AppleImage4, APFS, etc.) prelinked, and handling of the trust cache. HakiOS's current setup (xnu-8796 and our own user space) cannot run iPadOS user space. UniXNU already has this as generic components.
   - On the same MediaTek platform (MT8167, a04br3), it has a track record of reaching the iPadOS 17 home screen.
3. **The first target is a profile for iPadOS 17.7.11 (arm64, no PAC).**
   - The framework states that with this profile everything from the kernel to the UEFI can be built in WSL.
   - iPadOS 27 (arm64e) requires a Mac (Apple clang from Xcode 26.6). Without a Mac, the only option is GitHub's macOS runners.
   - HakiOS's current kernel is arm64 without PAC, so the knowledge gained here is most applicable to 17.
   - We will take on iPadOS 27 after the boot path is established with 17.
4. **The HakiOS results are carried over, not discarded** (table below).

## Verification results for each repository

| Repository | Claim | What was confirmed | Usable? |
|---|---|---|---|
| billyham07/UniXNU-tb375fc (26 commits, 11/09-10) | Hands off from UEFI to XNU, mounts RestoreRamDisk from a read-only window onto UFS, and the launchd signature passes (EL0 not confirmed) | The hardware values (GIC, timer, PSCI, UFS 0x112b0000, TOPRGU) match ours. Two Actions runs were confirmed as successful on the public page. There are no device logs in the repository. There is also no code to restore boot_a or misc | Useful as a reference for kernel-side patches (UFS transfers, ADT fixes `vmm-present`, `kernel-ctrr-to-be-enabled=0`, `sleep-disabled`, `use_contiguous_hint=0`, launchd tracing). Cannot boot on its own |
| UniXNU/UniXNU (716 commits) | Runs iOS and macOS from UEFI on non-Apple ARM64 | The boot flow is LK -> boot_a (gzip(BootShim+UEFI FD)) -> UniXNU.efi -> DarwinBoot -> XNU. On MTK only boot_a is rewritten. The arm64 17.7.11 profile can be built on Linux | **Use as the base.** We use the generic layers (ADT, ArmCpu, AMFI, trust cache, prelink). The Qualcomm-specific drivers (UFS, display, touch, GPU) cannot be used on MT6897 |
| liimagination/UniXNU-tb375fc (6 branches, 11/23-26) | macOS 27.3 desktop, touch, UFS persistence, 120 Hz | There is no evidence at all (photos, logs, JSON). The author is anonymous, and the first 5 commits all have the same timestamp. In the same author's 11/10 notes it was still stuck at `trust_cache_runtime_init`. The prerequisite tree is non-public. The LBAs are for the 256 GB model, so on our 128 GB device they are all outside the disk | The claims **cannot be verified**. The driver code (touch NT36532, Mali, display register reads) is only useful as a reference |
| liimagination/tb375fc-ipados27-progress (11/10) | Work log. It does not claim that iPadOS booted | The contents are a set of Mu-Silicium UEFI files for TB375FC (DSC, FDF, MT6897 Silicon, BootShim, a 2944×1840 GOP). It has a record of a WSL build and a record of the UniXNU menu appearing on the real device (11/08). It does not write to UFS | **Use as the starting point for the UEFI.** We supply the dependencies (Mu-Silicium `964a886f`, etc.), the DTB, and the build scripts ourselves |

## Safety cautions (as applied to our device)

- The only thing billyham07's kernel writes is LUN2 LBA 31234552-31234569 (18 blocks). In our GPT this is inside `mrdump`, and it is all zeros in the backup.
- billyham07's iPadOS region (`tb_ipados`, 14393088-31170552) does not exist on our device. These addresses fall inside our Android `userdata`. **Writing an OS image there would destroy the Android data.**
- liimagination's LBAs for macOS are for the 256 GB model and are outside the disk on our 128 GB device.
- UniXNU's procedures include `fastboot flash userdata` (which erases Android) and scripts that rewrite the GPT. **We will not use them.** Whenever we write to userdata, the GPT, vendor_boot, or misc, we get the user's permission each time.
- UniXNU's Linux toolchain setup script runs as root and places files in `/usr/bin`. **Run it in a disposable WSL distribution.** Do not run it in the current Ubuntu-24.04.
- liimagination's UEFI stops the watchdog. If it hangs, we can recover by holding the power button and entering the LK menu (A in [RECOVERY.md](RECOVERY.md)).
- Legal boundary: UniXNU's artifacts are mixed with Apple's proprietary binaries, so they cannot be distributed. We will not publish them either (Apple's license does not permit running iPadOS on non-Apple hardware).

## What we carry over from HakiOS

| Result | Role on the UniXNU path |
|---|---|
| Full backup of the device, GPT, stock boot_a | Use as is |
| Recovery procedures A (fastboot from the LK boot menu) and B (write within 7 seconds in BROM) | Use as is ([RECOVERY.md](RECOVERY.md)) |
| The method of writing with root `dd` on Android, verifying the whole image with sha256, then rebooting | Use when writing the UEFI boot_a |
| Knowledge about LK and vbmeta (if the image exceeds 16.4 MB, move vbmeta and rewrite the footer; `avbfooter.py`) | Use when the UEFI and payload grow large |
| The fact that LK overwrites pstore with a kedump in `expdb`, and the workaround | Use when bringing back UEFI and XNU logs via pstore |
| The loader (mtkloader) | Keep as a fallback for isolating problems. The current boot_a is in a state where Android boots through the loader |
| The WSL environment, usbipd, fastboot, mtkclient | Use as is |
| The display address issue | In liimagination's records the panel reads `0xFD619000`, not the reported base `0xFC16F000`. To be verified on our device |

## Switchover procedure (proposal)

1. **Stage 0 (no device access)**: Prepare UniXNU and Mu-Silicium in a disposable WSL distribution, overlay liimagination's `uefi-tb375fc`, and build a UEFI without a payload. Create the missing DTB from our live FDT.
2. **Stage 1 (boot_a only)**: `dd` the UEFI boot image (under 1 MB, so it does not reach vbmeta at 0xfac000) on Android, verify it, and reboot. Check whether the UniXNU menu appears. When done, restore the stock or loader boot_a.
3. **Stage 2**: Build UniXNU's iPadOS 17.7.11 arm64 kernel in WSL (the Apple inputs are fetched from Apple's CDN by the framework's mechanism). Proceed from the RAM disk to launchd.
   - Place the payload and root in a RAM disk or in `mrdump` (256 MiB, currently empty). Do not use `userdata`.
4. **Stage 3 and later**: UFS (using billyham07's transfers as a reference), display, touch, keys. Whether to move on to iPadOS 27 depends on whether a Mac or GitHub CI is available.

## Stage 1 results (2026-11-28 17:01-18:33)

| Version | Result |
|---|---|
| `boot.img` (version with the GOP placed at 0xfc16f000) | The backlight came on but nothing was displayed. After a long power-button press, the Lenovo logo did not appear and white text flashed by briefly |
| `boot-fd619000.img` (version placed at 0xFD619000) | It appeared frozen at the Lenovo logo. The UEFI probably cleared and drew into only the frame that was not being displayed |

- In both cases, LK accepted the image and proceeded to the UEFI. There was no boot loop (the preloader appeared only once).
- It was established that the frame being displayed is the one at 0xfc16f000. However, even using that frame the menu was not visible. The cause is unknown; we think it is one of the following.
  - It stops before drawing
  - The way the GOP draws is wrong (white text flashed briefly, so the display path itself may be working)
- **Recovery was difficult.**
  - This UEFI stops the watchdog and waits forever in the menu. If it is in boot_a, every reboot returns to the UEFI.
  - Because the logo does not appear, it is hard to enter the LK menu. At 17:11 we managed to enter fastboot once, but on that occasion we wrote a different test version (a failure; the countermeasure is the "iron rule" in [RECOVERY.md](RECOVERY.md)).
  - The second time we could not enter fastboot and it stopped at the preloader. In the end we used the BROM 3-button procedure to write the stock first 16 MiB and recover (18:29:24).
  - We confirmed that Android boots and that the sha256 of the head and tail match the stock (18:33).
- Policy going forward: **do not put the UEFI directly in boot_a.**
  - Leave the loader (mtkloader) in boot_a and use the pmsg marker to boot the UEFI FD exactly once (the same mechanism as for XNU).
  - Even on failure, the next reboot returns to Android.
  - This lets us safely try the UEFI display problem as many times as we like.

## Stage 1b results (2026-11-28 19:27-19:45): booting the UEFI once from the loader

- We wrote the candidate image `loader-uefi-boot_a-full.bin` (sha256 `6bc80716…`, `ff0468c` on branch `mt6897-uefi`) with `dd` on Android. The verification of the whole 64 MiB also matched.
- Rebooting without a marker booted Android through the loader in 40 seconds (`boot: Android`).
- `expdb` had the kedump header written by the previous abnormal reset back in it. We backed up the whole `expdb` (`tools-local\expdb-before-uefi-test.bin`) and then erased it.
- When we wrote `HAKIOS:BOOT-UEFI:1059c2b5152a54ef` and rebooted, the UEFI started. On screen only the backlight came on and nothing was displayed (the same as the 0xfc16f000 version in stage 1).
- A long power-button press made the loader boot Android (19:45, `ro.boot.bootreason=PowerKey`).
  - The long press was treated as a normal boot. The `expdb` header stayed empty.
  - The marker was gone, and the UEFI did not start the second time.
- **What we learned**: a UEFI failure can now be recovered by just a long power-button press. Neither fastboot nor BROM is needed.
- **Next problem**: we cannot see at all how far things progress inside the UEFI.
  - Idea: write a SerialPortLib that writes the UEFI debug output into the pmsg region of the ramoops area in DRAM, in the ramoops format (`DBGC`).
  - On a normal reboot (including a long press) the DRAM survives. It should be readable from Android as `/sys/fs/pstore/pmsg-ramoops-0`.
  - For that, reserve the pstore region 0x48090000-0x48170000 in the UEFI memory map.

## Stage 1c results (2026-11-28 20:16-20:40): logging UEFI. The log could not be captured

- We wrote the candidate `loader-uefi-log-boot_a-full.bin` (`c2190169…`) with `dd`. The whole 64 MiB matched. Booting without a marker brought Android up in 40 seconds. The `expdb` header was empty.
- We wrote the marker (nonce `34f028b958974015`) and rebooted at 20:20:58.
  - The preloader appeared at 20:21:12. The loader should have started the UEFI.
  - About 47 seconds later, at 20:21:59, the preloader appeared again. We think a reset was triggered by the UEFI menu's 10-second timeout (or an error).
- After that, the tablet was visible only as a USB MIDI device (`0e8d:2046`, with Android's serial number). When the user looked, the power was off, so we had them turn it on and boot Android (`bootreason=reboot`).
  - Our estimate: the UEFI's reset was a "power off" (equivalent to PSCI SYSTEM_OFF). With USB power, the charging mode used when powered off started, and it appeared as MIDI. The later power-on was a cold boot, so the DRAM was wiped.
- pstore contained only this Android boot's log. `[HAKIOS-UEFI]` remained neither in DRAM nor in `expdb`.
- With XNU, the loader returned via PSCI SYSTEM_RESET and the XNU log remained in pstore (item 44 in TEST_RESULTS). It is proven that DRAM survives with PSCI SYSTEM_RESET.
- **To fix**: make all of the UEFI's reset paths (menu timeout, ASSERT, exit) use PSCI SYSTEM_RESET (warm reset). Do not power off.

## Stage 1d results (2026-11-28 21:05-21:07): reached the UniXNU menu. The log was also captured, and it returned to Android automatically

- We wrote candidate B `loader-uefi-1d-alpha-boot_a-full.bin` (`b60b43f3…`) with `dd` and confirmed a full match. Booting without a marker brought Android up in 40 seconds.
- We wrote the marker (nonce `e47ec6111de8feac`) and rebooted. The UEFI started and, about 1 minute later, called PSCI SYSTEM_RESET by itself. The loader then booted Android (21:07, `bootreason=reboot`, `expdb` stayed empty). **No button presses were needed.**
- We retrieved the UEFI log from `/sys/fs/pstore/pmsg-ramoops-0` ([uefi-first-menu-tb375fc-2026-11-28.log](uefi-first-menu-tb375fc-2026-11-28.log)).
  - SEC: first instruction, watchdog stop, MMU, FVMAIN decompression, DXE core.
  - Display: the OVL0 `L0_CON` that LK left behind was 0x21ff, with per-pixel alpha (bit 8) enabled. The UEFI switched it to 0x20ff. OVL1 was the same. `L0_ADDR` was 0xfc16f000.
  - UniXNU: the GOP is 2944×1840 and the framebuffer is 0xFC16F000. The menu has 4 items (Return to firmware, Restart, Power off, Tools), and after drawing it timed out after 10 seconds.
  - Finally `reset: EfiResetShutdown (mapped to reset, never SYSTEM_OFF) -> PSCI SYSTEM_RESET`.
- **What we can say**: on TB375FC, the chain LK -> loader -> Mu-Silicium UEFI -> UniXNU menu works. We also confirmed, with a call from the UEFI, that DRAM survives PSCI SYSTEM_RESET.

### Second run (21:09-21:10): the user confirmed the menu on the screen

- With the same candidate B, we wrote the marker again (nonce `bbee10615c7ba086`) and booted. **The UniXNU menu was visible on the screen** (the user confirmed it by eye).
- About 1 minute later it rebooted automatically and returned to Android (21:10:42, `bootreason=reboot`). As in the first run, the log was also retrieved from pmsg (`logs/uefi-1d-2/`).
- With this, the stage 1 goal (the UniXNU menu appears with the TB375FC UEFI) is achieved.
  - The cause of the blank screen was the per-pixel alpha of the OVL that LK had enabled.
  - The cause of the power-off was the BDS cleanup calling PSCI SYSTEM_OFF.
- The test flow we established (no button presses needed):
  1. `dd` on Android and verify the whole image
  2. Check that the `expdb` header is empty
  3. Write `HAKIOS:BOOT-UEFI:<nonce>` and `adb reboot`
  4. The UEFI runs and returns via PSCI SYSTEM_RESET
  5. After returning to Android, read `pmsg-ramoops-0`
