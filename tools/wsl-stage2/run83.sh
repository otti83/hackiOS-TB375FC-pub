#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
R=/root/stage2/device-tb375fc-17
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk83.done; exit 1; }
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd $R
git add -A; git commit -q -m "v83: K-flip per-second lines over synth+10..+33 s (per-frame cap 60), v83 menu (mpl 619 = MetalColorWrites + M2V_CLAIM default, htdump dropped)

sed -e "s/v82-kbuild/v83-kbuild/g; s/209-kernel-v82/210-kernel-v83/g; s/^# v82 kernel.*/# v83 kernel: v82 + K-flip per-second lines./" /root/stage2/v82-kbuild.sh > /root/stage2/v83-kbuild.sh
bash /root/stage2/v83-kbuild.sh
grep -q "build kernel rc=0" $LOG/210-kernel-v83.log || fail kernel
mkdir -p $H/payload-v83
sed -e 's/gpu-owner-trust-v81/GOTKEEP/g; s/v81-menu/VMENUKEEP/g; s/209-kernel-v82/210-kernel-v83/g; s/v82/v83/g; s/GOTKEEP/gpu-owner-trust-v81/g; s/VMENUKEEP/v83-menu/g; s/MPL=619 //; s/\.replace(. hfb=385 ., . hfb=8 ., 1)/.replace(" hfb=385 htdump=40", " hfb=8", 1)/' $H/payload-v82c/mk-v82c.sh > $H/payload-v83/mk-v83.sh
bash $H/payload-v83/mk-v83.sh > $H/payload-v83/mk-v83.log 2>&1
echo done > $H/mk83.done
