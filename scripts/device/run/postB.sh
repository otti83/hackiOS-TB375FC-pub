id
grep -E ' sdc(79|80|81|83)$' /proc/partitions
echo "hakios bytes $(blockdev --getsize64 /dev/block/by-name/hakios)  start $(cat /sys/block/sdc/sdc83/start)"
echo "userdata bytes $(blockdev --getsize64 /dev/block/by-name/userdata)"
getprop ro.boot.slot_suffix
dd if=/dev/block/sdc bs=4096 count=8 2>/dev/null | sha256sum
dd if=/dev/block/sdc bs=4096 skip=31240184 count=8 2>/dev/null | sha256sum
