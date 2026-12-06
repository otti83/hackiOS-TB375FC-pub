# v59 kernel: v56 kernel + hakios-freeze-diag.patch (log-only thread dump), K-z5 thread, htpg paging, per-process Mali counts, K-flip window.
L=/root/stage2/logs/181-kernel-v59.log
exec > $L 2>&1
echo "start $(date -u +%FT%TZ)"
D=/root/stage2/device-tb375fc-17
G=/root/stage2/gpu-test-out
test -f $G/gpu_files.inc || { echo 'no gpu_files.inc'; echo 'build kernel rc=99'; exit 1; }
sha256sum $G/gpu_files.inc | grep -q '^2dfc9007' || { echo 'gpu_files.inc is not the v31..v33 one'; echo 'build kernel rc=98'; exit 1; }
grep -q hakios-freeze-diag.patch $D/patches/xnu/series || { echo 'series lacks the freeze patch'; echo 'build kernel rc=97'; exit 1; }
cd /root/stage2/UniXNU
set -x
./unixnu defconfig tb375fc_defconfig -D $D
./unixnu build kernel -D $D -j 4 --local-module driver:ArmCpu=$D/drivers/ArmCpu --local-module driver:GopFramebuffer=$D/drivers/GopFramebuffer
rc=$?
set +x
echo "build kernel rc=$rc"
O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
sha256sum $O/kernel/kernel.macho
ls -l $O/kernel/kernel.macho
echo "end $(date -u +%FT%TZ)"
