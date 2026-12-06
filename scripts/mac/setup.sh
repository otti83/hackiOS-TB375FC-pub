#!/bin/bash
# One-time Mac setup for HakiOS/UniXNU builds that need macOS (see README.md). Touches no device.
set -euo pipefail
UNIXNU_REV="${UNIXNU_REV:-5dc00d201496a1e7a72d1f5db23f041eb94ace1c}"   # framework revision used on the WSL side
WORK="${HAKIOS_MAC_WORK:-$HOME/hakios-mac-work}"

echo "== Xcode"
xcode-select -p >/dev/null || { echo "Xcode not found. Install it from the App Store, then run this again."; exit 1; }
XV=$(xcodebuild -version | awk 'NR==1{print $2}')
echo "Xcode $XV"
case "$XV" in 26.[6-9]*|2[7-9].*) ;; *) echo "Note: Xcode 26.6 or later is recommended (needed for the arm64e kernel). You have $XV.";; esac
xcrun --sdk iphoneos --show-sdk-path

echo "== Homebrew tools"
command -v brew >/dev/null || { echo "Homebrew is missing: install it by following https://brew.sh."; exit 1; }
brew install python@3.12 cmake ninja unifdef llvm mtools dtc lzfse coreutils

echo "== UniXNU ($UNIXNU_REV)"
mkdir -p "$WORK"
if [ ! -d "$WORK/UniXNU/.git" ]; then
  git clone https://github.com/UniXNU/UniXNU "$WORK/UniXNU"
fi
git -C "$WORK/UniXNU" fetch --quiet origin
git -C "$WORK/UniXNU" checkout --quiet "$UNIXNU_REV"
git -C "$WORK/UniXNU" submodule update --init --recursive --quiet
echo "Ready: $WORK"
