#!/bin/bash
# v11 QEMU (UniXNU-Build, after mk-v11.sh): a QEMU-only ADT copy of the raw v11 payload, then the menu with a short
# STOP for entry n (default) and entry b, each run at EL1 under the EL2 shim (PSCI over SMC, as on the device) with the
# v10 QEMU FD. Expect "== QEMU RESET (PSCI SYSTEM_RESET)" in both (QEMU drops TOPRGU writes, so B also ends by STOP).
set -uo pipefail
S=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/qemu
RAW=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/payload/payload.img
QFD=/root/stage2b/work-qemu-v10db/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd
export MTOOLS_SKIP_CHECK=1
SRC=$RAW DST=/root/stage2/v11-qemu-base.img bash $S/72-qemu-payload.sh > $S/v11-qemu-base.log 2>&1 || { echo "72 failed"; tail $S/v11-qemu-base.log; exit 1; }
for d in n b; do
	img=/root/stage2/v11-qemu-stop-$d.img
	cp /root/stage2/v11-qemu-base.img $img
	DEFAULT=$d STOP=20 HOLD=5 bash /root/stage2/device-tb375fc-17/scripts/v11-menu.sh $img > /dev/null
	PL=$img OUT=$S/v11-stop-$d LIMIT=150 SNAP=30 EL2=1 QFD=$QFD bash $S/71-qemu-xnu.sh > $S/v11-stop-$d.log 2>&1
	echo "== v11 stop ($d): $(grep -E 'QEMU RESET|NO QEMU RESET' $S/v11-stop-$d.log | tail -1)"
	grep -E 'K1 kernel entry|B: hakios-wdt=0|STOP:|reset: PSCI|PSCI SYSTEM_RESET returned' $S/v11-stop-$d.log | head -8
done
