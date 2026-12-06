#!/bin/bash
set -u
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
R=/root/stage2/device-tb375fc-17
LOG=/root/stage2/logs
T=/mnt/i/hakios-archive/20261202/stage2-out/payload-v77/mk-v77.sh
fail() { echo "FAILED: $1" > $H/mk80.done; exit 1; }
mountpoint -q /mnt/i || mount -t drvfs 'I:' /mnt/i
cd $R
python3 /mnt/c/Users/<user>/AppData/Local/Temp/fix80m.py || fail menu
git add -A; git commit -q -m "v80: backlight + battery drivers merged, review fixes (IOPlatformExpert include, volatile increments, i2c clock gate check, PWM gate log), v80 menu

sed -e "s/v77-kbuild/v80-kbuild/g; s/201-kernel-v77/207-kernel-v80/g; s/^# v77 kernel.*/# v80 kernel: v79f + backlight + battery drivers./" /root/stage2/v77-kbuild.sh > /root/stage2/v80-kbuild.sh
bash /root/stage2/v80-kbuild.sh
grep -q "build kernel rc=0" $LOG/207-kernel-v80.log || fail kernel
ADD=$(sha256sum /root/stage2/metal-plugin-out/src/metal-plugin/out/NativeMaliMetal.addon | cut -c1-64)
OLDADD=$(grep -o 'echo "[0-9a-f]\{64\}  $ADDON"' $T | grep -o '[0-9a-f]\{64\}')
mkdir -p $H/payload-v80 $H/payload-v80b
for v in v80 v80b; do
  sed -e "s/payload-v77/payload-$v/g; s/mk-v77/mk-$v/g; s/201-kernel-v77/207-kernel-v80/g; s/kernel-v77\b/kernel-v80/g; s/v77-menu/v80-menu/g; s/gpu-owner-trust-v77.bundle/gpu-owner-trust-v79f.bundle/; s/$OLDADD/$ADD/" $T > $H/payload-$v/mk-$v.sh
done
python3 - <<'PY'
H = '/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/'
old_a = ".replace(' hfb=385 ', ' hfb=8 ', 1) + ' hperf=7 mq=1 mlogoff=15 htsyn=150 htpg=20 mclk=1 mpl=41'"
for v, args in (('v80', ' hakios-backlight=1 hakios-battery-gauge=1'), ('v80b', ' hakios-backlight=2 hakios-bl-level=1000')):
    p = H + 'payload-%s/mk-%s.sh' % (v, v)
    s = open(p).read()
    assert s.count(old_a) == 1, (v, s.count(old_a))
    s = s.replace(old_a, ".replace(' hfb=385 htdump=40', ' hfb=0', 1) + ' hperf=7 mq=1 mlogoff=15" + args + "'")
    menu = 'bash /root/stage2/device-tb375fc-17/scripts/v80-menu.sh $d/payload.img'
    assert s.count('bash /root/stage2/device-tb375fc-17/scripts/v80-menu.sh $d/payload.img') == 1
    if v == 'v80b':
        s = s.replace(menu, "V80ARGS=' hakios-backlight=2 hakios-bl-level=1000' " + menu)
    open(p, 'w').write(s)
print('mk ok')
PY
bash $H/payload-v80/mk-v80.sh > $H/payload-v80/mk-v80.log 2>&1
bash $H/payload-v80b/mk-v80b.sh > $H/payload-v80b/mk-v80b.log 2>&1
echo done > $H/mk80.done
