#!/usr/bin/env bash
# Stage 2b v10: the QEMU loader cases with the v10 FD and payload (LZMA + FD trim, as v4). Ubuntu-24.04, host only.
set -uo pipefail
D=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out
mkdir -p "$D/logs/v10"
export UEFI_FD=$D/SILICIUM_UEFI-v10.fd
export UEFI_PAYLOAD=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/payload-v10/payload.img
export UEFI_CODEC=lzma UEFI_TRIM=1
cd /mnt/c/Users/<user>/Desktop/HakiOS
for what in uefi-payload uefi-payload-postfail uefi-payload-android; do
  echo "=== $what"
  bash /mnt/c/Users/<user>/Desktop/HakiOS/scripts/wsl/qemu-chain-test.sh $what > "$D/logs/v10/qemu-$what.txt" 2>&1; echo "rc=$?"
  tail -4 "$D/logs/v10/qemu-$what.txt"
done
for f in 1 2; do
  echo "=== uefi-payload-fault FAULT=$f"
  FAULT=$f bash /mnt/c/Users/<user>/Desktop/HakiOS/scripts/wsl/qemu-chain-test.sh uefi-payload-fault > "$D/logs/v10/qemu-uefi-payload-fault$f.txt" 2>&1; echo "rc=$?"
  tail -3 "$D/logs/v10/qemu-uefi-payload-fault$f.txt"
done
