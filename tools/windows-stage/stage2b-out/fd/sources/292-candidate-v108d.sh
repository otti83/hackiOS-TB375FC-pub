#!/usr/bin/env bash
# v60: the v61 payload (persistent pins) on the v21 FD. Was v58: the v21 FD + the v58 payload (prime behind hperf bit 2, request/restore gate, ring markers). Was v53c: the v21 FD + the v58 payload (reviewer v53b review fixes). Was v53b: the v21 FD + the v58 payload (reviewer v53 review fixes, hperf=3). Was v53: the v21 FD + the v53 payload (K-perf CPU/DRAM frequency, hperf=15). Was v52: the v21 FD + the v52 payload (double buffer + OVL flip, sheng-fb-flip=1; new plug-in FLIP_DEST). Was v51: the v21 FD + the v51 payload (GPU hand-off presenter, sheng-fb-gpu=1 default m8g). Was v50: the v21 FD + the v50 payload (read-only K-m4u diagnostics; default m8g). Was v49: the v21 FD + the v49 payload (read-only K-scan scanout diagnostics; default m8g). Was v48: the v21 FD + the v48 payload (refresh published at 60 Hz; m8v 120 Hz). Was v47: the v21 FD + the v47 payload (default m8g at 820 MHz, K-fc2; m8f removed). Was v46: the v21 FD + the v46 payload (single-thread fast copy m8f, not default; default m8g 300 s). Was v45: the v21 FD + the v45 payload (touch SPI wait htwait, menu default m8g 300 s). Was v44: the v21 FD + the v44 payload (timer counters only, m8f removed, m8g 300 s, m8t). Was v43: the v21 FD (unchanged) + the v43 payload (kernel gen43, GopFramebuffer v43, K-tmr per core; menu as v42: default m8g). Was v42: the v21 FD (unchanged) + the v42 payload (board GopFramebuffer gopfb-fastcopy, ArmCpu timer diagnostics; menu default m8g, m8f, m8). Was v41: the v21 FD (unchanged) + the v41 payload (ArmCpu asm fixes A-D, K-xc idle snapshot, display v41; menu m8 + m8g). Was v40 (K-xc fix: sequence lock, signed compares, double reads; display diag by swap generation; K-dtr in time order). Was v39 (kernel gen39.py: CNTVCT timing + K-xc, package K-disp2 frame pacing; menu: default m8 = 8 CPUs, m7 = 7, m8full = 8, s8). Loader unchanged.
# Stage 2 v10 device candidate: the v4 loader (99f1bc4, unchanged), the v10 FD (v9 hand-off fix + DarwinBoot TOPRGU arm) and the v10 payload
# (every end returns to Android: hk_exit + PSCI; see notes/unixnu-analysis/stage2-v10-build.md). Ubuntu-24.04. Same commands
# as 62-candidate-v4.sh; only the payload and the output names differ. Nothing here talks to the device.
# The output contains the Apple-derived payload: it stays in stage2b-out.
set -euo pipefail
REPO=~/hakios/xnu-kernel-mtk-helio
D=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out
STOCK=/mnt/c/Users/<user>/Desktop/HakiOS/tools-local/boot_a-stock.bin
FD=/mnt/c/Users/<user>/Desktop/HakiOS/artifacts/fd/SILICIUM_UEFI-v21.fd
export EXPECT_FD_SHA256=$(sha256sum "$FD" | cut -c1-64)   # v22: a new FD (the review brief pins it)
PL=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/payload-v108d/payload.img
export HAKIOS_BOARD=tb375fc
mkdir -p "$D/logs"
exec > >(tee "$D/logs/292-candidate-v108dc.log") 2>&1
cd "$REPO"
echo "== repo: $(git rev-parse --abbrev-ref HEAD) $(git rev-parse HEAD)"; git status --short
[ "$(git rev-parse --abbrev-ref HEAD)" = mt6897-uefi ]
[ "$(git rev-parse --short=7 HEAD)" = 99f1bc4 ]
echo "== stock: $(sha256sum "$STOCK" | cut -c1-64)"
echo "== FD: $(sha256sum "$FD" | cut -c1-64)"
echo "== payload: $(sha256sum "$PL" | cut -c1-64)"
bash loader/build.sh 2>&1 | tail -1
cp build/loader/mtkloader.bin "$D/mtkloader-payload-v108d.bin"
cp build/boards/tb375fc/hakios_platform.h "$D/hakios_platform-tb375fc.h"
echo "== loader: $(sha256sum "$D/mtkloader-payload-v108d.bin" | cut -c1-64) (v4: a9f7e4cd...)"
python3 loader/chainboot.py "$STOCK" build/loader/mtkloader.bin "$D/loader-payload-boot_a-v108d.img" --uefi "$FD" --uefi-trim --uefi-payload "$PL" --uefi-payload-codec lzma
python3 loader/avbfooter.py "$STOCK" "$D/loader-payload-boot_a-v108d.img" "$D/loader-payload-boot_a-full-v108d.bin"
python3 -I "$D/verify_candidate.py" "$D/loader-payload-boot_a-full-v108d.bin" "$D/loader-payload-boot_a-v108d.img" "$STOCK" \
        "$FD" "$D/mtkloader-payload-v108d.bin" "$D/hakios_platform-tb375fc.h" "$PL" > "$D/verify_candidate-v108d.txt" || true
echo "== verify: $(tail -1 "$D/verify_candidate-v108d.txt")"; grep -E '^FAIL|^INFO' "$D/verify_candidate-v108d.txt" || true
python3 - "$D/loader-payload-boot_a-v108d.img" <<'EOF'
import gzip, struct, sys
b = open(sys.argv[1], 'rb').read()
ks = struct.unpack_from('<I', b, 8)[0]
n = len(gzip.decompress(b[4096:4096 + ks]))
print(f'== inflated kernel field: {n} bytes (limit: the proven 54,231,360; v4 42,518,224) -> {"OK" if n < 54231360 else "TOO LARGE"}')
EOF
sha256sum "$D/loader-payload-boot_a-full-v108d.bin" "$D/loader-payload-boot_a-v108d.img" "$D/mtkloader-payload-v108d.bin"
git status --short
