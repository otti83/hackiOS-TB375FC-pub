#!/bin/bash
# Preparation for HakiOS GPU stage 4: export Xcode's iPhoneOS SDK to the NAS (to cross-build Mesa PanVK for iOS on WSL).
# Does not touch the device. The SDK consists of Apple's files, so it is placed only in the NAS's out/ and in a private folder on WSL, and is never published.
#   bash ./ios-sdk-export.sh
# Output: out/<timestamp>-ios-sdk/iPhoneOS.sdk.tar.gz, SHA256SUMS, build.log on the NAS
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
NAS="$(cd "$HERE/.." && pwd)"
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="$NAS/out/$STAMP-ios-sdk"
mkdir -p "$OUT"
exec > >(tee "$OUT/build.log") 2>&1
trap 'echo "FAILED (log: $OUT/build.log)"' ERR
SDK="$(xcrun --sdk iphoneos --show-sdk-path)"
SDK="$(cd "$SDK" && pwd -P)"   # iPhoneOS.sdk is a symlink to iPhoneOS<ver>.sdk: archive the real directory
VER="$(xcrun --sdk iphoneos --show-sdk-version)"
ls -ld "$(xcrun --sdk iphoneos --show-sdk-path)"; echo "== $STAMP SDK $SDK (version $VER), Xcode $(xcodebuild -version | head -1)"
[ -d "$SDK/usr/include" ] || { echo "iPhoneOS SDK not found"; exit 1; }
WORK="${HAKIOS_MAC_WORK:-$HOME/hakios-mac-work}"; mkdir -p "$WORK"
# Writing directly to the NAS is slow, so archive locally first and then copy. Symbolic links are kept as they are.
tar -C "$(dirname "$SDK")" -czf "$WORK/iPhoneOS.sdk.tar.gz" "$(basename "$SDK")"
cp "$WORK/iPhoneOS.sdk.tar.gz" "$OUT/"
echo "$VER" > "$OUT/SDK_VERSION"
SZ=$(stat -f %z "$OUT/iPhoneOS.sdk.tar.gz"); echo "== tar size $SZ bytes"
[ "$SZ" -gt 20000000 ] || { echo "tar is too small ($SZ bytes): the SDK is not in it"; exit 1; }
( cd "$OUT" && shasum -a 256 iPhoneOS.sdk.tar.gz > SHA256SUMS )
ls -la "$OUT"
echo "Done: $OUT"
echo "Tell the agent this folder name: $(basename "$OUT")"
