M=/root/stage0/work/Mu-Silicium
T=/root/stage0/work/tree
grep -rn -i 'fd619000\|fc16f000\|14AA000\|Display Reserved\|Tb375fcMarks' "$M/Platforms/Lenovo/tb375fcPkg" "$M/Silicon/MediaTek/MT6897Pkg" "$T/package" "$M/Resources/DTBs/dts" | grep -v '^.*MemoryMapLib.c:.*//' | head -40
echo "--- consumers of Display Reserved in SiliciumPkg"
grep -rln 'Display Reserved' "$M/Silicon/Silicium" | head
for f in $(grep -rl 'Display Reserved' "$M/Silicon/Silicium" --include=*.c); do echo "=== $f"; grep -n 'Display Reserved\|Length\|Address\|PcdFrameBuffer\|Pitch\|PixelsPerScanLine' "$f" | head -40; done
