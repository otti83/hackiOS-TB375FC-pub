#!/bin/bash
# v6 QEMU runs (UniXNU-Build): (1) the device payload as is, (2) the QEMU-GIC copy of it (72-qemu-payload.sh).
Q=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/qemu
PL=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/payload-v6/payload.img OUT=$Q/v6 LIMIT=150 SNAP=50 bash $Q/71-qemu-xnu.sh > $Q/v6.log 2>&1
PL=/root/stage2/payload-v6-qemu.img OUT=$Q/v6-qemugic LIMIT=600 SNAP=100 bash $Q/71-qemu-xnu.sh > $Q/v6-qemugic.log 2>&1
echo done
