#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk86.done; exit 1; }
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd /root/stage2/device-tb375fc-17
git diff 705fe49 --stat -- package/Tb375fcBattery.cpp | tail -1
git add -A; git commit -q -m "v86: hch alias for hakios-charger (one line on top of the signed-off 705fe49)

sed -e "s/v85-kbuild/v86-kbuild/g; s/211-kernel-v85/212-kernel-v86/g; s/^# v85 kernel.*/# v86 kernel: v85 + charger level 1 (705fe49) + hch alias./" /root/stage2/v85-kbuild.sh > /root/stage2/v86-kbuild.sh
bash /root/stage2/v86-kbuild.sh
grep -q "build kernel rc=0" $LOG/212-kernel-v86.log || fail kernel
mkdir -p $H/payload-v86
sed -e 's/gpu-owner-trust-v81/GKEEP/g; s/v83-menu/MKEEP/g; s/210-kernel-v83/212-kernel-v86/g; s/v84/v86/g; s/GKEEP/gpu-owner-trust-v81/g; s/MKEEP/v83-menu/g; s/hbl=1 hbg=1/hbl=1 hbg=1 hch=1/g' $H/payload-v84/mk-v84.sh > $H/payload-v86/mk-v86.sh
bash $H/payload-v86/mk-v86.sh > $H/payload-v86/mk-v86.log 2>&1
echo done > $H/mk86.done
