id -u
getprop ro.boot.slot_suffix
dd if=/dev/block/by-name/boot_a bs=1048576 2>/dev/null | sha256sum
head -c 4096 /dev/block/by-name/expdb | od -An -tx1 | sort -u | head -3
df -h /data | tail -1
