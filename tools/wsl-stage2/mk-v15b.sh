#!/bin/bash
# v15 payload (UniXNU-Build, after 116-kernel-v15b): unixnu payload, the v15 menu (default s: Mt6897Ufs read-only block device), the K-entry crumb.
# (default u), then the K-entry crumb. The unique chip id seed is read from a file, never printed.
set -euo pipefail
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
O=/root/stage2/UniXNU/out/tb375fc/ipados-17.7.11-21H461/tb375fc
export MTOOLS_SKIP_CHECK=1
grep -q 'build kernel rc=0' /root/stage2/logs/116-kernel-v15b.log
cp /mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/scripts/v15b-menu.sh /root/stage2/device-tb375fc-17/scripts/
cp $O/kernel/kernel.macho $H/kernel-v15b/kernel.macho
cp $O/tree/build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837.unstripped.noctf $H/kernel-v15b/
sha256sum $H/kernel-v15b/kernel.macho
cd /root/stage2/UniXNU
./unixnu build payload -D /root/stage2/device-tb375fc-17 --owner-trust-cache /root/stage2/rootfs-out/trustcache.bundle \
	--data-ramdisk /root/stage2/rootfs-out/root.img --unique-chip-id "$(cat /root/stage2/unique-chip-id.txt)" \
	--uefi /root/stage1d/work-alpha/Mu-Silicium 2>&1 | grep -v -i 'unique-chip-id' | tail -3
d=$H/payload-v15b
cp $O/payload/payload.img $d/payload.img
cp $O/payload/payload.json $d/payload-framework.json
bash /root/stage2/device-tb375fc-17/scripts/v15b-menu.sh $d/payload.img > $d/menu.log
tail -1 $d/menu.log
W=$(mktemp -d)
mcopy -n -i $d/payload.img ::/EFI/UniXNU/Payloads/kernel.macho $W/k < /dev/null
python3 /root/stage2/device-tb375fc-17/scripts/kentry-crumb.py $W/k
mdel -i $d/payload.img ::/EFI/UniXNU/Payloads/kernel.macho < /dev/null
mcopy -i $d/payload.img $W/k ::/EFI/UniXNU/Payloads/kernel.macho < /dev/null
rm -rf $W
fsck.fat -n $d/payload.img | tail -1
mcopy -n -i $d/payload.img ::/EFI/UniXNU/unixnu.toml $d/unixnu.toml < /dev/null
mcopy -n -i $d/payload.img ::/EFI/UniXNU/Payloads/kernel.macho $d/payload-kernel.macho < /dev/null
grep '^default' $d/unixnu.toml
sha256sum $d/payload.img $d/payload-kernel.macho
echo "== per file vs v15"
mdir -/ -b -i $d/payload.img ::/ < /dev/null | sort > /tmp/b.list
while read -r f; do
	case "$f" in */) continue ;; esac
	mcopy -n -i $H/payload-v15/payload.img "$f" /tmp/fa < /dev/null
	mcopy -n -i $d/payload.img "$f" /tmp/fb < /dev/null
	cmp -s /tmp/fa /tmp/fb && echo "same    $f" || echo "DIFFERS $f"
done < /tmp/b.list
diff $H/payload-v15/unixnu.toml $d/unixnu.toml > $d/toml-vs-v15.diff || true
