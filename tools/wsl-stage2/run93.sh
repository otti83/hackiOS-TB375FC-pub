#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk93.done; exit 1; }
rm -f $H/mk93.done
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd /root/stage2/device-tb375fc-17
git add -A; git commit -q -m "v93g: (reviewer rounds 1-6: union down on double failure) os_log mirror of chronod / pkd (addon launchd plists, OS_ACTIVITY_DT_MODE) and hakios_dump_file_lines (K-ulog at hulog s)

sed -e "s/222-kernel-v92/223-kernel-v93/g; s/^# v92 kernel.*/# v93 kernel: file dump./" /root/stage2/v92-kbuild.sh > /root/stage2/v93-kbuild.sh
bash /root/stage2/v93-kbuild.sh
grep -q "build kernel rc=0" $LOG/223-kernel-v93.log || fail kernel
n=v93; mkdir -p $H/payload-$n
NA=/root/stage2/hk-addon-v93/NativeMaliMetal-v93.addon; NS=$(sha256sum $NA | cut -c1-64)
sed -e "s/219-kernel-v90/223-kernel-v93/g; s/v90o/$n/g; s/hbx=1 hch=1/hbx=1 hch=1 hsa=1/g; s#^ADDON=.*#ADDON=$NA#; s/534dd9bff9b1d0de211f8b12c510012125f8264071905ccff69ac5616e06631a/$NS/; s/assert len(seen) == 3, sorted(seen)/assert len(seen) == 6, sorted(seen)/" $H/payload-v90o/mk-v90o.sh > $H/payload-$n/mk-$n.sh
grep -c "$NS\|len(seen) == 5\|hk-addon-v93" $H/payload-$n/mk-$n.sh
bash $H/payload-$n/mk-$n.sh > $H/payload-$n/mk-$n.log 2>&1 || fail "payload $n"
echo done > $H/mk93.done
