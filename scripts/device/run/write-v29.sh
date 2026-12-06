set -e
F=/data/local/tmp/cand.bin
[ "$(getprop ro.boot.slot_suffix)" = "_a" ] || { echo "slot not a"; exit 1; }
H=$(sha256sum $F | cut -d' ' -f1); echo "file $H"
[ "$H" = "5364a22f8ede737ca28764b46b98f5ed472ac846217e406a812e0e3ce8c6fa6a" ] || { echo "hash mismatch, not writing"; exit 1; }
dd if=$F of=/dev/block/by-name/boot_a bs=1048576 conv=fsync 2>&1 | tail -1
sync; blockdev --flushbufs /dev/block/by-name/boot_a; echo 3 > /proc/sys/vm/drop_caches
R=$(dd if=/dev/block/by-name/boot_a bs=1048576 2>/dev/null | sha256sum | cut -d' ' -f1); echo "readback $R"
[ "$R" = "$H" ] && echo "MATCH" || echo "MISMATCH"
rm $F
