#!/bin/bash
# v15 QEMU (UniXNU-Build, after mk-v15.sh): the v15 menu with a short STOP, at EL1 under the EL2 shim with the v10 QEMU FD:
#   s0: entry s with hakios-ufs=0 (NativeUfs declines; must be unchanged)
#   s4: entry s with hakios-ufs=4 (virt has no UFSHCI at 0x112b0000: Mt6897Ufs must stop at its first check, nothing published,
#       and the boot must still reach STOP and the PSCI reset)
set -uo pipefail
S=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/qemu
RAW=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/payload/payload.img
QFD=/root/stage2b/work-qemu-v10db/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd
export MTOOLS_SKIP_CHECK=1
SRC=$RAW DST=/root/stage2/v15b-qemu-base.img bash $S/72-qemu-payload.sh > $S/v15b-qemu-base.log 2>&1 || { echo "72 failed"; tail $S/v15b-qemu-base.log; exit 1; }
for c in s0 s4; do
	img=/root/stage2/v15b-qemu-$c.img
	cp /root/stage2/v15b-qemu-base.img $img
	case $c in
	s0) DEFAULT=s UFS=0 STOP=40 HOLD=5 bash /root/stage2/device-tb375fc-17/scripts/v15b-menu.sh $img > /dev/null; L=200 ;;
	s4) DEFAULT=s UFS=4 STOP=40 HOLD=5 bash /root/stage2/device-tb375fc-17/scripts/v15b-menu.sh $img > /dev/null; L=200 ;;
	w)  DEFAULT=w HOLD=5 bash /root/stage2/device-tb375fc-17/scripts/v15b-menu.sh $img > /dev/null; L=120 ;;
	esac
	PL=$img OUT=$S/v15b-$c LIMIT=$L SNAP=40 EL2=1 QFD=$QFD bash $S/71-qemu-xnu.sh > $S/v15b-$c.log 2>&1
	echo "== v15b $c: $(grep -E 'QEMU RESET|NO QEMU RESET' $S/v15b-$c.log | tail -1)"
	grep -a -E 'K-entry|K1 kernel entry|K-idle|K-ufs|K-ufs2|K-ufs4|idle: wfi|HAKIOS-INIT: /sbin|STOP:|reset: PSCI|panic' $S/v15b-$c.log | head -40
done
