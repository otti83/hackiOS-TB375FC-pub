set -e
F=/data/local/tmp/cand.bin
[ "$(getprop ro.boot.slot_suffix)" = "_a" ] || { echo "slot not a"; exit 1; }
H=$(sha256sum $F | cut -d' ' -f1); echo "file $H"
[ "$H" = "f609b3504c53aa9f2ef15af4eaf52438fda5bfeb4378ec10d3bcded59469c153" ] || { echo "hash mismatch, not writing"; exit 1; }
dd if=$F of=/dev/block/by-name/boot_a bs=1048576 conv=fsync 2>&1 | tail -1
sync; blockdev --flushbufs /dev/block/by-name/boot_a; echo 3 > /proc/sys/vm/drop_caches
R=$(dd if=/dev/block/by-name/boot_a bs=1048576 2>/dev/null | sha256sum | cut -d' ' -f1); echo "readback $R"
[ "$R" = "$H" ] && echo "MATCH" || echo "MISMATCH"
rm $F
