#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk87.done; exit 1; }
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd /root/stage2/device-tb375fc-17
git add -A; git commit -q -m "v87: fix a literal newline inside the IOLog string of 8692e52 (compile error)

sed -e "s/v86b-kbuild/v87-kbuild/g; s/213-kernel-v86b/214-kernel-v87/g; s/^# v86b kernel.*/# v87 kernel: v86b + backlight 8692e52 (calibration current keys)./" /root/stage2/v86b-kbuild.sh > /root/stage2/v87-kbuild.sh
bash /root/stage2/v87-kbuild.sh
grep -q "build kernel rc=0" $LOG/214-kernel-v87.log || fail kernel
mkdir -p $H/payload-v87
sed -e 's/213-kernel-v86b/214-kernel-v87/g; s/v86/v87/g; s/hbl=1 hbg=1 hch=1/hbx=1 hch=1/g' $H/payload-v86/mk-v86.sh > $H/payload-v87/mk-v87.sh
bash $H/payload-v87/mk-v87.sh > $H/payload-v87/mk-v87.log 2>&1
echo done > $H/mk87.done
