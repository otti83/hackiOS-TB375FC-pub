#!/bin/bash
# Run on the build machine. Prepares the metal2vulkan source tree used for the bridge library: the pinned 720ef1ce + all patches from upstream AdrenoMetal/bridge/patches (0001-0037, in the same order as upstream
# scripts/build-adreno-metal-bridge.py) + one change specific to this board (pool block limit 8 MiB, see below).
#   Usage: ./apply.sh [directory]   default $M2V (git clone --shared the original tree, then checkout 720ef1ce)
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$HERE/../../env.sh"
DIR="${1:-${M2V:?set M2V in .env or pass the directory}}"
UP="${UP:-${UNIXNU:?set UNIXNU in .env}/drivers/AdrenoMetal}"
REV="${REV:-d6ca655}"           # AdrenoMetal commit (upstream branch feat/ipados27-gpu-parity, 2026-10-29)
cd "$DIR"
[ "$(git rev-parse --short=8 HEAD)" = 720ef1ce ] || { echo "error: $DIR is not at 720ef1ce" >&2; exit 1; }
git checkout -q . && git clean -fdq
for f in $(git -C "$UP" ls-tree --name-only "$REV" bridge/patches/ | sort); do
	git -C "$UP" show "$REV:$f" | git apply - || { echo "error: $f does not apply" >&2; exit 1; }
done
/usr/bin/python3 - <<'PYEOF'
p = 'crates/metal2vulkan-runtime/src/memory.rs'
s = open(p).read()
old = "/// The size of a pooled block, at most the device's `maxMemoryAllocationSize`.\npub(super) const BLOCK_BYTES: u64 = 64 << 20;"
new = """/// The size of a pooled block, at most the device's `maxMemoryAllocationSize`.
///
/// EVB10 (Mali-G610 under UniXNU): 8 MiB, not 64. The kernel driver makes every allocation of a client of
/// physically contiguous, zeroed memory and maps it into the process, and a process lives under a memory limit
/// (200 MB for a lock screen poster): a poster extension's few textures took 331 to 550 MB of 64 MiB blocks
/// and was killed for it (jetsam), and each block cost 70 ms to make. Pools still start at FIRST_BLOCK_BYTES."""
new += "\npub(super) const BLOCK_BYTES: u64 = 8 << 20;"
assert old in s
open(p, 'w').write(s.replace(old, new, 1))
PYEOF
# Patches specific to this board (files starting from 0100- in this directory, in file name order):
#   0100  YCbCr two-plane texture: skip the conversion when the plane bytes have not changed (ycbcr_memo.rs; only effective with M2V_YCBCR_MEMO=N, N = number of 64-byte blocks per sample)
#   0101  Linear sampling of YCbCr two-plane textures: with M2V_YCBCR_FILTER=device, sample the converted shadow image with the device's own filter instead of emulating Metal's filter bit by bit in the fragment shader
#         (bind/plan/slots.rs; about 570 instructions per sample, and a full-screen wallpaper pass on the board at 750 MHz drops from 22.5 ms to 7.9 ms; default unchanged)
for f in "$HERE"/0*.patch; do
	[ -f "$f" ] || continue
	git apply "$f" || { echo "error: $f does not apply" >&2; exit 1; }
done
echo "== $(git diff --stat | tail -1)"
