# BUILD_ENVIRONMENT — Windows / WSL2 development environment

## 1. Current host (checked 2026-11-27)

| Item | State |
|---|---|
| OS | Windows 11 Pro 10.0.26300 |
| CPU / RAM | Intel N100 (4C/4T), 15.7 GB. Virtualization enabled (`VirtualizationFirmwareEnabled=True`), `HypervisorPresent=False` (VM Platform not enabled) |
| Disk | C: about 67–71 GB free |
| Git | 2.54 (Git for Windows). **System setting `core.autocrlf=true`** (the cause of the problem described below) |
| Python | 3.13.13 (`...\Python313\python.exe`). `python3` on PATH is a Microsoft Store stub (exit 49) |
| WSL | **Not installed** (`wsl.exe` is only a stub) |
| clang / lld / make / qemu / adb / fastboot / dtc / gh | **All not installed** |

Nothing was installed on the system this time (WSL, winget and so on need user approval).

## 2. Conclusions

- **macOS is not needed.** The XNU kernel, loader, userland and system image can be built on Linux (CI is also ubuntu-24.04). Only optional steps are Mac-only:
  - Loader font generation `tools/mkfont8x16.swift` (CoreText) — without it, the characters on screen are just blank. It does not affect the logs. **On Linux, `tools/mkfont8x16_psf.py` (patch 0008) generates the same header from a console font, so it is no longer needed**
  - CA wallpaper `tools/render-ca-wallpaper.m` (QuartzCore) — automatically skipped on non-Mac
  - `tools/ldid-codesign.sh` (macOS `codesign`) — replaced by `ldid` on Linux
- **Apple-derived inputs are required** (the user obtains them personally, **not redistributed**): `iPhoneOS16.5.sdk` (theos/sdks), `MacOSX13.3.sdk` (DriverKit headers, third-party mirror), the iOS IPSW (for the mtk line, iPhone10,3 iOS 16.5 **20F66**, about 7.4 GB). The Apple SDK license presumes use on Apple-branded machines, and the user must make the legal judgment.
- **Windows native (Git Bash) is unsuitable as a build host.** The following failures were actually confirmed (TEST_RESULTS.md):
  CRLF conversion makes 3751 XNU source files count as "modified" / backslash paths in Python tools / `os.pread` unsupported / git stdin path conversion fails / symbolic links become text / cp932 locale / `NAME:com.apple.decmpfs` cannot be created on NTFS.
- **Recommended setup: WSL2 Ubuntu 24.04, with the repository on ext4 (`~/hakios`)**. adb/fastboot/Ghidra stay on the Windows side.

## 3. Tool list

