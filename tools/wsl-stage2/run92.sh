#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk92.done; exit 1; }
rm -f $H/mk92.done
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd /root/stage2/device-tb375fc-17
git add -A; git commit -q -m "v92f: (reviewer rounds 1-5) staged system apps over /Applications (owner-staged-apps / hsa=1, ported from UniXNU-sheng), LaunchServices drop each boot, K-apps status line

sed -e "s/221-kernel-v91w/222-kernel-v92/g; s/^# v91w kernel.*/# v92 kernel: staged apps union./" /root/stage2/v91w-kbuild.sh > /root/stage2/v92-kbuild.sh
bash /root/stage2/v92-kbuild.sh
grep -q "build kernel rc=0" $LOG/222-kernel-v92.log || fail kernel
n=v92; mkdir -p $H/payload-$n
sed -e "s/219-kernel-v90/222-kernel-v92/g; s/v90o/$n/g; s/hbx=1 hch=1/hbx=1 hch=1 hsa=1/g" $H/payload-v90o/mk-v90o.sh > $H/payload-$n/mk-$n.sh
bash $H/payload-$n/mk-$n.sh > $H/payload-$n/mk-$n.log 2>&1 || fail "payload $n"
echo done > $H/mk92.done
