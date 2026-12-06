#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk88.done; exit 1; }
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd /root/stage2/device-tb375fc-17
git diff --stat | tail -1
git add -A; git commit -q -m "v88 (review: park only with mbcache): K-tl timeline lines (BO create/destroy, VM bind/unbind, slow submits) in the paging window, pooled BOs parked in the BO cache (mbpark)

sed -e "s/v87-kbuild/v88-kbuild/g; s/214-kernel-v87/215-kernel-v88/g; s/^# v87 kernel.*/# v88 kernel: v87 + K-tl timeline + pooled BO parking./" /root/stage2/v87-kbuild.sh > /root/stage2/v88-kbuild.sh
bash /root/stage2/v88-kbuild.sh
grep -q "build kernel rc=0" $LOG/215-kernel-v88.log || fail kernel
mkdir -p $H/payload-v88
sed -e 's/214-kernel-v87/215-kernel-v88/g; s/v87/v88/g' $H/payload-v87/mk-v87.sh > $H/payload-v88/mk-v88.sh
bash $H/payload-v88/mk-v88.sh > $H/payload-v88/mk-v88.log 2>&1
echo done > $H/mk88.done
