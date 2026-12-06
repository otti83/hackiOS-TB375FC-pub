# 2026-12-06 project close: put the tablet back to its stock layout (run as root in Android). Saves the current state first.
set -e
T=/data/local/tmp; D=/dev/block/sdc; S=$T/final-save; mkdir -p $S
BOOT=0cdc21211eaefc90115a5d2e8ab55e050a82d23da437d3de1cc7b81f71116f05
INIT=c15a74fd53fe253c15fc82a164edf26c0cd9a8200245762ec13a0b7bc6cbf134
OP=5d4b5820b763959f9346a3e2350dd4c257f9a971bb7f42580f89cdaaca6ce9a6
OB=88cb5b966b3a64cc0f56434f0ba2217c437ecb34e1fee3365bc5aee32ed8bf7b
NP=a071bfe73ac1831b342c89de5ff750bfd47b45ad61f83bfb415fe0c3a81bb5ac
NB=d0262932a9682bbfa9e26f537f1aa6b9f4c2a0d66a9bb0051336274db0c5f9c4
h() { sha256sum "$1" | cut -d' ' -f1; }
[ "$(h $T/boot_a-stock.bin)" = $BOOT ] || { echo "boot file bad"; exit 1; }
[ "$(h $T/init_boot_a-stock.bin)" = $INIT ] || { echo "init_boot file bad"; exit 1; }
[ "$(h $T/gpt-primary.bin)" = $OP ] && [ "$(h $T/gpt-backup.bin)" = $OB ] || { echo "gpt files bad"; exit 1; }
[ "$(dd if=$D bs=4096 count=8 2>/dev/null | sha256sum | cut -d' ' -f1)" = $NP ] || { echo "current primary GPT is not the plan-B one, abort"; exit 1; }
[ "$(dd if=$D bs=4096 skip=31240184 count=8 2>/dev/null | sha256sum | cut -d' ' -f1)" = $NB ] || { echo "current backup GPT is not the plan-B one, abort"; exit 1; }
for p in seccfg proinfo lenovocust init_boot_a boot_a; do dd if=/dev/block/by-name/$p of=$S/$p-now.bin 2>/dev/null; done
dd if=$D bs=4096 count=8 of=$S/gpt-primary-B-now.bin 2>/dev/null; dd if=$D bs=4096 skip=31240184 count=8 of=$S/gpt-backup-B-now.bin 2>/dev/null
echo "saved: $(ls $S | tr '\n' ' ')"
B=$(readlink -f /dev/block/by-name/boot_a); I=$(readlink -f /dev/block/by-name/init_boot_a)
dd if=$T/boot_a-stock.bin of=$B bs=1048576 conv=fsync 2>&1 | tail -1
dd if=$T/init_boot_a-stock.bin of=$I bs=1048576 conv=fsync 2>&1 | tail -1
sync; blockdev --flushbufs $B; blockdev --flushbufs $I; echo 3 > /proc/sys/vm/drop_caches
[ "$(h $B)" = $BOOT ] && echo "boot_a STOCK MATCH" || { echo "boot_a MISMATCH"; exit 1; }
[ "$(h $I)" = $INIT ] && echo "init_boot_a STOCK MATCH" || { echo "init_boot_a MISMATCH"; exit 1; }
dd if=$T/gpt-backup.bin of=$D bs=4096 seek=31240184 count=8 conv=fsync,notrunc 2>&1 | tail -1
dd if=$T/gpt-primary.bin of=$D bs=4096 seek=0 count=8 conv=fsync,notrunc 2>&1 | tail -1
sync; blockdev --flushbufs $D; echo 3 > /proc/sys/vm/drop_caches
RP=$(dd if=$D bs=4096 count=8 2>/dev/null | sha256sum | cut -d' ' -f1); RB=$(dd if=$D bs=4096 skip=31240184 count=8 2>/dev/null | sha256sum | cut -d' ' -f1)
[ $RP = $OP ] && [ $RB = $OB ] && echo "GPT ORIGINAL MATCH" || { echo "GPT MISMATCH primary $RP backup $RB"; exit 1; }
echo "FINAL RESTORE OK"
