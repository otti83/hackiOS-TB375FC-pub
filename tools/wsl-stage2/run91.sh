#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk91.done; exit 1; }
rm -f $H/mk91.done
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd /root/stage2/device-tb375fc-17
git add -A; git commit -q -m "v91: hitch timeline (log only): hakios-hitch-trace.patch sampler + Tb375fcTouchDiag hht=N (SB main state, per-core owner, offers/submits/HID on one clock)

sed -e "s/v90-kbuild/v91-kbuild/g; s/219-kernel-v90/220-kernel-v91/g; s/^# v90 kernel.*/# v91 kernel: v90 + hitch timeline./; s/grep -q hakios-freeze-diag.patch/grep -q hakios-hitch-trace.patch/" /root/stage2/v90-kbuild.sh > /root/stage2/v91-kbuild.sh
bash /root/stage2/v91-kbuild.sh
grep -q "build kernel rc=0" $LOG/220-kernel-v91.log || fail kernel
for p in "v91 hbx=1_hch=1_hht=8" "v91c hbx=1_hch=1_hht=8_hpct=99"; do set -- $p; n=$1; a=${2//_/ }
  mkdir -p $H/payload-$n
  sed -e "s/219-kernel-v90/220-kernel-v91/g; s/v90o/$n/g; s/hbx=1 hch=1/$a/g" $H/payload-v90o/mk-v90o.sh > $H/payload-$n/mk-$n.sh
  bash $H/payload-$n/mk-$n.sh > $H/payload-$n/mk-$n.log 2>&1 || fail "payload $n"
  grep -c -a "K-ht: swipe %u start" $H/payload-$n/payload-kernel.macho >> $H/payload-$n/mk-$n.log
done
echo done > $H/mk91.done
