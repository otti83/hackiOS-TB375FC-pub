#!/usr/bin/env bash
# HakiOS MT6897 port — WSL2 Ubuntu 24.04 host setup.
# Run INSIDE Ubuntu (not under /mnt/c):  bash /mnt/c/Users/<user>/Desktop/HakiOS/scripts/wsl/setup-ubuntu.sh
#
# What it does (nothing touches a phone, adb, fastboot or USB):
#   1. apt packages for the loader, XNU host tools, QEMU and Android image tooling
#   2. git settings that keep line endings intact
#   3. clones into ~/hakios (ext4): xnu-kernel-mtk-helio, hakios-xnu-kernel, AOSP mkbootimg + avb
#   4. a Python venv with the pure-Python FDT / ELF / Mach-O helpers
#   5. the checks that need no phone: make check + kernel/verify.sh (mtk-helio)
# What it does NOT do: install theos, download Apple SDKs or IPSWs (your licence decision; see docs/BUILD_ENVIRONMENT.md).
set -euo pipefail

WORK="${HAKIOS_WORK:-$HOME/hakios}"
case "$WORK" in /mnt/*) echo "Refusing: keep the work tree on ext4, not $WORK" >&2; exit 1;; esac

# SKIP_APT=1: packages were already installed (e.g. as root with `wsl -u root`).
SUDO=sudo; [ "$(id -u)" = 0 ] && SUDO=
if [ -z "${SKIP_APT:-}" ]; then
echo "== 1. apt packages"
$SUDO apt-get update
$SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y \
  build-essential git curl ca-certificates python3 python3-venv python3-pip perl xz-utils unzip \
  flex bison m4 autoconf automake libtool gawk clang lld llvm shellcheck file \
  zlib1g-dev libssl-dev uuid-dev gcc-aarch64-linux-gnu \
  qemu-user qemu-system-arm qemu-efi-aarch64 \
  7zip lz4 device-tree-compiler android-sdk-libsparse-utils meson ninja-build tcsh
# clang 19+ is needed by hakios-xnu-kernel (xnu-12377). Try clang-20; it is optional for mtk-helio.
if $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y clang-20 lld-20 llvm-20; then
  echo "clang-20 installed"
else
  echo "WARNING: clang-20 not available; hakios-xnu-kernel's LLVM path needs clang 19+." >&2
fi
[ -n "${APT_ONLY:-}" ] && exit 0
fi

echo "== 2. git settings"
git config --global core.autocrlf input
git config --global core.symlinks true

echo "== 3. clones into $WORK"
mkdir -p "$WORK"
cd "$WORK"
clone() { [ -d "$2/.git" ] && { echo "exists: $2"; return; }; git clone "$1" "$2"; }
clone https://github.com/oosexgang/xnu-kernel-mtk-helio.git xnu-kernel-mtk-helio
clone https://github.com/oosexgang/hakios-xnu-kernel.git hakios-xnu-kernel
clone https://android.googlesource.com/platform/system/tools/mkbootimg aosp-mkbootimg
clone https://android.googlesource.com/platform/external/avb aosp-avb
git -C xnu-kernel-mtk-helio fetch origin devices ios27 || true

echo "== 4. Python venv ($WORK/.venv)"
python3 -m venv "$WORK/.venv"
"$WORK/.venv/bin/pip" install --upgrade pip
"$WORK/.venv/bin/pip" install fdt extract-dtb pyelftools macholib

echo "== 5. host checks (no phone)"
cd "$WORK/xnu-kernel-mtk-helio"
make check 2>&1 | tee "$WORK/make-check.log" || echo "make check FAILED (see log)" >&2
kernel/verify.sh 2>&1 | tee "$WORK/verify.log" || echo "verify.sh FAILED (see log)" >&2
cd "$WORK/hakios-xnu-kernel"
[ -x scripts/setup-ubuntu.sh ] && scripts/setup-ubuntu.sh --check 2>&1 | tee "$WORK/hxk-setup-check.log" || true

echo
echo "Done. Versions:"
clang --version | head -1
ld.lld --version | head -1
qemu-system-aarch64 --version | head -1
7zz i 2>/dev/null | head -2 | tail -1 || true
dtc --version
echo "Logs: $WORK/make-check.log $WORK/verify.log $WORK/hxk-setup-check.log"
