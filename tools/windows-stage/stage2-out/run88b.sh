#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk88b.done; exit 1; }
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd /root/stage2/device-tb375fc-17
git add -A; git commit -q -m "v88b: log budget (K-tl 200 lines htsyn+10..+25 >=1 MiB or >=1 ms, no per-frame K-flip, trace 100, touch dump default 40, mlogoff bit 16 drops pl: img/shadow)

sed -e "s/v88-kbuild/v88b-kbuild/g; s/215-kernel-v88/216-kernel-v88b/g; s/^# v88 kernel.*/# v88b kernel: v88 + log budget./" /root/stage2/v88-kbuild.sh > /root/stage2/v88b-kbuild.sh
bash /root/stage2/v88b-kbuild.sh
grep -q "build kernel rc=0" $LOG/216-kernel-v88b.log || fail kernel
mkdir -p $H/payload-v88b
sed -e 's/v83-menu/MKEEP/g; s/215-kernel-v88/216-kernel-v88b/g; s/v88/v88b/g; s/MKEEP/v88b-menu/g' $H/payload-v88/mk-v88.sh > $H/payload-v88b/mk-v88b.sh
sed -i "s/mlogoff=15/mlogoff=31/g" $H/payload-v88b/mk-v88b.sh
bash $H/payload-v88b/mk-v88b.sh > $H/payload-v88b/mk-v88b.log 2>&1
echo done > $H/mk88b.done
