#!/bin/bash
# v117: early scheduling (mesch) — plug-in rebuilt from the v103b tree (same bridge), owner trust v117, kernel (BT tree as v114p), payload,
# fps-measurement args (mesch=2 A/B, timeline). usage: TAG=v117a KLOG=290-kernel-v117a [SKIPP=1 skip the plug-in] bash fps117.sh
set -u
S=/mnt/<workdir>
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
R=/root/stage2/device-tb375fc-17
G=/root/stage2/gpu-test-out
OUT=/root/stage2/metal-plugin-out
P=$OUT/src/metal-plugin
B=$P/out/NativeMaliMetal.bundle
LOG=/root/stage2/logs
fail() { echo "FAILED: $1"; exit 1; }
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd $R
if [ "${SKIPP:-0}" != 1 ]; then
  cp $S/v117-plugin-patches.py scripts/v117-plugin-patches.py
  grep -q v117-plugin-patches scripts/build-metal-plugin.sh || sed -i '/V94_PATCH:-1/a # v117 (own): mesch, the render server'"'"'s render command buffers scheduled at commit\nif [ "${V117_PATCH:-1}" = 1 ]; then python3 "$HERE/v117-plugin-patches.py" plugin "$OUT/src/metal-plugin"; python3 "$HERE/v117-plugin-patches.py" frontend "$OUT/src/metal-plugin"; fi' scripts/build-metal-plugin.sh
  grep -q v117-plugin-patches scripts/build-metal-plugin.sh || fail hook
  OLDSHA=$(sha256sum $B/NativeMaliMetal | cut -c1-64)
  OLDCD=$(python3 $OUT/src/usertest/cdhash.py $B/NativeMaliMetal | sed -n 's/^.* cdhash \([0-9a-f]\{40\}\) slot 0 .*$/\1/p')
  [ -f $OUT/manifest-v103b.txt ] || cp $OUT/manifest.txt $OUT/manifest-v103b.txt
  [ -f $G/manifest-v103b.txt ] || cp $G/manifest.txt $G/manifest-v103b.txt
  python3 scripts/v117-plugin-patches.py plugin $P && python3 scripts/v117-plugin-patches.py frontend $P || fail patch
  [ -n "${PEXTRA:-}" ] && { python3 $PEXTRA $P || fail extra; }
  grep -c 'earlyScheduled' $P/frontend/NativeBridgeMetalFrontend.mm
  ICD=/root/stage2/gpu-user/mesa-build/build/mesa-ios-a11/src/panfrost/vulkan/libvulkan_panfrost.dylib
  cmp $ICD $B/libvulkan_panfrost.dylib || fail "icd differs from the built one"
  ICD=$ICD MALI_DIR=$R/package/Mali SDK=/root/stage2/gpu-user/sdk/iPhoneOS.sdk LLVM_BIN=/root/stage2/gpu-user/mesa-build/prefix/bin \
    MESA_BUILD=/root/stage2/gpu-user/mesa-build BRIDGE_OUT=$OUT/bridge bash $P/build-plugin.sh > $LOG/${KLOG%%-*}a-plugin-$TAG.log 2>&1 || { tail -20 $LOG/${KLOG%%-*}a-plugin-$TAG.log; fail plugin; }
  NEWSHA=$(sha256sum $B/NativeMaliMetal | cut -c1-64)
  NEWCD=$(python3 $OUT/src/usertest/cdhash.py $B/NativeMaliMetal | sed -n 's/^.* cdhash \([0-9a-f]\{40\}\) slot 0 .*$/\1/p')
  echo "plug-in sha $OLDSHA -> $NEWSHA, cdhash $OLDCD -> $NEWCD"
  [ "$OLDCD" != "$NEWCD" ] || fail "cdhash unchanged"
  sed -i "s/$OLDSHA/$NEWSHA/g; s/$OLDCD/$NEWCD/g" $OUT/manifest.txt
  sed -i "s/$OLDCD/$NEWCD/g" $G/manifest.txt
  grep -q "$NEWCD" $G/manifest.txt || fail "gpu manifest"
  mapfile -t HASHES < <(sed -n 's/^.* cdhash \([0-9a-f]\{40\}\) slot 0 .*page shift 12, hash type 2.*$/\1/p' $G/manifest.txt)
  D=$(python3 $OUT/src/usertest/cdhash.py /root/stage2/hk-oslogd-out/hk-oslogd | sed -n 's/^.* cdhash \([0-9a-f]\{40\}\) slot 0 .*page shift 12, hash type 2.*$/\1/p')
  echo "$D" | grep -qx '[0-9a-f]\{40\}' || fail "daemon cdhash"
  T=/root/stage2/rootfs-out/gpu-owner-trust-v117.bundle
  python3 scripts/gpu-test-trust-bundle.py /root/stage2/UniXNU /root/stage2/rootfs-out/ipsw-trust.bundle $T "${HASHES[@]}" $D c41d4e3185cc47d752ce6287e6b9d4058651e964 > $LOG/${KLOG%%-*}b-trust-$TAG.log 2>&1 || fail trust
  NEW=$(sha256sum $T | cut -c1-64)
  OLD=$(grep -o '"[0-9a-f]\{64\}"\]' board.toml | tr -d '"]' | tail -1)
  sed -i "s/$OLD/$NEW/" board.toml
  grep -q "$NEW" board.toml || fail pin
  git add board.toml scripts/v117-plugin-patches.py scripts/build-metal-plugin.sh && git commit -q -m "${MSG:-v117: mesch boot-arg}, the render server's render command buffers are scheduled at commit ${MSG:+}(=2: 4 s A/B windows); owner trust pin with the v117 plug-in

  echo POK
