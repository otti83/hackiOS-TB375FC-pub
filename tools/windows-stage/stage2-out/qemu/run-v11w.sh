#!/bin/bash
# v11w QEMU (UniXNU-Build, after mk-v11w.sh): a QEMU-only ADT copy of the raw v11w payload, then the v11w menu with a short
# STOP for entry w (idle) and entry n, each at EL1 under the EL2 shim (PSCI over SMC) with the v10 QEMU FD.
# Expect: w shows "FIRST WFI", "K-idle: first WFI returned", "idle:" lines, launchd, heartbeat, STOP, QEMU RESET.
set -uo pipefail
S=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/qemu
RAW=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/payload/payload.img
QFD=/root/stage2b/work-qemu-v10db/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd
export MTOOLS_SKIP_CHECK=1
SRC=$RAW DST=/root/stage2/v11w-qemu-base.img bash $S/72-qemu-payload.sh > $S/v11w-qemu-base.log 2>&1 || { echo "72 failed"; tail $S/v11w-qemu-base.log; exit 1; }
for d in w n; do
	img=/root/stage2/v11w-qemu-stop-$d.img
	cp /root/stage2/v11w-qemu-base.img $img
	DEFAULT=$d STOP=40 HOLD=5 bash /root/stage2/device-tb375fc-17/scripts/v11w-menu.sh $img > /dev/null
	PL=$img OUT=$S/v11w-stop-$d LIMIT=200 SNAP=40 EL2=1 QFD=$QFD bash $S/71-qemu-xnu.sh > $S/v11w-stop-$d.log 2>&1
	echo "== v11w stop ($d): $(grep -E 'QEMU RESET|NO QEMU RESET' $S/v11w-stop-$d.log | tail -1)"
	grep -a -E 'K-entry|K1 kernel entry|FIRST WFI|K-idle|idle: wfi|HAKIOS-INIT: /sbin|STOP:|reset: PSCI' $S/v11w-stop-$d.log | head -14
done
