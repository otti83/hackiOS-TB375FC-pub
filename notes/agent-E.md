# Agent E: build environment, reproducibility, QEMU, and what this host can check

Scope: toolchains, reproducibility, QEMU test structure, host capability. Architecture is Agent A's area.
Repos are under `third_party/hakios/`, shortened below to `mtk/` (xnu-kernel-mtk-helio), `hxk/` (hakios-xnu-kernel),
`uefi/` (hakios-uefi) and `mt6833/` (Hackios-mt6833-port). Line references are `file:line`.
Nothing was installed system-wide. All runs used copies of the repos in my scratch dir
(`<workdir>`) and a
scratch venv.

## TL;DR

* **Every repo builds on Linux. macOS is not required** for the kernel, the loader, userland or the system image.
  The macOS-only steps are cosmetic or optional: the loader's font (Swift + CoreText), the CA wallpaper render
  (Objective-C + QuartzCore on the Mac), and `ldid-codesign.sh` (macOS `codesign`), for which Linux `ldid` is the
  replacement. CI for `mtk/` and `hxk/` runs on `ubuntu-24.04`. Neither CI builds or links the kernel.
* **Apple-licensed inputs are still needed**, fetched by the user and never redistributed:
  * `iPhoneOS16.5.sdk` (theos/sdks)
  * the `MacOSX13.3.sdk` DriverKit headers (third-party GitHub mirror)
  * for `hxk/` also `MacOSX26.5.sdk` (a "rolling" mirror)
  * the iOS IPSW (20F66 for `mtk/`, 24B119/Darwin 27.2 for `hxk/`)
* **Windows-native (Git Bash) is not a viable build host. I showed this with real failures:**
  * CRLF corruption from Git for Windows' system `core.autocrlf=true`
  * Windows path separators in the Python tools
  * POSIX-only `os.pread`
  * a git stdin path-translation failure
  * a symlink checked out as a text file
  * the cp932 locale
  * NTFS can't hold the `NAME:com.apple.decmpfs` files the image steps create

  Use **WSL2 Ubuntu 24.04 with the repos on ext4 (`~/hakios`)**. Keep adb/fastboot on Windows, or use usbipd.
* **QEMU:** `hxk/` has a full QEMU `virt` (GICv3, PL011, UEFI) boot and test harness (`make qemu`). `mt6833/qemu/run.sh` is
  a simpler version of the same. `mtk/` has none of its own: it was moved to `hxk` (`mtk/docs/migrating.md:42`).
  QEMU is a good stand-in for generic arm64 XNU bring-up. It is not a stand-in for MT6897's boot chain or SoC
  blocks (see section 3).

---

## 1. Toolchain per repo

### 1.1 `xnu-kernel-mtk-helio` (the MediaTek port; XNU `xnu-8796.121.2`, Darwin 22.5)

