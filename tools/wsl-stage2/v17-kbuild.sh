# v17 kernel (R2: SHNGROOT windows of GPT partition `hakios`, hakios-ufs=6). The device repo in WSL is the source here (edited
# in place); it is mirrored to the Windows side afterwards (v17-sync.sh).
L=/root/stage2/logs/121-kernel-v17.log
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
