#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk86b.done; exit 1; }
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd /root/stage2/device-tb375fc-17
sed -e "s/v86-kbuild/v86b-kbuild/g; s/212-kernel-v86/213-kernel-v86b/g; s/^# v86 kernel.*/# v86b kernel: v86 + backlight af84b6e nits mapping./" /root/stage2/v86-kbuild.sh > /root/stage2/v86b-kbuild.sh
bash /root/stage2/v86b-kbuild.sh
grep -q "build kernel rc=0" $LOG/213-kernel-v86b.log || fail kernel
mkdir -p $H/payload-v86 $H/payload-v85e $H/payload-v85f
sed -e 's/212-kernel-v86/213-kernel-v86b/g' $H/payload-v86/mk-v86.sh > /tmp/mk-v86.new && cp /tmp/mk-v86.new $H/payload-v86/mk-v86.sh
for p in "v85e 0" "v85f 4"; do set -- $p; v=$1; h=$2
  sed -e "s/211-kernel-v85/213-kernel-v86b/g; s/v85a/$v/g; s/hbp=1/hbp=$h/g" $H/payload-v85a/mk-v85a.sh > $H/payload-$v/mk-$v.sh
done
for v in v86 v85e v85f; do bash $H/payload-$v/mk-$v.sh > $H/payload-$v/mk-$v.log 2>&1; done
echo done > $H/mk86b.done
