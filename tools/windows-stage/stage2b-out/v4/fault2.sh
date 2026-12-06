cd ~/hakios/xnu-kernel-mtk-helio
export UEFI_CODEC=lzma UEFI_TRIM=1 UEFI_FD=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/SILICIUM_UEFI-2b-alpha.fd
FAULT=2 timeout 900 bash /mnt/c/Users/<user>/Desktop/HakiOS/scripts/wsl/qemu-chain-test.sh uefi-payload-fault 2>&1 | tail -20
grep -a 'UEFI: exception\|UEFI: payload\|UEFI: LZMA' ~/hakios/qemu-uefi-payload-fault/case-fault2.log
