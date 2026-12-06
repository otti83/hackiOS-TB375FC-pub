#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk91w.done; exit 1; }
rm -f $H/mk91w.done
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd /root/stage2/device-tb375fc-17
git add -A; git commit -q -m "v91w: hitch timeline over 980 ms, newest irq pc of k/B cores

sed -e "s/220-kernel-v91/221-kernel-v91w/g; s/^# v91 kernel.*/# v91w kernel: 980 ms timeline + irq pcs./" /root/stage2/v91-kbuild.sh > /root/stage2/v91w-kbuild.sh
bash /root/stage2/v91w-kbuild.sh
grep -q "build kernel rc=0" $LOG/221-kernel-v91w.log || fail kernel
n=v91w; mkdir -p $H/payload-$n
sed -e "s/219-kernel-v90/221-kernel-v91w/g; s/v90o/$n/g; s/hbx=1 hch=1/hbx=1 hch=1 hht=8/g" $H/payload-v90o/mk-v90o.sh > $H/payload-$n/mk-$n.sh
bash $H/payload-$n/mk-$n.sh > $H/payload-$n/mk-$n.log 2>&1 || fail "payload $n"
echo done > $H/mk91w.done
