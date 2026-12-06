#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
R=/root/stage2/device-tb375fc-17
S=/mnt/<workdir>
LOG=/root/stage2/logs
fail() { echo "FAILED: $1" > $H/mk94.done; exit 1; }
rm -f $H/mk94.done
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd $R
cp $S/v94-plugin-patches.py scripts/v94-plugin-patches.py
grep -q v94-plugin-patches scripts/build-metal-plugin.sh || sed -i '/^if \[ "${V81_PATCH:-1}" = 1 \]; then python3 "$HERE\/v81-plugin-patches.py" plugin/a # v94 (own): os_log hook in WidgetRenderer / SpringBoard (mpl bit 1024)\nif [ "${V94_PATCH:-1}" = 1 ]; then python3 "$HERE/v94-plugin-patches.py" plugin "$OUT/src/metal-plugin"; fi' scripts/build-metal-plugin.sh
grep -c v94-plugin-patches scripts/build-metal-plugin.sh
grep -q 'v94: the plug-in' package/Mali/Mali.cpp || python3 $S/mali94.py
git add -A; git commit -q -m "v94: plug-in os_log hook in WidgetRenderer / SpringBoard (mpl bit 1024), ol: rows through the Mali log filter

( echo "start $(date -u +%FT%TZ)"; bash scripts/build-metal-plugin.sh; echo "build-metal-plugin rc=$?" ) > $LOG/225a-metal-plugin-v94.log 2>&1
grep -q "build-metal-plugin rc=0" $LOG/225a-metal-plugin-v94.log || fail plugin
grep -a -c 'ol: hook installed' /root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.bundle/NativeMaliMetal >> $LOG/225a-metal-plugin-v94.log
( echo "start $(date -u +%FT%TZ)"; ICD=panvk ICD_IN_KERNEL=0 PLUGIN_EXE=/root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.bundle/NativeMaliMetal bash scripts/build-gpu-test.sh; echo "build-gpu-test rc=$?" ) > $LOG/225b-gpu-test-v94.log 2>&1
grep -q "build-gpu-test rc=0" $LOG/225b-gpu-test-v94.log || fail gpu-test
sha256sum /root/stage2/gpu-test-out/gpu_files.inc | grep -q '^b306b3cc' || fail gpu_files.inc
cp /root/stage2/gpu-test-out/gpu-owner-trust.bundle /root/stage2/rootfs-out/gpu-owner-trust-v94.bundle
NEW=$(sha256sum /root/stage2/rootfs-out/gpu-owner-trust-v94.bundle | cut -c1-64)
OLD=$(grep -o '"[0-9a-f]\{64\}"\]' board.toml | tr -d '"]' | tail -1)
sed -i "s/$OLD/$NEW/" board.toml
grep -q "$NEW" board.toml || fail pin
git add -A board.toml; git commit -q -m "v94: owner trust pin for the v94 plug-in

sed -e "s/224-kernel-v93h/225-kernel-v94/g" /root/stage2/v93h-kbuild.sh > /root/stage2/v94-kbuild.sh
bash /root/stage2/v94-kbuild.sh
grep -q "build kernel rc=0" $LOG/225-kernel-v94.log || fail kernel
A=/root/stage2/hk-addon-v93; P=/root/stage2/metal-plugin-out/src/metal-plugin/out
python3 /root/stage2/UniXNU/scripts/addon-add-dir.py $P/NativeMaliMetal.addon /root/stage2/hk-addon-v93/NativeMaliMetal-v94.addon ulog $A/ulog daemons $A/daemons || fail addon
n=v94; mkdir -p $H/payload-$n
NA=/root/stage2/hk-addon-v93/NativeMaliMetal-v94.addon; NS=$(sha256sum $NA | cut -c1-64)
sed -e "s/gpu-owner-trust-v89/gpu-owner-trust-v94/g; s/219-kernel-v90/225-kernel-v94/g; s/v90o/$n/g; s/hbx=1 hch=1/hbx=1 hch=1 hsa=1/g; s/mpl=619/mpl=1643/g; s/MEXTRA=/MPL=1643 MEXTRA=/; s#^ADDON=.*#ADDON=$NA#; s/534dd9bff9b1d0de211f8b12c510012125f8264071905ccff69ac5616e06631a/$NS/; s/assert len(seen) == 3, sorted(seen)/assert len(seen) == 6, sorted(seen)/" $H/payload-v90o/mk-v90o.sh > $H/payload-$n/mk-$n.sh
bash $H/payload-$n/mk-$n.sh > $H/payload-$n/mk-$n.log 2>&1 || fail "payload $n"
echo done > $H/mk94.done
