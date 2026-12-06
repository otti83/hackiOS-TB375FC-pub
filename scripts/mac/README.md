# Building on a Mac (only the steps that require macOS)

Regular builds are done in WSL. The Mac is used only for steps that can be done only on macOS.

- The arm64e kernel (iPadOS 26 / 27). It needs the real Apple clang (Xcode 26.6).
- Decrypting the iPadOS 27 OS image (AEA encryption) (`/usr/bin/aea`)
- Creating and extending the Data seed, and `--skip-setup` (`hdiutil` / `diskutil`)

The NAS is used for hand-over: `X:\<share>\lenovo xiaoxin pad pro\hakios-mac\` (on the Mac, open `smb://<nas-ip>/<nas-share>`, then `<share>/lenovo xiaoxin pad pro/hakios-mac`).

| In the NAS | Contents |
|---|---|
| `scripts/` | A copy of this folder (`setup.sh`, `build.sh`) |
| `device/` | Device configuration (prepared on the WSL side and placed here) |
| `inputs/` | Required inputs (UEFI DTB and so on. The framework fetches the Apple files itself) |
| `out/<date-time>/` | Output from the Mac, with `SHA256SUMS`. The WSL side imports from here |

## First time only: setup

Run this in a terminal.

```sh
cd "/Volumes/<nas-share>/<share>/lenovo xiaoxin pad pro/hakios-mac/scripts"
bash ./setup.sh
```

`setup.sh` does the following.
- Checks Xcode and its version (26.6 or later)
- Installs the tools needed for the build with Homebrew (python3, cmake, ninja, unifdef, llvm, mtools, dtc)
- Prepares UniXNU at a pinned revision in the working folder `~/hakios-mac-work`

## Build

```sh
cd "/Volumes/<nas-share>/<share>/lenovo xiaoxin pad pro/hakios-mac/scripts"
bash ./build.sh <device-folder-name> <steps...>
```

Examples:
- `bash ./build.sh tb375fc-27 kernel`: build the iPadOS 27 (arm64e) kernel
- `bash ./build.sh tb375fc-17 kernel payload`: build the iPadOS 17 kernel and payload

The output is placed in `out/<date-time>/` on the NAS with `SHA256SUMS` and `build.log`. When it finishes, tell the agent the name of that date-time folder.

## Rules

- These scripts never touch the tablet (they do not write to it either).
- Keep output that contains Apple's proprietary files only on the NAS and locally. Do not publish or push it.
- The scripts are prepared on the WSL side and placed on the NAS for use. If you change them on the Mac, tell the agent.
