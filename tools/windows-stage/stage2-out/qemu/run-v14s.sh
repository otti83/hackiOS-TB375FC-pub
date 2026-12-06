#!/bin/bash
# v14s QEMU (UniXNU-Build, after mk-v14s.sh): a QEMU-only ADT copy of the raw v14s payload, then the v14s menu with a short
# STOP, each at EL1 under the EL2 shim (PSCI over SMC) with the v10 QEMU FD:
#   u0: entry u with hakios-ufs=0  (the probe is not scheduled)
#   u1: entry u with hakios-ufs=1  (virt has no UFSHCI at 0x112b0000: unassigned PCIe space reads 0/~0, so the probe
#       must stop at its precondition check and the boot must still reach STOP and the PSCI reset)
#   w:  entry w (v12's long-run entry; STOP is fixed at 600 s there, so LIMIT only checks it is alive and idling)
set -uo pipefail
S=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/qemu
RAW=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/payload/payload.img
QFD=/root/stage2b/work-qemu-v10db/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd
export MTOOLS_SKIP_CHECK=1
SRC=$RAW DST=/root/stage2/v14s-qemu-base.img bash $S/72-qemu-payload.sh > $S/v14s-qemu-base.log 2>&1 || { echo "72 failed"; tail $S/v14s-qemu-base.log; exit 1; }
for c in u0 u2; do
	img=/root/stage2/v14s-qemu-$c.img
	cp /root/stage2/v14s-qemu-base.img $img
	case $c in
	u0) DEFAULT=u UFS=0 STOP=40 HOLD=5 bash /root/stage2/device-tb375fc-17/scripts/v14s-menu.sh $img > /dev/null; L=200 ;;
	u2) DEFAULT=u UFS=2 STOP=40 HOLD=5 bash /root/stage2/device-tb375fc-17/scripts/v14s-menu.sh $img > /dev/null; L=200 ;;
	w)  DEFAULT=w HOLD=5 bash /root/stage2/device-tb375fc-17/scripts/v14s-menu.sh $img > /dev/null; L=120 ;;
	esac
	PL=$img OUT=$S/v14s-$c LIMIT=$L SNAP=40 EL2=1 QFD=$QFD bash $S/71-qemu-xnu.sh > $S/v14s-$c.log 2>&1
	echo "== v14s $c: $(grep -E 'QEMU RESET|NO QEMU RESET' $S/v14s-$c.log | tail -1)"
	grep -a -E 'K-entry|K1 kernel entry|K-idle|K-ufs|K-ufs2|idle: wfi|HAKIOS-INIT: /sbin|STOP:|reset: PSCI|panic' $S/v14s-$c.log | head -40
done
