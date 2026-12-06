#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk89b.done; exit 1; }
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd /root/stage2/device-tb375fc-17
git add -A; git commit -q -m "v89b: logCost measurement, hlq=1 quiet run, stall thread coarse polling, and the v88b budget items that a failed edit script had skipped (trace cap 100, no per-frame K-flip, touch dump default 40)

sed -e "s/v89-kbuild/v89b-kbuild/g; s/217-kernel-v89/218-kernel-v89b/g; s/^# v89 kernel.*/# v89b kernel: v89 + logCost, hlq./" /root/stage2/v89-kbuild.sh > /root/stage2/v89b-kbuild.sh
bash /root/stage2/v89b-kbuild.sh
grep -q "build kernel rc=0" $LOG/218-kernel-v89b.log || fail kernel
cp $H/payload-v89/mk-v89.sh /tmp/mk-v89.orig
sed -e 's/217-kernel-v89/218-kernel-v89b/g' /tmp/mk-v89.orig > $H/payload-v89/mk-v89.sh
mkdir -p $H/payload-v89q
sed -e 's/payload-v89/payload-v89q/g; s/mk-v89/mk-v89q/g; s/kernel-v89\b/kernel-v89q/g; s/hbx=1 hch=1/hbx=1 hch=1 hlq=1/g' $H/payload-v89/mk-v89.sh > $H/payload-v89q/mk-v89q.sh
bash $H/payload-v89/mk-v89.sh > $H/payload-v89/mk-v89.log 2>&1
bash $H/payload-v89q/mk-v89q.sh > $H/payload-v89q/mk-v89q.log 2>&1
echo done > $H/mk89b.done
