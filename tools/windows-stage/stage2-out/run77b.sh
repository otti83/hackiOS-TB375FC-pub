#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
R=/root/stage2/device-tb375fc-17
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk77b.done; exit 1; }
cd $R
( echo "start $(date -u +%FT%TZ)"; bash scripts/build-metal-plugin.sh; echo "build-metal-plugin rc=$?" ) > $LOG/202a-metal-plugin-v77b.log 2>&1
grep -q "build-metal-plugin rc=0" $LOG/202a-metal-plugin-v77b.log || fail plugin
( echo "start $(date -u +%FT%TZ)"; ICD=panvk ICD_IN_KERNEL=0 PLUGIN_EXE=/root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.bundle/NativeMaliMetal bash scripts/build-gpu-test.sh; echo "build-gpu-test rc=$?" ) > $LOG/202b-gpu-test-v77b.log 2>&1
grep -q "build-gpu-test rc=0" $LOG/202b-gpu-test-v77b.log || fail gpu-test
sha256sum /root/stage2/gpu-test-out/gpu_files.inc | grep -q '^b306b3cc' || fail gpu_files.inc
cp /root/stage2/gpu-test-out/gpu-owner-trust.bundle /root/stage2/rootfs-out/gpu-owner-trust-v77b.bundle
NEW=$(sha256sum /root/stage2/rootfs-out/gpu-owner-trust-v77b.bundle | cut -c1-64)
OLD=$(grep -o '"[0-9a-f]\{64\}"\]' board.toml | tr -d '"]' | tail -1)
sed -i "s/$OLD/$NEW/" board.toml
grep -q "$NEW" board.toml || fail pin
git add -A board.toml; git commit -q -m "v77b: owner trust pin for the v77b plug-in

sed -e "s/v77-kbuild/v77b-kbuild/g; s/201-kernel-v77/202-kernel-v77b/g; s/^# v77 kernel.*/# v77b kernel: = v77 (the plug-in changed)./" /root/stage2/v77-kbuild.sh > /root/stage2/v77b-kbuild.sh
bash /root/stage2/v77b-kbuild.sh
grep -q "build kernel rc=0" $LOG/202-kernel-v77b.log || fail kernel
ADD=$(sha256sum /root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.addon | cut -c1-64)
OLDADD=$(grep -o 'echo "[0-9a-f]\{64\}  $ADDON"' $H/payload-v77/mk-v77.sh | grep -o '[0-9a-f]\{64\}')
mkdir -p $H/payload-v77b
sed -e "s/payload-v77/payload-v77b/g; s/mk-v77/mk-v77b/g; s/201-kernel-v77/202-kernel-v77b/g; s/kernel-v77\b/kernel-v77b/g; s/v77-menu/v77-menu/g; s/gpu-owner-trust-v77.bundle/gpu-owner-trust-v77b.bundle/; s/$OLDADD/$ADD/" $H/payload-v77/mk-v77.sh > $H/payload-v77b/mk-v77b.sh
bash $H/payload-v77b/mk-v77b.sh > $H/payload-v77b/mk-v77b.log 2>&1
echo done > $H/mk77b.done
