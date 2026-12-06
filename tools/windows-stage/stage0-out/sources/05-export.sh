#!/bin/bash
# Runs in Ubuntu-24.04 (read-only use): pack the inputs into a transfer dir on C:.
set -euo pipefail
X=/mnt/c/Users/<user>/AppData/Local/Temp/unixnu-stage0/xfer
rm -rf "$X"; mkdir -p "$X"
cd /home/<user>/hakios/ext/liim-tb375fc-progress
git log -1 --format='liim-tb375fc-progress %H %cd' > "$X/liim-progress-rev.txt"
tar -cf "$X/liim-uefi.tar" uefi-tb375fc source-diffs
cd /home/<user>/hakios/ext/UniXNU-tb375fc
git log -1 --format='UniXNU-tb375fc %H %cd' > "$X/billyham-rev.txt"
tar -cf "$X/billyham.tar" board.toml soc dts
cp /home/<user>/hakios/device-images/live-fdt.dtb "$X/live-fdt.dtb"
sha256sum "$X"/*
