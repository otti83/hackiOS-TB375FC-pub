#!/usr/bin/env bash
# Stage 2b device candidate, run in Ubuntu-24.04 (loader repo, branch mt6897-uefi, the stage-2b change).
# The same commands as scripts/wsl/build-images.sh "uefi-payload"; output into stage2b-out. Nothing here
# talks to the device. The output contains the Apple-derived payload: it stays in stage2b-out.
set -euo pipefail
REPO=~/hakios/xnu-kernel-mtk-helio
D=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out
STOCK=/mnt/c/Users/<user>/Desktop/HakiOS/tools-local/boot_a-stock.bin
FD=$D/SILICIUM_UEFI-2b-alpha.fd
PL=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/payload/payload.img
export HAKIOS_BOARD=tb375fc
mkdir -p "$D/logs"
exec > >(tee "$D/logs/60-candidate.log") 2>&1
cd "$REPO"
echo "== repo: $(git rev-parse --abbrev-ref HEAD) $(git rev-parse HEAD)"; git status --short
[ "$(git rev-parse --abbrev-ref HEAD)" = mt6897-uefi ]
echo "== stock: $(sha256sum "$STOCK" | cut -c1-64)"
echo "== FD: $(sha256sum "$FD" | cut -c1-64)"
echo "== payload: $(sha256sum "$PL" | cut -c1-64)"
bash loader/build.sh 2>&1 | tail -1
cp build/loader/mtkloader.bin "$D/mtkloader-payload.bin"
cp build/boards/tb375fc/hakios_platform.h "$D/hakios_platform-tb375fc.h"
echo "== loader: $(sha256sum "$D/mtkloader-payload.bin" | cut -c1-64)"
python3 loader/chainboot.py "$STOCK" build/loader/mtkloader.bin "$D/loader-payload-boot_a.img" --uefi "$FD" --uefi-payload "$PL"
python3 loader/avbfooter.py "$STOCK" "$D/loader-payload-boot_a.img" "$D/loader-payload-boot_a-full.bin"
python3 -I "$D/verify_candidate.py" "$D/loader-payload-boot_a-full.bin" "$D/loader-payload-boot_a.img" "$STOCK" \
        "$FD" "$D/mtkloader-payload.bin" "$D/hakios_platform-tb375fc.h" "$PL" > "$D/verify_candidate.txt" || true
echo "== verify: $(tail -1 "$D/verify_candidate.txt")"; grep -E '^FAIL|^INFO' "$D/verify_candidate.txt" || true
git status --short
