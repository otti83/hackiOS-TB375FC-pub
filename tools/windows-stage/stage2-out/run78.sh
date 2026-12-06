#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
R=/root/stage2/device-tb375fc-17
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk78.done; exit 1; }
cd $R
( echo "start $(date -u +%FT%TZ)"; bash scripts/build-metal-plugin.sh; echo "build-metal-plugin rc=$?" ) > $LOG/204a-metal-plugin-v78.log 2>&1
grep -q "build-metal-plugin rc=0" $LOG/204a-metal-plugin-v78.log || fail plugin
( echo "start $(date -u +%FT%TZ)"; ICD=panvk ICD_IN_KERNEL=0 PLUGIN_EXE=/root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.bundle/NativeMaliMetal bash scripts/build-gpu-test.sh; echo "build-gpu-test rc=$?" ) > $LOG/204b-gpu-test-v78.log 2>&1
grep -q "build-gpu-test rc=0" $LOG/204b-gpu-test-v78.log || fail gpu-test
sha256sum /root/stage2/gpu-test-out/gpu_files.inc | grep -q '^b306b3cc' || fail gpu_files.inc
cp /root/stage2/gpu-test-out/gpu-owner-trust.bundle /root/stage2/rootfs-out/gpu-owner-trust-v78.bundle
NEW=$(sha256sum /root/stage2/rootfs-out/gpu-owner-trust-v78.bundle | cut -c1-64)
OLD=$(grep -o '"[0-9a-f]\{64\}"\]' board.toml | tr -d '"]' | tail -1)
sed -i "s/$OLD/$NEW/" board.toml
grep -q "$NEW" board.toml || fail pin
git add -A board.toml; git commit -q -m "v78: owner trust pin for the v78 plug-in

sed -e "s/v77-kbuild/v78-kbuild/g; s/201-kernel-v77/204-kernel-v78/g; s/^# v77 kernel.*/# v78 kernel: = v77 (the plug-in changed)./" /root/stage2/v77-kbuild.sh > /root/stage2/v78-kbuild.sh
bash /root/stage2/v78-kbuild.sh
grep -q "build kernel rc=0" $LOG/204-kernel-v78.log || fail kernel
ADD=$(sha256sum /root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.addon | cut -c1-64)
OLDADD=$(grep -o 'echo "[0-9a-f]\{64\}  $ADDON"' $H/payload-v77/mk-v77.sh | grep -o '[0-9a-f]\{64\}')
mkdir -p $H/payload-v78
sed -e "s/payload-v77/payload-v78/g; s/mk-v77/mk-v78/g; s/201-kernel-v77/204-kernel-v78/g; s/kernel-v77\b/kernel-v78/g; s/v77-menu/v78-menu/g; s/gpu-owner-trust-v77.bundle/gpu-owner-trust-v78.bundle/; s/$OLDADD/$ADD/; s/mclk=1 mpl=41'/mclk=1 mpl=105'/" $H/payload-v77/mk-v77.sh > $H/payload-v78/mk-v78.sh
bash $H/payload-v78/mk-v78.sh > $H/payload-v78/mk-v78.log 2>&1
echo done > $H/mk78.done
