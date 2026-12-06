#!/usr/bin/env bash
# Stage 2b v8 device candidate: the v4 loader (99f1bc4, unchanged) with the stage-2 v8 payload
# (confirmation run: menu A wfi=1 / B hakios-wdt=0 / C PSCI reset, see notes/unixnu-analysis/stage2-v8-plan.md). VAR= (default A), VAR=b (default B) or VAR=c (default C). Ubuntu-24.04. Same commands
# as 62-candidate-v4.sh; only the payload and the output names differ. Nothing here talks to the device.
# The output contains the Apple-derived payload: it stays in stage2b-out.
set -euo pipefail
REPO=~/hakios/xnu-kernel-mtk-helio
D=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out
STOCK=/mnt/c/Users/<user>/Desktop/HakiOS/tools-local/boot_a-stock.bin
FD=$D/SILICIUM_UEFI-2b-alpha.fd
VAR=${VAR:-}
if [ "$VAR" = b ] || [ "$VAR" = c ]; then PL=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/payload-v8/payload-${VAR}default.img; else PL=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/payload-v8/payload.img; fi
export HAKIOS_BOARD=tb375fc
mkdir -p "$D/logs"
exec > >(tee "$D/logs/69-candidate-v8$VAR.log") 2>&1
cd "$REPO"
echo "== repo: $(git rev-parse --abbrev-ref HEAD) $(git rev-parse HEAD)"; git status --short
[ "$(git rev-parse --abbrev-ref HEAD)" = mt6897-uefi ]
[ "$(git rev-parse --short=7 HEAD)" = 99f1bc4 ]
echo "== stock: $(sha256sum "$STOCK" | cut -c1-64)"
echo "== FD: $(sha256sum "$FD" | cut -c1-64)"
echo "== payload: $(sha256sum "$PL" | cut -c1-64)"
bash loader/build.sh 2>&1 | tail -1
cp build/loader/mtkloader.bin "$D/mtkloader-payload-v8$VAR.bin"
cp build/boards/tb375fc/hakios_platform.h "$D/hakios_platform-tb375fc.h"
echo "== loader: $(sha256sum "$D/mtkloader-payload-v8$VAR.bin" | cut -c1-64) (v4: a9f7e4cd...)"
python3 loader/chainboot.py "$STOCK" build/loader/mtkloader.bin "$D/loader-payload-boot_a-v8$VAR.img" --uefi "$FD" --uefi-trim --uefi-payload "$PL" --uefi-payload-codec lzma
python3 loader/avbfooter.py "$STOCK" "$D/loader-payload-boot_a-v8$VAR.img" "$D/loader-payload-boot_a-full-v8$VAR.bin"
python3 -I "$D/verify_candidate.py" "$D/loader-payload-boot_a-full-v8$VAR.bin" "$D/loader-payload-boot_a-v8$VAR.img" "$STOCK" \
        "$FD" "$D/mtkloader-payload-v8$VAR.bin" "$D/hakios_platform-tb375fc.h" "$PL" > "$D/verify_candidate-v8$VAR.txt" || true
echo "== verify: $(tail -1 "$D/verify_candidate-v8$VAR.txt")"; grep -E '^FAIL|^INFO' "$D/verify_candidate-v8$VAR.txt" || true
python3 - "$D/loader-payload-boot_a-v8$VAR.img" <<'EOF'
import gzip, struct, sys
b = open(sys.argv[1], 'rb').read()
ks = struct.unpack_from('<I', b, 8)[0]
n = len(gzip.decompress(b[4096:4096 + ks]))
print(f'== inflated kernel field: {n} bytes (limit: the proven 54,231,360; v4 42,518,224) -> {"OK" if n < 54231360 else "TOO LARGE"}')
EOF
sha256sum "$D/loader-payload-boot_a-full-v8$VAR.bin" "$D/loader-payload-boot_a-v8$VAR.img" "$D/mtkloader-payload-v8$VAR.bin"
git status --short
