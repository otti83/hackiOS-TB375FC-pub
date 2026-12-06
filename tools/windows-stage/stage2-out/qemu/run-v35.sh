#!/bin/bash
# v35 QEMU (UniXNU-Build, after mk-v35.sh). QEMU ONLY, never for the device. Two runs of entry o (UFS=0: no storage driver, no root
# ever appears; the boot must still reach the pulse):
#   s0:   cpus=1 regression of the v35 kernel (SMP-safe ring writer, per-core idle): EL2=1 (PSCI over SMC as on the device), STOP 40,
#         must end in "QEMU RESET (PSCI SYSTEM_RESET)" as v23w s0 did.
#   smp2: o with cpus=2 sheng-smp=1 armcpu-self-ipi=1 hakios-smp=1 on `-smp 2`, the ADT of 72-qemu-payload-smp.sh (virt MPIDRs, psci hvc),
#         EL2=0 (no EL2/EL3: QEMU's PSCI CPU_ON over HVC starts the new core at EL1; the PSCI SYSTEM_RESET of hk_reset is an SMC and
#         cannot reset here, so this run ends at LIMIT). It shows UniXNU ArmCpu + this kernel bringing up a second core under TCG and the
#         K-smp lines; the device decides PSCI/GenieZone/GIC behaviour on MT6897.
set -uo pipefail
S=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/qemu
SRC=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc/payload/payload.img   # the raw v35 payload (before the menu), as run-v23w.sh
QFD=/root/stage2b/work-qemu-v21db/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd
M=/root/stage2/device-tb375fc-17/scripts/v35-menu.sh
export MTOOLS_SKIP_CHECK=1
SRC=$SRC DST=/root/stage2/v35-qemu-base.img bash $S/72-qemu-payload.sh > $S/v35-qemu-base.log 2>&1 || { echo "72 failed"; tail $S/v35-qemu-base.log; exit 1; }
SRC=$SRC DST=/root/stage2/v35-qemu-smp-base.img bash $S/72-qemu-payload-smp.sh > $S/v35-qemu-smp-base.log 2>&1 || { echo "72-smp failed"; tail $S/v35-qemu-smp-base.log; exit 1; }
for c in ${RUNS:-s0 smp2}; do
	case $c in
	s0)
		img=/root/stage2/v35-qemu-s0.img; cp /root/stage2/v35-qemu-base.img $img
		DEFAULT=o UFS=0 STOP=40 HOLD=5 bash $M $img > /dev/null
		# QEMU only: with timeout 5 the v35 menu never left its wait under this harness (both runs of 2026-12-02); boot the default at once.
		W=$(mktemp -d); mcopy -n -i $img ::/EFI/UniXNU/unixnu.toml $W/t < /dev/null; sed -i 's/^timeout = 5$/timeout = 1/' $W/t
		mdel -i $img ::/EFI/UniXNU/unixnu.toml < /dev/null; mcopy -i $img $W/t ::/EFI/UniXNU/unixnu.toml < /dev/null; rm -rf $W
		PL=$img OUT=$S/v35-s0 LIMIT=220 SNAP=40 EL2=1 QFD=$QFD bash $S/71-qemu-xnu.sh > $S/v35-s0.log 2>&1 ;;
	smp2)
		img=/root/stage2/v35-qemu-smp2.img; cp /root/stage2/v35-qemu-smp-base.img $img
		DEFAULT=o UFS=0 STOP=90 HOLD=5 bash $M $img > /dev/null
		W=$(mktemp -d)
		mcopy -n -i $img ::/EFI/UniXNU/unixnu.toml $W/t < /dev/null
		python3 - $W/t <<'PY'
import re, sys
p = sys.argv[1]; t = open(p).read()
m = re.search(r'(\[\[entry\]\]\nid = "o"\n(?:[^\n]*\n){4}args = ")([^"]+)(")', t)
a = m.group(2); assert a.count(' cpus=1 ') == 1
a = a.replace(' cpus=1 ', ' cpus=2 ', 1) + ' sheng-smp=1 armcpu-self-ipi=1 hakios-smp=1'
t = t[:m.start(2)] + a + t[m.end(2):]
t = t.replace('timeout = 5\n', 'timeout = 1\n', 1)   # QEMU only, as s0
open(p, 'w').write(t); print('smp2 o args', len(a))
PY
		mdel -i $img ::/EFI/UniXNU/unixnu.toml < /dev/null; mcopy -i $img $W/t ::/EFI/UniXNU/unixnu.toml < /dev/null; rm -rf $W
		QSMP=2 PL=$img OUT=$S/v35-smp2 LIMIT=${SMPLIMIT:-300} SNAP=60 EL2=0 QFD=$QFD bash $S/71-qemu-xnu.sh > $S/v35-smp2.log 2>&1 ;;
	esac
	echo "== v35 $c: $(grep -E 'QEMU RESET|NO QEMU RESET' $S/v35-$c.log | tail -1)"
	grep -a -E 'K1 kernel entry|K-smp|smp: |K-idle|FIRST WFI|idle: wfi|pulse armed|STOP:|reset: PSCI|panic|ArmCpu|IOCPU' $S/v35-$c.log | head -60
done
