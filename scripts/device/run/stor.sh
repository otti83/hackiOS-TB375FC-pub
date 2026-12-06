echo "== mem"; head -3 /proc/meminfo
echo "== ufs nodes"
for f in $(find /proc/device-tree -maxdepth 3 -name compatible 2>/dev/null); do
  c=$(tr '\0' ' ' < $f)
  case "$c" in *ufs*|*mphy*|*unipro*) d=${f%/compatible}; echo "$d : $c"; [ -e $d/reg ] && od -An -tx1 -v $d/reg | tr -d '\n'; echo;; esac
done
echo "== block"; ls -l /dev/block/ | grep -E ' sd[a-z]$' ; cat /proc/partitions | grep -E 'sd[a-z]$'
echo "== big partitions"
for p in super userdata metadata misc vendor_boot boot_a boot_b init_boot_a dtbo_a vbmeta_a expdb; do n=$(readlink -f /dev/block/by-name/$p); s=$(blockdev --getsize64 $n 2>/dev/null); echo "$p -> $n $s"; done
echo "== ufs sysfs"; ls /sys/bus/platform/drivers | grep -i ufs; cat /sys/devices/platform/*ufs*/string_descriptors/product_name 2>/dev/null | head -2
ls -d /sys/devices/platform/*ufs* 2>/dev/null | head
df -h /data | tail -1
