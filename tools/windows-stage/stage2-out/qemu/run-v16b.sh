#!/bin/bash
# v16 QEMU (UniXNU-Build, after mk-v16.sh): the v16 menu with a short STOP, at EL1 under the EL2 shim with the v10 QEMU FD:
#   s0: entry s with hakios-ufs=0 (NativeUfs declines; must be unchanged)
#   s5: entry s5 with hakios-ufs=5 (virt has no UFSHCI at 0x112b0000: Mt6897Ufs must stop at its first check, nothing published,
#       and the boot must still reach STOP and the PSCI reset)
set -uo pipefail
S=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/qemu
RAW=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/payload/payload.img
QFD=/root/stage2b/work-qemu-v10db/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd
export MTOOLS_SKIP_CHECK=1
SRC=$RAW DST=/root/stage2/v16b-qemu-base.img bash $S/72-qemu-payload.sh > $S/v16b-qemu-base.log 2>&1 || { echo "72 failed"; tail $S/v16b-qemu-base.log; exit 1; }
for c in s0 s5; do
	img=/root/stage2/v16b-qemu-$c.img
	cp /root/stage2/v16b-qemu-base.img $img
	case $c in
	s0) DEFAULT=s5 UFS=0 STOP=40 HOLD=5 bash /root/stage2/device-tb375fc-17/scripts/v16b-menu.sh $img > /dev/null; L=200 ;;
	s5) DEFAULT=s5 UFS=5 STOP=40 HOLD=5 bash /root/stage2/device-tb375fc-17/scripts/v16b-menu.sh $img > /dev/null; L=200 ;;
	w)  DEFAULT=w HOLD=5 bash /root/stage2/device-tb375fc-17/scripts/v16b-menu.sh $img > /dev/null; L=120 ;;
	esac
	PL=$img OUT=$S/v16b-$c LIMIT=$L SNAP=40 EL2=1 QFD=$QFD bash $S/71-qemu-xnu.sh > $S/v16b-$c.log 2>&1
	echo "== v16b $c: $(grep -E 'QEMU RESET|NO QEMU RESET' $S/v16b-$c.log | tail -1)"
	grep -a -E 'K-entry|K1 kernel entry|K-idle|K-ufs|K-ufs2|K-ufs4|K-ufs5|idle: wfi|HAKIOS-INIT: /sbin|STOP:|reset: PSCI|panic' $S/v16b-$c.log | head -40
done
