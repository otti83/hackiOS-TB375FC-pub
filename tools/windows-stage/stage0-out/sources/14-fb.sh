#!/bin/bash
# Stage 0b: rebuild with the GOP at 0xFC16F000; keep the 0xFD619000 image for reference.
set -euo pipefail
H=/mnt/c/Users/<user>/AppData/Local/Temp/unixnu-stage0
W=/root/stage0/work
M=$W/Mu-Silicium
P=$M/Platforms/Lenovo/tb375fcPkg
exec > >(tee /root/stage0/logs/14-fb.log) 2>&1

echo "== keep previous outputs as reference"
rm -rf /root/stage0/out-fd619000
cp -a /root/stage0/out /root/stage0/out-fd619000
cp "$P/Library/MemoryMapLib/MemoryMapLib.c" "$W/MemoryMapLib.c.fd619000"
cp "$P/Include/Tb375fcMarks.h" "$W/Tb375fcMarks.h.fd619000"

echo "== patch"
python3 -I "$H/14-fb-patch.py" "$P/Library/MemoryMapLib/MemoryMapLib.c" "$P/Include/Tb375fcMarks.h"
# DTS: comment only (node already at 0xfc16f000, 2944x1840, stride 11776)
sed -i 's|^ \*    the "Display Reserved" region of MemoryMapLib.c (0xFD619000, frame 1).| *    the "Display Reserved" region of MemoryMapLib.c (stage 0b: 0xFC16F000, frame 0, same as this node).|' \
    "$M/Resources/DTBs/dts/tb375fc.dts"
diff -u "$W/MemoryMapLib.c.fd619000" "$P/Library/MemoryMapLib/MemoryMapLib.c" > "$W/memorymaplib-fc16f000.diff" || true
diff -u "$W/Tb375fcMarks.h.fd619000" "$P/Include/Tb375fcMarks.h" >> "$W/memorymaplib-fc16f000.diff" || true
cat "$W/memorymaplib-fc16f000.diff"
echo "== Tb375fcMarks.h consumers (expect none):"; grep -rln 'Tb375fcMarks.h' "$M/Platforms" "$M/Silicon" "$W/tree" || echo none

echo "== recompile DTB (must be byte-identical: comment-only change)"
dtc -i "$M/Resources/DTBs/dts" -I dts -O dtb -o "$W/tb375fc.dtb.new" "$M/Resources/DTBs/dts/tb375fc.dts"
cmp "$W/tb375fc.dtb.new" "$M/Resources/DTBs/tb375fc.dtb" && echo "DTB unchanged"
grep -n 'Display' "$P/Library/MemoryMapLib/MemoryMapLib.c" | grep '{"'
