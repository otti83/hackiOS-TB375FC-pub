#!/usr/bin/env bash
# Phase 1: reproduce the xnu-kernel-mtk-helio kernel build (reference phone x6826b) on WSL2 Ubuntu.
# Run as the normal user inside Ubuntu:  bash /mnt/c/Users/<user>/Desktop/HakiOS/scripts/wsl/build-xnu.sh
# Needs setup-ubuntu.sh first. Fetches theos (+ its Linux iOS toolchain) and iPhoneOS16.5.sdk.
# Apple SDK contents stay in ~/theos and are never copied into the project.
set -euo pipefail
WORK="${HAKIOS_WORK:-$HOME/hakios}"
export THEOS="${THEOS:-$HOME/theos}"
REPO="$WORK/xnu-kernel-mtk-helio"
LOG="$WORK/build-xnu.log"
exec > >(tee -a "$LOG") 2>&1
echo "== $(date -Is) build-xnu.sh"

echo "== 1. theos"
if [ ! -d "$THEOS/.git" ]; then
  git clone --depth 1 --recursive https://github.com/theos/theos.git "$THEOS"
fi
echo "theos $(git -C "$THEOS" rev-parse HEAD)"

echo "== 2. theos Linux iOS toolchain (cctools ld64, ldid)"
if [ ! -x "$THEOS/toolchain/linux/iphone/bin/ld" ]; then
  mkdir -p "$THEOS/toolchain"
  url="https://github.com/L1ghtmann/llvm-project/releases/latest/download/iOSToolchain-$(uname -m).tar.xz"
  echo "downloading $url"
  curl -fL --retry 3 -o "$WORK/iOSToolchain.tar.xz" "$url"
  sha256sum "$WORK/iOSToolchain.tar.xz"
  tar -xJf "$WORK/iOSToolchain.tar.xz" -C "$THEOS/toolchain/"
  rm -f "$WORK/iOSToolchain.tar.xz"
fi
"$THEOS/toolchain/linux/iphone/bin/ld" -v 2>&1 | head -2 || true

echo "== 3. iPhoneOS16.5.sdk"
if [ ! -d "$THEOS/sdks/iPhoneOS16.5.sdk/usr/include" ]; then
  rm -rf "$WORK/theos-sdks"
  git clone --depth 1 --filter=blob:none --sparse https://github.com/theos/sdks.git "$WORK/theos-sdks"
  git -C "$WORK/theos-sdks" sparse-checkout set iPhoneOS16.5.sdk
  echo "theos/sdks $(git -C "$WORK/theos-sdks" rev-parse HEAD)"
  mkdir -p "$THEOS/sdks"
  rm -rf "$THEOS/sdks/iPhoneOS16.5.sdk"
  mv "$WORK/theos-sdks/iPhoneOS16.5.sdk" "$THEOS/sdks/"
fi

echo "== 4. reference device package (x6826b)"
cd "$REPO"
[ -d devices/x6826b ] || python3 tools/device.py add x6826b

echo "== 5. assemble, deps, build"
[ -d "$WORK/xnu-8796-hakios/.git" ] || kernel/assemble.sh "$WORK/xnu-8796-hakios"
export XNU_SRC="$WORK/xnu-8796-hakios"
JOBS=4 kernel/deps/setup.sh
start=$(date +%s)
kernel/build.sh -j4 -k || echo "build.sh exit $? (code 2 from the lldbmacros step is expected)"
echo "build took $(( $(date +%s) - start )) s"

K="$XNU_SRC/BUILD/obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837"
if [ -f "$K" ]; then
  echo "== RESULT: kernel built"
  ls -l "$K"; file "$K"; sha256sum "$K"
else
  echo "== RESULT: no kernel at $K" ; exit 1
fi
