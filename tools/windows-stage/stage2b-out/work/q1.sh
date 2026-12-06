cd ~/hakios/xnu-kernel-mtk-helio
sed -i 's/\r$//' loader/mtkloader.c /mnt/c/Users/<user>/Desktop/HakiOS/scripts/wsl/*.sh /mnt/c/Users/<user>/Desktop/HakiOS/scripts/wsl/*.py
export UEFI_FD=/mnt/c/Users/<user>/Desktop/HakiOS/stage1d-out/SILICIUM_UEFI-1d-alpha.fd
time bash /mnt/c/Users/<user>/Desktop/HakiOS/scripts/wsl/qemu-chain-test.sh uefi-payload
