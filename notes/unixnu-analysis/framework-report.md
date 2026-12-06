# UniXNU framework report (pinned 5dc00d2) and how the TB375FC port depends on it

Read-only analysis. Nothing was built, no repo script was run, no device was touched.
Sources: `~/hakios/ext/UniXNU` @ `5dc00d201496a1e7a72d1f5db23f041eb94ace1c` (716 commits, 2026-10-19 .. 2026-11-07),
`~/hakios/ext/UniXNU-tb375fc` @ `cc4da0e` (26 commits), plus two third-party repos found during the search and cloned
read-only (`~/hakios/ext/liim-tb375fc-progress`, `~/hakios/ext/liim-UniXNU-tb375fc`).
Labels: **[V]** = verified by reading source/docs at the pin, **[C]** = claimed by a README/record (not checkable here), **[I]** = my inference.

## Summary

- **Structure**: Android bootloader (LK/ABL) → the kernel field of boot.img = gzip(BootShim + UEFI FD) → Mu-Silicium-family UEFI → `UniXNU.efi` (menu, `unixnu.toml`) → `DarwinBoot` (loads Mach-O/ADT/TrustCache and jumps at EL1) → a self-built XNU kernel **merged by prelink with kexts from Apple's stock kernelcache**. The payload (kernel.macho, .adt, .trustcache, the Data seed) is carried in a FAT image in the ramdisk field (or vendor_boot).
- **For MTK**: nothing is added between LK and UEFI ("Plan A"). LK just unpacks the kernel field to `kernel_addr` (0x40000000 on both TB365FC and TB375FC) and jumps. No LK patch is needed; it only has to be written to boot_a.
- **TB375FC's UEFI source**: it is **not included** in billyham07's public repository. `bin/tb375fc-uefi-build.sh` / `bin/tb375fc-uefi-port.py` / `tb375fcPkg`, which `board.toml` refers to, are published nowhere (the only public repository under the same account is UniXNU-tb375fc). **billyham07's port cannot be reproduced as is** (the kernel can be built, but a bootable boot.img cannot). However, another person (liimagination) has published a **text snapshot of a Mu-Silicium platform for TB375FC**, and `LittleStar-OuO/uefi-tb365fc` for MT6835 is fully public. There is a way to write the UEFI ourselves on top of these (there is a record of building in WSL; unverified).
- **Build environment**: the framework officially supports building the kernel on Linux, but **only the arm64 (iPadOS 17 / xnu-10063) profile** (`arm64-apple-ios17.0` is fixed at `kernel.py:100`). **arm64e (iPadOS 27 / xnu-12377) practically requires macOS + Apple clang from Xcode 26.6.** UEFI (package/firmware), bootimg, payload and userdata (when there is no AEA encryption) work on Linux. Without a Mac, it can be done on GitHub's `macos-26` runner (the framework's CI only outputs logs; the device-side CI returns a kernel encrypted with your own public key as the artifact).
- **Apple proprietary inputs**: from the IPSW (fetched per member from the Apple CDN by HTTP Range) the KernelCache / DeviceTree / StaticTrustCache / Cryptex1 SystemTrustCache / OS and SystemOS disk images, the iphoneos SDK (Xcode), and the Data seed. None of them is included in the repository. iPadOS 27's OS images are AEA-encrypted, and decryption needs macOS `/usr/bin/aea`.
- **Maturity**: those that reached the UI are the Qualcomm ones (sheng SM8550: home screen, touch, GPU, Wi-Fi; uke SM7675) and MT8167 (a04br3, home screen on iPadOS 17). **There is no UniXNU port on an MT68xx in devices.toml that got beyond launchd** (TB365FC got only to the UEFI menu, and malachite got to launchd/lsd with a different kernel). In the arm64e device table, only sheng is "in development".
- **What HakiOS lacks**: PAC/arm64e kernel, reuse of stock AMFI/CoreTrust/AppleImage4/APFS/sandbox kexts (prelink), the TrustCache runtime, conversion of code-signing hashes for 4K pages, ADT generation, the owner-signed root (VerifiedRoot), RamBlock/GOP framebuffer, and so on. **SoC-dependent**: UFS, touch, GPU, Wi-Fi/BT, USB and power are all specific to Qualcomm/sheng and cannot be reused on MT6897.
- **Risks**: the framework itself does not write anything (it only prints commands), but the procedures include `fastboot flash userdata` (full erase), `dual_sys` (shrinking userdata + rewriting the GPT), and persistent writes to the end of userdata while the kernel runs. The TB375FC port has **split userdata and created `tb_ipados`**, and does diagnostic writes into 2 slots inside mrdump. The license is BSD-2-Clause-Patent, but the resulting kernel is a "mixture" that includes Apple kexts and cannot be redistributed.

