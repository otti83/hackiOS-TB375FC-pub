#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk85.done; exit 1; }
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd /root/stage2/device-tb375fc-17
sed -e "s/v83-kbuild/v85-kbuild/g; s/210-kernel-v83/211-kernel-v85/g; s/^# v83 kernel.*/# v85 kernel: v84 + backlight hbp bisect mask./" /root/stage2/v83-kbuild.sh > /root/stage2/v85-kbuild.sh
bash /root/stage2/v85-kbuild.sh
grep -q "build kernel rc=0" $LOG/211-kernel-v85.log || fail kernel
n=1
for s in a:1 b:2 c:4 d:8; do x=${s%%:*}; p=${s##*:}; v=v85$x; mkdir -p $H/payload-$v
  sed -e 's/gpu-owner-trust-v81/GKEEP/g; s/v83-menu/MKEEP/g; s/210-kernel-v83/211-kernel-v85/g; s/v84/'$v'/g; s/GKEEP/gpu-owner-trust-v81/g; s/MKEEP/v83-menu/g; s/hbl=1 hbg=1/hbx=1 hbp='$p'/g' $H/payload-v84/mk-v84.sh > $H/payload-$v/mk-$v.sh
  bash $H/payload-$v/mk-$v.sh > $H/payload-$v/mk-$v.log 2>&1
done
echo done > $H/mk85.done
