#!/bin/bash
cd /root
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out
for v in v74 v74g v74h; do bash $H/payload-$v/mk-$v.sh > $H/payload-$v/mk-$v.log 2>&1; done
echo done > $H/mk74.done
