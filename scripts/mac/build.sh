#!/bin/bash
# HakiOS/UniXNU build on the Mac (only for macOS-only steps; see README.md). Touches no device.
#   ./build.sh <device-folder-on-NAS> <step...>     steps: kernel payload userdata prelink package firmware
# The device folder is ../device/<name> on the NAS (prepared on the WSL side). Output: ../out/<timestamp>/.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
NAS="$(cd "$HERE/.." && pwd)"
WORK="${HAKIOS_MAC_WORK:-$HOME/hakios-mac-work}"
NAME="${1:?Specify the device folder name (e.g. tb375fc-27)}"; shift
[ $# -gt 0 ] || { echo "Specify a step (e.g. kernel)"; exit 1; }
DEV="$NAS/device/$NAME"
[ -f "$DEV/board.toml" ] || { echo "$DEV/board.toml is missing (prepare it on the WSL side)"; exit 1; }
FW="$WORK/UniXNU"
[ -x "$FW/unixnu" ] || { echo "Run ./setup.sh first"; exit 1; }

STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="$NAS/out/$STAMP-$NAME"
mkdir -p "$OUT"
exec > >(tee "$OUT/build.log") 2>&1
echo "== $STAMP device=$NAME steps=$* framework=$(git -C "$FW" rev-parse HEAD) xcode=$(xcodebuild -version | head -1)"

# Work on a local copy of the device folder (the NAS is slow and the framework writes into it).
LDEV="$WORK/device-$NAME"
rm -rf "$LDEV"; cp -R "$DEV" "$LDEV"

# A device folder may ask for framework patches (e.g. prepare-xnu-source.patch of the TB375FC arm64e port).
if [ -d "$LDEV/patches/framework" ]; then
  git -C "$FW" checkout --quiet -- .
  for p in "$LDEV"/patches/framework/*.patch; do
    [ -e "$p" ] || continue
    echo "== framework patch $(basename "$p")"; git -C "$FW" apply "$p"
  done
fi

cd "$FW"
export UNIXNU_DEVICE="$LDEV"
DEFCONFIG="${DEFCONFIG:-$(cd "$LDEV/configs" && ls *_defconfig | head -1)}"
echo "== defconfig $DEFCONFIG"
./unixnu defconfig "$DEFCONFIG" -D "$LDEV"
# Optional local inputs (DTB etc.) come from the device folder's unixnu.local.toml, if present.
[ -f "$LDEV/unixnu.local.toml" ] && cp "$LDEV/unixnu.local.toml" "$FW/unixnu.local.toml"
echo "== build $*"
./unixnu build "$@"

echo "== collect"
# The framework's output tree: out/<device>/<os_profile>/<config>/...
SRC="$(ls -dt "$FW"/out/*/*/* 2>/dev/null | head -1)"
[ -n "$SRC" ] || { echo "Output not found"; exit 1; }
for d in kernel package boot payload userdata logs; do
  [ -d "$SRC/$d" ] && cp -R "$SRC/$d" "$OUT/"
done
( cd "$OUT" && find . -type f ! -name SHA256SUMS ! -name build.log -print0 | xargs -0 shasum -a 256 > SHA256SUMS )
echo "Done: $OUT"
echo "Tell the agent this folder name: $(basename "$OUT")"
