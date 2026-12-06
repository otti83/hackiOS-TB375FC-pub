# v16b kernel (the run-ID ring reader fix, RingRunId.h) (S3: the super-tail write window, hakios-ufs=5): sync the device repo from the Windows mirror, then the framework build (archives: components + build-mt6897-ufs.py).
L=/root/stage2/logs/118-kernel-v16b.log
exec > $L 2>&1
echo "start $(date -u +%FT%TZ)"
W=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17
D=/root/stage2/device-tb375fc-17
mkdir -p $D/package/Mt6897Ufs
cp $W/package/Mt6897Ufs/* $D/package/Mt6897Ufs/
cp $W/tests/mt6897_ufs_static_test.py $W/tests/mt6897_ufs_chunk_test.py $W/tests/mt6897_ufs_window_test.py $W/tests/s3_verify.py $W/tests/mt6897_ring_runid_test.py $D/tests/
cp $W/scripts/build-mt6897-ufs.py $W/scripts/v16-menu.sh $W/scripts/v16b-menu.sh $D/scripts/
cp $W/board.toml $D/board.toml
cp $W/configs/tb375fc_defconfig $D/configs/tb375fc_defconfig
sed -i 's/\r$//' $D/package/Mt6897Ufs/* $D/scripts/build-mt6897-ufs.py $D/scripts/v16-menu.sh $D/scripts/v16b-menu.sh $D/board.toml $D/configs/tb375fc_defconfig
cd /root/stage2/UniXNU
set -x
./unixnu defconfig tb375fc_defconfig -D $D
./unixnu build kernel -D $D -j 4
rc=$?
set +x
echo "build kernel rc=$rc"
O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
sha256sum $O/kernel/kernel.macho
