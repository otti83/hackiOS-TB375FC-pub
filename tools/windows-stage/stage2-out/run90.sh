#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk90.done; exit 1; }
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd /root/stage2/device-tb375fc-17
git add -A; git commit -q -m "v90: hakios-sched-ui.patch (stall dump with processor/type/bucket and per-core irq pcs; hsch Edge P->E edge), hpct (dom1/dom2 OPP share)

sed -e "s/v89b-kbuild/v90-kbuild/g; s/218-kernel-v89b/219-kernel-v90/g; s/^# v89b kernel.*/# v90 kernel: v89b + sched-ui patch + hpct./" /root/stage2/v89b-kbuild.sh > /root/stage2/v90-kbuild.sh
bash /root/stage2/v90-kbuild.sh
grep -q "build kernel rc=0" $LOG/219-kernel-v90.log || fail kernel
for p in "v90 hbx=1_hch=1_hsch=3" "v90o hbx=1_hch=1" "v90c hbx=1_hch=1_hpct=99"; do set -- $p; n=$1; a=${2//_/ }
  mkdir -p $H/payload-$n
  sed -e "s/gpu-owner-trust-v89/GKEEP/g; s/v88b-menu/MKEEP/g; s/218-kernel-v89b/KKEEP/g; s/v89/$n/g; s/KKEEP/219-kernel-v90/g; s/MKEEP/v88b-menu/g; s/GKEEP/gpu-owner-trust-v89/g; s/hbx=1 hch=1/$a/g" $H/payload-v89/mk-v89.sh > $H/payload-$n/mk-$n.sh
  bash $H/payload-$n/mk-$n.sh > $H/payload-$n/mk-$n.log 2>&1
done
echo done > $H/mk90.done
