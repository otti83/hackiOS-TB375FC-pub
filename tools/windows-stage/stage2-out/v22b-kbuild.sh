# v22b kernel: v22 + UFS local patch 2 (Linux sd timeouts, wait stats).
L=/root/stage2/logs/130-kernel-v22b.log
exec > $L 2>&1
echo "start $(date -u +%FT%TZ)"
D=/root/stage2/device-v22b
cd /root/stage2/UniXNU
set -x
./unixnu defconfig tb375fc_defconfig -D $D
grep -E 'OWNER|RAM_BLOCK|HAKIOS|LEGACY_DISPLAY' out/tb375fc/ipados-17.7.11-21H461/tb375fc/.config
./unixnu build kernel -D $D -j 4
rc=$?
set +x
echo "build kernel rc=$rc"
O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
sha256sum $O/kernel/kernel.macho
echo "end $(date -u +%FT%TZ)"
