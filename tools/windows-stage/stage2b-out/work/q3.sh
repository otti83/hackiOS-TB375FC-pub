#!/bin/bash
# Stage 2b host tests of the loader in QEMU, with the stage-2b device FD (its bytes are what is copied and compared).
L=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/logs
S=/mnt/c/Users/<user>/Desktop/HakiOS/scripts/wsl
mkdir -p "$L/qemu-uefi-payload" "$L/qemu-uefi-payload-postfail" "$L/qemu-uefi"
sed -i 's/\r$//' $S/*.sh $S/*.py
export UEFI_FD=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/SILICIUM_UEFI-2b-alpha.fd UEFI_CODEC=lzma UEFI_TRIM=1
cd ~/hakios/xnu-kernel-mtk-helio
for m in uefi-payload uefi-payload-postfail uefi-payload-android loader uefi-android uefi; do
	echo "######## qemu-chain-test.sh $m"
	bash $S/qemu-chain-test.sh $m > "$L/qemu-$m.txt" 2>&1; echo "rc=$?"
	grep -E "RESULT|Booting Linux|Linux version" "$L/qemu-$m.txt" | head -3
done
cp ~/hakios/qemu-uefi-payload/case-*.log ~/hakios/qemu-uefi-payload/*.sha256 ~/hakios/qemu-uefi-payload/*.dtb "$L/qemu-uefi-payload/" 2>/dev/null
cp ~/hakios/qemu-uefi/case-*.log "$L/qemu-uefi/" 2>/dev/null
cp ~/hakios/qemu-uefi-payload-postfail/case-*.log "$L/qemu-uefi-payload-postfail/" 2>/dev/null
for m in uefi-payload-android loader uefi-android; do cp ~/hakios/qemu-$m-serial.txt "$L/" 2>/dev/null; done
