set -e
F=/data/local/tmp/cand.bin
[ "$(getprop ro.boot.slot_suffix)" = "_a" ] || { echo "slot not a"; exit 1; }
H=$(sha256sum $F | cut -d' ' -f1); echo "file $H"
[ "$H" = "6a5b73767952832aee8f5d77b22256f0f28d6a5a63bbfa4d930dee6e000211e5" ] || { echo "hash mismatch, not writing"; exit 1; }
dd if=$F of=/dev/block/by-name/boot_a bs=1048576 conv=fsync 2>&1 | tail -1
sync; blockdev --flushbufs /dev/block/by-name/boot_a; echo 3 > /proc/sys/vm/drop_caches
R=$(dd if=/dev/block/by-name/boot_a bs=1048576 2>/dev/null | sha256sum | cut -d' ' -f1); echo "readback $R"
[ "$R" = "$H" ] && echo "MATCH" || echo "MISMATCH"
rm $F
