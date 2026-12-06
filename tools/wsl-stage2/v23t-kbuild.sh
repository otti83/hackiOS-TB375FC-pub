# v23t kernel: v22 + touch stage 0+1 diagnostics (package/Tb375fcTouchDiag.cpp in the legacy display archive).
L=/root/stage2/logs/130-kernel-v23t.log
exec > $L 2>&1
echo "start $(date -u +%FT%TZ)"
D=/root/stage2/device-tb375fc-17
cd /root/stage2/UniXNU
set -x
./unixnu defconfig tb375fc_defconfig -D $D
./unixnu build kernel -D $D -j 4
rc=$?
set +x
echo "build kernel rc=$rc"
O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
sha256sum $O/kernel/kernel.macho
echo "end $(date -u +%FT%TZ)"
