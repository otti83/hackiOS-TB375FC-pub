L=/root/stage2/logs/114-kernel-v14s.log
exec > $L 2>&1
echo "start $(date -u +%FT%TZ)"
cd /root/stage2/UniXNU
set -x
./unixnu defconfig tb375fc_defconfig -D /root/stage2/device-tb375fc-17
./unixnu build kernel -D /root/stage2/device-tb375fc-17 -j 4
rc=$?
set +x
echo "build kernel rc=$rc"
O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
sha256sum $O/kernel/kernel.macho
