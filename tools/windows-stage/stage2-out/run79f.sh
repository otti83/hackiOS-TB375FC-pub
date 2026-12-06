#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
R=/root/stage2/device-tb375fc-17
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk79f.done; exit 1; }
cd $R
( echo "start $(date -u +%FT%TZ)"; bash scripts/build-metal-plugin.sh; echo "build-metal-plugin rc=$?" ) > $LOG/206a-metal-plugin-v79f.log 2>&1
grep -q "build-metal-plugin rc=0" $LOG/206a-metal-plugin-v79f.log || fail plugin
( echo "start $(date -u +%FT%TZ)"; ICD=panvk ICD_IN_KERNEL=0 PLUGIN_EXE=/root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.bundle/NativeMaliMetal bash scripts/build-gpu-test.sh; echo "build-gpu-test rc=$?" ) > $LOG/206b-gpu-test-v79f.log 2>&1
grep -q "build-gpu-test rc=0" $LOG/206b-gpu-test-v79f.log || fail gpu-test
sha256sum /root/stage2/gpu-test-out/gpu_files.inc | grep -q '^b306b3cc' || fail gpu_files.inc
cp /root/stage2/gpu-test-out/gpu-owner-trust.bundle /root/stage2/rootfs-out/gpu-owner-trust-v79f.bundle
NEW=$(sha256sum /root/stage2/rootfs-out/gpu-owner-trust-v79f.bundle | cut -c1-64)
OLD=$(grep -o '"[0-9a-f]\{64\}"\]' board.toml | tr -d '"]' | tail -1)
sed -i "s/$OLD/$NEW/" board.toml
grep -q "$NEW" board.toml || fail pin
git add -A board.toml; git commit -q -m "v79f: owner trust pin for the v79f plug-in

sed -e "s/v77-kbuild/v79f-kbuild/g; s/201-kernel-v77/206-kernel-v79f/g; s/^# v77 kernel.*/# v79f kernel: = v77 (the plug-in changed, log caps)./" /root/stage2/v77-kbuild.sh > /root/stage2/v79f-kbuild.sh
bash /root/stage2/v79f-kbuild.sh
grep -q "build kernel rc=0" $LOG/206-kernel-v79f.log || fail kernel
ADD=$(sha256sum /root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.addon | cut -c1-64)
OLDADD=$(grep -o 'echo "[0-9a-f]\{64\}  $ADDON"' $H/mnt/i/hakios-archive/20261202/stage2-out/payload-v77/mk-v77.sh | grep -o '[0-9a-f]\{64\}')
mkdir -p $H/payload-v79f $H/payload-v79fa
sed -e "s/payload-v77/payload-v79f/g; s/mk-v77/mk-v79f/g; s/201-kernel-v77/206-kernel-v79f/g; s/kernel-v77\b/kernel-v79f/g; s/v77-menu/v79-menu/g; s/gpu-owner-trust-v77.bundle/gpu-owner-trust-v79f.bundle/; s/$OLDADD/$ADD/; s/mclk=1 mpl=41'/mclk=1 mpl=233'/" $H/mnt/i/hakios-archive/20261202/stage2-out/payload-v77/mk-v77.sh > $H/payload-v79f/mk-v79f.sh
sed -e "s/payload-v77/payload-v79fa/g; s/mk-v77/mk-v79fa/g; s/201-kernel-v77/206-kernel-v79f/g; s/kernel-v77\b/kernel-v79f/g; s/v77-menu/v79-menu/g; s/gpu-owner-trust-v77.bundle/gpu-owner-trust-v79f.bundle/; s/$OLDADD/$ADD/; s/mclk=1 mpl=41'/mclk=1 mpl=489'/; s#^bash /root/stage2/device-tb375fc-17/scripts/v79-menu.sh#MPL=489 bash /root/stage2/device-tb375fc-17/scripts/v79-menu.sh#" $H/mnt/i/hakios-archive/20261202/stage2-out/payload-v77/mk-v77.sh > $H/payload-v79fa/mk-v79fa.sh
bash $H/payload-v79f/mk-v79f.sh > $H/payload-v79f/mk-v79f.log 2>&1
bash $H/payload-v79fa/mk-v79fa.sh > $H/payload-v79fa/mk-v79fa.log 2>&1
echo done > $H/mk79f.done