| Need | What, exactly | Evidence |
|---|---|---|
| Kernel source | Apple `xnu-8796.121.2` @ `c54f35ca7679...` (I verified the tag resolves to this commit) | `kernel/UPSTREAM:4-6` |
| Compiler | **Stock `/usr/bin/clang`** (any recent; not Apple clang) through the wrapper `xnu-clang`, which forces `-target arm64-apple-ios16.5`, strips Apple-only flags and links with `--ld-path=ld64` | `kernel/deps/host/bin/xnu-clang:17` |
| Linker / Mach-O tools | **theos's Linux toolchain cctools** (`$THEOS/toolchain/linux/iphone/bin/{ld,nm,otool,strip,lipo,libtool,nmedit,ctf_insert,codesign_allocate,install_name_tool}`). On macOS, Xcode CLT through `xcrun`. There is **no ld64.lld path** in this repo. | `kernel/deps/setup.sh:32-36,76,152-155` |
| SDK | `$THEOS/sdks/iPhoneOS16.5.sdk` (github.com/theos/sdks, **not pinned to a commit**), turned into a symlink tree plus `usr/local` | `kernel/deps/setup.sh:37,77,161-185`; `components.toml:84-91` |
| DriverKit headers (stand-in for Apple's closed `iig`) | `MacOSX13.3.sdk.tar.xz` from `github.com/joseluisq/macosx-sdks` (**name-pinned only, no hash**: the manifest says so) | `kernel/deps/setup.sh:38,95-105`; `kernel/deps/host/bin/iig`; `components.toml:75-82` |
| MIG | `markmentovai/bootstrap_cmds` @ `f337e600` built with autotools (Linux); macOS uses Xcode's | `kernel/deps/setup.sh:86-90,126-131` |
| Other host tools | tcsh (for XNU's csh `doconf`), unifdef, `unzbm` (LZBITMAP), plus stubs: `codesign` (exit 0), `plutil` (no-op), `sw_vers` (13.4), a minimal `xcrun`, an `install` wrapper and `python` (python3) | `kernel/deps/setup.sh:89-156`; `kernel/deps/host/bin/*` |
| Apple OSS libs | AvailabilityVersions-115.4, libdispatch-1415.100.11 (firehose), libpthread-514.100.2, built as static libs linked into the kernel (no kexts) | `kernel/deps/setup.sh:80-85,194-230` |
| ctfconvert / ctfmerge | **Not used** (`DO_CTFMERGE=0`) | `kernel/build.sh:32-34` |
| kmutil / kextcache | **Not used**: monolithic kernel, pthread linked statically | `kernel/deps/setup.sh:189-193` |
| codesign / ldid | Kernel: the stub. Userland: `ldid -S<ent>` for 5 test programs (optional). `tools/ldid-codesign.sh` = macOS `codesign` | `userland/build.sh:195-248`; `tools/ldid-codesign.sh:5` |
| Host packages (Linux) | `git curl tar make cc clang clang++ flex bison m4 perl python3 xz autoreconf automake` | `kernel/deps/setup.sh:12-14,69-75` |
| Python | 3.9+, stdlib only | `Makefile:3-4`; `docs/building.md` table |
| Loader | `clang --target=aarch64-linux-gnu` (freestanding), linked with **ld.lld** or **zig 0.13.0's `zig ld.lld`** (SHA-256 pinned per host) | `loader/build.sh:18-21,42-47`; `tools/get-zig.sh:55-62` |
| Font (Swift) | `tools/mkfont8x16.swift`: CoreText/Menlo, **runs only on macOS**. Without it the loader's on-panel text is blank and its log is unaffected | `loader/build.sh:32-40` |
| Wallpaper (ObjC) | `tools/render-ca-wallpaper.m`: QuartzCore on a Mac, guarded by `uname = Darwin`. Skipped elsewhere | `userland/build.sh:326-335` |
| Userland ObjC programs | Built for iOS by `xnu-clang` against the iPhoneOS SDK's `.tbd` stubs and linked by cctools ld64: **work on Linux** | `userland/build.sh:75-77,182-248` |
| System image | `system/fetch.sh` pulls 2 DMGs out of Apple's 20F66 IPSW on Apple's CDN with HTTP range reads, then **7-Zip >= 23** (APFS) and `unzbm`. About 7.4 GB downloaded, 8 GB of disk while it runs | `system/fetch.sh:1-40`; `components.toml:120-127` |
| Image writer | `tools/apfs/mkapfs.py` (pure Python, deterministic) | see section 6 |
| Optional GPU | Mesa via `tools/mk-mesa.sh` (meson, ninja) | `docs/building.md` |
| Kernel build | `kernel/build.sh -j8 -k` (needs `-k`: the lldbmacros step fails harmlessly) | `kernel/build.sh:1-3`; `kernel/README.md:23` |

* **Documentation status:** `docs/building.md:4-6` says the documented run was on an Intel Mac (macOS 14, Apple clang 15) and
  that "On Linux the steps are the same ... that side was not run again for this page".
* **Broken reference:** `docs/building.md` sends Linux users to "the packages of kernel/README.md", but `kernel/README.md` lists none.
  The real list is the comment at `kernel/deps/setup.sh:12-14`.

### 1.2 `hakios-xnu-kernel` (generic successor; XNU `xnu-12377.121.6`)

* **Kernel source:** `kernel/UPSTREAM` = `xnu-12377.121.6` @ `ac9718fb1af6...` (I verified it resolves).
* **Toolchains:** three are selectable (`kernel/build.sh:82-93,144-167`):
  * `apple` (Xcode, macOS only)
  * `cctools` (theos ld64)
  * `llvm` (`ld64.lld` and `llvm-*` from LLVM 20)

  `build.config.arm64.llvm` selects the newest `/usr/lib/llvm-N/bin` that has `ld64.lld`.
* **What has been verified with the LLVM path:** `Documentation/building.md:106-119` says `ld64.lld` lacks
  `-image_base/-segment_order/-static`, so `kernel/host/llvm/place-kernel.py` relocates the image.
  The table at the end of the same file says:
  * the LLVM-linked kernel **boots in QEMU** (34 tests, 1477 checks, 2026-11-16)
  * **phone kernels are linked with theos ld64**
  * the theos path "was last run before this restructuring"
* **Compiler:** clang **19+** (xnu-12377 uses `__builtin_clzg/ctzg`; clang 18 fails). On Ubuntu 24.04 that means
  `clang-20 lld-20 llvm-20` with `XNU_CLANG_DIR=/usr/lib/llvm-20/bin` (`Documentation/building.md:101-105,126-130`).
* **Python:** **3.12+** (`Makefile:3-4`; `scripts/setup-macos.sh:46`).
* **gawk:** needed, because mawk breaks the syscall table generator (`Documentation/building.md:96-100`).
* **Package groups:** `scripts/setup-ubuntu.sh:17-23` defines the authoritative apt groups (check, kernel, loader, qemu, phone),
  and `--check` installs nothing.
* **SDKs** (`components/upstream.dts:77-103`):
  * `MacOSX26.5.sdk` from a **"rolling" release URL** with a SHA-256 pin (`kernel/build.sh:125,136`). It will break, not drift silently, when the mirror rolls.
  * `MacOSX13.3.sdk` (hash pinned here, unlike `mtk/`)
  * theos (not fetched or pinned)
* **Loader:** a PE/UEFI application (`clang --target aarch64-unknown-windows`, `lld-link`; `build.config.loader:10-15`).
* **Darwin 27 userland:** `darwin/tools/unpack.sh` needs `unzip`, 7z >= 23, blacktop `ipsw` (AEA-encrypted images; it
  asks Apple's server for the key) and `cc`. The largest image is 9 GB, or 15 GB of files (`darwin/tools/unpack.sh:1-21`).
  `darwin/userland/inj26.sh` adds `pacstrip` and `ldid`.
  `Documentation/darwin26-boot.md:16` says that path also needs "the team's working tree (`darwin-renoir`)", which is **not published**.
* **Repo inconsistency at HEAD `62e09f85`:** `tools/components.py check` fails with
  `mu-silicium: pinned-in 'arch/arm64/boot/uefi/BASE' is not a file of the repository`.
  `components/upstream.dts:105-112` points at a directory that is no longer in the tree (it moved to the companion
  `hakios-uefi`?). So `make lint`/`make check` should fail on this checkout.

### 1.3 `hakios-uefi`

* **U-Boot:** `v2026.07` @ `ece349ad...`, pinned in `u-boot/BASE` and `BASE_COMMIT`, cloned from source.denx.de (`u-boot/apply.sh:28-46`).
* **Toolchain:** an AArch64 GCC cross toolchain (`aarch64-linux-gnu-` etc.), GNU make, Python 3 and OpenSSL 3 headers
  (`u-boot/build.sh:30-41`, plus the macOS branch at `:43-74`).
* **Output:** `u-boot/pack.py` writes an Android boot image, **header v1**, for a "RAM-boot" bootloader (`u-boot/pack.py:36-60`).
  There are no device profiles yet (README).

### 1.4 `Hackios-mt6833-port` (older, monolithic)

* **Same core toolchain:** theos cctools and `iPhoneOS16.5.sdk`, xnu-8796 (`xnu-env.sh`).
* **Not reproducible as shipped:** it hard-codes the author's home (`/home/ankit/.local/...`, `/home/ankit/theos/...`) in
  `xnu-env.sh:20-30`, so it must be edited before use.
* **CI:** `ci/github-check.yml` runs on `ubuntu-latest`. It runs Python and shell checks, and does a `git apply --check` of
  `xnu/hakios.patch` on xnu-8796.121.2 (`:71-74`).
* **Prior art for Windows:** `docs/windows.md` is the closest to our host. It splits the work into WSL2 (on its own
  filesystem) for image builds and Git Bash + Windows platform-tools for driving the phone. Its reason: the
  `NAME:com.apple.decmpfs` files that `unpack.sh` creates are illegal on NTFS (`docs/windows.md:8-14`).
* **Ships prebuilt binaries:** `prebuilt/{hakios-kernel,loader.efi,userland}` with `SHA256SUMS`. Treat them as untrusted.
  Don't run them on hardware.

### 1.5 What truly needs macOS (answer to Q1/Q5)

| Step | macOS needed? | Linux alternative |
|---|---|---|
| XNU compile and link (both repos) | No | stock clang + theos cctools ld64 (`mtk`), or LLVM 20 `ld64.lld` (`hxk`, QEMU-verified only) |
| MIG, tcsh, unifdef, iig | No | built from source / shim (above) |
| SDK headers | Apple-licensed files, but no Mac needed | theos/sdks iPhoneOS16.5 + mirrored MacOSX SDK tarballs. **Licence note:** Apple's SDK agreement ties SDK use to Apple-branded systems. These repos fetch them from third-party mirrors. Don't redistribute them, and decide on the legal question deliberately. |
| Loader (`mtk`) | No | clang + ld.lld (or zig) |
| Loader font | **Yes** (CoreText/Menlo) | Optional. Use a free 8x16 bitmap font (e.g. a PSF from `console-setup` or `unifont`) converted by a small Python script into the same `font8x16[95][16]` header (my suggestion; not in the repo) |
| CA wallpaper render | **Yes** (QuartzCore) | Optional. It is skipped off-Mac. |
| Entitlement signing | No | `ldid` (theos's Linux toolchain carries it; set `LDID=ldid`) |
| System image fetch/unpack | No | 7-Zip >= 23 on Linux, `unzbm`, `ipsw` (Linux build) |
| Metal plug-in, Mesa | No | meson/ninja on Linux |

Nothing in these repos needs Xcode. (`hxk/scripts/setup-macos.sh` needs Xcode only for the optional `TOOLCHAIN=apple` route.)

---

## 2. Userland / system image requirements (Q2)

* **Source of the Darwin userland: Apple's own iOS binaries,** taken from an IPSW:
  * `mtk/`: iPhone10,3 iOS 16.5 build **20F66**, pulled by range requests from `updates.cdn-apple.com` (`mtk/system/fetch.sh:24-27`;
    `components.toml:120-127`, pin `032-85130`), about 7.4 GB.
  * `hxk/`: iOS **27.2 / 24B119**, AEA-encrypted images decrypted with a key from Apple's server (`hxk/darwin/tools/unpack.sh:13-21`),
    about 9 GB plus 15 GB of files.
* **What the build produces:**
  * `system.apfs`, about 2.4–2.5 GB: Apple's root filesystem subset + dyld shared cache + cryptexes, with HakiOS's `stage0` as `/sbin/launchd`
  * `root.apfs`, about 4 MB: HakiOS's own init, tests and launchd jobs

  (`mtk/userland/build.sh:5-50`)
* **Licensing:** the repos never commit Apple binaries. `check-publishable.sh` and `provenance-check.py` enforce this.
  The system-image licence is "yours to accept". **Our plan must not redistribute `system.apfs`, IPSW contents, the SDK,
  or any image containing them.** Booting iOS userland on non-Apple hardware is outside Apple's EULA. That is a legal and
  policy decision for the user, not a technical blocker.
* **Fallback with no Apple bits:** `hxk/tools/qemu-root.sh` + `tools/qemu-init/` build a root with nothing of Apple's: a static
  shell as `/sbin/launchd` (`hxk/Documentation/qemu.md:44-50`). That is the clean way to bring up a kernel on MT6897 before any
  Darwin userland is involved.

---

## 3. QEMU (Q3)

### What exists

| Repo | Script / config | Machine | What it proves |
|---|---|---|---|
| `hxk` | `build.config.qemu:9-21`; `tools/qemu-kernel.sh`; `make qemu` = `workbench/qemu_boot_test.sh`, `qemu_post_test.sh`, `qemu_smp_test.sh` (`Makefile:176-180`); CI's `workbench/loader_boot_test.sh` | `virt`, `gic-version=3`, `-cpu cortex-a76`, 6 GB, TCG `tb-size=384`, edk2 `QEMU_EFI.fd`/AAVMF; PL011 at `0x09000000`, GICD `0x08000000`, GICR `0x080A0000` (`arch/arm64/boot/dts/qemu-virt/soc.dtsi:12-14`); virtio-mmio net/blk/input/sound and ramfb | See below |
| `mt6833` | `qemu/run.sh:37-43` | `virt,gic-version=3`, cortex-a76, UEFI at EL1, payload at `0xF0000000` through `-device loader` (or the ESP) | The same flow, older |
| `mtk` | none | n/a | Its overlay still carries `gic_v3_irq.c` and virtio drivers (`kernel/overlay/osfmk/arm64/gic_v3_irq.c`, `bsd/dev/hakios_virtio_*.c`). `docs/porting.md:188` says "the same kernel boots QEMU, the Qualcomm phone and this one" |

What `hxk`'s `make qemu` proves:
* the UEFI→loader→kernel handoff
* PSCI SMP
* GICv3 interrupts and the generic timer
* the VM, Mach IPC, BSD syscalls and APFS
* virtio net, blk, input and sound
* IOKit framebuffer
* XNU's own POST tests (`kernPOST=1`, about 30 suites, 1000+ checks, `Documentation/qemu.md:135-198`)

CI runs only the **loader** under QEMU/UEFI. It does not boot the kernel, because no kernel toolchain exists in CI.

### As an MT6897 stand-in: what it covers

* Generic arm64 XNU: MMU/VM, exceptions, GICv3 distributor and redistributor programming, the arch timer, PSCI CPU_ON, the scheduler,
  APFS ramdisk root, launchd/init and syscalls.
* Board-table plumbing: a `qemu-virt`-like board file can be made to mimic MT6897's memory map (DRAM base, reserved regions)
  so that the loader and kernel address logic gets exercised.
* A build-and-boot regression loop that needs no phone at all. This is very valuable, because every phone cycle in `mtk/` rewrites `boot_a`.

### What it does not cover (be explicit with the team)

* **Boot chain.** The phone has no UEFI. `mtk/` uses a bare-metal chain loader inside the Android boot image that LK enters.
  `mtk/loader/chainboot.py:33` **asserts boot header v2**, and `:20` assumes a 32 MB boot partition.
  * MT6897 devices launched on Android 14 use GKI: boot header **v4** with `vendor_boot` (dtb, vendor ramdisk) and `init_boot`.
    This needs checking against the tablet's actual `boot`/`vendor_boot` images, but expect `chainboot.py` to need a v4 path.
    QEMU can't validate any of that.
* **Exception level and firmware.** We need to know whether LK/bl2_ext hands the kernel EL1 or EL2, and whether MediaTek's GenieZone (EL2 hypervisor) is present.
  This must be read off the device. QEMU `-M virt,virtualization=on` can emulate "entered at EL2" once the answer is known.
* **CPU.** MT6897 uses Cortex-A715/A510-class (ARMv9) cores. QEMU uses cortex-a76 (v8.2). The kernel is built plain arm64 (no PAC), so this mostly
  doesn't matter. Newer QEMU (8.x, Ubuntu 24.04 ships 8.2) has ARMv9 models (`-cpu help` should list e.g. `neoverse-n2`/`cortex-a710`; check).
* **SoC blocks:**
  * UART: MTK is 8250-like, not PL011
  * GIC-600 redistributor stride and count, and any ESPI
  * watchdog/RGU, PMIC wrapper, clocks/power domains, SCP
  * **UFS** (MT6897 storage is UFS; the `mtk/` driver is eMMC `msdc`)
  * DSI/DSC display, touch, Mali GPU

  None of these is emulated. Early MT6897 debugging has to rely on the `mtk/` approach: ramoops/pstore log + DRAM marker + framebuffer.
* **Speed.** On this host (Intel N100, 4 cores, 16 GB) TCG will be several times slower than the authors' numbers. `QEMU_MEMORY=6G` needs WSL's memory raised (section 5).

---

## 4. Android image tooling (Q4)

| Tool | Best source | Notes |
|---|---|---|
| `mkbootimg.py`, `unpack_bootimg.py`, `repack_bootimg.py` | AOSP `platform/system/tools/mkbootimg` (pure Python 3, header v0–v4, `vendor_boot`) | **Not on PyPI** (`pip index versions mkbootimg` → no distribution; I verified this). `git clone https://android.googlesource.com/platform/system/tools/mkbootimg`. `mt6833/mkxnuimg.py:69` already expects `mkbootimg` as a script path. |
| `avbtool.py` | AOSP `platform/external/avb` | Pure Python; `info_image` and `add_hash_footer`. Not on PyPI (verified). Needed to inspect `vbmeta` and the footers on the tablet's images. |
| `simg2img`/`img2simg` | apt `android-sdk-libsparse-utils` (WSL) | No PyPI package (verified). The repo has its own `tools/mksparse.py`. |
| `lpunpack`/`lpmake` (super.img) | AOSP `system/extras/partition_tools` (C++). On Ubuntu check for an `android-*` package, else build from AOSP. A third-party `lpunpack.py` port exists; review it before use. | Not on PyPI (verified) |
| OTA `payload.bin` | PyPI `payload-dumper` 0.3.0 exists (verified on the index, not installed) | Only if the Lenovo firmware is an OTA zip |
| DTB | `dtc` via apt `device-tree-compiler`. Pure Python: PyPI **`fdt` 0.3.3** (installed and round-trip tested here), `pyfdt` 0.3, `pylibfdt` (needs a compiler), **`extract-dtb` 1.2.3** (installed) | The repo's `tools/devicetree.py`, `tools/fdtfind.py` and `tests/tools_test.py:130-131` parse FDTs with no dtc. |
| ELF / Mach-O inspection | PyPI `pyelftools` 0.33, `macholib` 1.16.4 (both installed in the venv); `lief`, `capstone` have binary wheels | |
| MediaTek BROM/DA | `mtkclient` (Python; the repo's recovery path, `mtk/docs/building.md` "If it does not come back") | On Windows it needs the UsbDk driver; on Linux, libusb. Support for MT6897 (Dimensity 8300 class) BROM exploits is **not established**. Verify before relying on it as the unbrick path. |
| Ghidra | GitHub release zip (NSA) | Needs **JDK 21** (`winget install Microsoft.OpenJDK.21` or Temurin 21), about 1 GB unpacked. Runs natively on Windows. |
| Android platform-tools | `winget install Google.PlatformTools` (or the zip to `C:\platform-tools`) | Native Windows. `mt6833/docs/windows.md:18-19` found fastboot worked without an extra driver. |
| usbipd-win | `winget install --exact dorssel.usbipd-win` | Only if adb/fastboot/mtkclient must run inside WSL. The device re-enumerates (Android → fastboot → BROM) under a new VID/PID, so use `usbipd attach --wsl --auto-attach --busid X-Y` or re-attach each time. |

---

## 5. Recommended Windows + WSL2 setup (Q5)

**Host facts (checked read-only):**
* Intel N100, 4C/4T, `VirtualizationFirmwareEnabled=True`, SLAT yes, 15.7 GB RAM
* `HypervisorPresent=False`, so the WSL2/VM Platform is not active yet; the `wsl.exe` inbox stub is present
* C: has 71.3 GB free (the brief said about 67)
* the `python3` on PATH is the **Windows Store stub** (exit 49). Real Python 3.13 is at `...\Python313\python.exe`.

The user must approve these. The commands are exact, but I have not run any of them.

```powershell
# Admin PowerShell (needs a reboot):
wsl --install --no-distribution
# after reboot:
wsl --install -d Ubuntu-24.04
wsl --version                     # expect WSL 2.x
```

`%UserProfile%\.wslconfig`:
```ini
[wsl2]
memory=12GB        # QEMU_MEMORY=6G plus a -j4 kernel build; WSL's default (50%) is about 7.8 GB
processors=4
swap=8GB
[experimental]
sparseVhd=true     # give freed space back to C:
```

Inside Ubuntu (the union of `hxk/scripts/setup-ubuntu.sh:17-23`, `mtk/kernel/deps/setup.sh:12`, `mtk/system/fetch.sh` and `uefi/u-boot/build.sh`):
```bash
sudo apt-get update
sudo apt-get install -y build-essential git curl python3 python3-venv perl xz-utils unzip flex bison m4 \
  autoconf automake gawk clang lld clang-20 lld-20 llvm-20 shellcheck file zlib1g-dev libssl-dev \
  gcc-aarch64-linux-gnu qemu-user qemu-system-arm qemu-efi-aarch64 7zip lz4 device-tree-compiler \
  android-sdk-libsparse-utils meson ninja-build
7zz i | head -3   # must be >= 23 (needed for APFS). Ubuntu 24.04's "7zip" package is 23.01.
mkdir -p ~/hakios && cd ~/hakios      # ext4, NOT /mnt/c
git config --global core.autocrlf input
git clone https://github.com/oosexgang/xnu-kernel-mtk-helio.git   # etc.
cd xnu-kernel-mtk-helio && make check && kernel/verify.sh
```

theos (needed for the `mtk/` kernel; optional for `hxk`):
* The official installer is `bash -c "$(curl -fsSL https://raw.githubusercontent.com/theos/theos/master/bin/install-theos)"`.
  It downloads and runs code: read it first, and it is the user's call. It installs the Linux iOS toolchain (clang + cctools-port ld64 + ldid).
* For just the SDK: `git clone --depth 1 --filter=blob:none --sparse https://github.com/theos/sdks && git -C sdks sparse-checkout set iPhoneOS16.5.sdk`
  (233 MB, `hxk/Documentation/building.md:111-112`), then put it in `$THEOS/sdks/`.
* **Pin it:** record the theos and sdks commit hashes yourself, because the repos don't.

**Disk budget (approximate):**

| Item | Size |
|---|---|
| Ubuntu + apt packages | about 6 GB |
| theos + toolchain + SDK | 2–4 GB |
| XNU tree + deps + build | about 1.5 GB per release |
| `mtk/` system path (20F66) | 20 GB peak (`mtk/docs/building.md` table) |
| `hxk/` Darwin 27 path | about 35+ GB peak |
| Lenovo stock firmware dump (super.img etc.) | 10–15 GB |
| Ghidra + JDK | about 1.5 GB |

With about 71 GB free, the **`mtk`-style (20F66) path fits; the Darwin 27 path plus a firmware dump does not**, unless the WSL VHDX
moves to another drive (`wsl --manage Ubuntu-24.04 --move D:\wsl`).

**Filesystem, case and line-ending rules (all observed):**
1. Keep the repos and every build tree on WSL ext4. NTFS has these problems:
   * no `:` in names (decmpfs side files)
   * Git for Windows checks symlinks out as text (`core.symlinks=false`): `mtk/fw-wifi` becomes a text file containing
     `/Users/wryzzew/darwin-redwood/fw-wifi`, and `make lint` fails with "home path" and "old name"
   * the SDK symlink tree that `setup.sh` builds won't work
   * the iOS rootfs is case-sensitive
   * small-file I/O is slow
2. Case collisions in XNU itself: **none** in either pinned tag (I checked `git ls-tree` of xnu-8796.121.2, 4995 files, and
   xnu-12377.121.6, 6113 files: no case-folded duplicates, no symlinks, no NTFS-illegal characters). So case-sensitivity
   matters for the iOS system image and the SDK tree, not for XNU's sources.
3. Git for Windows ships `core.autocrlf=true` in `C:/Program Files/Git/etc/gitconfig`.
   * `mtk/.gitattributes` (`* text=auto eol=lf`) protects the repo's own checkout.
   * Scripts that make new git trees are not protected: `mtk/kernel/assemble.sh:120` does `git checkout` without `-c core.autocrlf=false`, and every Apple file came out "changed" (section 6).

**Division of labour (as `mt6833/docs/windows.md` found):**
* WSL: everything that builds.
* Windows: platform-tools adb/fastboot, Ghidra.
* Copy finished images to `/mnt/c/...` to flash from Windows, or use usbipd.

---

## 6. What ran on this host (Q6)

The setup for every run below:
* a shim `scratch/bin/python3` pointing to `...\Python313\python.exe`, because the `python3` on PATH is the Store stub (exit 49)
* repos copied with `cp -r` into `scratch/work/`
* `TMPDIR` set to the scratch dir
* nothing written to the original repos

| # | Command (in the scratch copy) | Result |
|---|---|---|
| 1 | `python3 tools/components.py check` (mtk) | **OK**: `components: 13 pinned, each as its script fetches it` |
| 2 | `python3 tests/tools_test.py` (mtk; TOML reader, board checks, gen) | **OK**: `Ran 10 tests ... OK` |
| 3 | `python3 tools/boards.py check` (mtk) | **OK**: `0 board(s) and 1 SoC file(s), all consistent` (only `soc/mt6768.toml`; devices are on the `devices` branch) |
| 4 | `python3 tools/boards.py --alone --devices tests/devices --soc-dir tests/soc gen --out ...` | **OK**: wrote `hakios_board_table.h` and `phone-a/hakios_platform.h` |
| 5 | `python3 tests/bootargs_test.py` (mtk) | **FAIL, 2 errors.** (a) `UnicodeDecodeError: 'cp932'` (the host locale). With `PYTHONUTF8=1` that one becomes an AssertionError on the same test, because docs/boot-args.md is grouped differently. (b) `KeyError: 'bsd/dev/mtk_battery.c'`: `tools/bootargs.py:82` keys on `str(path.relative_to(...))`, which gives backslashes on Windows. **These are Windows portability bugs, not repo errors.** |
| 6 | `bash tools/lint.sh` (mtk; 2 min under Git Bash) | **FAIL.** Without UTF-8: cp932 decode error in the `ast.parse` step. With `PYTHONUTF8=1`: shell and Python syntax OK, components OK, shellcheck skipped (absent), then `check-publishable.sh` reports `home path: fw-wifi` and `old name: fw-wifi`. Cause: the committed symlink `fw-wifi` → `/Users/wryzzew/darwin-redwood/fw-wifi` (git mode 120000) was checked out as a regular file. On Linux CI it stays a dangling symlink and is skipped. (It also shows the repo committed an author's absolute path.) |
| 7 | `tests/run.sh` C parts / `make check` | **Not runnable**: no `cc`, `clang` or `make` on the host. Driver tests (`tests/*_test.c` + `fakekernel`) and the loader `-fsyntax-only` need a C compiler. |
| 8 | `bash kernel/verify.sh` (mtk; network; fetches xnu-8796.121.2 depth 1) | **1st run FAIL**: assemble OK ("181 files added or changed"), but export reported **3751** Apple files as "changed files ... that no line of kernel/patches/series claims". Root cause: the system-level `core.autocrlf=true` applied by `assemble.sh:120`'s plain `git checkout`. **2nd run with `GIT_CONFIG_NOSYSTEM=1`: PASS in 35 s**: `verify.sh: ok: xnu-8796.121.2 + 104 overlay files + 7 patches assemble and export back unchanged`. **This is the key reproducibility result: the pinned kernel sources assemble exactly.** |
| 9 | `bash kernel/verify.sh` (hxk; xnu-12377.121.6) with `GIT_CONFIG_NOSYSTEM=1` | **FAIL** (Windows-only): `fatal: could not open '/c/Users/.../kern_minimac.c'` followed by `malformed index info`. `hxk/kernel/lib.sh:141` pipes MSYS-style paths into native `git hash-object --stdin-paths`, which can't translate them. Expected to pass on Linux, where CI runs it. |
| 10 | `python3 workbench/boards_test.py` (hxk) | **FAIL** 54 failures, 1 error. All are backslash-vs-slash path assertions plus one `WinError 193` from exec'ing a script. Windows-only. |
| 11 | `python3 workbench/bootargs_test.py` (hxk) | **FAIL** 1 (the same path and grouping class). |
| 12 | `python3 tools/components.py check` (hxk) | **FAIL (real repo issue)**: `mu-silicium: pinned-in 'arch/arm64/boot/uefi/BASE' is not a file of the repository` |
| 13 | `python3 tools/boards.py check` (hxk) | **OK**: `1 boards, 1 SoCs: ok` |
| 14 | `python3 -I tools/apfs/test_sparse.py` (mtk) | **OK**: `read_stream hole handling: 9 cases, 0 failed`. The other `test_*.py` need a compiled `fmt_check` or an Apple image. |
| 15 | `mkapfs.py -z -o r1/root.apfs Test=dir` then the same into `r2/` | **OK and deterministic**: identical SHA-256 `f23df2f3...0f06`. Note: the container UUID is seeded from the output file's basename (`mkapfs.py:923`), so `t1.apfs` and `t2.apfs` differ in 72 bytes. Reproducible builds must keep the output name the same. |
| 16 | `apfs.py census t1.apfs` | **FAIL on Windows**: `os.pread` (`tools/apfs/apfs.py:184`) is POSIX-only |
| 17 | `git ls-tree` of both pinned XNU tags (bare fetch) | No case collisions, symlinks or NTFS-illegal names. Both tags resolve to the commits pinned in `UPSTREAM`. |
| 18 | venv: `pip install fdt pyelftools macholib extract-dtb` | **OK** on Python 3.13. `fdt` DTB build/parse round trip OK. `pip index versions` found **no** PyPI package for mkbootimg, avbtool, lpunpack or simg2img. |

**Conclusion:** the pure-Python data layer (TOML, boards, component pins, APFS writer) works on Windows. Anything with a path
separator, `os.pread`, symlinks, a locale or git plumbing breaks. The pinned kernel sources assemble byte-exactly, which shows the
source side is reproducible. The toolchain side (theos, the SDK mirrors) is the weak point.

---

## 7. Reproducibility gaps to fix or pin in our own plan

1. **theos, its toolchain and `theos/sdks`: no commit pin anywhere** (`mtk/components.toml:84-91`; `hxk/components/upstream.dts:95-103`).
   Record the hashes, or vendor them privately (they are not redistributable).
2. **`MacOSX13.3.sdk`: no hash in `mtk/`** (`components.toml:77`). `hxk` pins `518e35ea...`, so reuse that hash.
3. **`MacOSX26.5.sdk` comes from a "rolling" release** (`hxk`). It is SHA-pinned, so it fails loudly when the mirror rolls. Mirror it privately.
4. **The `mtk/` Linux kernel build is not recently tested** (`docs/building.md:5-6`). The first WSL build is itself a validation step.
   Budget time for host-tool breakage (glibc/C23, e.g. the `-std=gnu11` workaround at `setup.sh:136`).
5. **Make assemble immune to the user's git config:** use `-c core.autocrlf=false` on all git calls (`mtk/kernel/assemble.sh:120`),
   or always run in WSL with `core.autocrlf=input`.
6. **`mt6833/xnu-env.sh:20-30` hard-codes `/home/ankit`.**
7. **Build-time variability:** the board table is generated from whatever device packages are present (`kernel/build.sh` → `boards.py gen`),
   so the kernel binary depends on the local `devices/` set. Record which packages were present for each build.
8. **No kernel binary reproducibility check exists.** Only source assembly is verified. `BUILD/` contains timestamps (the version
   string). If we want byte-reproducible kernels, compare section hashes rather than whole files.

## 8. Suggested first steps (once the user approves the install)

1. Install WSL2 + Ubuntu 24.04 with the `.wslconfig` above, and clone into `~/hakios`.
2. Run `make check` and `kernel/verify.sh` in `mtk/`; run `scripts/setup-ubuntu.sh --check` then `make check` in `hxk/`. Expect everything green except `hxk`'s mu-silicium pin.
3. In `hxk/`: `make kernel-check` (LLVM 20, no theos) → `tools/qemu-root.sh` → `make qemu`. This gets a booting XNU in QEMU with no Apple binaries beyond SDK headers.
4. In `mtk/`: install theos + the 16.5 SDK, then `kernel/deps/setup.sh` and `kernel/build.sh -j4 -k` (the first Linux validation of that path).
5. In parallel on Windows: platform-tools, Ghidra + JDK 21, and the AOSP `mkbootimg`/`avbtool` clones. Dump and inspect the tablet's `boot`/`vendor_boot`/`init_boot`
   header versions before touching `chainboot.py`.
