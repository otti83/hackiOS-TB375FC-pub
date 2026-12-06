python3 /mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/v4/edit-check.py
S=/mnt/c/Users/<user>/Desktop/HakiOS/scripts/wsl
L=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/logs
sed -i 's/\r$//' $S/*.sh $S/*.py; python3 -m py_compile $S/qemu-uefi-check.py; bash -n $S/qemu-chain-test.sh
grep -n "noinitrd)\|badmagic)\|badcrc)\|badlzma)" $S/qemu-chain-test.sh | cut -c1-140
export UEFI_FD=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/SILICIUM_UEFI-2b-alpha.fd UEFI_CODEC=lzma UEFI_TRIM=1
cd ~/hakios/xnu-kernel-mtk-helio
bash $S/qemu-chain-test.sh uefi-payload > $L/qemu-uefi-payload.txt 2>&1; echo rc=$?
grep -E "RESULT|nonce .* is taken|^   FAIL" $L/qemu-uefi-payload.txt
rm -rf $L/qemu-uefi-payload; mkdir -p $L/qemu-uefi-payload; cp ~/hakios/qemu-uefi-payload/case-*.log ~/hakios/qemu-uefi-payload/*.sha256 ~/hakios/qemu-uefi-payload/*.dtb $L/qemu-uefi-payload/
