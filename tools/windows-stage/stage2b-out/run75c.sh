#!/bin/bash
S=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out
for n in 188-candidate-v75 189-candidate-v75c; do bash $S/fd/sources/$n.sh > /dev/null 2>&1; done
echo ok > $S/c75.done
