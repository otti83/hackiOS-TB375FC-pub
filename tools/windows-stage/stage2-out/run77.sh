#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
R=/root/stage2/device-tb375fc-17
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk77.done; exit 1; }
cd $R
( echo "start $(date -u +%FT%TZ)"; bash scripts/build-metal-plugin.sh; echo "build-metal-plugin rc=$?" ) > $LOG/201a-metal-plugin-v77.log 2>&1
grep -q "build-metal-plugin rc=0" $LOG/201a-metal-plugin-v77.log || fail plugin
( echo "start $(date -u +%FT%TZ)"; ICD=panvk ICD_IN_KERNEL=0 PLUGIN_EXE=/root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.bundle/NativeMaliMetal bash scripts/build-gpu-test.sh; echo "build-gpu-test rc=$?" ) > $LOG/201b-gpu-test-v77.log 2>&1
grep -q "build-gpu-test rc=0" $LOG/201b-gpu-test-v77.log || fail gpu-test
sha256sum /root/stage2/gpu-test-out/gpu_files.inc | grep -q '^b306b3cc' || fail gpu_files.inc
cp /root/stage2/gpu-test-out/gpu-owner-trust.bundle /root/stage2/rootfs-out/gpu-owner-trust-v77.bundle
NEW=$(sha256sum /root/stage2/rootfs-out/gpu-owner-trust-v77.bundle | cut -c1-64)
OLD=$(grep -o '"[0-9a-f]\{64\}"\]' board.toml | tr -d '"]' | tail -1)
sed -i "s/$OLD/$NEW/" board.toml
grep -q "$NEW" board.toml || fail pin
git add -A board.toml; git commit -q -m "v77: owner trust pin for the v77 plug-in

sed -e "s/v76-kbuild/v77-kbuild/g; s/200-kernel-v76/201-kernel-v77/g; s/^# v76 kernel.*/# v77 kernel: v76 + MALI_GOP_KEY./" /root/stage2/v76-kbuild.sh > /root/stage2/v77-kbuild.sh
bash /root/stage2/v77-kbuild.sh
grep -q "build kernel rc=0" $LOG/201-kernel-v77.log || fail kernel
ADD=$(sha256sum /root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.addon | cut -c1-64)
OLDADD=$(grep -o 'echo "[0-9a-f]\{64\}  $ADDON"' $H/payload-v76/mk-v76.sh | grep -o '[0-9a-f]\{64\}')
mkdir -p $H/payload-v77
sed -e "s/payload-v76/payload-v77/g; s/mk-v76/mk-v77/g; s/200-kernel-v76/201-kernel-v77/g; s/kernel-v76/kernel-v77/g; s/v76-menu/v77-menu/g; s/gpu-owner-trust-v76.bundle/gpu-owner-trust-v77.bundle/; s/$OLDADD/$ADD/; s/mclk=1 mpl=9'/mclk=1 mpl=41'/" $H/payload-v76/mk-v76.sh > $H/payload-v77/mk-v77.sh
bash $H/payload-v77/mk-v77.sh > $H/payload-v77/mk-v77.log 2>&1
echo done > $H/mk77.done
