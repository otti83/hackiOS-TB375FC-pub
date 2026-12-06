#!/bin/bash
S=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out
until [ -f /mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/mk77b.done ]; do sleep 10; done
bash $S/fd/sources/195-candidate-v77b.sh > /dev/null 2>&1
echo ok > $S/c77b.done
