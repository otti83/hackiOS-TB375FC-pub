#!/bin/bash
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
T=/mnt/i/hakios-archive/20261202/stage2-out/payload-v77/mk-v77.sh
ADD=$(sha256sum /root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.addon | cut -c1-64)
OLDADD=$(grep -o 'echo "[0-9a-f]\{64\}  $ADDON"' $T | grep -o '[0-9a-f]\{64\}')
for pair in "v79f 233" "v79fa 489"; do set -- $pair; v=$1; m=$2
  mkdir -p $H/payload-$v
  sed -e "s/payload-v77/payload-$v/g; s/mk-v77/mk-$v/g; s/201-kernel-v77/207-kernel-v80/g; s/kernel-v77\b/kernel-$v/g; s/v77-menu/v79-menu/g; s/gpu-owner-trust-v77.bundle/gpu-owner-trust-v79f.bundle/; s/$OLDADD/$ADD/; s/mclk=1 mpl=41'/mclk=1 mpl=$m'/" $T > $H/payload-$v/mk-$v.sh
  [ $v = v79fa ] && sed -i "s#^bash /root/stage2/device-tb375fc-17/scripts/v79-menu.sh#MPL=489 bash /root/stage2/device-tb375fc-17/scripts/v79-menu.sh#" $H/payload-$v/mk-$v.sh
  bash $H/payload-$v/mk-$v.sh > $H/payload-$v/mk-$v.log 2>&1
done
echo ok > $H/mk79p.done
