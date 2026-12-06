#!/bin/bash
S=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out
for n in 190-candidate-v75b 191-candidate-v75cb; do bash $S/fd/sources/$n.sh > /dev/null 2>&1; done
echo ok > $S/c75b.done
