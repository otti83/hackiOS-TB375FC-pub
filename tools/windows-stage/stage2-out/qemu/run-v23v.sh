#!/bin/bash
# v23v QEMU (UniXNU-Build, after mk-v23v.sh): the v23v menu (entry t would need SPI2: s0 stays on entry o) with a short STOP, at EL1 under the EL2 shim with the v10 QEMU FD:
#   s0: entry o with hakios-ufs=0 (no storage driver: no root ever appears; the boot must end in the stall/stop/panic PSCI reset)
#   o:  entry o with hakios-ufs=7 (virt has no UFSHCI: Mt6897Ufs stops at its first check, no root; must still end in the PSCI reset)
set -uo pipefail
S=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/qemu
RAW=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/payload/payload.img
QFD=/root/stage2b/work-qemu-v21db/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd
export MTOOLS_SKIP_CHECK=1
SRC=$RAW DST=/root/stage2/v23v-qemu-base.img bash $S/72-qemu-payload.sh > $S/v23v-qemu-base.log 2>&1 || { echo "72 failed"; tail $S/v23v-qemu-base.log; exit 1; }
for c in s0; do
	img=/root/stage2/v23v-qemu-$c.img
	cp /root/stage2/v23v-qemu-base.img $img
	case $c in
	s0) DEFAULT=o UFS=0 STOP=40 HOLD=5 bash /root/stage2/device-tb375fc-17/scripts/v23v-menu.sh $img > /dev/null; L=220 ;;
	o)  DEFAULT=o UFS=7 STOP=40 HOLD=5 bash /root/stage2/device-tb375fc-17/scripts/v23v-menu.sh $img > /dev/null; L=220 ;;
	esac
	PL=$img OUT=$S/v23v-$c LIMIT=$L SNAP=40 EL2=1 QFD=$QFD bash $S/71-qemu-xnu.sh > $S/v23v-$c.log 2>&1
	echo "== v23v $c: $(grep -E 'QEMU RESET|NO QEMU RESET' $S/v23v-$c.log | tail -1)"
	grep -a -E 'K-entry|K1 kernel entry|K-idle|K-ufs|K-ufs2|K-ufs4|K-ufs5|K-ufs6|K-ufs7|DISPLAY|legacy|screen:|keystore|AKS|launch policy|EL0 |exception_log|root device|rootvp|IOFindBSDRoot|Waiting on|owner|idle: wfi|mem: |exec pid=|NO WINDOW|window 0x|XNU window|] map|mem: span|HakiOS battery|DARWINBOOT|kernel   va|args     pa|HAKIOS-INIT: /sbin|STOP:|reset: PSCI|panic' $S/v23v-$c.log | head -90
done
