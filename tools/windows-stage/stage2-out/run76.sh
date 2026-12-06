#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
R=/root/stage2/device-tb375fc-17
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk76.done; exit 1; }
cd $R
( echo "start $(date -u +%FT%TZ)"; bash scripts/build-metal-plugin.sh; echo "build-metal-plugin rc=$?" ) > $LOG/200a-metal-plugin-v76.log 2>&1
grep -q "build-metal-plugin rc=0" $LOG/200a-metal-plugin-v76.log || fail plugin
( echo "start $(date -u +%FT%TZ)"; ICD=panvk ICD_IN_KERNEL=0 PLUGIN_EXE=/root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.bundle/NativeMaliMetal bash scripts/build-gpu-test.sh; echo "build-gpu-test rc=$?" ) > $LOG/200b-gpu-test-v76.log 2>&1
grep -q "build-gpu-test rc=0" $LOG/200b-gpu-test-v76.log || fail gpu-test
sha256sum /root/stage2/gpu-test-out/gpu_files.inc | grep -q '^b306b3cc' || fail gpu_files.inc
cp /root/stage2/gpu-test-out/gpu-owner-trust.bundle /root/stage2/rootfs-out/gpu-owner-trust-v76.bundle
NEW=$(sha256sum /root/stage2/rootfs-out/gpu-owner-trust-v76.bundle | cut -c1-64)
OLD=843a778f58810a6f5d80ba4a9c336cccfe9ac4b14b4ad0596e57d0562c709216
sed -i "s/$OLD/$NEW/" board.toml
grep -q "$NEW" board.toml || fail pin
git add -A board.toml; git commit -q -m "v76: owner trust pin for the v76 plug-in

sed -e "s/v75b-kbuild/v76-kbuild/g; s/199-kernel-v75b/200-kernel-v76/g; s/^# v75b kernel.*/# v76 kernel: v75b + pl: img cap, K-z5 30 s./" /root/stage2/v75b-kbuild.sh > /root/stage2/v76-kbuild.sh
bash /root/stage2/v76-kbuild.sh
grep -q "build kernel rc=0" $LOG/200-kernel-v76.log || fail kernel
ADD=$(sha256sum /root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.addon | cut -c1-64)
mkdir -p $H/payload-v76 $H/payload-v76o
sed -e "s/payload-v75b/payload-v76/g; s/mk-v75b/mk-v76/g; s/199-kernel-v75b/200-kernel-v76/g; s/kernel-v75b/kernel-v76/g; s/v75b-menu/v76-menu/g; s/gpu-owner-trust-v75.bundle/gpu-owner-trust-v76.bundle/; s/ccd0c818005deadf493064da7fd4c6f94766ec8d923cbc55308a29e1af4557d6/$ADD/; s/mclk=1 mpl=1'/mclk=1 mpl=9'/" $H/payload-v75b/mk-v75b.sh > $H/payload-v76/mk-v76.sh
sed -e "s/payload-v75cb/payload-v76o/g; s/mk-v75cb/mk-v76o/g; s/199-kernel-v75b/200-kernel-v76/g; s/kernel-v75b/kernel-v76/g; s/v75b-menu/v76-menu/g; s/gpu-owner-trust-v75.bundle/gpu-owner-trust-v76.bundle/; s/ccd0c818005deadf493064da7fd4c6f94766ec8d923cbc55308a29e1af4557d6/$ADD/; s/mclk=1 mpl=3'/mclk=1 mpl=25'/; s/MPL=3 bash/MPL=25 bash/" $H/payload-v75cb/mk-v75cb.sh > $H/payload-v76o/mk-v76o.sh
for v in v76 v76o; do bash $H/payload-$v/mk-$v.sh > $H/payload-$v/mk-$v.log 2>&1; done
echo done > $H/mk76.done