---

## 1. Architecture and boot chain

### 1.1 Chain (framework, generic) [V]

`docs/concepts/boot-chain.md`, `docs/guide/boot.md`, `docs/building.md`:

1. **Stock Android bootloader -> BootShim.** `./unixnu bootimg` (`scripts/unixnu/bootimg.py`) builds an Android boot image whose *kernel* field is `gzip(BootShim + UEFI firmware volume)` with the DTB appended; the *ramdisk* field is the payload FAT volume. BootShim (from the Mu-Silicium checkout, `BootShim/BootShim.S`) optionally carries an ARM64 Image header, relocates the FD to `FD_BASE` and enters SEC.
2. **UEFI -> UniXNU.efi.** The FD must contain `UniXNU.efi`, `UniXNUDxe` (registers a `Boot####` option), `DarwinBoot`, `UniXNURamDiskDxe` (publishes the FDT `linux,initrd-start/end` range as a block device), DiskIoDxe and FAT (`docs/porting/uefi-firmware.md:25-34`). UniXNU reads `\EFI\UniXNU\unixnu.toml`, loads drivers/kits, patches the DT, shows a menu.
3. **UniXNU -> DarwinBoot** via `UNIXNU_LOADER_BOOT_REQUEST` (kernel path, boot-args, DT, ramdisk, kexts).
4. **DarwinBoot -> XNU.** Reads `kernel.macho` (must be `MH_EXECUTE`, arm64, `LC_MAIN`), `kernel.macho.adt` (Apple-format device tree sidecar, required), optional `kernel.macho.trustcache`; allocates a contiguous window (256 MiB default), builds Darwin `boot_args`, fills `/chosen/memory-map` placeholders, ExitBootServices, MMU off, jump at EL1.
5. **XNU -> userland.** Generic `ArmDTPlatform` platform expert matches the ADT (`/cpus`, `/arm-io`, `/defaults`, `/options`, `/chosen`); a native storage driver publishes the root; root matched by APFS volume UUID; launchd.

### 1.2 The kernel is a hybrid [V]

- Source-built XNU from `apple-oss-distributions/xnu`, machine config `BCM2837` (kept because it carries the 4 KiB page layout), patched with a per-arch/SoC/OS/device series (`patches/xnu` = xnu-10063 for arm64, `patches/xnu-12377` for arm64e; ~60-70 patches each).
- **Prelink** (`kits/XnuPrelink/emit_prelink.py`, `docs/concepts/prelink.md`): copies selected kexts *out of the original Apple kernelcache* (APFS, AMFI, AppleImage4, CoreTrust, sandbox, corecrypto, IOStorageFamily, IOHIDFamily, IOSurface, IOGPUFamily, IOMobileGraphicsFamily, ApplePMGR, AppleARMPlatform... 31 roots for 27.0.1, `profiles/os/ipados-27.0.1-24A446/profile.toml`) into the native kernel, rebinding pointers, pinned by `kernelcache_sha256`. For arm64e the 27.0.1 kernelcache is an `MH_FILESET` with stripped symbols, so the prelink matches against a symbol-bearing RELEASE build of the same source (`scripts/build-fileset-release-reference.py`) and routes unmatched calls to a reporting stub (`fileset-unmapped-call.patch`, `--allow-missing`).
- **ADT generation**: `scripts/make-adt.py` / `scripts/unixnu/devicetree.py` compile a Linux-style DTS (device repo `dts/`) plus typed `[adt.*]` tables from the OS profile and `board.toml` into the Apple device tree (identity `iPad17,3 / J820AP`, `amfi-only-platform-code`, `vmm-present`, etc.).

### 1.3 Components (catalog `components.toml`, 28 entries) [V]

