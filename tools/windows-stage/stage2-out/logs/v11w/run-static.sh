#!/bin/bash
# v11 static tests (UniXNU-Build): wdt_exit_test.py on the built v11 binaries, wdt_sequence_test.py on the v11 kernel.
set -uo pipefail
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
DB=/root/stage2b/work-v10db/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/AARCH64/DarwinBoot.efi
mkdir -p $H/logs/v11w/framework
cp $O/logs/payload-patch.log $H/logs/v11w/framework/
cp /root/stage2/logs/110-kernel-v11w.log /root/stage2/logs/111-payload-v11w.log $H/logs/v11w/
echo "== DarwinBoot.efi $(sha256sum $DB | cut -c1-16)"
cd $H/device-tb375fc-17/tests
python3 wdt_exit_test.py $H/kernel-v11w/mach.development.bcm2837.unstripped.noctf $H/payload-v11w/payload-kernel.macho \
	$O/logs/payload-patch.log $DB > $H/logs/v11w/wdt_exit_test.txt 2>&1
echo "wdt_exit_test rc=$?"
grep -v '^kernel:' $H/logs/v11w/wdt_exit_test.txt
# wdt_sequence_test: fbdiag.c and the platform header (as in v7..v10)
FB=/mnt/c/Users/<user>/Desktop/HakiOS/third_party/hakios/xnu-kernel-mtk-helio/loader/fbdiag.c
PH=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/hakios_platform-tb375fc.h
echo "== fbdiag: ${FB:-not found}"
if [ -n "$FB" ]; then
	python3 wdt_sequence_test.py $H/kernel-v11w/mach.development.bcm2837.unstripped.noctf "$FB" $PH 0x2200007d > $H/logs/v11w/wdt_sequence_test.txt 2>&1
	echo "wdt_sequence_test rc=$?"
	cat $H/logs/v11w/wdt_sequence_test.txt
fi
