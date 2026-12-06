#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
R=/root/stage2/device-tb375fc-17
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk89.done; exit 1; }
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd $R
cp scripts/v75-plugin-patches.py /mnt/c/Users/<user>/Desktop/HakiOS/notes/display/v75-plugin-patches.py
git add -A; git commit -q -m "v89: BO cache (mbcap 512, mbmax 896, 12.5 % larger reuse, evict smaller on park), stall dump thread, pass log window 161..166 s

( echo "start $(date -u +%FT%TZ)"; bash scripts/build-metal-plugin.sh; echo "build-metal-plugin rc=$?" ) > $LOG/217a-metal-plugin-v89.log 2>&1
grep -q "build-metal-plugin rc=0" $LOG/217a-metal-plugin-v89.log || fail plugin
( echo "start $(date -u +%FT%TZ)"; ICD=panvk ICD_IN_KERNEL=0 PLUGIN_EXE=/root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.bundle/NativeMaliMetal bash scripts/build-gpu-test.sh; echo "build-gpu-test rc=$?" ) > $LOG/217b-gpu-test-v89.log 2>&1
grep -q "build-gpu-test rc=0" $LOG/217b-gpu-test-v89.log || fail gpu-test
sha256sum /root/stage2/gpu-test-out/gpu_files.inc | grep -q '^b306b3cc' || fail gpu_files.inc
cp /root/stage2/gpu-test-out/gpu-owner-trust.bundle /root/stage2/rootfs-out/gpu-owner-trust-v89.bundle
NEW=$(sha256sum /root/stage2/rootfs-out/gpu-owner-trust-v89.bundle | cut -c1-64)
OLD=$(grep -o '"[0-9a-f]\{64\}"\]' board.toml | tr -d '"]' | tail -1)
sed -i "s/$OLD/$NEW/" board.toml
grep -q "$NEW" board.toml || fail pin
git add -A board.toml; git commit -q -m "v89: owner trust pin for the v89 plug-in

sed -e "s/v88b-kbuild/v89-kbuild/g; s/216-kernel-v88b/217-kernel-v89/g; s/^# v88b kernel.*/# v89 kernel: v88b + BO cache policy + stall dump./" /root/stage2/v88b-kbuild.sh > /root/stage2/v89-kbuild.sh
bash /root/stage2/v89-kbuild.sh
grep -q "build kernel rc=0" $LOG/217-kernel-v89.log || fail kernel
ADD=$(sha256sum /root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.addon | cut -c1-64)
T=$H/payload-v88b/mk-v88b.sh
OLDADD=$(grep -o 'echo "[0-9a-f]\{64\}  $ADDON"' $T | grep -o '[0-9a-f]\{64\}')
mkdir -p $H/payload-v89
sed -e "s/gpu-owner-trust-v81/GKEEP/g; s/v88b-menu/MKEEP/g; s/216-kernel-v88b/KKEEP/g; s/v88b/v89/g; s/KKEEP/217-kernel-v89/g; s/MKEEP/v88b-menu/g; s/GKEEP/gpu-owner-trust-v89/g; s/$OLDADD/$ADD/" $T > $H/payload-v89/mk-v89.sh
bash $H/payload-v89/mk-v89.sh > $H/payload-v89/mk-v89.log 2>&1
echo done > $H/mk89.done