| Tool | Purpose | Required version / source | Where |
|---|---|---|---|
| WSL2 + Ubuntu 24.04 | All builds | `wsl --install` | Windows |
| clang + lld | Loader (`clang --target=aarch64-linux-gnu`, ld.lld), XNU compilation (via the `xnu-clang` wrapper, `-target arm64-apple-ios16.5`) | Stock Ubuntu clang is fine. hakios-xnu-kernel (xnu-12377) needs **clang 19+** (`__builtin_clzg`) -> `clang-20 lld-20 llvm-20` | WSL |
| zig 0.13.0 | Alternative for linking the loader (SHA-256 pinned, `tools/get-zig.sh`) | Optional | WSL |
| theos (Linux toolchain: cctools-port ld64, ldid) | **Required for linking XNU for mtk-helio** (`kernel/deps/setup.sh:32-36`). mtk-helio has no `ld64.lld` path | **Not pinned to a commit** -> record the hash yourself | WSL |
| iPhoneOS16.5.sdk / MacOSX13.3.sdk | XNU headers, iig replacement | theos/sdks (about 233 MB with sparse). 13.3 has no hash pinned on the mtk side -> reuse hxk's `518e35ea…` | WSL |
| MIG (markmentovai/bootstrap_cmds `f337e600`), tcsh, unifdef, unzbm | XNU build helpers (`setup.sh` builds them from source) | — | WSL |
| GNU make, flex, bison, m4, perl, autotools, **gawk** | XNU build (mawk breaks syscall table generation) | — | WSL |
| Python 3 | Tooling (mtk: 3.9+, hxk: **3.12+**) | Ubuntu 24.04 has 3.12 | WSL (+ Windows 3.13 for analysis) |
| 7-Zip ≥ 23 | Extracting APFS from the IPSW | Ubuntu 24.04 `7zip` = 23.01 | WSL |
| QEMU AArch64 (`qemu-system-arm`, `qemu-efi-aarch64`) | hxk's `make qemu` (virt + GICv3 + PL011 + edk2) | Ubuntu 24.04 = 8.2 | WSL |
| Device Tree Compiler | DTB disassembly | apt `device-tree-compiler`. Pure-Python alternatives: PyPI `fdt` 0.3.3 / `extract-dtb` 1.2.3 (verified to work), our own `fdt2dts.py` | WSL / Windows |
| AOSP mkbootimg / unpack_bootimg / avbtool | Parsing and rebuilding boot/vendor_boot/init_boot v4, checking vbmeta | **Not on PyPI** (confirmed) -> `git clone https://android.googlesource.com/platform/system/tools/mkbootimg`, `.../platform/external/avb` | WSL |
| simg2img / lpunpack | Extracting sparse / super.img | apt `android-sdk-libsparse-utils`; lpunpack is from AOSP `system/extras/partition_tools` | WSL |
| Android Platform Tools | adb / fastboot | `winget install Google.PlatformTools` | Windows |
| usbipd-win | Only when using USB from inside WSL | `winget install --exact dorssel.usbipd-win`. Use `--auto-attach` because the VID/PID changes between Android -> fastboot -> BROM | Windows |
| mtkclient | **Read** backup through BROM/Preloader | UsbDk on Windows, libusb on Linux. **MT6897 support is limited** (BOOTLOADER.md §5) | Either |
| Ghidra | Analysis of LK / gpueb.ko / the panel .ko and so on | JDK 21 required (`winget install Microsoft.OpenJDK.21`), about 1.5 GB | Windows |
| pyelftools / macholib / lief / capstone | ELF / Mach-O analysis | PyPI (verified to work in a venv) | Either |

## 4. Recommended setup procedure (not yet run; to be done after user approval)

**Status (2026-11-28): installed.** WSL 3.0.5, Ubuntu 24.04 (on C:, user `<user>`, password not set -> set it with `wsl -d Ubuntu-24.04 -u root passwd <user>`), working tree `~/hakios`, theos `~/theos`. The build of the XNU kernel has been reproduced (TEST_RESULTS.md §8).
A dependency needed on Linux but not listed in the repository: **`uuid-dev`**.

Scripted: `scripts/wsl/build-xnu.sh` (fetch theos and the SDK, and build the kernel), `scripts/wsl/wslconfig.example` (a template for `.wslconfig`), `scripts/wsl/setup-ubuntu.sh` (runs apt, clone, venv, `make check` and `verify.sh` inside Ubuntu. It does not install theos or the Apple SDK).
Note: I: to Z: are network drives, so the WSL VHDX cannot be placed there. The only local disk is C: (about 66 GB free).

```powershell
# Administrator PowerShell (a reboot is required)
wsl --install --no-distribution
# After the reboot
wsl --install -d Ubuntu-24.04
```

`%UserProfile%\.wslconfig`:
```ini
[wsl2]
memory=12GB
processors=4
swap=8GB
[experimental]
sparseVhd=true
```

