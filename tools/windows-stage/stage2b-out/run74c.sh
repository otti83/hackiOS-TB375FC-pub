#!/bin/bash
S=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out
for n in 185-candidate-v74 186-candidate-v74g 187-candidate-v74h; do bash $S/fd/sources/$n.sh > /dev/null 2>&1; done
echo ok > $S/c74.done
