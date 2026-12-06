#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
T=/mnt/i/hakios-archive/20261202/stage2-out/payload-v77/mk-v77.sh
ADD=$(sha256sum /root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.addon | cut -c1-64)
OLDADD=$(grep -o 'echo "[0-9a-f]\{64\}  $ADDON"' $T | grep -o '[0-9a-f]\{64\}')
mkdir -p $H/payload-v79 $H/payload-v79a
sed -e "s/payload-v77/payload-v79/g; s/mk-v77/mk-v79/g; s/201-kernel-v77/205-kernel-v79/g; s/kernel-v77\b/kernel-v79/g; s/v77-menu/v79-menu/g; s/gpu-owner-trust-v77.bundle/gpu-owner-trust-v79.bundle/; s/$OLDADD/$ADD/; s/mclk=1 mpl=41'/mclk=1 mpl=233'/" $T > $H/payload-v79/mk-v79.sh
sed -e "s/payload-v77/payload-v79a/g; s/mk-v77/mk-v79a/g; s/201-kernel-v77/205-kernel-v79/g; s/kernel-v77\b/kernel-v79/g; s/v77-menu/v79-menu/g; s/gpu-owner-trust-v77.bundle/gpu-owner-trust-v79.bundle/; s/$OLDADD/$ADD/; s/mclk=1 mpl=41'/mclk=1 mpl=489'/; s#^bash /root/stage2/device-tb375fc-17/scripts/v79-menu.sh#MPL=489 bash /root/stage2/device-tb375fc-17/scripts/v79-menu.sh#" $T > $H/payload-v79a/mk-v79a.sh
bash $H/payload-v79/mk-v79.sh > $H/payload-v79/mk-v79.log 2>&1
bash $H/payload-v79a/mk-v79a.sh > $H/payload-v79a/mk-v79a.log 2>&1
echo done2 > $H/mk79t.done