Generic: `ArmCpu`, `ArmDTPlatform`, `DarwinBoot`, `XnuPrelink`, `GopFramebuffer`, `RamBlock`, `SoftwareAES`, `AppleKeyStoreState`, `VerifiedRoot`, `ArmSmmu4K`, `VirtioMmio*`, `ArmVirtPlatform` (QEMU). Everything else is Qualcomm/sheng (see section 4). Drivers/kits are git submodules of separate `UniXNU/*` repos; the pinned checkout here has them as (unfetched) submodules.

### 1.4 MTK: what sits between LK and UEFI [V for TB365FC docs / C for hardware results]

**Nothing extra.** The only MTK "LK-to-UEFI reference" in the framework is the TB365FC (MT6835) record, `docs/devices/tb365fc.md:55-89` ("Plan A"):

- FD is packed as the gzip kernel of an Android boot **v4** image; LK decompresses it to the vendor_boot `kernel_addr` (0x40000000) and jumps into it; stock `init_boot`, `vendor_boot` ramdisk and DTB stay in place; LK's reservations (DTB 0x47C80000, ramdisk 0x66F00000) survive the handoff.
- The record says "no shim is needed" for TB365FC; the third-party TB375FC snapshot says the opposite for the generic `bootimg.py` path and ships a board-local relocating BootShim because `FD_BASE == kernel_addr` makes source and destination overlap (`liim-tb375fc-progress/uefi-tb375fc/README.md`, `BootShim/BootShim.S`).
- No LK patch, no preloader change, no secondary bootloader. Written partition: `boot_a` only (TB365FC record: "flashed to this unit's boot_a only, boot_b stays stock as the recovery path").
- TB365FC status: UEFI + UniXNU menu on hardware [C]; "no XNU image has been built or booted yet" (`docs/devices/tb365fc.md:9`).

For large payloads the framework documents putting the payload FAT in the `vendor_ramdisk` of `vendor_boot` (`docs/guide/boot.md` "Payload in vendor_boot": stock header leaves only 15 MiB between ramdisk 0x01000000 and DTB 0x01f00000; FAT16 via `mformat -T 8192 -h 64 -s 32`). The TB375FC board uses a 192 MiB payload volume (`board.toml:48`), far larger than a 64 MiB `boot_a`, so its real delivery path (vendor_boot? firmware-embedded LZMA? a UFS window?) is defined by the unpublished firmware/bin scripts [I].

### 1.5 Is the TB375FC UEFI firmware source public? **No (for the billyham07 port).** [V]

- `UniXNU-tb375fc/board.toml:38-42` points at `Platforms/Lenovo/tb375fcPkg/tb375fc.dsc`, FD `Build/tb375fcPkg/{target}_CLANGPDB/FV/SILICIUM_UEFI.fd`, "Built by bin/tb375fc-uefi-build.sh (tb375fcPkg is regenerated by bin/tb375fc-uefi-port.py)". Neither `bin/` nor any UEFI tree is in the repo (51 tracked files; no `.gitmodules`; `feeds.toml` only has the local `soc/mt6897`). `patches/framework/prepare-xnu-source.patch` also references an unpublished `bin/tb375fc-unixnu-local-fetch.py`.
- GitHub user listing for `billyham07` shows one relevant public repo (`UniXNU-tb375fc`); `billyham07/uefi-tb375fc` and `billyham07/Mu-Silicium` do not resolve. Upstream `Project-Silicium/Mu-Silicium` `Platforms/Lenovo` has only `9707fPkg`, `a850lcPkg`, `j706fPkg`. README/NOTICE confirm "private Git history ... not part of this publication" and that the workflow builds the kernel only.
- Also unpublished and required for a bootable image: payload delivery, the device DTB input, the watchdog/restore tooling ("restored boot_a/misc"), trust-cache bundle, Data seed, owner private key, root policy bundle.
- **Consequence: the billyham07 port cannot be reproduced end to end from public sources.** The public part yields (via macOS CI) a prelinked kernel; the firmware that hands off to it must be recreated.

Public material that could substitute (not the same firmware, unverified):

