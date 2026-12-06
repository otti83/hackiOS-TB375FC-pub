# S3 write window = last 256 MiB of super. Read-only checks + reference hashes.
SUP=/dev/block/by-name/super
SB=$(( $(cat /sys/block/sdc/sdc79/size) / 8 ))          # super size in 4K blocks (sysfs, 512B sectors)
ST=$(( $(cat /sys/block/sdc/sdc79/start) / 8 ))         # super start, absolute 4K LBA on LU2
WB=65536                                                # 256 MiB
WO=$(( SB - WB ))                                       # window offset inside super (4K blocks)
echo "super blocks=$SB start_lba=$ST window: super+$WO..+$((SB-1)) = abs LBA $((ST+WO))..$((ST+SB-1))"
echo "== lp last used sector:"; lpdump | grep -E "linear super" | awk '{e=$1; split($0,a," "); print}' | tail -3
echo "== snapshots:"; snapshotctl dump 2>/dev/null | head -5
echo "== window all zero?"; dd if=$SUP bs=4096 skip=$WO count=$WB 2>/dev/null | od -An -tx1 -v | grep -v -m1 "00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00" && echo "NOT ZERO" || echo "ZERO"
echo "== sha256 super outside window (first $WO blocks):"; dd if=$SUP bs=4096 count=$WO 2>/dev/null | sha256sum
echo "== sha256 window:"; dd if=$SUP bs=4096 skip=$WO count=$WB 2>/dev/null | sha256sum
