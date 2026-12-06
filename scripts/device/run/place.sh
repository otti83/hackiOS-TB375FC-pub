echo "== props"; for p in ro.virtual_ab.enabled ro.virtual_ab.compression.enabled ro.boot.dynamic_partitions ro.crypto.state ro.crypto.type ro.crypto.metadata.enabled ro.build.version.release ro.build.display.id; do echo "$p=$(getprop $p)"; done
echo "== mmc / sd"; ls /sys/class/mmc_host 2>/dev/null; cat /proc/partitions | grep -i mmc; ls /dev/block | grep -i mmc | head
echo "== lpdump"; (lpdump 2>/dev/null || /system/bin/lpdump 2>/dev/null) | grep -i -E "size|free|group|Name:|Extents|Partition table|Block device" | head -60
echo "== userdata mount"; mount | grep -E " /data | /metadata " | head -3
echo "== dm for userdata"; dmctl list devices 2>/dev/null | head; dmctl table userdata 2>/dev/null | head -3
echo "== f2fs"; cat /sys/fs/f2fs/*/features 2>/dev/null | head -2; df -k /data | tail -1
echo "== fstab userdata"; grep -h -E "userdata|/data " /vendor/etc/fstab* 2>/dev/null | head -3
