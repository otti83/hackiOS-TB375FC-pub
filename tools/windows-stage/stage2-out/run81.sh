#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
R=/root/stage2/device-tb375fc-17
LOG=/root/stage2/logs
T=/mnt/i/hakios-archive/20261202/stage2-out/payload-v77/mk-v77.sh
fail() { echo "FAILED: $1" > $H/mk81.done; exit 1; }
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd $R
cp /mnt/c/Users/<user>/Desktop/HakiOS/notes/display/v81-plugin-patches.py scripts/v81-plugin-patches.py
python3 /mnt/c/Users/<user>/AppData/Local/Temp/fix81.py || fail edits
python3 - <<'PY'
def edit(p, pairs):
    s = open(p).read()
    for a, b in pairs:
        assert s.count(a) == 1, (p, a[:70], s.count(a))
        s = s.replace(a, b)
    open(p, 'w').write(s)
edit('scripts/build-metal-plugin.sh', [
 ('if [ "${V79_PATCH:-1}" = 1 ]; then python3 "$HERE/v79-plugin-patches.py" plugin "$OUT/src/metal-plugin"; python3 "$HERE/v79-plugin-patches.py" frontend "$OUT/src/metal-plugin"; fi\n',
  'if [ "${V79_PATCH:-1}" = 1 ]; then python3 "$HERE/v79-plugin-patches.py" plugin "$OUT/src/metal-plugin"; python3 "$HERE/v79-plugin-patches.py" frontend "$OUT/src/metal-plugin"; fi\n# v81 (own): M2V_HALF_NATIVE (mpl bit 512)\nif [ "${V81_PATCH:-1}" = 1 ]; then python3 "$HERE/v81-plugin-patches.py" plugin "$OUT/src/metal-plugin"; fi\n'),
 ('if [ "${V79_PATCH:-1}" = 1 ]; then python3 "$HERE/v79-plugin-patches.py" rust "$M2V"; fi\n',
  'if [ "${V79_PATCH:-1}" = 1 ]; then python3 "$HERE/v79-plugin-patches.py" rust "$M2V"; fi\nif [ "${V81_PATCH:-1}" = 1 ]; then python3 "$HERE/v81-plugin-patches.py" rust "$M2V"; fi\n')])
d = 'scripts/'
s = open(d + 'v79-menu.sh').read()
a = "' htsyn=150 htpg=20 mclk=1 mpl=' + os.environ.get('MPL', '233')"
assert s.count(a) == 1
s = s.replace(a, "' htsyn=150 htpg=20 mpl=' + os.environ.get('MPL', '617')")
open(d + 'v81-menu.sh', 'w').write(s)
print('menu ok')
PY
git add -A; git commit -q -m "v81: backlight and battery logging (written levels with readback, iPadOS requests, 30 s / 60 s summaries), short boot-arg aliases, M2V_HALF_NATIVE (mpl bit 512), v81 menu

( echo "start $(date -u +%FT%TZ)"; bash scripts/build-metal-plugin.sh; echo "build-metal-plugin rc=$?" ) > $LOG/208a-metal-plugin-v81.log 2>&1
grep -q "build-metal-plugin rc=0" $LOG/208a-metal-plugin-v81.log || fail plugin
( echo "start $(date -u +%FT%TZ)"; ICD=panvk ICD_IN_KERNEL=0 PLUGIN_EXE=/root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.bundle/NativeMaliMetal bash scripts/build-gpu-test.sh; echo "build-gpu-test rc=$?" ) > $LOG/208b-gpu-test-v81.log 2>&1
grep -q "build-gpu-test rc=0" $LOG/208b-gpu-test-v81.log || fail gpu-test
sha256sum /root/stage2/gpu-test-out/gpu_files.inc | grep -q '^b306b3cc' || fail gpu_files.inc
cp /root/stage2/gpu-test-out/gpu-owner-trust.bundle /root/stage2/rootfs-out/gpu-owner-trust-v81.bundle
NEW=$(sha256sum /root/stage2/rootfs-out/gpu-owner-trust-v81.bundle | cut -c1-64)
OLD=$(grep -o '"[0-9a-f]\{64\}"\]' board.toml | tr -d '"]' | tail -1)
sed -i "s/$OLD/$NEW/" board.toml
grep -q "$NEW" board.toml || fail pin
git add -A board.toml; git commit -q -m "v81: owner trust pin for the v81 plug-in

sed -e "s/v77-kbuild/v81-kbuild/g; s/201-kernel-v77/208-kernel-v81/g; s/^# v77 kernel.*/# v81 kernel: v80 + backlight\/battery logging./" /root/stage2/v77-kbuild.sh > /root/stage2/v81-kbuild.sh
bash /root/stage2/v81-kbuild.sh
grep -q "build kernel rc=0" $LOG/208-kernel-v81.log || fail kernel
ADD=$(sha256sum /root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.addon | cut -c1-64)
OLDADD=$(grep -o 'echo "[0-9a-f]\{64\}  $ADDON"' $T | grep -o '[0-9a-f]\{64\}')
mkdir -p $H/payload-v81 $H/payload-v81n $H/payload-v81bl
for pair in "v81 617" "v81n 105"; do set -- $pair; v=$1; m=$2
  sed -e "s/payload-v77/payload-$v/g; s/mk-v77/mk-$v/g; s/201-kernel-v77/208-kernel-v81/g; s/kernel-v77\b/kernel-$v/g; s/v77-menu/v81-menu/g; s/gpu-owner-trust-v77.bundle/gpu-owner-trust-v81.bundle/; s/$OLDADD/$ADD/; s/htpg=20 mclk=1 mpl=41'/htpg=20 mpl=$m'/" $T > $H/payload-$v/mk-$v.sh
  [ $v = v81n ] && sed -i "s#^bash /root/stage2/device-tb375fc-17/scripts/v81-menu.sh#MPL=105 bash /root/stage2/device-tb375fc-17/scripts/v81-menu.sh#" $H/payload-$v/mk-$v.sh
done
sed -e "s/payload-v77/payload-v81bl/g; s/mk-v77/mk-v81bl/g; s/201-kernel-v77/208-kernel-v81/g; s/kernel-v77\b/kernel-v81bl/g; s/v77-menu/v80-menu/g; s/gpu-owner-trust-v77.bundle/gpu-owner-trust-v81.bundle/; s/$OLDADD/$ADD/" $T > $H/payload-v81bl/mk-v81bl.sh
python3 - <<'PY'
H = '/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/'
p = H + 'payload-v81bl/mk-v81bl.sh'
s = open(p).read()
old = ".replace(' hfb=385 ', ' hfb=8 ', 1) + ' hperf=7 mq=1 mlogoff=15 htsyn=150 htpg=20 mclk=1 mpl=41'"
assert s.count(old) == 1
s = s.replace(old, ".replace(' hfb=385 htdump=40', ' hfb=0', 1) + ' hperf=7 mq=1 mlogoff=15 hbl=2 hbll=1000 hbg=1'")
menu = 'bash /root/stage2/device-tb375fc-17/scripts/v80-menu.sh $d/payload.img'
assert s.count(menu) == 1
s = s.replace(menu, "V80ARGS=' hbl=2 hbll=1000 hbg=1' " + menu)
open(p, 'w').write(s)
print('mk ok')
PY
for v in v81 v81n v81bl; do bash $H/payload-$v/mk-$v.sh > $H/payload-$v/mk-$v.log 2>&1; done
echo done > $H/mk81.done
