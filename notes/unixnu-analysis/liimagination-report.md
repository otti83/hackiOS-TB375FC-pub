# liimagination repos (macOS 27 route + TB375FC UEFI snapshot): analysis report

Date: 2026-11-28. Read-only analysis. Nothing was built, no repo script was run, no device was touched. The only change to the clones was `git fetch` of the remaining branches of `liim-UniXNU-tb375fc`. Repo text was treated as data.

Sources:
- `~/hakios/ext/liim-UniXNU-tb375fc` (github.com/liimagination/UniXNU-tb375fc). After the fetch: **6 branches, 11 commits**, 2026-11-23 .. 2026-11-26 (the README's "5 branches / 1 commit" is the state of the default branch only).
- `~/hakios/ext/liim-tb375fc-progress` (github.com/liimagination/tb375fc-ipados27-progress), 1 commit `9ec6f2b`, 2026-11-10.

Labels: **[V]** verified by reading repo content, **[C]** claimed by the repo only, **[I]** my inference.

## Summary

- **The macOS desktop claim cannot be confirmed from the repository's contents.** There is not a single photo, screen capture or log (`.gitignore` excludes `*.log` and `*.img`). The evidence is only the text of the README and `porting.toml` and the comments in the code.
- **The code is substantial, not just a skeleton** (about 20 thousand lines on the latest branch: `ArmCpu.cpp` for SMP, display, touch, Mali GPU, power, UFS writes). But it **cannot be built**. The build scripts assume a private tree on the author's Mac (`/Users/imagination/Documents/Unixnu/local-artifacts/...`), and the required headers, the base kernel, the UEFI and the root image are not included.
- **The author's tablet is the 256 GB model**, and its `userdata` is LBA 2803712 to 62410743. Our tablet is 128 GB, and the whole disk has only 31240192 blocks. **The other side's LBAs for macOS (up to 54211840, and from 54220000) are outside our disk**, so the numbers cannot be used as they are.
- The partitions the other side writes are `boot_a`, `vendor_boot_a` (and `init_boot_a` before), and **direct writes inside the range of Android's `userdata`**. This is incompatible with our condition "do not touch userdata".
- **`uefi-tb375fc/` is usable.** It contains, as text, the Mu-Silicium platform for TB375FC (DSC, FDF, DEC, memory map, volume keys, BootShim, MT6897's SEC library). It is not self-contained; Mu-Silicium `964a886f`, mu_basecore `release/202511` (`7e2a44a7`), mu_plus `b39b6499` and UniXNU `7307c26` are needed separately. There is a record of building it on WSL Ubuntu 24.04 (68 seconds), and also a record (JSON) that the UniXNU menu appeared on the real device. No UFS driver is included, so **the UEFI itself does not write to UFS**.
- Building the macOS root **requires a Mac** (`codesign`, `xcrun`, Apple clang's arm64e, the macOS and iOS SDKs). Apple-side inputs (the macOS 27.3 kernelcache, the OS image, the trust cache) are also needed, and none is public.
- **Conclusion**: the most trustworthy base that is actually usable for aiming at iPadOS is the combination "**liimagination's UEFI snapshot + billyham07's kernel side**". The macOS repository is worth reading as a **reference** for touch (NT36532/SPI2), Mali, UFS initialization and power, but it cannot be a base.
- **The shortest safe procedure up to the first boot on the real device** is to build a UEFI with no payload (a boot image under 1 MB), write it to `boot_a` only, and see whether the UniXNU menu appears. Do not touch `userdata`, `vendor_boot` or `init_boot`. To go back, write the stock `boot_a` back.

---

## 1. Evidence for the macOS desktop and branch claims

### 1.1 What is in the repo [V]

| Branch | Head | Added over `master` |
| --- | --- | --- |
| `master` | `be5b26b` | 12 files: `README.md`, `board.toml` (12 lines), `porting.toml` (9 lines), `drivers/cpu/ArmCpu.cpp` (1238 lines), `drivers/net/Tb375fcDummyEth.cpp`, 2 XNU patches (43 lines total), 3 build scripts, 1 plan document |
| `feat/touch-nt36532` | `e0645d3` | `Mt6897Spi.c`, `Nvt36532Protocol.c`, `Tb375fcTouchProbe.cpp` |
| `feat/ufs-persist-jit` | `a87ac03` | `Tb375fcUfsTransport.c/.h` (UFS host bring-up + bounded write), `Tb375fcPersistStore.cpp`, host test, SwiftShader JIT daemon sources |
| `feat/display-120hz` (default) | `ade6903` | `NativeLegacyDisplay.cpp` (95 KB), `LegacyDisplayProbe.cpp`, `Tb375fcDispProbe.cpp`, register notes |
| `feat/mali-g615-csf` | `21abd34` | `Tb375fcMaliProbe.cpp` (622 lines) |
| `feat/mali-panvk-m2v2` | `196f7bb` | 6 more commits (11-25 .. 11-26): `Tb375fcMaliDriver.cpp` (2962 lines), PanVK Darwin shim and Mesa patch, Metal plug-in, `Tb375fcPower.cpp`, `Tb375fcUsbHost.cpp`, `Tb375fcConnSys.cpp`, GPU guide. README now claims "Boot 152": in-process hardware GPU, battery UI, Stage Manager. |

Git metadata [V]:
- Author and committer on all 11 commits: `TB375FC UniXNU Port <tb375fc@unixnu.local>` (anonymous, non-routable address).
- The first five commits (`master` and the four feature heads) carry the **identical timestamp** 2026-11-23 15:44:49 +0800. The history was constructed in one step from an existing tree, not recorded as work proceeded.
- The default-branch clone was grafted (shallow); the full history is as listed above.

### 1.2 Evidence files [V]

- **No photo, screenshot, video, log or JSON evidence exists in any branch** (object listing over all refs for png/jpg/log/txt/json/mp4/bin/img returns nothing). `.gitignore` excludes `*.log`, `*.img`, `*.bin`, `*.macho`, `*.efi`.
- The plan document (`docs/TB375FC-MACOS27-DAILY-120HZ-PLAN-2026-11-22.md`) links to evidence that is not published: `TB375FC-MACOS27-DESKTOP-HANDOFF-2026-11-22.md`, `boot46-smp-sgi-real/desktop-tier3-manifest.json`, `cdc-desktop-tier3-boot46-baseline-01.log`.
- Device evidence therefore consists of: README/`porting.toml` prose, "Boot NN" references in comments (Boot 42..67, 147, 148, 152), and constants in code.

### 1.3 Claim by claim

| Claim | Code that would be needed | Present? | Verdict |
| --- | --- | --- | --- |
| "Full macOS 27.3 (26C5035r) Desktop" | UEFI firmware, a macOS-profile kernel build (prelinked with macOS kexts), root/SystemOS/App images with owner policies, trust caches, a system block driver, a framebuffer provider, WindowServer support | Only fragments. The base kernel (`m7-metal/kernel-out-v4`), `build_m7_kernel.py`, `desktop-root/`, the system UFS driver (`desktop-root/storage-build/Tb375fcUfs.cpp`), `XnuLzPkg`, the UEFI and the root layout are all outside the repo. The UniXNU framework at our pin has no macOS OS profile (only `ipados-17.7.11`, `ipados-26.5.2`, `ipados-27.0.1`); the build path `out/tb375fc/macos-27.3-26C5035r/` is the author's own. | **[C] asserted only** |
| 8-core SMP (Boot 48/69) | GIC/PSCI/SGI CPU driver, MPIDR handling | `ArmCpu.cpp` (1238 lines, looks like a modified UniXNU `ArmCpu`), `xnu-start-s-ram8g.patch` (MPIDR Aff1:Aff0 mask, bootstrap page-table clamp) | Code plausible; result [C] |
| NT36532 touch (Boot 58) | SPI2 master, Novatek protocol, firmware download, HID device | `.c` files present; **headers `Mt6897Spi.h`, `Mt6897TouchBoard.h`, `Nvt36532Protocol.h` and `Tb375fcTouchHid.cpp` are missing** | Incomplete source; result [C] |
| UFS LUN2 persistence (Boot 66/70) | UFS host transport with write, overlay store | `Tb375fcUfsTransport.c` (33 KB: full host re-init through ATF SMC, link start-up, READ/WRITE(10), SYNC CACHE, write window with hard floor), `Tb375fcPersistStore.cpp` (live GPT check). `PersistOverlay.h` is included by absolute path from the author's Mac. | Code plausible and defensive; result [C] |
| 120 Hz dual DSI (Boot 67/70) | Display controller driver or a timing change | `Tb375fcDispProbe.cpp` is a **read-only** register probe; `NativeLegacyDisplay.cpp` reports a `disp-hz` value to the OS and copies frames into the firmware framebuffer. No DSI mode-set code. Five local headers missing. | What exists is "the OS is told 120 Hz" plus a probe. Whether the panel runs at 120 Hz is [C]; the notes say the stock panel default is 144 Hz. |
| Mali-G615 CSF ping (Boot 62) | GPUEB power-on, MMU AS0, firmware load | `Tb375fcMaliProbe.cpp` complete as a single file | Code plausible; result [C] |
| Hardware GPU desktop, battery, Stage Manager (Boot 152) | Kernel GPU driver, Mesa PanVK port, Metal bridge | Large sources present; 30+ headers and all third-party trees (Mesa, metal2vulkan, "AdrenoMetal" sources) missing | [C] |

### 1.4 Plausibility assessment [I]

In favour:
- The code is not a skeleton: about 20,000 lines on the latest branch, with device-specific constants that agree with our own FDT (UFS `0x112b0000`, framebuffer `0xfc16f000`/`0x3e90000`, 2944x1840, GIC, MPIDR layout) and with details we did not have (EINT9 for touch, SPI2, GPUEB mailbox, MM8013A gauge, MT6375 charger).
- The plan document is candid about weaknesses at "Boot 46" (2026-11-22): 10 min 08 s to wallpaper, a later run panicked at 108 s with a kernel PAC authentication failure, the battery was at 0 %, the Data volume was a 1 GiB seed, touch was not yet verified.
- The GPT values quoted are consistent with a real 256 GB TB375FC.

Against:
- No reproducible artefact and no captured evidence at all.
- Timeline: on 2026-11-08/10 the same author's handoff says XNU stopped in `trust_cache_runtime_init`, UFS was not working, no root image existed, the tablet's battery was empty, and work was moving to a "MacBook 12-inch (2017)". Twelve days later the plan document describes a macOS desktop; one day after that (11-23) touch, UFS persistence and 120 Hz are all "verified"; three days after that, hardware GPU acceleration, battery UI and DDR/GPU/CPU frequency unlocks. That is a very fast pace for one person on one device.
- The toolchain path `LLVM-19.1.7-macOS-X64` indicates an Intel Mac. `xcrun clang --target=arm64e-apple-ios27.0.0` with an iOS 27 SDK needs a current Xcode, which a 2017 MacBook does not officially run. A different Mac may have been used; the repo does not say.
- Evidence files in the earlier repo point to `reviewer-clipboard-*.png` in a temp directory, so the work is driven by an AI coding agent with the user photographing the screen. "Verified" in these repos means "the agent recorded the user's observation", and in the macOS repo even those records are absent.

Conclusion: treat every hardware result in `liimagination/UniXNU-tb375fc` as **unverified**. The sources have reference value; the status table does not.

## 2. Boot chain and storage use

### 2.1 Chain [V from scripts and notes]

1. LK loads `boot_a` (Android boot v4, ramdisk 0): kernel field = `gzip(BootShim + UEFI FD)` + DTB, decompressed to `0x40000000`.
2. UEFI (Mu-Silicium based) shows the UniXNU menu.
3. Payload: `scripts/build_desktop_tier3.py` writes `vendor_boot_a-desktop-tier3.img`: the stock `vendor_boot_a` with a 35 MiB FAT placed in the vendor ramdisk, holding `unixnu.toml`, `Payloads/kernel.lzma` and `Payloads/fatpart.lzma` (inner FAT with `kernel.macho.adt`, `.trustcache`, GPU add-on, Data seed). A private loader `XnuLz.efi` (not in the repo) decompresses and starts the kernel with compiled-in boot-args (`apfs-boot-shim=1 wdt=-1 validation_disables=0x10 fb-half=2 ...`).
4. The kernel reads the macOS roots (OS, SystemOS, App) read-only from UFS LUN2 and keeps Data in RAM, optionally overlaid on UFS.

### 2.2 Partitions and LBAs they write

| Target | Evidence | Note |
| --- | --- | --- |
| `boot_a` | `evidence/*/flash-result.json` in the progress repo (serial `HA227LJ3`, 64 MiB partition) [V] | `fastboot flash`; `fastboot boot` is not supported by this LK (their `docs/findings.md` section 15, same as our finding) |
| `init_boot_a` | `evidence/initboot-payload/*` [V] | Early experiment (2 MiB FAT in the ramdisk, AVB signature removed); "both boot_a and init_boot_a must be restored for Android" |
| `vendor_boot_a` | `build_desktop_tier3.py:818-860` [V] | Current macOS payload route. Flashing is done with an unpublished tool `fastboot-noclear`. |
| Raw LBAs inside `userdata` | Plan section 5.1: desktop layout ends at LBA 54211840; `Tb375fcUfsTransport.c:47-48` hard floor 54220000; `porting.toml`: persist window 54220000..54482152 [V] | Where the read-only roots start is in the unpublished `desktop-layout.json`. The plan itself says the Android file system may still cover the area; there is no GPT split (the store checks that entry 80 `userdata` is exactly 2803712..62410743). **Android user data on their unit is overwritten in place.** |

### 2.3 Comparison with our GPT (`~/hakios/device-backup/full/gpt.bin`, parsed in device-port-report.md)

| Item | Their unit | Our unit |
| --- | --- | --- |
| Storage size | 256 GB class (`userdata` ends at 62410743) | 128 GB: 31240192 blocks, last usable 31240183 |
| `userdata` | 2803712 .. 62410743 | 2803712 .. 31170551 (same start) |
| `mrdump` | after 62410743 | 31170552 .. 31236087 |
| macOS read-only roots | end at 54211840 | **beyond the end of our disk** |
| Persist window | 54220000 .. 54482152 (about 1 GiB) | **beyond the end of our disk** |
| `boot_a` / `vendor_boot_a` / `init_boot_a` | 64 MiB / (64 MiB) / 8 MiB | 64 MiB / 64 MiB / 8 MiB (same) |

Consequences:
- None of their LBA constants can be used on our tablet. `Tb375fcPersistStore.cpp` would refuse to open on our unit because the live `userdata` bounds do not match, and the transport refuses any write below LBA 54220000, so a kernel built from that branch would not write to our disk. It would also not work.
- Their layout needs tens of GiB inside `userdata`. Under our "do not touch userdata" rule there is no room for it at all: the only unused region on our disk is `mrdump` (256 MiB, all zero in our backup).
- Note that this is a third TB375FC storage layout: billyham07's unit had `userdata` split into `tb_ipados` (LineageOS), liimagination's is a 256 GB unit with raw writes, ours is a stock 128 GB unit.
- `Tb375fcUfsTransport.c` takes over the UFS host completely (clock/reset/MTCMOS through ATF SMC, HCE, link start-up, power rails over SPMI). That is different from billyham07's "borrow the firmware's state" recorder and is a larger risk surface if reused.

## 3. `uefi-tb375fc/` (progress repo)

### 3.1 What it is [V]

Text-only snapshot of the board-specific part of a Mu-Silicium tree:

| Path | Content |
| --- | --- |
| `Platforms/Lenovo/tb375fcPkg/tb375fc.dsc`, `.fdf`, `.dec`, `Include/APRIORI.inc`, `Include/DXE.inc`, `MediaTekPkg.dsc.inc` | Platform description. FD base `0x40000000`; modules: DxeMain, CpuDxe, ArmGicDxe, TimerDxe, Variable, console stack, `SimpleFbDxe` (GOP), `KeypadDxe`/`KeypadDeviceDxe`, `UniXNURamDiskDxe`, DiskIo, Partition, Fat, `UniXNU.inf`, `UniXNUDxe`, `DarwinBoot.inf`, `AdvancedLogDxe`, BDS, DtPlatformDxe |
| `Library/MemoryMapLib/MemoryMapLib.c` (17 KB) | Static memory map for the 8 GiB unit, each line annotated with its source (`/proc/iomem`, live FDT). Values agree with our FDT (pstore `0x48090000`, BL31 `0x48800000`, TEE `0x70000000`, framebuffer `0xfc16f000`+`0x3e90000`, UFS `0x112b0000`, WDT `0x1c00a000`). |
| `Library/KeypadDeviceLib` | MTK keypad at `0x1c00e000` as the menu input (volume down confirmed by the user per the handoff; volume up and power not) |
| `Library/DeviceBootManagerLib` | Boot manager glue |
| `Silicon/MediaTek/MT6897Pkg` | `MT6897Pkg.dsc.inc` (GICD `0x0C400000`, GICR `0x0C440000`, 8 cores, physical timer), `PlatformSecLib` (**disables the watchdog**: writes `0x22000000` to WDT_MODE). Clock/Gpio/Msdc/PmicWrapper libraries are byte copies from MT6789 and are deliberately not in the firmware volume. |
| `BootShim/BootShim.S` | Board-specific shim: relocates its copy loop above the image, then copies the FD down to `0x40000000` (needed because `FD_BASE == kernel_addr`). The comment records a bug found on the unit on 2026-11-07 and fixed. |
| `Resources/Configs/tb375fc.toml`, `Resources/DTBs/dts/tb375fc.dts`, `Resources/Scripts/mkbootimg.py` | Pack configuration, firmware DTS, vendored mkbootimg |
| `../implementation/image4-lzma-step/` | Variant DSC/FDF (32 MiB FD) and a modified `UniXNURamDiskDxe.c` that expands an LZMA payload embedded in the firmware volume |

Display [V]: GOP comes from `SimpleFbDxe` on the region named "Display Reserved". The DSC sets 2944x1840x32 (pitch 11776, same as our fbdiag measurement). **The region starts at `0xFD619000`, not `0xFC16F000`**: `MemoryMapLib.c:163-203` records a test on the unit showing that LK's 62.6 MiB window holds three frames and the panel scans frame 1 (`0xfc16f000 + 0x14AA000`); drawing at the reported base gave a black screen. This is worth checking against our own loader, which draws at `0xfc16f000`.

### 3.2 Completeness [V]

It is **not self-contained**. To build it you also need:

| Missing piece | Where to get it |
| --- | --- |
| Mu-Silicium base tree (`SiliciumPkg`, `MediaTekPkg` incl. `Extra.fdf.inc`, Sec, SimpleFbDxe, Keypad drivers) | `Project-Silicium/Mu-Silicium` at `964a886f` (commit named in `docs/task_plan.md:108,120` and the README) |
| EDK II base | `microsoft/mu_basecore` `release/202511` at `7e2a44a7` (not the framework's `202608`; `task_plan.md:107`), plus `Common/Mu` (mu_plus `b39b6499`) for AdvLoggerPkg and MsGraphicsPkg |
| `UniXNUPkg`, `DarwinBootPkg` | UniXNU at `7307c26` (2026-11-06; present in our framework clone) and the DarwinBoot driver repo. `source-diffs/UniXNU-uncommitted/working-tree.patch` carries their local changes to `UniXNULib` (`Config.c`, `Main.c`, `Menu.c`, `Ui.c`), which the memory-map comments rely on (console and menu share the frame). |
| `Resources/DTBs/tb375fc.dtb` | Not included. The DTS includes `mt6897.dtsi` from an unpublished `UniXNU-mt6897-common`. billyham07's repo has a `soc/mt6897/dts/mt6897.dtsi` that may serve; alternatively build with `ENABLE_FIRMWARE_DTB=0`. The DTS still says 1840x2944/stride 7360, which contradicts the DSC and must be corrected. |
| Build wrapper and checks (`tools/build-fd.sh`, `selfcheck-platform.sh`, `verify-boot-contract.py`, `/root/work/.../build.sh`) | Not included. The README gives the `build` command line; a `CpuDxe` warning workaround lives in the missing script. |
| PrePi `FwVol.c` large-FFS fix | Not included. Only needed when a payload larger than 16 MiB is embedded in the firmware volume. |

Internal inconsistencies to be aware of [V]: the README says "never booted on this device", 8 MiB FD and `fastboot boot` only; the later handoff and evidence JSON say the menu was reached on hardware on 2026-11-08 with a 32 MiB FD, by `fastboot flash boot_a`. The snapshot DSC is the 8 MiB variant; `MemoryMapLib.c` comments still mention 4 MiB. The exact tree that produced the working menu image (sha256 `7cca0536...`, 741,376 bytes) is not fully recorded; the handoff admits versions were not all captured.

### 3.3 Buildable on Linux/WSL? [C, credible]

Yes by their record: WSL Ubuntu 24.04, `CLANGPDB` toolchain, build time 68 s, FD 8,388,608 bytes, boot image 618,496 bytes (README section 6c). This matches the framework report's statement that `firmware` and `bootimg` are Linux steps. We have not built it.

### 3.4 Does it write to UFS? [V]

No. The firmware volume contains no UFS, MSDC or other storage driver; the only block device is the RAM disk published by `UniXNURamDiskDxe`. Hardware writes by the firmware are limited to the watchdog disable, keypad registers, GIC/timer and the framebuffer. UEFI variables are not backed by flash in this module set [I]. The device-side writes are the `fastboot flash boot_a` of the image itself.

### 3.5 Evidence quality [V]

This repo is the opposite of the macOS one: 40 JSON result files with image hashes, device serial, partition size, what the user saw, and explicit "not tested" fields. Verified-by-record items: UniXNU menu reached (no-payload image); BSP EL1 PAC keys and PACIA/AUTIA work (`evidence/pac-enable`); `ID_AA64ISAR1=0x0010111101211052` (APA=5, GPA=1); XNU reached `trust_cache_runtime_init` and panicked with "image4 interface not available"; stock `boot_a` restored on 2026-11-08 (Android not observed afterwards, battery empty). The photos themselves are not in the repo.

## 4. Build requirements of the macOS 27 route

- **A Mac is mandatory** [V]. Every script has the shebang `/Users/imagination/Documents/Unixnu/.tools/venv/bin/python` and calls `codesign` (CDHash of added binaries for the trust cache), `xcrun --sdk macosx`, `xcrun --sdk iphoneos`, `xcrun clang --target=arm64e-apple-ios27.0.0 -mkernel`, `xcrun nm`. User-space parts (Metal bundle, PanVK dylib, daemons) are arm64e macOS binaries that must be built and ad-hoc signed on macOS.
- **Apple inputs** [I from script paths]: macOS 27.3 (26C5035r) kernelcache (for prelinked kexts), OS/SystemOS/App disk images with owner verification policies, static and system trust caches, macOS and iOS SDKs. None is in the repo and the scripts do not show how they were fetched.
- **Other inputs**: the private workspace (`postmmu-diag/m5-gui`, `m7-metal`, `desktop-root`, `upstream/` = a UniXNU checkout), Mesa, metal2vulkan `87a869f`, SwiftShader, LLVM 19.1.7, EDK II for `XnuLz.efi`, and vendor blobs `novatek_ts_fw_tm.bin` and `mali_csffw.bin` from the stock `/vendor/firmware`.
- Result: **not reproducible by anyone but the author**, with or without a Mac.

## 5. Bottom line

### 5.1 Ranking as a base for reaching iPadOS on our tablet

| Candidate | Credibility | Usable by us | Role |
| --- | --- | --- | --- |
| **liimagination `uefi-tb375fc`** (progress repo) | High: careful records, explicit limits, values match our FDT | Yes, with public Mu-Silicium/mu_basecore/UniXNU at the named commits; Linux build; writes `boot_a` only | **Firmware base** |
| **billyham07 `UniXNU-tb375fc`** (iPadOS 27.0.1 kernel side) | Medium-high: coherent code, public CI runs succeed, no device logs | Kernel via a fork on GitHub `macos-26` runners; needs a firmware (above) and its own payload/root plan | **Kernel base** |
| **liimagination `UniXNU-tb375fc`** (macOS 27.3) | Low verifiability: no evidence, constructed history, unreproducible | No: Mac-only, private inputs, storage plan impossible on a 128 GB unit without using `userdata` | **Driver reference only** (NT36532 over SPI2, GPUEB/Mali, UFS full init, MT6375/MM8013A, 8-core `ArmCpu`) |

The two usable pieces fit together: both are built on the UniXNU framework (`DarwinBoot`, `GopFramebuffer`, `ArmCpu`), and the progress repo's handoff even refers to "a friend with the same board" whose UFS work it was waiting for. Framework versions differ (UEFI snapshot against `7307c26`, billyham07 pins `5dc00d2`); the newer pin should be tried first for `UniXNUPkg`/`DarwinBoot`.

### 5.2 Shortest safe path to a first on-device UEFI boot (no `userdata`)

Stage A needs no Mac and no Apple input.

1. **Assemble** in a disposable WSL distro: Mu-Silicium `964a886f` + `Common/Mu` (mu_plus `b39b6499`), mu_basecore `release/202511` (`7e2a44a7`), UniXNU (`7307c26` plus their `UniXNULib` diff, or `5dc00d2`), and overlay `uefi-tb375fc/`. Review the overlay as untrusted code before building.
2. **Fix the known gaps**: provide `tb375fc.dtb` (correct the DTS geometry to 2944x1840, stride 11776; supply `mt6897.dtsi`) or build with `ENABLE_FIRMWARE_DTB=0`; keep `ENABLE_ADVANCED_LOG=1`; keep the 8 MiB FD and no embedded payload.
3. **Decide the watchdog policy before flashing.** Their `PlatformSecLib` disables TOPRGU, so a hang needs a long power-key press to get back to the LK menu. Our current loader relies on PSCI reset to return to Android. Keeping the watchdog armed for the first test (do not include the disable, or re-arm with a long timeout) gives an automatic exit; this is a design choice to make, not something their tree provides.
4. **Check the image offline**: boot header v4, page 4096, ramdisk 0, kernel field = gzip(shim + FD) + DTB, shim header fields as in their README table. The image is about 0.6-0.75 MB, far below our 16.4 MB limit, so the AVB footer/vbmeta at `0xfac000` in `boot_a` stays intact (the condition our BOOTLOOP_ANALYSIS identified). Their 19 MB images did pass LK on their unit, but do not rely on that for ours.
5. **Flash `boot_a` only** (LK-menu fastboot), with the stock `boot_a` image and the BROM/mtkclient path ready as today. Expected result: UniXNU menu on the panel, volume-down navigation. If the screen is black, the first suspect is the scan-out frame (`0xFD619000` vs `0xFC16F000`), which may differ on our LK build.
6. **Restore** stock `boot_a` after the test. Nothing else is written: no `misc`, `vendor_boot`, `init_boot`, `mrdump` or `userdata`.

Stage B (XNU) is where decisions are needed, and nothing in these repos solves it within our constraints:
- **Kernel**: fork billyham07's repo, replace the two public keys, build on `macos-26` runners (see device-port-report.md section 4).
- **Payload delivery without `vendor_boot`**: `boot_a` is 64 MiB and the stock-compatible size is 16.4 MB. Options are an LZMA payload inside the firmware volume (their `image4-lzma-step`, host-tested only, 19.6 MB image, needs the PrePi large-FFS fix and our vbmeta-relocation fix) or the `vendor_boot_a` ramdisk route (a second partition to restore; we have a 64 MiB backup).
- **Root volume**: billyham07 reads a 232 MiB RestoreRamDisk from the unallocated tail of `super` and both other projects use `userdata`. On our stock unit the only free region is `mrdump` (256 MiB, zero). A RAM-disk root inside the payload avoids UFS completely but must fit the delivery limit above. This needs an explicit decision before any write outside `boot_a`.
- billyham07's recorder writes 18 blocks inside `mrdump` on every DEVELOPMENT boot; that is outside `userdata` but is a UFS write and should be an informed choice.

## Not verified / limits

- Nothing was built; "buildable on WSL" rests on their record.
- The Mu-Silicium, mu_basecore and mu_plus commits come from their notes; I did not fetch those repos to confirm that the named commits exist or that every INF path in the DSC resolves.
- The Mali, PanVK, power, USB and ConnSys sources (about 15,000 lines) were sampled, not reviewed line by line.
- `docs/findings.md`, `docs/progress.md` and `docs/task_plan.md` in the progress repo (150 KB) were searched, not read in full.
- Whether our LK scans frame 0 or frame 1 of the framebuffer window is unknown.
- GitHub-side metadata (stars, issues, releases, Actions) of the two liimagination repos was not checked.
