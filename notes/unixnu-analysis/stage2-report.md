# Stage 2 report: UniXNU iPadOS 17.7.11 (arm64, xnu-10063) kernel and payload for the TB375FC, built off-device

Date: 2026-11-28. **No device access** (no adb, fastboot, mtkclient or usbipd; no partition written).
- Everything was built in the disposable WSL distro `UniXNU-Build`.
- `Ubuntu-24.04` was only read: the UniXNU clone was copied out as a tar, and the backups were read.
- Apple-derived files (the IPSW members, `kernel.macho`, `payload.img`) exist only in `UniXNU-Build` and in `C:\Users\<user>\Desktop\HakiOS\stage2-out\`. Nothing was pushed or published.

Output: `C:\Users\<user>\Desktop\HakiOS\stage2-out\` (`SHA256SUMS`, 61 files, 138 MB).

## Summary

- **Toolchain**: UniXNU's Linux toolchain is installed in `/opt/unixnu-linux` in UniXNU-Build. `setup-toolchain.py` was read before it was run.
  - It took **6,762 s (about 1 h 53 min)**, most of it the LLVM build (4 cores, 11 GB).
  - Contents: clang 24.0.0git (`58c46bae`, with the built-in patch for xnu), cctools-port 1030.6.3 / ld64-956.6, mig (bootstrap_cmds-138), iig, lzfse.
  - `--check` passed.
- **Board configuration**: created in `stage2-out/device-tb375fc-17/`. It uses format 2 and is modelled on the tb365fc configuration.
  - The SoC layer `soc/mt6897` is in the same folder.
  - All values were taken from the FDT of our own device:
    - GICv3: 0x0c400000, redist 0x0c440000, stride 0x20000
    - Timer: 13 MHz
    - PSCI: smc
    - CPUs: 8 (MPIDR 0x000 to 0x700; A510 x4 are E, A715 x4 are P)
    - Memory: 8 GiB from 0x40000000
  - The framebuffer (0xfc16f000, 2944x1840, 11776 bytes per row) is passed from the GOP through DarwinBoot. The ADT node stays disabled and is kept in the DTS as a record.
  - The ADT includes findings from billyham07: `vmm-present=1`, `sleep-disabled=1`, `kernel-ctrr-to-be-enabled=0`, `use_contiguous_hint=0`.
  - **There is no setting that touches userdata, the GPT or super** (there is no `[userdata]` table).
- **Build**: kernel, then package, then payload; all succeeded.
  - **Only one fix was needed.** The last OS patch, `zzz-boot-progress.patch`, did not apply at `bsd_init.c:773`. The cause is that two patches are missing from the framework's arm64 series.
    - Following the same fix as the sirius record, the SoC series now includes `sheng-platform-power.patch` (its content is empty because XNU_SHENG_PMGR is undefined) and `native-smp-secondary.patch` (MAX_CPUS 8, core numbering by Aff1).
  - The payload's panic screen needs Mu-Silicium's Font.h, so the stage 1d tree is given with `--uefi` (it is only read).
- **Root (RAM disk)**: the profile's standard mockfs root (`rd=md0`).
  - init is our own static arm64 program, `hakios-init.S`, and **contains no Apple binary**. It prints a banner to `/dev/console` and a heartbeat every 10 s.
  - It is signed with an ad-hoc CodeDirectory built in Python (4K pages, SHA-256). The CDHash is `b51dc684…eb42`.
  - A custom trust cache (56 bytes) containing only this CDHash is passed with `--owner-trust-cache`.
- **Sizes**:

  | Item | Raw size | gzip -9 | xz -9e |
  | --- | --- | --- | --- |
  | Original kernel | 18,163,152 B | — | — |
  | Prelinked `kernel.macho` (30 stock kexts, 69,294 binds) | **51,007,488 B (48.6 MiB)** | 9.41 MB | 6.41 MB |
  | ADT | 14,080 B | — | — |
  | RAM disk `root.img` | 49,152 B | — | — |
  | Payload FAT32 | **67,108,864 B (64 MiB)** | 9.71 MB | 6.47 MB |

  - The payload uses 51.07 MB and has 14.99 MB free. `fsck.fat` reported no errors.
- **Delivery (not executed); the recommendation is (a), bundling into boot_a**.
  - Method: in the loader's gzip kernel field, a new "UEPL" container (the payload) is added after UEFD. Only when a UEFI boot is requested, the loader does the following two things and then enters the FD:
    1. It copies the payload to **0x66F00000**. In our UEFI memory map this is already reserved as the 64 MiB "Boot Ramdisk".
    2. It rewrites `/chosen linux,initrd-start/end` in the DTB at x0 (0x47c80000). Both are 4-byte cells, so they can be overwritten in place at the same length.
  - Measured (actually compressed and measured):
    - The boot_a image is **23.13 MiB**, leaving 40.9 MiB of the 64 MiB (including the vbmeta move).
    - The inflated size is 110.9 MB (0x40000000 to 0x469c8000), leaving 18.7 MiB of margin before LK's DTB.
  - (b) vendor_boot_a:
    - LK appends init_boot's 2.06 MB after the 64 MiB payload, so the total reaches 0x6B10EA4F, beyond the UEFI reservation.
    - The stock vendor_boot has two ramdisk fragments (platform and recovery). Because of this, the framework's `vendor_boot` tool could not reproduce the stock image (`--verify-against` failed).
    - Android boot would also break.
  - (c) The other options (reading mrdump 256 MiB, init_boot, embedding in the FD) each need a UFS driver, lack capacity, or break Android.
- **Not verified**:
  - Nothing was run on the device.
  - Whether XNU gets as far as the `rd=md0` mockfs root on MT6897, and whether AMFI accepts the self-signed init, must be checked on the device.
  - DarwinBoot's 256 MiB window fits only in 0x4b001000 to 0x66efffff (447 MiB) of the UEFI map.

---

## 1. Toolchain (task 1)

| Item | Value |
| --- | --- |
| Distro | UniXNU-Build, Ubuntu 24.04.5, 4 CPUs, 11 GiB RAM, host clang 18.1.3, Python 3.12.3 |
| Script | `scripts/linux/setup-toolchain.py` at UniXNU `5dc00d2` (read in full before running; the shims `xcrun`, `plutil`, `codesign`, `clang*`, `install`, `gm4` were also read) |
| Command | `python3 scripts/linux/setup-toolchain.py -j 4` as root, then `--check` |
| Time | 2026-11-28 12:14:37Z → 14:07:20Z, **6,762 s**. LLVM accounts for about 1 h 50 min; cctools, mig, iig and lzfse take a few minutes |
| Result | `toolchain ready in /opt/unixnu-linux`; `--check`: `host dependencies ready: /usr/lib/llvm-18/bin/clang, /usr/bin/llvm-config` |
| Installed | `/opt/unixnu-linux/llvm` (clang 24.0.0git, llvm-project `58c46bae` + `llvm-xnu-builtin-type.patch`, AArch64 only); CLT layout with cctools-port 1030.6.3 / ld64-956.6 (`ld`, `libtool`, `nm`, `lipo`, `otool`, `vtool`, …); `mig`/`migcom` (bootstrap_cmds-138); `iig` (iig-port `ea6d147` + patch); `xnu-host-cc`; libdispatch swift-6.4.0; `lzfse` `e634ca5`. Shims in `/usr/bin`: `xcrun`, `plutil`, `codesign` |
| apt | build-essential, clang, lld, llvm-dev, libclang-dev, mtools, device-tree-compiler, … (the list `--print-packages` prints; log `logs/10-setup-toolchain.log`). Later: `dosfstools`, for `fsck.fat` |

## 2. Board configuration (task 2): `stage2-out/device-tb375fc-17/`

| File | Content |
| --- | --- |
| `board.toml` | Format 2, `os_profile = "ipados-17.7.11-21H461"`, `soc_source = "mt6897"`, kit `tb375fc`. Components: ArmDTPlatform, ArmCpu, SoftwareAES, XnuPrelink, DarwinBoot (the tb365fc bootstrap set). Details below the table. |
| `feeds.toml` | `source name = "mt6897" kind = "soc" local = "soc/mt6897"` |
| `soc/mt6897/` | `soc.toml`; `configs/mt6897.config` (ARM_DT_PLATFORM, ARMCPU, NATIVE_ARCH_TIMER, NATIVE_PAN); `dts/mt6897.dtsi`; `patches/xnu/series` (the two build-fix patches, §3) |
| `dts/mt6897.dtsi` | 8 CPUs: cpu@0..cpu@300 A510 (E), cpu@400..cpu@700 A715 (P); `timebase-frequency` 13 MHz; `/psci` arm,psci-1.0 smc; timer PPIs 13/14/11/10; GIC `reg <0xc400000 0x40000>, <0xc440000 0x200000>` plus `redistributor-stride = <0 0x20000>` (ArmCpu reads it; otherwise it infers from GICR_TYPER), exported as `intc`; uart0 0x11001000 disabled |
| `dts/tb375fc.dts` | `memory@40000000 reg = <0 0x40000000 2 0>` (live tree, 8 GiB); `framebuffer@fc16f000` simple-framebuffer 2944×1840, stride 11776, **disabled / not exported** (documentation: XNU gets the framebuffer from the GOP through DarwinBoot's boot_args) |
| `configs/tb375fc_defconfig` | As tb365fc: ARM_DT_PLATFORM, ARMCPU, NATIVE_ARCH_TIMER, NATIVE_PAN, CRYPTO_BOOTSTRAP="prelinked", ARMVIRT_PLATFORM=n, SOURCE_MOCKFS=y |
| `rootfs/hakios-init.S`, `rootfs/build-rootfs.py` | The RAM-disk root (§3.4) |
| `patches/xnu/series`, `package/.gitkeep` | Empty |
| `unixnu.lock` | Written by `unixnu fetch`: xnu `d8b80295`, libplatform `a00a4cc3`, libdispatch `30fe6a7d`, AvailabilityVersions `933f9360`, libpthread `c0e60fb5`, corecrypto-2023 `11fba65b`, IOStorageFamily `e45fbe30`, edk2/mu_basecore `cfb93724` |

`board.toml` details:
- No `[userdata]` table.
- `[firmware]` only documents the stage-1d tree; `build firmware` and `bootimg` are not used.
- `[payload]`:
  - `size_mib = 64`, `timeout = 5`, `panic_screen = true`;
  - `kernel_args = -v serial=3 debug=0x14e use_contiguous_hint=0 rd=md0 cpus=1`.
- `[payload.adt]`:
  - `chip_id = 0x375FC`, `unique_chip_id = "required"`;
  - `owned_memory_size = 0x10000000`;
  - `psci_method = smc`;
  - dense RAMDisk.
- `[adt.defaults.u32]`: `vmm-present = 1`, `sleep-disabled = 1`.
- `[adt.chosen.u32]`: `kernel-ctrr-to-be-enabled = 0`.

The resolved configuration (`unixnu status --json`, `logs/22-status.json`):
- The profiles merge in the order arch → soc (local) → OS → board.
- `/defaults` is `kern.maxvnodes, vmm-present, sleep-disabled`.
- There are 59 patches, plus the two SoC patches.

Generated ADT (`payload/kernel.macho.adt`, 14,080 B):

| Node | Contents |
| --- | --- |
| root | `compatible = "J120AP lenovo,tb375fc mediatek,mt6897"`, model iPad7,1 |
| `/chosen` | dram-base 0x40000000, dram-size 0x200000000, unique-chip-id, chip-id 0x375fc, darwinboot-memory-size 0x10000000, ephemeral-storage 1, `kernel-ctrr-to-be-enabled` 0; `memory-map/RAMDisk` and `memory-map/TrustCache` placeholders |
| `/cpus` | cpu0..cpu7, reg 0x000..0x700, cluster-type E/P; cpu0 running, the others waiting |
| `/psci` | smc |
| `/arm-io` | window 0x0c000000 + 16 MiB; `intc` arm,gic-v3, reg offsets 0x400000/0x40000 and 0x440000/0x200000, redistributor-stride 0x20000 |

The platform seed (`--unique-chip-id`) is a random 63-bit value generated in UniXNU-Build (`/root/stage2/unique-chip-id.txt`). It is in no repository.

## 3. Build (task 3); every command is logged in `stage2-out/logs/`

Commands, run from `/root/stage2/UniXNU` with `D=/root/stage2/device-tb375fc-17`:

1. `./unixnu defconfig tb375fc_defconfig -D $D`, then `./unixnu fetch -D $D`, then `./unixnu status --json -D $D`. Logs: `20-defconfig-status.log`, `21-fetch.log`, `22-status.json`.
2. `./unixnu ipsw info` and `./unixnu ipsw fetch DeviceTree StaticTrustCache Cryptex1,SystemTrustCache`, then `./unixnu ipsw fetch KernelCache` (log `23-ipsw-info-fetch.log`):
   - These are the profile's own `fetch` members, read by HTTP range from Apple's CDN.
   - The decompressed kernelcache is 46,415,872 B. Its sha256 `f18b4df8…`, equal to the profile's pin.
3. `./unixnu build kernel -D $D -j 4` (`30-kernel.log`, and `framework/kernel*.log.xz`):
   - **First attempt failed** (`30-kernel-attempt1-patchfail.log`). `zzz-boot-progress.patch: patch failed: bsd/kern/bsd_init.c:773`.
   - Reproduced by hand: the hunk quotes the `XNU_SHENG_PMGR` block that `patches/xnu/sheng-platform-power.patch` adds. The arm64 series does not list that patch.
   - The framework's device records for sirius document the same failure on Linux and fix it in their SoC series.
   - **Minimal fix:** in our SoC series, add `arch:../../../patches/xnu/native-smp-secondary.patch` and `arch:../../../patches/xnu/sheng-platform-power.patch`.
     - The PMGR hook compiles to nothing (XNU_SHENG_PMGR is unset).
     - native-smp-secondary sets MAX_CPUS 8 and the Aff1 core numbering, which is MT6897's MPIDR layout.
   - **Second attempt: rc 0, 600 s.**
     - The bootstrap pass for the compile records took about 7 min. It ends, as designed, at the link, with the mockfs symbols missing before the fixture exists.
     - Then the archives were built: corecrypto ×2, ArmDTPlatform, ArmCpu, SoftwareAES, AES bindings, mockfs fixture, libpthread.
     - Then the link: `mach.development.bcm2837.unstripped.noctf`, 18,163,152 B, sha256 `73bc19b8…`.
     - Then the prelink: 30 kernelcache components (IOHIDEventDriver codeless), 69,294 bindings, the AMFI early security init.
   - Result: `kernel.macho` 51,007,488 B, sha256 `722db2b3…`, MH_EXECUTE PIE.
4. `./unixnu build package -D $D -j 4`: rc 0, 56 s. The outputs, in AARCH64-DEBUG:
   - UniXNU.efi 96,256 B
   - UniXNUDxe.efi 14,848 B
   - UniXNURamDiskDxe.efi 15,360 B
   - HelloPayload, SampleDriver and XnuTest
5. `python3 $D/rootfs/build-rootfs.py /root/stage2/rootfs-out` (`40-rootfs.log`; §3.4).
6. `./unixnu build payload -D $D --owner-trust-cache rootfs-out/trustcache.bundle --data-ramdisk rootfs-out/root.img --unique-chip-id <seed> --uefi /root/stage1d/work-alpha/Mu-Silicium` (`50-package-payload.log`):
   - The first try failed: "Panic screen requires Mu-Silicium FrameBufferSerialPortLib/Font.h". `--uefi` was added; the stage-1d tree is only read for that header.
   - Then rc 0. The panic screen is patched into the payload's copy of the kernel, giving payload kernel sha256 `b114e650…`.

### 3.4 RAM-disk root (mockfs, no userdata)

- The 17.7.11 profile already builds XNU with `MOCKFS=1`. mockfs is the last `vfs_mountroot` candidate.
- With `rd=md0`, `IOFindBSDRoot` makes md0 out of `/chosen/memory-map/RAMDisk`. That is the payload's `scratch-data.img`, which DarwinBoot copies into the kernel window and records there.
- A plain Mach-O image is the legacy mockfs layout: the whole device is `/sbin/launchd`.
- XNU `DEVELOPMENT` allows static executables (`mach_loader.c:877`).

The image is own code only (`apple_bytes: 0`):
- `hakios-init.S` does `open("/dev/console")`, writes a banner, then writes a heartbeat every 10 s through `select()` timeouts. If the open fails it blocks in `sigsuspend`. It never exits.
- It is linked `ld -static -e _start -platform_version ios 17.0 17.0 -headerpad 0x400 -no_adhoc_codesign`. Then `vtool -set-build-version ios 17.0 17.0`, as the framework's own fixture does.
- `build-rootfs.py` signs it ad hoc without Apple's codesign:
  - a new LC_CODE_SIGNATURE and SuperBlob;
  - one CodeDirectory, version 0x20400, flags `adhoc`, SHA-256, 4 KiB pages, identifier `org.hakios.init`, exec segment = __TEXT with the main-binary flag;
  - an empty requirements blob in special slot −2.
- It then re-verifies every page hash.

| Item | Value |
| --- | --- |
| init (launchd) | 33,328 B, sha256 `10be3c07…`, CDHash `b51dc6844fc3e9388ccbd01809a9e34f4752eb42` |
| root.img | 49,152 B (padded to 16 KiB), sha256 `3d144941…` |
| trustcache.bundle | 56 B: count 1, one v2 module with 1 entry (hash type 2), sha256 `f2bbc322…` |

## 4. Measurements (task 4; `logs/60-measure.log`, `logs/70-delivery-sizes.log`)

| Artifact | Bytes | gzip -9 | xz -9e |
| --- | --- | --- | --- |
| native kernel (unstripped.noctf) | 18,163,152 | 6,036,422 | 4,104,268 |
| prelinked `kernel.macho` | 51,007,488 | 9,408,670 | 6,405,240 |
| payload copy (panic screen) | 51,007,488 | 9,410,903 | 6,414,980 |
| `kernel.macho.adt` | 14,080 | 1,654 | 1,532 |
| `root.img` (RAM disk) | 49,152 | 967 | 896 |
| trust cache bundle | 56 | — | — |
| **payload.img (FAT32, label TB375FC)** | **67,108,864** | **9,706,577** | **6,466,372** |

- **Payload FAT.**
  - 131,072 sectors of 512 B, FAT32, cluster 512 B, 99,754 of 129,022 clusters in use.
  - Files take 51,071,211 B; 14,985,216 B are free. `fsck.fat -n` reports no errors.
  - The non-zero 4 KiB blocks add up to 27.2 MB, and the last one ends at 64 MiB.
  - `size_mib` cannot go below 54: `payload.py` requires the files to stay under 95 % of the volume.
- **Kernel window.** DarwinBoot copies the kernel, ADT, RAM disk and trust cache into one window of 256 MiB (`darwinboot-memory-size`). It takes the first EfiConventionalMemory run that fits.
  - On our UEFI map, only "DDR Mid 2b" (0x4b001000..0x66efffff, 447 MiB) is large enough.
  - All of the 256 MiB is XNU's physical memory; about 200 MiB remain after the 51 MB kernel image.

## 5. Delivery plan (task 5, **not executed**)

What is needed:
- `UniXNURamDiskDxe` publishes `[linux,initrd-start, linux,initrd-end)` of the FDT that SEC received in x0 as a read-only block device.
- It reserves nothing itself. The range must therefore already be `Reserved` in `tb375fcPkg/MemoryMapLib`. Today that means "Boot Ramdisk" 0x66F00000 + 0x4000000.
- Otherwise DXE, or DarwinBoot's window, could overwrite it.

| | (a) boot_a, via our loader | (b) vendor_boot_a ramdisk | (c) other |
| --- | --- | --- | --- |
| Partition written | `boot_a` only (as in stages 1b–1d) | `vendor_boot_a`; **needs your approval** | — |
| Fits? | **Yes, measured.** Boot image 23.13 MiB (kernel field gzip -9: 24,244,432 B) + vbmeta page and footer → 24,256,512 of 67,108,864 B; 42.85 MB free. The inflated blob is 110,919,680 B (0x40000000..0x469c8000), 19.6 MB below LK's DTB at 0x47c80000 | Partly. 64 MiB partition − header − DTB (411,876 B) − table − vbmeta leaves about 63.5 MiB for the payload. But LK appends init_boot's generic ramdisk (2,157,263 B) behind it, so the published range is 69,266,127 B, ending at 0x6B10EA4F, **past the 64 MiB Boot Ramdisk reservation** (MemoryMapLib must grow, or size_mib must be ≤ 61). The FAT at the head with trailing bytes is fine for the FAT driver | **mrdump** (256 MiB, all zero in the backup): needs a UFS read path in the UEFI or the loader, which neither has. **init_boot_a**: 8 MiB, too small, breaks Android. **FV-embedded RAM disk in the FD**: the FD window ends at 0x47c00000 and would eat the DXE heap; 9.7 MB compressed means a 16 MiB FD and a rebuilt FD for every payload. **boot_b**: LK never loads it; needs UFS too |
| Android afterwards | Unchanged: the copy and the FDT patch happen only on the one-shot UEFI path | **Broken**: the vendor ramdisk is gone until vendor_boot_a is restored by fastboot | — |
| Framework support | Container idea already used (UEFD) | `unixnu vendor_boot --verify-against` **fails** on our stock image. It has 2 ramdisk-table fragments (platform 25,936,232 B + "recovery" 1,037,012 B), and the tool rewrites both entries as (size, 0). It needs a fix before it can be trusted | — |

**Recommendation: (a).** What the loader (`xnu-kernel-mtk-helio`, `mt6897-uefi`) would need:

1. **`loader/chainboot.py`**: a new `--uefi-payload FILE` option.
   - It appends, 4 KiB-aligned, a container after UEFD: `"UEPL"`, u32 flags, u64 size, u64 dest = 0x66F00000, sha256, then the FAT.
   - `image_size` must cover it (0x69c8000 for this payload; `UEFI_IMAGE_MAX` 0x10000000 already allows it).
   - The boot image is padded to 64 MiB, and vbmeta is relocated with `avbfooter.py` as in stage 1d.
2. **`mtkloader.c`, `uefi_find()`**: also return the UEPL header.
   - Check the magic, that it lies inside `image_size`, 16/4 KiB alignment, size ≤ 0x4000000 (the Boot Ramdisk reservation), and that dest equals 0x66F00000.
   - Check that the FAT boot sector has `55 AA` at offset 510 and "FAT32" at offset 82.
3. **`boot_uefi()`, before the stub copy**:
   - Check `uefi_area_clash(0x66F00000, size)` and that the destination meets neither the FD's source nor its target.
   - memcpy the payload to 0x66F00000 and `dcache_clean_range` it.
   - Optionally verify the sha256, or a cheaper CRC, after the copy. Log `UEFI: payload <size> -> 0x66f00000` to ramoops.
4. **FDT patch** of LK's DTB at `lk_entry[0]` (0x47c80000):
   - Find `/chosen` in the structure block and the property names `linux,initrd-start` / `linux,initrd-end` in the strings block.
   - Both are one 4-byte cell in the live tree, so overwrite them in place (`fdt_setprop_inplace` semantics, no resize) with 0x66F00000 and 0x66F00000 + size.
   - Refuse, and start Android instead, if either is missing or has an unexpected length.
   - Clean the DTB lines to the point of coherency and log the old and new values.
   - Android's own path never sees this patch.
5. **UEFI**: no change while the payload is ≤ 64 MiB. "Boot Ramdisk" 0x66F00000..0x6AEFFFFF is already Reserved.
   - For a larger payload, grow it into "DDR Mid 3" (up to 0x6FFFE000; 145 MiB in all).
   - Later, add DRAM above 4 GiB (LK: free 0xfffff000..0x23bc00000) to the map, so the DarwinBoot window can grow beyond 256 MiB.

Expected sequence on the device:
1. LK hands over to the loader, which sees the UEFI request.
2. The loader copies the payload and patches the FDT; the FD (candidate B) starts.
3. UniXNURamDiskDxe logs `initrd block device 0x66f00000 size 0x4000000`.
4. The menu reads `unixnu.toml`, then after 5 s boots the "xnu" entry automatically.
5. DarwinBoot logs `NO WINDOW …` on a failure, or paints its green band just before XNU.
6. The XNU verbose console appears; then the panic screen, or `HAKIOS-INIT:` lines.

## 6. Risks and what is not verified

1. **Nothing ran on hardware or in QEMU.**
   - Unknown: whether xnu-10063 with ArmCpu/ArmDTPlatform reaches `bsd_init` on MT6897 at EL1 under GenieZone.
   - Unknown: whether AMFI (prelinked) accepts the self-signed init from the owner trust cache (`amfi-only-platform-code = 1`, launch-constraint category 0).
   - Unknown: whether `vmm-present` is enough to keep the 17.7.11 AMFI from waiting for ApplePMGR. sirius needed a PMGR stand-in on another SoC.
2. **No watchdog once XNU runs.** The UEFI disabled TOPRGU, and XNU has no MTK watchdog driver. A hang needs a long press on power: a cold reset that loses the DRAM log. UEFI logging into ramoops ends at ExitBootServices.
3. **Display.** XNU draws into the GOP buffer. Candidate B switches LK's per-pixel alpha off in SEC. With candidate A, XNU's pixels with alpha 0 would most likely be invisible.
4. **SMP.** `cpus=1` is set for the first run. The ADT carries all 8 CPUs, and native-smp-secondary is applied, so removing `cpus=1` tries PSCI CPU_ON.
5. **FD and package versions.** The stage-1d FD contains its own UniXNU, DarwinBoot and UniXNURamDiskDxe builds. Before a device run, check that they come from the same framework pin (`5dc00d2`, DarwinBoot `3c757340`) as this payload. The newly built `UniXNURamDiskDxe.efi` is in `stage2-out/package/` for comparison.
6. **LK limits for (a).** LK's limit on the size of the inflated kernel field is untested at 110.9 MB; it is known to accept 43.8 MB. If it refuses, a 54 MiB payload brings the blob to about 101 MB. Alternatively, the trailing zero blocks of the FAT could be left out, and the loader would zero-fill them.
7. **Licensing.** `kernel.macho` and `payload.img` contain Apple kexts (prelinked from the 21H461 kernelcache). They stay in UniXNU-Build and stage2-out. The IPSW members are cached in `UniXNU-Build:/root/stage2/UniXNU/out/ipsw/21H461/`.

## 7. Files in `stage2-out/`

| Path | Content |
| --- | --- |
| `device-tb375fc-17/` | The board configuration (§2) and `rootfs/` sources |
| `kernel/kernel.macho` | Prelinked kernel (Apple-derived) |
| `kernel/mach.development.bcm2837.unstripped.noctf`, `kernel/tb375fc.config` | Native kernel; resolved .config |
| `kernel/kernel.prelink.json.xz` | Prelink record |
| `payload/payload.img` | The payload FAT (Apple-derived) |
| `payload/payload.json`, `payload/unixnu.toml`, `payload/kernel.macho.adt` | Payload report, boot configuration, ADT |
| `device-tree/hardware.dtb` | Compiled board DTB |
| `package/*.efi` | UniXNU package build |
| `rootfs/` | init, `root.img`, trust cache, `rootfs.json` |
| `logs/` | Our step logs (10–70, including `30-kernel-attempt1-patchfail.log`) |
| `logs/framework/` | The framework's own logs (large ones as `.xz`) and `xnu-patches.list` |
| `logs/unixnu-revision.txt` | Framework and submodule revisions |
| `SHA256SUMS` | Hashes of all of the above |
