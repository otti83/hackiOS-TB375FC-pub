#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
R=/root/stage2/device-tb375fc-17
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk82.done; exit 1; }
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd $R
git add -A; git commit -q -m "v82: boot-arg hbx=1 (backlight mode 2 level 1000 + battery gauge, 6 B), ring markers before each MMIO/shared-memory access after ACTIVE_SLEEP_CONTROL and around Mali's first GPU reads, 50 ms quiet + MFG gate re-read before Mali

sed -e "s/v81-kbuild/v82-kbuild/g; s/208-kernel-v81/209-kernel-v82/g; s/^# v81 kernel.*/# v82 kernel: v81 + hbx alias + GPU power-up ring markers./" /root/stage2/v81-kbuild.sh > /root/stage2/v82-kbuild.sh
bash /root/stage2/v82-kbuild.sh
grep -q "build kernel rc=0" $LOG/209-kernel-v82.log || fail kernel
for v in v81 v81n v81c v81bl; do n=${v/v81/v82}; mkdir -p $H/payload-$n
  sed -e 's/gpu-owner-trust-v81/GOTKEEP/g; s/v81-menu/VMENUKEEP/g; s/v80-menu/V80MENUKEEP/g; s/208-kernel-v81/209-kernel-v82/g; s/v81/v82/g; s/GOTKEEP/gpu-owner-trust-v81/g; s/VMENUKEEP/v81-menu/g; s/V80MENUKEEP/v80-menu/g' $H/payload-$v/mk-$v.sh > $H/payload-$n/mk-$n.sh
  if [ $v = v81bl ]; then sed -i "s/hbl=2 hbll=1000 hbg=1/hbx=1/g" $H/payload-$n/mk-$n.sh
  else
    sed -i "s#^\(MPL=[0-9]* \)\?bash /root/stage2/device-tb375fc-17/scripts/v81-menu.sh#\1MEXTRA=' hbx=1' bash /root/stage2/device-tb375fc-17/scripts/v81-menu.sh#; s#\( mpl=[0-9]*\)'\$#\1 hbx=1'#" $H/payload-$n/mk-$n.sh
  fi
  bash $H/payload-$n/mk-$n.sh > $H/payload-$n/mk-$n.log 2>&1
done
echo done > $H/mk82.done