Inside WSL:
```bash
sudo apt-get update
sudo apt-get install -y build-essential git curl python3 python3-venv perl xz-utils unzip flex bison m4 \
  autoconf automake gawk clang lld clang-20 lld-20 llvm-20 shellcheck file zlib1g-dev libssl-dev \
  gcc-aarch64-linux-gnu qemu-user qemu-system-arm qemu-efi-aarch64 7zip lz4 device-tree-compiler \
  android-sdk-libsparse-utils meson ninja-build
git config --global core.autocrlf input
mkdir -p ~/hakios && cd ~/hakios     # on ext4, not /mnt/c
git clone https://github.com/oosexgang/xnu-kernel-mtk-helio.git
git clone https://github.com/oosexgang/hakios-xnu-kernel.git
git clone https://android.googlesource.com/platform/system/tools/mkbootimg
git clone https://android.googlesource.com/platform/external/avb
cd xnu-kernel-mtk-helio && make check && kernel/verify.sh
```

The official theos installer runs external code, so read its contents before installing. If you only need the SDK:
```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/theos/sdks
git -C sdks sparse-checkout set iPhoneOS16.5.sdk
```

On the Windows side:
```powershell
winget install Google.PlatformTools
winget install Microsoft.OpenJDK.21
```

## 5. Disk budget

| Item | Size |
|---|---|
| Ubuntu + apt | about 6 GB |
| theos + SDK | 2–4 GB |
| XNU tree + dependencies + build | about 1.5 GB per release |
| Creating the mtk-line system image (20F66) | peak about 20 GB |
| hxk's Darwin 27 path | peak about 35 GB or more |
| Lenovo stock firmware (super.img and so on) | 10–15 GB |
| Ghidra + JDK | about 1.5 GB |

With about 70 GB free, **the mtk-line (20F66) path fits, but the Darwin 27 path + firmware dump does not**. If needed, move the VHDX to another drive with `wsl --manage Ubuntu-24.04 --move D:\wsl`.

## 6. Reproducibility notes (to be addressed)

1. theos / theos-sdks have no commit pinning (`components.toml:84-91`) -> record it yourself.
2. `MacOSX13.3.sdk` has no hash pinned on the mtk side (`components.toml:77`).
3. The `git checkout` at `kernel/assemble.sh:120` is affected by the user's git settings (autocrlf) -> use `core.autocrlf=input` in WSL, or `GIT_CONFIG_NOSYSTEM=1`.
4. The author has not recently re-run the Linux build of mtk-helio (`docs/building.md:5-6`). The first build in WSL is itself an item to verify.
5. The kernel binary changes with the local `devices/` configuration (`boards.py gen`) -> record the device package configuration for each build.
6. There is no binary reproducibility check for the kernel (only the reproducibility of source assembly has been verified).
7. At hakios-xnu-kernel HEAD, `tools/components.py check` fails because of a dangling reference to `mu-silicium` (a real repository inconsistency).

## 7. Division of roles

- **WSL**: all builds, QEMU, image analysis (mkbootimg/avbtool/dtc).
- **Windows**: adb/fastboot (platform-tools), Ghidra, mtkclient (optional). Artifacts are copied to `/mnt/c/...` and handled from Windows.

## Builds that use the Mac (added 2026-11-28)

- The user has a Mac. Use it **only for steps that can be done only on macOS**.
  - The arm64e (iPadOS 26 / 27) kernel: Apple clang from Xcode 26.6
  - Decrypting the AEA-encrypted OS image
  - Creating and extending the Data seed
- Hand-over is via the NAS: `X:\<share>\lenovo xiaoxin pad pro\hakios-mac\`
  - `scripts/`: `setup.sh` (once only), `build.sh <device> <steps...>`, `README.md`
  - `device/`: device configuration prepared on the WSL side. Currently `tb375fc-27` (a copy of billyham07's configuration for iPadOS 27)
  - `inputs/`: inputs such as the DTB
  - `out/<date-time>-<device>/`: Mac output (with `SHA256SUMS` and `build.log`)
- The original of the scripts is [scripts/mac/](../scripts/mac/) in this project. When you fix them, copy them to the NAS as well.
- The Mac does not touch the tablet either. Output containing Apple's proprietary files is kept only on the NAS and locally.
