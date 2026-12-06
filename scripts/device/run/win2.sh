SUP=/dev/block/by-name/super; SB=$(( $(cat /sys/block/sdc/sdc79/size) / 8 )); WB=65536; WO=$(( SB - WB ))
echo "== window nonzero lines (first 3):"; dd if=$SUP bs=4096 skip=$WO count=$WB 2>/dev/null | od -An -tx1 -v | grep -v -m3 "00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00" || echo "window ZERO"
echo "== sha256 window:"; dd if=$SUP bs=4096 skip=$WO count=$WB 2>/dev/null | sha256sum
echo "== sha256 super outside window:"; dd if=$SUP bs=4096 count=$WO 2>/dev/null | sha256sum
