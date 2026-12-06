#!/usr/bin/env bash
# Stage 1c device candidate, run in Ubuntu-24.04 (branch mt6897-uefi of the loader repo).
# Same commands as scripts/wsl/build-images.sh "uefi", but with the logging FD and the output in
# stage1c-out instead of ~/hakios/device-images (so the stage-1b images there stay untouched).
# Nothing here talks to the device.
set -euo pipefail
REPO=~/hakios/xnu-kernel-mtk-helio
D=/mnt/c/Users/<user>/Desktop/HakiOS/stage1c-out
STOCK=/mnt/c/Users/<user>/Desktop/HakiOS/tools-local/boot_a-stock.bin
FD=$D/SILICIUM_UEFI-log.fd
export HAKIOS_BOARD=tb375fc
mkdir -p "$D/logs"
exec > >(tee "$D/logs/30-candidate.log") 2>&1
cd "$REPO"
echo "== repo: $(git rev-parse --abbrev-ref HEAD) $(git rev-parse HEAD)"; git status --short
[ "$(git rev-parse --abbrev-ref HEAD)" = mt6897-uefi ]
echo "== stock: $(sha256sum "$STOCK" | cut -c1-64) (= ~/hakios/device-backup/full/boot_a.bin: $(sha256sum ~/hakios/device-backup/full/boot_a.bin | cut -c1-64))"
bash loader/build.sh | tail -1
cp build/loader/mtkloader.bin "$D/mtkloader-uefi.bin"
cp build/boards/tb375fc/hakios_platform.h "$D/hakios_platform-tb375fc.h"
echo "== loader vs stage1b: $(sha256sum "$D/mtkloader-uefi.bin" | cut -c1-64) / $(grep mtkloader-uefi.bin /mnt/c/Users/<user>/Desktop/HakiOS/stage1b-out/SHA256SUMS | cut -c1-64)"
python3 loader/chainboot.py "$STOCK" build/loader/mtkloader.bin "$D/loader-uefi-log-boot_a.img" --uefi "$FD"
python3 loader/avbfooter.py "$STOCK" "$D/loader-uefi-log-boot_a.img" "$D/loader-uefi-log-boot_a-full.bin"
python3 -I "$D/verify_candidate.py" "$D/loader-uefi-log-boot_a-full.bin" "$D/loader-uefi-log-boot_a.img" "$STOCK" \
        "$FD" "$D/mtkloader-uefi.bin" "$D/hakios_platform-tb375fc.h" | tee "$D/verify_candidate.txt"
git -C "$REPO" status --short