| Repo | What | Note |
| --- | --- | --- |
| `LittleStar-OuO/uefi-tb365fc` (HEAD 432ddec) | Complete Mu-Silicium tree for MT6835 TB365FC incl. `Platforms/Lenovo/tb365fcPkg`, `Silicon`, `BootShim`, MuPatches | The stated reference of the TB375FC port (NOTICE.md). Different SoC: memory map, GIC, UART, UFS/MSDC, panel differ. |
| `liimagination/tb375fc-ipados27-progress` (9ec6f2b, 2026-11-10) `uefi-tb375fc/` | **Text-only** TB375FC platform snapshot: `tb375fcPkg` (dsc/fdf/dec, MemoryMapLib, KeypadDeviceLib, DeviceBootManagerLib), `Silicon/MediaTek/MT6897Pkg` (PlatformSecLib, Msdc/Pmic/Gpio/Clock impl libs), `BootShim.S`, `Resources/Configs/tb375fc.toml` (FD base 0x40000000, 8 MiB, boot v4) | By a different author; described as a "private working snapshot" although the repo is public; binaries/DTBs excluded; not a full Mu-Silicium checkout. [C] reached the UniXNU menu on TB375FC, BSP EL1 PAC check passed, XNU reached `trust_cache_runtime_init`. Built in WSL Ubuntu 24.04. |
| `liimagination/UniXNU-tb375fc` (ade6903, 2026-11-23) | Device repo claiming "Full macOS 27.3 Desktop" on TB375FC with touch, UFS persistence, 120 Hz, Mali CSF ping | Extraordinary [C]; no firmware, small repo (437 KB); treat as unverified until examined separately. |

## 2. Build requirements

### 2.1 Per step [V]

| Step | macOS | Linux | Evidence |
| --- | --- | --- | --- |
| `fetch`, `tree`, `defconfig`, `status` | yes | yes | pure Python/git |
| `ipsw info/fetch` (range-read members from Apple CDN) | yes | yes; kernelcache LZFSE via `lzfse` instead of `compression_tool` | `scripts/unixnu/ipsw.py:259-270`, `util.py:42` |
| **kernel, arm64 profile (iPadOS 17.7.11 / iOS 16, xnu-10063)** | Xcode + iphoneos SDK | **yes**: patched upstream clang (`llvm-xnu-builtin-type.patch`), cctools-port ld64, mig/iig ports, `xcrun/plutil/codesign` shims installed to `/usr/bin`, toolchain under `/opt/unixnu-linux` (root, long LLVM build) | `docs/guide/requirements.md` "Linux", `scripts/linux/*`, commits b0fe495/6dc20eb (2026-10-23), PR #100 |
| **kernel, arm64e profile (iPadOS 27.0.1, xnu-12377)** | Xcode 26.6 | **not supported as shipped** | `scripts/unixnu/kernel.py:82-100` hardcodes `DARWIN_TRIPLE=arm64-apple-ios17.0`, `UNIXNU_SDK_VERSION=17.0` ("The target is plain arm64 for iOS 17"); `build-fileset-release-reference.py:138` calls `xcrun clang -arch arm64e -mkernel -isysroot <iphoneos SDK>`; device README: "Use the real Apple clang ... XNU headers require the fourth `__ptrauth` qualifier argument" |
| prelink (`XnuPrelink`) | yes | yes for arm64 (Python); arm64e needs the RELEASE reference kernel, i.e. the arm64e compiler | `docs/concepts/prelink.md` |
| `package` (UniXNU.efi etc., EDK II) | yes | yes | `docs/building.md` "Package, firmware and boot image commands run locally on supported macOS or Linux hosts" |
| `firmware` (Mu-Silicium FD) | yes | yes (clang/lld; `CLANGPDB` toolchain) | same; liimagination built in WSL [C] |
| `payload` (FAT via mtools, ADT via dtc) | yes | yes, except `--skip-setup` (hdiutil) | `payload.py:82-90`, `cli.py:339-345` |
| `userdata` (OS + SystemOS windows) | hdiutil | yes via `udif.py` + lzfse (commit 0f85bc2), **but AEA-encrypted images (iOS/iPadOS 27) need macOS `/usr/bin/aea` + `ipsw` tool** | `ipsw.py:198-226`, `docs/guide/userdata.md:5` |
| Data seed create/grow (`make-data-seed.py`, `seed-data-grow.py`) | hdiutil/diskutil | no | `docs/guide/requirements.md` |
| `bootimg` | yes | yes (clang aarch64-none-elf, llvm-objcopy, mkbootimg.py) | `bootimg.py` |

