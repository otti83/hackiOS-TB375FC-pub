#!/bin/bash
cd /root
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
until grep -q "^end " /root/stage2/logs/198-kernel-v75.log; do sleep 10; done
grep -q "build kernel rc=0" /root/stage2/logs/198-kernel-v75.log || { echo kernel failed > $H/mk75.done; exit 1; }
for v in v75 v75c; do bash $H/payload-$v/mk-$v.sh > $H/payload-$v/mk-$v.log 2>&1; done
echo done > $H/mk75.done