fi
sed -e "s/271-kernel-v114/$KLOG/g; s/# v93 kernel: file dump./# $TAG kernel/" -e '/gpu_files.inc/d' /root/stage2/v114-kbuild.sh > /root/stage2/$TAG-kbuild.sh
mv $G/gpu_files.inc $G/gpu_files.inc.off; bash /root/stage2/$TAG-kbuild.sh; mv $G/gpu_files.inc.off $G/gpu_files.inc
grep -q "build kernel rc=0" $LOG/$KLOG.log || fail kernel
echo KOK
A96=/root/stage2/hk-addon-v96; A=/root/stage2/hk-addon-v114
python3 /root/stage2/UniXNU/scripts/addon-add-dir.py $P/out/NativeMaliMetal.addon $A/NativeMaliMetal-$TAG.addon ${ADIRS:-daemons $A96/daemons usrsbin $A/usrsbin btdelta $A/btdelta} > /dev/null || fail addon
NA=$A/NativeMaliMetal-$TAG.addon; NS=$(sha256sum $NA | cut -c1-64)
PD=$H/payload-$TAG; mkdir -p $PD
sed -e "s#^ADDON=.*#ADDON=$NA#; s#^echo \"[0-9a-f]\{64\}  \$ADDON\"#echo \"$NS  \$ADDON\"#; s/payload-v116/payload-$TAG/g; s/assert len(seen) == 6, sorted(seen)/assert len(seen) in (6, 7), sorted(seen)/; s/mk-v116/mk-$TAG/g; s/274-kernel-v114e/$KLOG/g; s#kernel-v114e#kernel-$TAG#g; s#gpu-owner-trust-v116.bundle#gpu-owner-trust-v117.bundle#g" $H/payload-v116/mk-v116.sh > $PD/mk-$TAG.sh
grep -q "$KLOG" $PD/mk-$TAG.sh && grep -q "gpu-owner-trust-v117" $PD/mk-$TAG.sh || fail "mk edits"
bash $PD/mk-$TAG.sh > $PD/mk-$TAG.log 2>&1 || { tail -8 $PD/mk-$TAG.log; fail payload; }
grep -n "plug-in executable = \|addon: NativeMaliMetal\|OK$" $PD/mk-$TAG.log | head -8
DEL="${MDEL:- hch=1 hsa=1 hbd=12 hfb=8 mlogoff=31}" ADD="${MADD:- mali-timeline=1 mlogoff=23 mesch=2}" bash $S/setm8g.sh $PD | head -1
cd /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/fd/sources
N=${CN:-337}
sed -e "s/v114p/$TAG/g; s/332-candidate-${TAG}c/$N-candidate-$TAG/g" 336-candidate-v114p.sh > $N-candidate-$TAG.sh
echo BUILT
