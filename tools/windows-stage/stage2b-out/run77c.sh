#!/bin/bash
S=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out
bash $S/fd/sources/194-candidate-v77.sh > /dev/null 2>&1
echo ok > $S/c77.done
