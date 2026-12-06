# SpringBoard / lock screen reuse survey (2026-11-30, read-only)

Target: TB375FC (MT6897), iPadOS 17.7.11 (21H461), xnu-10063, UniXNU profile `ipados-17.7.11-21H461`.
Policy: the order in [docs/DRIVER_POLICY.md](../../docs/DRIVER_POLICY.md) (same device -> same SoC -> other XNU ports -> Linux -> other OSS).
The real device and adb were not touched at all. No Apple binaries or serial numbers were copied.

Notation: **[Confirmed]** = a fact checked at file:line or URL, **[Inferred]** = reasoning from the evidence.

Revisions consulted:
- UniXNU working tree (WSL `UniXNU-Build:/root/stage2/UniXNU`) HEAD is `d336e74` (HakiOS local commit. Its parent is `79b83ea`, and below that `5dc00d2`) [Confirmed: git log]
- drivers/GopFramebuffer `e47c1b8`, drivers/AppleKeyStoreState `58e5461`, drivers/RamBlock `4be2d7e` [Confirmed: git log]
- billyham07/UniXNU-tb375fc `cc4da0e` (`third_party/ufs-compare/UniXNU-tb375fc`) [Confirmed]
- Our kernel source: WSL `/root/stage2/xnu-hakios`, board: `/root/stage2/device-tb375fc-17` (= `stage2-out/device-tb375fc-17`)

---

## 0. What can be read from the log (stage2b-v18d-run1)

File: `logs/stage2b-v18d-run1/run-records.txt`

