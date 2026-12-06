#!/bin/bash
# Runs in UniXNU-Build: import the inputs, then remove the transfer copy from C:.
set -euo pipefail
X=/mnt/c/Users/<user>/AppData/Local/Temp/unixnu-stage0/xfer
I=/root/stage0/inputs
rm -rf "$I"; mkdir -p "$I/liim" "$I/billyham" "$I/private"
tar -xf "$X/liim-uefi.tar" -C "$I/liim"
tar -xf "$X/billyham.tar" -C "$I/billyham"
cp "$X"/*-rev.txt "$I/"
cp "$X/live-fdt.dtb" "$I/private/live-fdt.dtb"
chmod 700 "$I/private"
sha256sum "$I/private/live-fdt.dtb"
rm -rf "$X"
echo "transfer dir removed: $( [ -e "$X" ] && echo NO || echo yes )"
cat "$I"/*-rev.txt
# BOM / CRLF scan of the overlay (EDK II parsers reject BOMs)
echo '--- BOM files:'; grep -rlI $'^\xEF\xBB\xBF' "$I/liim/uefi-tb375fc" || true
echo '--- CRLF files:'; grep -rlI $'\r' "$I/liim/uefi-tb375fc" || true
