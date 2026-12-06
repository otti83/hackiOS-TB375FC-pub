# v20 kernel: v19 + mem/exec ring lines (gen20.py), K-ufs8 Data UUID line fix.
L=/root/stage2/logs/127-kernel-v20.log
exec > $L 2>&1
echo "start $(date -u +%FT%TZ)"
D=/root/stage2/device-tb375fc-17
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