| Item | Content | Line |
|---|---|---|
| Screen | GOP 2944x1840, 2944 px/line, pixel format 1 (BGRX8888), FB 0xFC16F000, size 0x14AA000 (= 2944*1840*4) | 701 [Confirmed] |
| Screen | OVL0 L0_ADDR 0xfc16f000, L0_PITCH 0x2e00 (=11776 B). OVL1 is 0xfc1706d4 (the right half of the same buffer = dual pipe)| 7, 8, 10 [Confirmed] / dual pipe is [Inferred] |
| Screen | In the UEFI memory map, 0xFC16F000-0xFFFFF000 is reserved | 283 [Confirmed] |
| Identification | AMFI reads the model as iPad7,1. "AMFI: Booted in a VM" (because of vmm-present=1 in the ADT)| 902, 905 [Confirmed] |
| SEP | `init_data_protection: No SEP present on this device` | 1242 [Confirmed] |
| keybag | `MKB_INIT: FATAL KEYBAG ERROR: failed to load system bag` (no systembag.kb, "Can't load secure keybag Object: -8")| 1299-1313 [Confirmed] |
| AMFI | "Enabling developer mode since protected data is not available" | 1002 [Confirmed] |
| usermanagerd | Failure to load the user session and persona manifest, "Mobile user not found" | 1320-1347 [Confirmed] |
| Mounts | The data volume is MISSING at first, then mounted later as disk1s1. BindFS: the preboot firmware and FactoryData paths are missing | 1153, 1238-1259 [Confirmed] |
| launchd | "Early boot complete" t=73 s (log time 00:01:13)| 1711 [Confirmed] |
| Processes started (those whose names appear in the log) | amfid[47], driverkitd[66], MobileGestaltHelper[94], pid 99 (trust cache query), mediaserverd[29], SpringBoard[110,114,118,122,129,133,139], liveactivitiesd[111] | 1716-1802 [Confirmed] |
| backboardd | **Never appears in the log** (no start line and no crash line). There are no exec/exit records, so whether it is alive is unknown | [Confirmed: grep] |
| IOMobileFramebuffer / IOSurface / AGX / Metal | **Do not appear in the log at all**. The board's components have no display driver (GopFramebuffer) | board.toml [Confirmed] |
| jetsam | driverkitd exceeded the 6 MB memory high watermark -> EXC_RESOURCE (twice)| 1720, 1727 [Confirmed] |
| User-space exceptions | `EL0 breakpoint pc=0x1ab0972ec esr=0xf2000000` (BRK #0) 10 times | 1732-1801 [Confirmed] |
| | `EL0 breakpoint pc=0x1cd5ae4f8 esr=0xf2000001` (BRK #1) 2 times -> liveactivitiesd[111] right after | 1740, 1744, 1745 [Confirmed] |
| | `EL0 abort` 4 entries (ESR 0x92000007 data, 0x82000007 instruction, both L3 translation faults, in the shared cache range) t=215 s | 1781-1785 [Confirmed] |
| corpse | At the first SpringBoard crash (pid 110, t=95 s), "Too many corpses being created" was already printed | 1742 [Confirmed] |

Inferences from the log:
- **SpringBoard dies every time with a BRK #0 at the same PC 0x1ab0972ec (a deliberate trap = an assertion)**. The 10 BRKs match the pattern of 7 SpringBoard crashes plus 1 mediaserverd crash. The 3 before pid 110 are thought to be SpringBoard from the time when corpses could still be created (no record appears). The line just before mediaserverd[29] (line 1801) has the same PC, so it may be the same assertion in a shared library that both use [Inferred].
- The BRK #1 (0x1cd5ae4f8) in liveactivitiesd is quite likely the same instruction that sirius-huajifruit described as "a Swift runtime trap inside SessionSyncEngine (harmless, it got as far as the Setup screen)" (PC 0x1ca09a4f8 in sirius). The difference 0x3514000 is page-aligned (= the difference in shared cache slide) [Inferred]. If this is right, **our slide can be back-computed** from the slide written in sirius's evidence log, and **0x1ab0972ec can be symbolicated offline** (section 4.4).
- The corpse limit is 5 (`TOTAL_CORPSES_ALLOWED`, xnu-hakios `osfmk/corpses/task_corpse.h:67` [Confirmed]). "Too many corpses" is printed when this gate is full and `task_mark_corpse` fails (`bsd/kern/kern_exit.c:2040-2052` [Confirmed]). The 5 slots are filled by 2 driverkitd EXC_RESOURCE events plus 3 to 4 earlier BRKs, and **nobody is consuming corpses = ReportCrash/osanalyticshelper is not running (or is stuck waiting for protected data)** [Inferred]. In that case the `.ips` files were probably not written.
- The most likely causes of SpringBoard's death are two that other ports have already demonstrated:
  1. **No display service (IOMobileFramebuffer)**: on sirius, "The GOP framebuffer nub publishes under /arm-io as display-subsystem in phase 4 ... so SpringBoard stops crash-looping" (UniXNU `docs/devices/sirius-huajifruit.md:405` [Confirmed]). merlinx (MediaTek MT6768) is in the same state as ours: "SpringBoard starts but there is no scanout provider" (`docs/devices/merlinx-gytis283123.md:243` [Confirmed]).
  2. **AppleKeyStore does not respond**: "On asteroids SpringBoard never finished booting on persistent Data without the AppleKeyStore stand-in" (`docs/devices/sirius-huajifruit.md` Power section, quoting asteroids T20-T29 [Confirmed]). We also have persistent Data + FATAL KEYBAG.

---

## 1. How other UniXNU ports brought up SpringBoard and the lock screen

### 1.1 List (UniXNU `docs/devices/*.md`, with the commit of the generating porting.toml)

| Port | SoC / GPU | OS | Reached | Display | GPU | Evidence |
|---|---|---|---|---|---|---|
| **alioth** (FFT-infra/UniXNU-alioth `f188378`) | SM8250 / Adreno 650 | 17.7.11 | Lock screen (about 104 s, date/time only, no wallpaper)| GopFramebuffer (NativeLegacyDisplay), CONFIG_XNU_NATIVE_LEGACY_DISPLAY=y | **No GPU used** at the lock screen ("gpu offered=0 confirms the GPU stack takes no part"). Adreno Metal was added later | alioth.md:291-341, 680, 694 [Confirmed] |
| **QEMU** (xVanTuring/UniXNU-qemu) | virt | 17 | **Home screen and Settings**. Without `--metal`: "no Metal device and QuartzCore uses the CPU renderer" | NativeLegacyDisplay on ramfb (simple FB)| Works without | devices/qemu.md:21-24 [Confirmed] |
| **sirius-huajifruit** (HuajiFruit/UniXNU-sirius `ac0c900`) | SDM710 / Adreno 616 | 17.7.11 | **Setup screen without a GPU driver** (about 358 s)| GopFramebuffer; the display-subsystem nub ended SpringBoard's crash loop | None | sirius-huajifruit.md:405, 762 [Confirmed] |
| **evb10** (Ken-u/UniXNU-evb10 `37befa9`) | RK3588 / **Mali-G610 (Valhall CSF)** | 17.7.11 | SpringBoard and lock screen, composited with Mali | GopFramebuffer + VOP2 | MaliMetal (PanVK + metal2vulkan) | evb10.md:7, 263-300, 367-395 [Confirmed] |
| orangepi5 (Ken-u/UniXNU-orangepi5 `f96d273`) | RK3588S / Mali-G610 | 17.7.11 | SpringBoard. "GOP CPU copy path reached SpringBoard ... about 53 ms per 8294400-byte frame" | GOP CPU copy -> later VOP | mali-metal=1 | orangepi5.md:307, 390 [Confirmed] |
| merlinx-gytis283123 | **MediaTek MT6768** / Mali-G52 | - | SpringBoard starts, no display provider, IOMFB_FDR_loader exit 1 | None | NativeMali partway | merlinx-gytis283123.md:7, 243, 301-329 [Confirmed] |
| pong | SM8475 | iPadOS 18 | A different profile. There is a case where SpringBoard stopped waiting for InterfaceNamer | - | - | pong.md:7, 299 [Confirmed]|
| **Same device: billyham07/UniXNU-tb375fc** `cc4da0e` | MT6897 | 27.0.1 (24A446) | Up to launchd accepting signatures. "Display, touch, keys and the other drivers still need porting" | Includes GopFramebuffer but CONFIG_XNU_NATIVE_LEGACY_DISPLAY=n | None | top of README.md, board.toml:17, configs/bootstrap_defconfig:13 [Confirmed] |

Conclusion [Inferred, from the evidence in the table above]: **every port that got a first lock screen on 17.7.11 used "a simple UEFI GOP FB + GopFramebuffer (a subclass of IOMobileFramebufferLegacy) + CPU copy", with no GPU**. The 104 s on alioth also used this path (Adreno Metal came afterwards).

### 1.2 Components UniXNU provides (paths and commits)

| Function | Component | Path / revision | Contents |
|---|---|---|---|
| **Display** | GopFramebuffer | `drivers/GopFramebuffer` `e47c1b8` (BSD-2-Clause-Patent). `os_abi` in components.toml includes `ipados-17.7.11-21H461` | `NativeLegacyDisplay.cpp` (897 lines, `class NativeLegacyDisplay : public IOMobileFramebufferLegacy`, gets the FB from `PE_current_console` :154, :293), `NativeGOPPresenter.cpp`, `NativeGOPWire.h`. BGRA 32-bit only (:108). A timer vsync via `sheng-vsync=<Hz>` [Confirmed]|
| Display (procedure)| docs/porting/display.md | UniXNU | `CONFIG_XNU_NATIVE_LEGACY_DISPLAY=y`, `offline-legacy-*` arguments, late display archive. "A captured 300-second boot ... displayed the Apple logo" (:65-71) [Confirmed]|
| Display (kernel-side hooks)| `patches/xnu/offline-legacy-start.patch`, `offline-component-load-probes.patch` | UniXNU arch patches | Call `native_legacy_display_probe()` / `native_legacy_display_late_probe()` from bsd_init / IOUserClient [Confirmed]|
| Display (ABI audit)| `scripts/audit-mobile-graphics-legacy.py`, `check-native-legacy-display.py` and others | UniXNU | Checks for the work of binding the IOMobileFramebufferLegacy vtable to absolute addresses in the original kernelcache [Confirmed]|
| Display (**board-side implementation**)| `LegacyDisplayProbe.cpp`, `LegacyDisplayStubs.c`, `build-native-legacy-display.py`, `scripts/data/mobile-graphics-legacy-abi.json` | **In the board repositories** (UniXNU-sheng, UniXNU-sirius, UniXNU-alioth, UniXNU-qemu, UniXNU-evb10). Not in the framework | About 30 `native_legacy_*` hooks (NativeLegacyDisplay.cpp:22-107) and nub publication. sirius has the ABI data for 21H461 (358 vtable entries, ~170 methods bound) (sirius-huajifruit.md:401-404) [Confirmed: not in the framework / documents]; contents not obtained |
| Another display implementation | unixnu-nativemobiledisplay (RigoLigoRLC) | docs/drivers/community-unixnu-nativemobiledisplay.md | For SM-T733, CPU software display [Confirmed]|
| **SEP/keybag** | AppleKeyStoreState | `drivers/AppleKeyStoreState` `58e5461` (`NativeKeyStoreEvents.cpp` 315 lines)| `sheng-aks=1`, `sheng-aks-sls=3` (no passcode). Keys are software-derived (`native_aks_device_id`), not data protection (docs/drivers/apple-key-store-state.md:11-13) [Confirmed]. The board side needs `KeyStoreProbe.cpp` (sheng `08cde20`) and `offline-key-events=1` (sirius-huajifruit.md Power section) [Confirmed]|
| Input | ShengHidInput | docs/drivers/sheng-hid-input.md | IOHIDFamily 2031.120.4. Not needed to "show" the lock screen, needed to operate it. Note on `dk=0` (sirius 455-458) [Confirmed]|
| GPU (Qualcomm) | Adreno740 / AdrenoMetal / AirNir | `drivers/Adreno740`, `drivers/AdrenoMetal` | metal2vulkan + Turnip. Cannot be used on MTK [Confirmed]|
| **GPU-less mode** | (not a component; OS behavior)| docs/devices/qemu.md:23 | Without a Metal device, QuartzCore uses the CPU renderer [Confirmed]|
| PMGR | No dedicated component | Our board.toml `[adt.defaults.u32] vmm-present=1` (avoids "AMFI: No PMGR?", from billyham07)| Already handled [Confirmed]|
| Data | RamBlock | `drivers/RamBlock` `4be2d7e` | The persistent overlay format is in `PersistOverlay.h:4-19` [Confirmed]|
| Skip Setup | `scripts/seed-data-skip-setup.py` | docs/guide/skip-setup.md | purplebuddy SetupDone, `BKNoWatchdogs=true` in `com.apple.springboard`, `--no-auto-dim`. **Requires macOS** (hdiutil) [Confirmed]|
| Disabling launchd jobs | `sheng-disable-jobs=<list>`, `sheng-disable-watchdogd=1`, `sheng-lite=1/2` | docs/xnu/boot-arguments.md:80-81, docs/guide/skip-setup.md "Jobs" | The implementation is not in the framework but in **UniXNU-sheng's BootProgress (board code)** (comment in scripts/build-sheng-source-storage.py:202) [Confirmed]|
| vnode jetsam | OS profile `[adt.defaults.u32] kern.maxvnodes = 66560` | profiles/os/ipados-17.7.11-21H461/profile.toml | Already applies to us [Confirmed]. evb10: "with a 256 MiB Data, ENOSPC stops SpringBoard; with 512 MiB, the lock screen appears" (evb10.md:240) [Confirmed]|
| Avoiding the CoreImage GL crash | `[payload] text_fixups` | sirius: `dyld_shared_cache_arm64.11` offset 0x34f3b84 bl -> `mov x0, xzr` (sirius-huajifruit.md:389)| Avoids iconservicesagent getting SIGSEGV in CI::GLContext::init without a GPU. **It is the same 21H461 cache, so it is expected to apply as is** [Inferred]|

---

## 2. What iPadOS 17's SpringBoard (backboardd / QuartzCore) needs

| Element | What is needed | Provided generically by UniXNU | Needed per device |
|---|---|---|---|
| Display | The IOMobileFramebuffer service and user client (opened by backboardd = the render server), the display-subsystem nub, power management, swap completion | GopFramebuffer (the driver itself), kernel patches, the ABI audit script | **A board probe** (the `native_legacy_*` hooks, nub publication, passing FB base, width, height and stride). We use the GOP as is, so a qemu/sirius-style probe can be reused [Inferred]|
| IOSurface | The original kernelcache's IOSurface.kext (included in the prelinked roots)| The OS profile's prelink roots include `com.apple.iokit.IOSurface`, `IOMobileGraphicsFamily`, `IOGPUFamily` (profile.toml) [Confirmed]| Not needed |
| Metal device | Not required: QuartzCore falls back to the CPU renderer (qemu.md:23) [Confirmed]. However, CoreImage falls back to GL and crashes -> text fixup (sirius) [Confirmed]| AdrenoMetal is Qualcomm-only | **Not needed** for the first lock screen [Inferred]|
| HID events | Not needed for display only. Operation needs IOHIDFamily + touch/button drivers | ShengHidInput | The touch IC driver (later)|
| keybag / AKS | The AppleKeyStore user client answering state queries | AppleKeyStoreState | Something equivalent to `KeyStoreProbe.cpp` (reuse sheng's) and `native_aks_device_id` |
| Jetsam / memory | kern.maxvnodes (already provided by the OS profile), free space in Data (our 16 GiB is enough)| Provided | Need to check `cpus=1` and the 256 MiB owned window (see the risks below)|
| watchdog | `BKNoWatchdogs` (skip-setup tool), or `sheng-disable-watchdogd` (sheng board code)| The skip-setup tool | With the slow CPU copy, stopping the watchdog is nearly mandatory [Inferred]|
| `/usr/libexec` daemons | backboardd, ReportCrash, usermanagerd, keybagd and others stay as in the IPSW | - | Stop the ones that crash individually, equivalent to `sheng-disable-jobs` (needs a port of the board code)|
| Device identification | iPad7,1 / J120, artwork-device-subtype 2732, home-button-type 2 | Already set by the OS profile + board.toml [Confirmed]| Handling the screen size mismatch (see risks)|

---

## 3. MediaTek-specific matters

### 3.1 Existing MediaTek display / Mali drivers for XNU
- **No XNU driver for MediaTek display (OVL/RDMA/DSI) was found**. Among all UniXNU device documents (MediaTek: a04br3 MT8167, camellia MT6833, dali MT6991, malachite MT6878, merlinx MT6768, ruby MT6877, yunluo MT6789, x9 MT6993, gta4l MT6768, tb365fc MT6835), none reached user-space display [Confirmed: summary line of each md]. tb365fc (same Lenovo LK family, MT6835) has no XNU build (tb365fc.md:7) [Confirmed].
- **Mali (XNU)**:
  - merlinx's MaliG52 + MaliMetal (Bifrost, jobs not complete) (merlinx-gytis283123.md:301-329) [Confirmed].
  - **evb10 / orangepi5's Mali-G610 + MaliMetal (PanVK + metal2vulkan + Metal plugin) already composites the lock screen** (evb10.md:367-395) [Confirmed]. The MT6897 GPU has `compatible = "mediatek,mali", "arm,mali-valhall"` and `firmware-idle-hysteresis-time-ms` (CSF) in the DTS (`third_party/mt6897/decoded/TB375FC_dtb.dts:8011-8023`) [Confirmed]. The Mali-G615 is the same Valhall CSF generation as the G610, so **the strongest reuse source when moving to a GPU is the Mali and MaliMetal of UniXNU-rk3588-common / UniXNU-evb10** [Inferred]. Power (MFG, GPUEB `gpueb@13c00000`) and the CSF firmware are MTK-specific, and the reference is Linux's MediaTek vendor kernel / mainline panthor [Inferred].
- **Linux side**: mediatek-drm (mtk_drm_*, OVL/RDMA/DSI) and panthor (Mali CSF) exist, but are not needed for the first lock screen [Inferred].

### 3.2 The simplest reuse path
**Tie GopFramebuffer directly to our GOP FB** (= the same as QEMU, sirius and alioth).
- Our GOP is 2944x1840, stride 11776, pixel format 1 (BGRX), 0xFC16F000 (log 701, 740) [Confirmed]. It meets GopFramebuffer's requirement of "8-bit BGRA" [Confirmed: NativeLegacyDisplay.cpp:108, display.md:99].
- It is designed to work from the information in `PE_current_console`, so **it does not touch the OVL registers** (it uses the OVL0/OVL1 that LK set up as is). The UEFI alpha-off handling (log 9-11) is already done [Confirmed].
- That the FB is in the DarwinBoot boot_args video has already been confirmed by the kernel console already being able to draw (log 770) [Confirmed].

### 3.3 Is a GPU needed for the first lock screen?
- **Expected not to be**. Evidence: QEMU (CPU renderer up to the home screen), sirius (Setup screen without a GPU), alioth (gpu offered=0 at the lock screen) [Confirmed].
- alioth showed the lock screen through the **CPU copy path**, not "Adreno Metal". Metal was added from u258 onward, and it has problems such as "SpringBoard loses its Metal device" (alioth.md:7, 319-335) [Confirmed].
- Note: on sirius, without a GPU there was at first a **black frame** (sirius-huajifruit.md:414-419), and drawing appeared after adding ephemeral-storage and a keystore replacement (:762, Power section) [Confirmed]. The cause of the black frame is unresolved in the documents [Confirmed].

---

## 4. Ways to get the crash reason quickly (fastest first)

### 4.1 No code change: `exception_log_max_pid=<N>`
- xnu-hakios `osfmk/kern/exception.c:143-145, 811-816` [Confirmed]: on the DEVELOPMENT kernel, every time a process with pid <= N sends an exception, it emits `record_system_event(... "exception_log_max_pid: pid %d (%s): sending exception %d (0x%llx 0x%llx)")`.
- We have a DEVELOPMENT kernel (the OS profile's prelink is `DEVELOPMENT_ARM64_BCM2837/mach.development...`) [Confirmed: profile.toml], and the `[System Event]` lines appear on the console (ramoops) (log 1643 onward) [Confirmed].
- For BRK, code[1] = PC (`osfmk/arm64/sleh.c:1231, 1242`) [Confirmed]. -> **The pid, name and exception type are visible on one line** (e.g. SpringBoard -> EXC_BREAKPOINT, PC 0x1ab0972ec). This also shows whether backboardd is crashing [Inferred].
- Example: `exception_log_max_pid=400`. Watch the boot-args length.

### 4.2 A small kernel change: increase the output of the existing hooks
- Our `hakios-ramoops-console.patch` already receives `boot_progress_user_breakpoint/abort/exit` (patch:259-292) [Confirmed], but its output is only PC/ESR/FAR, and `hakios_bp_exit` discards the exit reason (namespace/code) (:292) [Confirmed].
- **The same device's billyham07 implementation** (`third_party/ufs-compare/UniXNU-tb375fc/package/Tb375fcDiagGlue.c:190-247`, `patches/xnu-12377/tb375fc-user-trace.patch`) outputs LR/SP and the exit reason [Confirmed]. UniXNU's fault probe specification (docs/guide/debugging.md:269-282) covers pid, name, PC/LR/SP/FP, ESR/FAR, the **shared region slide**, x0-x28, 12 frames, and also searches the malloc region for the reason string of an uncaught exception [Confirmed] (the implementation is in the sheng-family boards' BootProgress.c, not in the framework [Confirmed]).
- Minimum items to add [Inferred]: pid / p_comm, LR, x0-x2, the **shared region slide**, and the exit reason ns/code. A BRK #0 assertion often carries a message pointer in x0/x1, so printing about 128 bytes of the string x0 points to with `copyinstr` would very likely let the reason be read directly [Inferred].
- This is a kernel change, not a payload change. By the memory rule "device-iteration-speed" it is a kernel diagnostic outside the boot chain, so how to handle it is the user's decision.

### 4.3 Symbolicating the shared cache
- If the slide is known, the 21H461 `dyld_shared_cache_arm64*` (inside the SystemOS cryptex, partly LZBITMAP-compressed so apfs-fuse is needed) can be looked up with `ipsw dyld a2s` (sirius-huajifruit.md, Diagnostics section, "Crash records on the panel symbolize ...") [Confirmed].
- **Shortcut (unverified)**: if liveactivitiesd's BRK #1 is the same instruction as in sirius, then from the slide and PC 0x1ca09a4f8 in sirius's `docs/evidence/sirius-crash-symbols-20261028.log` (HuajiFruit/UniXNU-sirius, public), our slide = sirius's slide + 0x3514000. Then 0x1ab0972ec can be symbolicated without rebooting [Inferred].

### 4.4 Reading `.ips` offline from the Data store
- The format is RamBlock `PersistOverlay.h:4-19` [Confirmed]: block 0 = header "SHNGDATA" (version 1, page count, SHA-256 of the seed, generation, crc32), blocks 1..B = presence bitmap (1 bit per page, B = ceil(pages/32768)), page i is block B+1+i (valid only when its bit is set). A page is 4096 B.
- The original APFS image = the packed seed (DBRDISK1, the unpacker is `drivers/DarwinBoot/Test/packed_ramdisk.py`, mentioned by `scripts/seed-data-skip-setup.py:7`) [Confirmed] + the overlay from the hakios partition at LBA 26713975.
- **No host-side extraction tool was found** (searching UniXNU scripts, device-tb375fc-17 and HakiOS tools/scripts for "SHNGDATA" gave 0 hits) [Confirmed]. Writing one would take about 50 to 80 lines of Python (unpack the seed + apply the bitmap), and APFS would be read with apfs-fuse (Linux/WSL) or on macOS [Inferred].
- Constraint: reading requires a `dd` from Android (a device operation). `sheng-data-reset=1` is in the boot-args (log 1228), so the overlay is discarded at the next boot -> to read it, do it before the next boot [Inferred, boot-arguments.md:79 "1 discards the Data overlay" [Confirmed]].
- **However, because the corpses are full, the `.ips` files were most likely not written** (section 0) [Inferred]. Its value is lower than 4.1/4.2. Look at `/private/var/mobile/Library/Logs/CrashReporter/` and launchd's log.

### 4.5 Other
- `panic_on_error_exit=<name>` (kern_exit.c:268) [Confirmed] causes a panic -> the screen stops -> return to Android, so it is unsuitable for automated runs.
- `-no_corpses` (corpse.c:94, 161) [Confirmed] only stops corpses from being created and adds no information.

---

## 5. Steps to the first visible lock screen (ranked)

The reuse sources follow the order in DRIVER_POLICY. Same device -> same SoC has no display or keybag implementation (section 1.1, section 3.1), so the main reuse source is "other XNU ports".

| Order | Step | Reuse source | Parts we write ourselves (reason) | Size |
|---|---|---|---|---|
| 1 | **Get the crash reason**: add `exception_log_max_pid=400` and run once (no kernel change)| XNU itself (section 4.1)| None | 1 argument |
| 1b | (If needed) add pid, name, LR, x0-x2, slide and exit reason to `hakios_bp_user_fault` / `hakios_bp_exit` | billyham07 `Tb375fcDiagGlue.c`, UniXNU fault probe specification | A few dozen lines (to match the format of our ramoops patch)| Small |
| 2 | **AppleKeyStore replacement**: `AppleKeyStoreState` in components, `sheng-aks=1 sheng-aks-sls=3 offline-key-events=1` | UniXNU AppleKeyStoreState `58e5461`, sheng `package/KeyStoreProbe.cpp` (`08cde20`, sirius also reuses it)| `native_aks_device_id` (returns the board's identifier. Does not use the serial number; from soft values such as chip_id 0x375FC)| Small |
| 3 | **Display**: `GopFramebuffer` in components, `CONFIG_XNU_NATIVE_LEGACY_DISPLAY=y`, `offline-legacy-*`, `sheng-vsync=60` | UniXNU GopFramebuffer `e47c1b8`; the board probe is reused from **UniXNU-qemu (simple FB, 17, proven with CPU drawing) or UniXNU-sirius (17.7.11 real device, ships 21H461 ABI data)** | A TB375FC version equivalent to `LegacyDisplayProbe` (nub publication, `native_legacy_*` hooks, FB information). Reason: the framework has no board-side implementation | Medium (based on reuse. If it grows large, get user approval before starting, DRIVER_POLICY section 3)|
| 4 | **Skip Setup and stop the watchdog**: rebuild the seed with `seed-data-skip-setup.py --no-auto-dim` (run on a Mac)| UniXNU scripts | None | Small |
| 5 | **Things that crash without a GPU**: work around iconservicesagent's CoreImage GL with the same text fixup as sirius | sirius board.toml `[payload] text_fixups` | None (offsets must be checked against the same 21H461 cache)| Small |
| 6 | Identify the remaining crashes with method 1 and stop unnecessary jobs (equivalent to `sheng-disable-jobs`)| The job policy code in UniXNU-sheng's BootProgress | Port of launchd job disabling (because it is not in the framework)| Small to medium |
| 7 | (Later) touch and the power button | ShengHidInput + touch IC driver (ported from the corresponding Linux driver)| The touch IC part | Medium |
| 8 | (Later) GPU | Mali + MaliMetal (Valhall CSF) of UniXNU-rk3588-common / evb10; MTK power from the Linux vendor kernel / panthor | MTK-specific MFG/GPUEB power and loading of the CSF firmware | Large (needs approval)|

2 and 3 are called from the same late probe (sirius: "The late display probe calls native_keystore_probe() first"), so in practice they go in together in one change [Confirmed: sirius-huajifruit.md:396].

### Risks
- **CPU copy is slow**: 21.7 MB per frame. sirius is about 47 MB/s uncached (200 ms for 9.45 MB), and orangepi5 is 53 ms for 8.3 MB [Confirmed]. By simple calculation ours is 140 to 460 ms per frame [Inferred]. It is fine for a static lock screen, but together with `cpus=1` it is easily caught by the watchdog -> step 4 is important. Consider a write-combine mapping (equivalent to sirius's `sirius-fb-wc=1`).
- **Screen size mismatch**: the OS assumes iPad7,1 (2732x2048 class), and the panel is 2944x1840 (landscape, ratio 1.6). On evb10, at 1080x1920, backboardd drew in a different shape and requested scaling, and it was rejected by the full-screen swap validation (worked around with 1072x1904) (evb10.md:277) [Confirmed]. A similar adjustment may be needed [Inferred].
- **Black frame**: on sirius, black in the early stage without a GPU (cause unresolved) [Confirmed].
- **Keystore probe deadlock**: on asteroids T75f, `native_keystore_probe` inverted the lock order between the OSMetaClass class lock and sKextLock (asteroids.md:237) [Confirmed]. Our Mt6897Ufs also uses late registration, so be careful [Inferred].
- **Crash loop of the wallpaper poster extension** (AegirPoster and others, common to alioth / sirius / asteroids): the lock screen text appears but the wallpaper stays black [Confirmed].
- A case where SpringBoard stops **waiting for InterfaceNamer** (pong) [Confirmed]. We have no network interface, so it could happen [Inferred].
- `vmm-present=1` (treated as a virtual platform): on iPadOS 27, brightness requests are discarded (display.md:126) [Confirmed]. The effect on 17 is unknown.
- Owned memory window 256 MiB and `cpus=1`: on sirius, SpringBoard was very heavy even with 1 GiB (sirius-huajifruit.md:233) [Confirmed]. Ours is smaller still -> jetsam is likely [Inferred].
- A new display driver is a change close to the kernel and boot chain, so per the memory policy (no-device-test-until-reviewed-fix) it needs review before the real device.

---

## Appendix: main files consulted
- HakiOS: `docs/DRIVER_POLICY.md`, `logs/stage2b-v18d-run1/run-records.txt`, `stage2-out/device-tb375fc-17/{board.toml,patches/xnu/hakios-ramoops-console.patch}`, `third_party/mt6897/decoded/TB375FC_dtb.dts`
- Same device: `third_party/ufs-compare/UniXNU-tb375fc/{README.md,board.toml,configs/bootstrap_defconfig,package/Tb375fcDiagGlue.c,patches/xnu-12377/tb375fc-user-trace.patch}`
- UniXNU (WSL): `docs/devices/{alioth,qemu,sirius-huajifruit,evb10,orangepi5,merlinx-gytis283123,asteroids,pong}.md`, `docs/drivers/{gop-framebuffer,apple-key-store-state,adreno-metal,ram-block,community-*}.md`, `docs/porting/{display,gpu}.md`, `docs/guide/{debugging,skip-setup,mobilegestalt}.md`, `docs/xnu/boot-arguments.md`, `components.toml`, `profiles/os/ipados-17.7.11-21H461/profile.toml`, `drivers/GopFramebuffer/*`, `drivers/AppleKeyStoreState/*`, `drivers/RamBlock/PersistOverlay.h`, `patches/xnu/zzz-boot-progress.patch`
- XNU: `/root/stage2/xnu-hakios/{bsd/kern/kern_exit.c,osfmk/corpses/corpse.c,osfmk/corpses/task_corpse.h,osfmk/kern/exception.c,osfmk/arm64/sleh.c}`
- External repositories (the contents of UniXNU-qemu, UniXNU-sirius, UniXNU-sheng and UniXNU-evb10) were not fetched this time. The descriptions are based on UniXNU's documents.
