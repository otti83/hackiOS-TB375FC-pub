#!/bin/bash
# v18d QEMU (UniXNU-Build, after mk-v18d.sh): the v18d menu with a short STOP, at EL1 under the EL2 shim with the v10 QEMU FD:
#   s0: entry o with hakios-ufs=0 (no storage driver: no root ever appears; the boot must end in the stall/stop/panic PSCI reset)
#   o:  entry o with hakios-ufs=7 (virt has no UFSHCI: Mt6897Ufs stops at its first check, no root; must still end in the PSCI reset)
set -uo pipefail
S=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/qemu
RAW=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/payload/payload.img
QFD=/root/stage2b/work-qemu-v10db/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd
export MTOOLS_SKIP_CHECK=1
SRC=$RAW DST=/root/stage2/v18d-qemu-base.img bash $S/72-qemu-payload.sh > $S/v18d-qemu-base.log 2>&1 || { echo "72 failed"; tail $S/v18d-qemu-base.log; exit 1; }
for c in s0; do
	img=/root/stage2/v18d-qemu-$c.img
	cp /root/stage2/v18d-qemu-base.img $img
	case $c in
	s0) DEFAULT=o UFS=0 STOP=40 HOLD=5 bash /root/stage2/device-tb375fc-17/scripts/v18d-menu.sh $img > /dev/null; L=220 ;;
	o)  DEFAULT=o UFS=7 STOP=40 HOLD=5 bash /root/stage2/device-tb375fc-17/scripts/v18d-menu.sh $img > /dev/null; L=220 ;;
	esac
	PL=$img OUT=$S/v18d-$c LIMIT=$L SNAP=40 EL2=1 QFD=$QFD bash $S/71-qemu-xnu.sh > $S/v18d-$c.log 2>&1
	echo "== v18d $c: $(grep -E 'QEMU RESET|NO QEMU RESET' $S/v18d-$c.log | tail -1)"
	grep -a -E 'K-entry|K1 kernel entry|K-idle|K-ufs|K-ufs2|K-ufs4|K-ufs5|K-ufs6|K-ufs7|root device|rootvp|IOFindBSDRoot|Waiting on|owner|idle: wfi|HAKIOS-INIT: /sbin|STOP:|reset: PSCI|panic' $S/v18d-$c.log | head -40
done