So: for the **iPadOS 17 / arm64 non-PAC** profile the whole pipeline can run on WSL2. For the **iPadOS 27 / arm64e** profile that the TB375FC port uses, the kernel (and AEA decryption, Data seed) need macOS. Making the Linux toolchain do arm64e would be new work (upstream clang lacks Apple's 4-argument `__ptrauth`/`authenticates-null-values`; the Linux wrapper defaults mention an arm64e macOS 26 triple but the driver never selects it) [I].

### 2.2 Apple proprietary inputs and how they are obtained [V]

- **IPSW members**, read by HTTP range from `updates.cdn-apple.com` (URL in the OS profile; never the whole file): `fetch = ["KernelCache", "DeviceTree", "StaticTrustCache", "Cryptex1,SystemTrustCache"]` for 27.0.1 (`profile.toml`), plus `OS` and `Cryptex1,SystemOS` disk images for userdata. sha256 pins in profile/board.
- **Kernelcache kexts**: taken from that kernelcache by prelink (not redistributed).
- **Trust caches**: `scripts/bundle-ipsw-trust.py` / `make-owner-trust-bundle.py` build the bundle passed with `--trust-cache` / `--owner-trust-cache`; DarwinBoot accepts trust cache v2 only [C, device README].
- **SDK**: Xcode `iphoneos` SDK on macOS; on Linux a "fakeroot" SDK assembled from Apple open-source headers (arm64/iOS 17 only).
- **Open-source references** fetched at pinned commits: xnu, libpthread, libdispatch, libplatform, AvailabilityVersions, IOStorageFamily, IOHIDFamily, `ONLYA/corecrypto-2023` (a third-party mirror of Apple's corecrypto source; its license is Apple's internal-use corecrypto license, not open source), Microsoft `mu_basecore` (`feeds.toml`).
- **Data seed** (writable Data volume image) and **platform seed** (`unique_chip_id`): user-produced; the seed derives from the OS image on macOS.
- **Vendor firmware** (touch, GPU, Wi-Fi blobs): extracted from the device, listed in the device repo's `proprietary-files.txt`, kept in `.cache/firmware`.

### 2.3 CI-only path without a Mac [V]

- Framework `.github/workflows/macos.yml`: manual dispatch, `runs-on: macos-26`, Xcode 26.6 default, steps `kernel` / `kernel payload` / `kernel userdata [payload]`, `pre_build` hook, optional IPSW/trust-cache/data-seed URLs. **Publishes only redacted `*.log` files; no kernel or image leaves the runner** ("It is a build check"). So by itself it does not give a Mac-less user an artifact.
- TB375FC device repo `.github/workflows/macos.yml`: same runner, pins the framework revision, builds the kernel, then `ci/seal-build.py` encrypts `kernel/` to `ci/recipient.pem` (CMS AES-256-GCM/RSA-OAEP) and uploads `kernel.tar.gz.cms`; `ci/receive-build.py` decrypts locally (plain Python + OpenSSL, works on Linux [I]). A fork must replace `recipient.pem` with its own certificate. A second workflow `data-seed.yml` creates the Data seed on the runner (commits e346350..78dee4f).
- Therefore a user without a Mac **can** obtain the arm64e kernel and Data seed through a fork's Actions, and build package/firmware/payload/bootimg on WSL. Caveats: Actions minutes on macOS runners; Apple-derived binaries transit GitHub storage (encrypted); GitHub ToS / Apple licence exposure is the fork owner's.

## 3. Maturity

### 3.1 Catalog [V]

`devices.toml` (schema 2): 265 entries. `os_profile` counts: 75 x `ipados-17.7.11-21H461`, 16 x `ipados-27.0.1-24A446`, 7 x 18.7.10, 6 x ios-16.7.16, 150 with none (format 1 / link only). Most entries are stubs ("Record pending", "Repository link"); 79 have generated porting records. The framework's own profiles at the pin: `ipados-17.7.11-21H461` (arm64), `ipados-26.5.2-23F84` and `ipados-27.0.1-24A446` (arm64e).

`docs/porting/arm64e.md` "Supported devices": **only `sheng | SM8550 | ipados-27.0.1-24A446 | In development`**. arm64e work is 12 days old at the pin (4ed86f6 2026-10-26 "add the arm64e and iPadOS 26.5.2 profiles"; 7b02190/ab11a8c 2026-10-28 "xnu series and profiles for iPadOS 27"; dec111b 2026-11-02 "Integrate iPadOS 27 startup fixes"; 7fdf1e6 2026-11-07 AppSync adapter).

### 3.2 UniXNU-sheng (Xiaomi Pad 6S Pro, SM8550), the reference device [C, from the generated record `docs/devices/sheng.md` @ sheng 4601795]

- All 13 areas "implemented" (config, firmware, CPU, memory, storage/root, display, input, GPU, network, audio, power, packaging, diagnostics).
- iPadOS 27.0.1 (24A446) device evidence: Home Screen with Settings/App Store icons (`sheng.md:93`), SpringBoard/backboardd/wifid PIDs (`:696`), touch 8.3 ms report interval and five-finger tracking (`:398-400`), "boots and accepts touch interaction" (`:432`), Adreno 740 Metal (`:91`), idle panic on home screen fixed (`:452`), "responsive desktop through 360 s" (`:454`). Known defects: App Switcher gestures fail, icon artwork/caching issues, Jetsam kills, latency.
- The record's own `arm64e-os` area is still `planned` and its text is stale (speaks of 26.5.2, "kernel has not booted"), contradicting the newer evidence lines; README news: "Adreno740 and AdrenoMetal implement GPU acceleration".
- Security state on sheng: one random PAC key set per boot shared by kernel and all processes (`arm64e.md`); AppSync-style hook auto-trusts user app code hashes (`docs/concepts/security.md`); device install/launch "remain unverified".

### 3.3 Others

- `uke` (Xiaomi Pad 7, SM7675, 27.0.1): most areas `device-verified`; devices.toml summary "Apple logo and early userland; reboot under investigation", page header claims UI issues resolved [C].
- **MediaTek** entries (all community, none maintained by the org):

| Device | SoC | Profile | Stage [C] |
| --- | --- | --- | --- |
| a04br3 (Benesse tablet) | MT8167 (4x A35, GICv2, eMMC) | format 1, iPadOS 17 class | **iPadOS home screen, 4 CPUs, eMMC DMA, CPU framebuffer rendering**; own forks of UniXNU/ArmCpu, `NativeMsdc` driver |
| malachite (POCO X7) | MT6878 | not UniXNU kernel: "HackiOS" kernel + `uefi-malachite` | UEFI + UFS work; iOS 16.5 root on userdata; launchd and lsd run; userland unstable; no display driver/touch/USB |
| tb365fc | MT6835 | ipados-17.7.11 | UEFI + UniXNU menu on hardware; no XNU built |
| merlinx | MT6768 | 17.7.11 | UEFI boots; "storage init blocks UniXNU and XNU" |
| camellia MT6833, yunluo MT6789, ruby MT6877, dandelion MT6765 | | 17.7.11 / 16.7.16 | bootstrap configs, hardware pending |
| dali MT6991, x9 MT6993 | | format 1 | single-core early boot / UEFI not reached |

- **No MT6897 and no TB375FC entry exists in `devices.toml` or docs at the pin** (grep for `6897`, `tb375`, `billyham` returns nothing). The TB375FC port is outside the catalog; its status is entirely its own README [C]: XNU handoff, read-only UFS window, RestoreRamDisk APFS mount, owner-signed root accept/reject, `launchd[1] exec process signature accepted`, EL0 not observed, no display/touch/keys.
- No MTK device in the catalog has reached EL0 on the arm64e/27 profile. The only MTK device with a UI is on the arm64 (iPadOS 17) line.

## 4. What the framework offers that the HakiOS route lacks

HakiOS today: own loader in `boot_a`, xnu-8796 non-PAC arm64 built on Linux, BCM2837-derived config, reaches BSD init, APFS RAM disk, panics at `/sbin/launchd` exec; pstore logs; no Apple kexts.

| Capability | UniXNU | SoC-specific? |
| --- | --- | --- |
| arm64e/PAC kernel: `native-pac-keys.patch` (programs APIA/APIB/APDA/APDB/APGA natively; public XNU only does it for VMAPPLE), `arm64e-threaded-starts.patch`, non-SPTM pmap (`public-pmap-without-monitor`, `public-pmap-sart`), `darwin26-syscalls/kpi/shared-region` to run 24A446 userland on xnu-12377 | yes | Generic ARMv8.3+; needs FEAT_PAuth at EL1/EL0 not trapped by EL2. MT6897 (A715/A510) should have it; third party reports BSP EL1 pass on TB375FC [C], other cores/EL0 unmeasured |
| Reuse of **original Apple kexts** via prelink (APFS, AMFI, CoreTrust, AppleImage4, sandbox, corecrypto, IOKit families) | yes | Generic, but tied to exact kernelcache hash; arm64e fileset path uses `--allow-missing` (bring-up quality) |
| AMFI / trust cache: `trustcache-runtime-layout`, `native-security-init`, `early_security_init` hook into the real AMFI initializer, ADT `amfi-only-platform-code`, `vmm-present` to skip PMGR/SEP waits, DarwinBoot loads trust cache into `/chosen/memory-map/TrustCache` | yes | Generic |
| 16K-signed userland on a 4K kernel: `native-4k-signature-hash-cache` (verifies 16K CodeDirectory blocks, derives 4K hashes), `native-4k-user-abi`, `native-4k-shared-region-slide`, `native-4k-block-split` | yes | Generic (needed wherever the SoC/firmware cannot do 16K granule) |
| Owner-signed root (`VerifiedRoot` kit: RSA3072/SHA256 policy, per-read verification), `offline-owner-*` patches (boot manifest, SystemOS cryptex union mount, skip launch constraints) | yes | Generic; block transport is per-device |
| Root/Data layout: `SHNGROOT` userdata windows holding unmodified OS + SystemOS images, RAM or persistent Data seed, Skip-Setup, staged system apps, MobileGestalt identity | yes | Generic format; storage driver per SoC |
| ADT generator, DT patching, `ArmDTPlatform`/`ArmCpu` (GICv3, arch timer, PSCI, SMP), `SoftwareAES`, `AppleKeyStoreState` | yes | Generic ARM (a04br3 needed an ArmCpu fork for GICv2) |
| Display: `GopFramebuffer` (UEFI GOP -> IOMobileFramebuffer-compatible provider, CPU rendering) | yes | Generic *if* the UEFI exposes GOP (LK-initialised panel via SimpleFb) |
| Storage drivers: `ShengUfs` (QC UFS HC), `RamBlock`, `VirtioMmioBlock`; community `NativeMsdc` (MT8167 eMMC), `NativeUfs*` | partly | **UFS is board/SoC-specific.** MTK UFSHCI (ufs-mediatek, MPHY, HS-G4 switch) must be written; the TB375FC port has its own `Tb375fcUfs.cpp` read-only transport |
| HID/touch: `ShengHidInput`, `ShengNovatekTouch` over `QcomGeniSpi` | yes | **Qualcomm/board-specific** (TB375FC also uses NT36532, but over MTK SPI: protocol code reusable, bus driver not) |
| GPU: `Adreno740`, `AdrenoMetal` (Turnip/Mesa based Metal bridge), `AdrenoPM4`, `AdrenoFirmware`, `AirNir`, `ArmSmmu4K` | yes | **Qualcomm-only.** MT6897 has Mali-G615 (CSF): nothing in the framework; software rendering only |
| Wi-Fi `Ath12kWifi`, BT `QcaBluetooth`, USB `QcomDwc3`, modem `QcomBaseband`, `Sm8550Platform`, `ShengPreflight`, `sheng-platform-power.patch` | yes | **Qualcomm-only** (MT6897 uses MT6639/MT7925-class connsys, MTU3 USB) |
| Tooling: reproducible `unixnu` CLI, lock file, defconfig flags, ~200 host check/audit scripts, QEMU smoke path, panic screen, boot-progress bands, QR log export from UEFI, debug terminal | yes | Generic |

Net for MT6897: the generic layer gets a kernel to *launchd exec with real AMFI and trust caches* (which is exactly where HakiOS stops and where the TB375FC port also stops), but everything after that on this SoC (persistent UFS write path, display beyond LK framebuffer, touch bus, GPU, connectivity, power) is unwritten. With no GPU driver, SpringBoard would depend on CPU rendering, which the framework has only demonstrated on a04br3 (iPadOS 17 line) [C].

## 5. Risks

### 5.1 Device writes

Framework host tools [V]:
- `bootimg`: builds an image "meant for `fastboot boot` only" (`bootimg.py:4`); nothing is flashed by the CLI. On MTK LK `fastboot boot` is generally unavailable, so ports flash **`boot_a`** (TB365FC record, malachite doc, liimagination handoff; the latter also touched `init_boot_a`).
- `build userdata`: only prints `fastboot flash userdata <img>` (`userdata.py:21,180`). Running it **destroys Android userdata**.
- `scripts/dual_sys/partition.py` + `twrp.sh` (experimental): over ADB in TWRP, shrinks F2FS and **rewrites primary and backup GPT** to carve a `unixnu` partition out of `userdata`.
- `seed-data-grow.py --auto`: read-only `fastboot getvar`. `debug_terminal.py reboot.fastboot`: reboots only.
- `payload in vendor_boot` path implies rewriting **`vendor_boot`** (AVB footer retargeted).
- Kernel at run time: persistent Data store writes into a window at the **end of the userdata partition** with FUA when `sheng-data-persist=2` (`docs/concepts/userdata.md`), plus a log reserve (default 1024 MiB).

TB375FC port [V from source/README, hardware effects C]:
- `Tb375fcUfs.cpp:198` comment: "super unallocated tail, mrdump, **tb_ipados (sdc83, split from userdata 2026-11-09)**": the author **repartitioned userdata** on LUN2; the hard-coded LBAs (`MRD_LBA 31170552`) are for that one unit ("not a generic MT6897 storage map").
- Diagnostic recorder writes two slots inside **`mrdump`** (`Tb375fcDiag.c:25,180-182`); root adapter is read-only.
- Each experiment rewrites **`boot_a` and `misc`** and relies on an unpublished watchdog to restore them. Our unit has slot A only (slot B lk/dtbo empty), so a bad `boot_a`/`misc` state leaves LK-menu fastboot or BROM as the only recovery; no `boot_b` fallback as on TB365FC.
- The kernel takes exclusive ownership of the UFS host and switches the link PWM-G1 -> HS-G4 (commit b0525bb); a transport bug with write access could corrupt LUN2. Our full backup exists; GPT differences versus the author's unit must be assumed.

### 5.2 Licensing / proprietary boundary

- Framework, components and device ports: **BSD-2-Clause-Patent** (`LICENSE`, `package/LICENSE`). Patches target Apple APSL sources; APSL continues to apply to patched files. Mesa/Turnip patches under Mesa's MIT; LLVM patch Apache-2.0 WITH LLVM-exception.
- `CONTRIBUTING.md:34`: no IPSW, kernelcache, disk image, trust cache, Data seed or vendor firmware may be committed. The repos are clean in that sense, but **every bootable output is a mixed binary containing Apple kexts** and Apple OS images, usable only under Apple's software licence (which does not permit running iOS/iPadOS on non-Apple hardware) and not redistributable. The Xcode/SDK licence likewise restricts use to Apple-branded hosts; GitHub macOS runners satisfy the host condition, the output target does not.
- `corecrypto-2023` is pulled from a third-party GitHub mirror; Apple's corecrypto licence is evaluation-only.
- The design deliberately *weakens* platform security rather than bypassing Apple signatures: software "chip id", `vmm-present`, owner trust caches, shared PAC keys, skip-launch-constraints, AppSync-style auto-trust. No Apple root-of-trust is forged [C, device README]. This is a research setup, not a secure system.
- Supply-chain: the framework is three weeks old with 716 commits, pulls ~30 submodule/feeds repos plus an unvetted corecrypto mirror, and its Linux setup script runs as root and installs shims into `/usr/bin`. Run it only in a disposable WSL distro/container.

## 6. Bottom line for HakiOS

1. Reproducing billyham07's TB375FC result is blocked on the unpublished UEFI firmware and `bin/` tooling. Verified public substitutes are the complete MT6835 tree (`uefi-tb365fc`) and a partial third-party TB375FC text snapshot; a UEFI for our unit would have to be assembled from these (Linux/WSL-buildable).
2. The arm64e/iPadOS 27 kernel cannot be built on our WSL host with the framework as shipped; the only Mac-less route is a GitHub `macos-26` workflow in a fork with our own recipient certificate.
3. The fully Linux-buildable framework route is the **arm64 iPadOS 17.7.11 profile** (xnu-10063, no PAC), which is also where the only MTK UI success (a04br3) and the TB365FC reference sit. It is the closest match to our current non-PAC kernel and no-Mac constraint, at the cost of an EOL OS line.
4. Whichever profile: the framework stops being helpful for MT6897 at exactly the storage/display/input drivers; those remain our work.
