#!/bin/bash
# Stage 2b v4: every QEMU case of the loader (trimmed FD, LZMA payload), the fault injections included.
L=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/logs
S=/mnt/c/Users/<user>/Desktop/HakiOS/scripts/wsl
sed -i 's/\r$//' $S/*.sh $S/*.py
export UEFI_FD=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/SILICIUM_UEFI-2b-alpha.fd UEFI_CODEC=lzma UEFI_TRIM=1
cd ~/hakios/xnu-kernel-mtk-helio
run() {   # name mode [env...]
	n=$1; m=$2; shift 2
	echo "######## $n"
	env "$@" bash $S/qemu-chain-test.sh $m > "$L/qemu-$n.txt" 2>&1; echo "rc=$?"
	grep -E "RESULT|Booting Linux" "$L/qemu-$n.txt" | head -2
	if [ -d ~/hakios/qemu-$m ]; then mkdir -p "$L/qemu-$n"; cp ~/hakios/qemu-$m/case-*.log "$L/qemu-$n/" 2>/dev/null; fi
}
run uefi-payload uefi-payload
run uefi-payload-postfail uefi-payload-postfail
run uefi-payload-fault1 uefi-payload-fault FAULT=1
run uefi-payload-fault2 uefi-payload-fault FAULT=2
run uefi-payload-android uefi-payload-android
run loader loader
run uefi-android uefi-android
run uefi uefi
