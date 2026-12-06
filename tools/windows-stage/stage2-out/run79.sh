#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
R=/root/stage2/device-tb375fc-17
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk79.done; exit 1; }
cd $R
( echo "start $(date -u +%FT%TZ)"; bash scripts/build-metal-plugin.sh; echo "build-metal-plugin rc=$?" ) > $LOG/205a-metal-plugin-v79.log 2>&1
grep -q "build-metal-plugin rc=0" $LOG/205a-metal-plugin-v79.log || fail plugin
( echo "start $(date -u +%FT%TZ)"; ICD=panvk ICD_IN_KERNEL=0 PLUGIN_EXE=/root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.bundle/NativeMaliMetal bash scripts/build-gpu-test.sh; echo "build-gpu-test rc=$?" ) > $LOG/205b-gpu-test-v79.log 2>&1
grep -q "build-gpu-test rc=0" $LOG/205b-gpu-test-v79.log || fail gpu-test
sha256sum /root/stage2/gpu-test-out/gpu_files.inc | grep -q '^b306b3cc' || fail gpu_files.inc
cp /root/stage2/gpu-test-out/gpu-owner-trust.bundle /root/stage2/rootfs-out/gpu-owner-trust-v79.bundle
NEW=$(sha256sum /root/stage2/rootfs-out/gpu-owner-trust-v79.bundle | cut -c1-64)
OLD=$(grep -o '"[0-9a-f]\{64\}"\]' board.toml | tr -d '"]' | tail -1)
sed -i "s/$OLD/$NEW/" board.toml
grep -q "$NEW" board.toml || fail pin
git add -A board.toml; git commit -q -m "v79: owner trust pin for the v79 plug-in

sed -e "s/v77-kbuild/v79-kbuild/g; s/201-kernel-v77/205-kernel-v79/g; s/^# v77 kernel.*/# v79 kernel: = v77 (the plug-in changed, log caps)./" /root/stage2/v77-kbuild.sh > /root/stage2/v79-kbuild.sh
bash /root/stage2/v79-kbuild.sh
grep -q "build kernel rc=0" $LOG/205-kernel-v79.log || fail kernel
ADD=$(sha256sum /root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.addon | cut -c1-64)
OLDADD=$(grep -o 'echo "[0-9a-f]\{64\}  $ADDON"' $H/payload-v77/mk-v77.sh | grep -o '[0-9a-f]\{64\}')
mkdir -p $H/payload-v79 $H/payload-v79a
sed -e "s/payload-v77/payload-v79/g; s/mk-v77/mk-v79/g; s/201-kernel-v77/205-kernel-v79/g; s/kernel-v77\b/kernel-v79/g; s/v77-menu/v79-menu/g; s/gpu-owner-trust-v77.bundle/gpu-owner-trust-v79.bundle/; s/$OLDADD/$ADD/; s/mclk=1 mpl=41'/mclk=1 mpl=233'/" $H/payload-v77/mk-v77.sh > $H/payload-v79/mk-v79.sh
sed -e "s/payload-v77/payload-v79a/g; s/mk-v77/mk-v79a/g; s/201-kernel-v77/205-kernel-v79/g; s/kernel-v77\b/kernel-v79/g; s/v77-menu/v79-menu/g; s/gpu-owner-trust-v77.bundle/gpu-owner-trust-v79.bundle/; s/$OLDADD/$ADD/; s/mclk=1 mpl=41'/mclk=1 mpl=489'/; s#^bash /root/stage2/device-tb375fc-17/scripts/v79-menu.sh#MPL=489 bash /root/stage2/device-tb375fc-17/scripts/v79-menu.sh#" $H/payload-v77/mk-v77.sh > $H/payload-v79a/mk-v79a.sh
bash $H/payload-v79/mk-v79.sh > $H/payload-v79/mk-v79.log 2>&1
bash $H/payload-v79a/mk-v79a.sh > $H/payload-v79a/mk-v79a.log 2>&1
echo done > $H/mk79.done
