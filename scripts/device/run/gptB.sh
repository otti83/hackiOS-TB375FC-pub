set -e
D=/dev/block/sdc; T=/data/local/tmp
OP=5d4b5820b763959f9346a3e2350dd4c257f9a971bb7f42580f89cdaaca6ce9a6
OB=88cb5b966b3a64cc0f56434f0ba2217c437ecb34e1fee3365bc5aee32ed8bf7b
NP=a071bfe73ac1831b342c89de5ff750bfd47b45ad61f83bfb415fe0c3a81bb5ac
NB=d0262932a9682bbfa9e26f537f1aa6b9f4c2a0d66a9bb0051336274db0c5f9c4
[ "$(sha256sum $T/gpt-primary-B.bin | cut -d' ' -f1)" = $NP ] || { echo "new primary file hash bad"; exit 1; }
[ "$(sha256sum $T/gpt-backup-B.bin | cut -d' ' -f1)" = $NB ] || { echo "new backup file hash bad"; exit 1; }
[ "$(dd if=$D bs=4096 count=8 2>/dev/null | sha256sum | cut -d' ' -f1)" = $OP ] || { echo "current primary != backup copy, abort"; exit 1; }
[ "$(dd if=$D bs=4096 skip=31240184 count=8 2>/dev/null | sha256sum | cut -d' ' -f1)" = $OB ] || { echo "current backup != backup copy, abort"; exit 1; }
echo "pre-checks OK"
dd if=$T/gpt-backup-B.bin of=$D bs=4096 seek=31240184 count=8 conv=fsync,notrunc 2>&1 | tail -1
dd if=$T/gpt-primary-B.bin of=$D bs=4096 seek=0 count=8 conv=fsync,notrunc 2>&1 | tail -1
sync; blockdev --flushbufs $D; echo 3 > /proc/sys/vm/drop_caches
RP=$(dd if=$D bs=4096 count=8 2>/dev/null | sha256sum | cut -d' ' -f1)
RB=$(dd if=$D bs=4096 skip=31240184 count=8 2>/dev/null | sha256sum | cut -d' ' -f1)
echo "readback primary $RP"; echo "readback backup  $RB"
if [ $RP = $NP ] && [ $RB = $NB ]; then echo "GPT-B WRITTEN OK"; else
  echo "MISMATCH -> restoring original"; dd if=$T/gpt-backup.bin of=$D bs=4096 seek=31240184 count=8 conv=fsync,notrunc; dd if=$T/gpt-primary.bin of=$D bs=4096 seek=0 count=8 conv=fsync,notrunc; sync; exit 1; fi
