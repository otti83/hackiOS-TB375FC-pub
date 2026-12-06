#!/bin/bash
S=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out
for n in 192-candidate-v76 193-candidate-v76o; do bash $S/fd/sources/$n.sh > /dev/null 2>&1; done
echo ok > $S/c76.done
