# R1: write the SHNGROOT image (pushed to /data/local/tmp/hakios-root.img) raw into the hakios partition, from offset 0.
# Usage: sh write-hakios-root.sh <expected sha256 of the image>
# Note: Android's mksh does 32-bit arithmetic, so sizes above 2 GiB are checked with awk.
set -e
E=$1; F=/data/local/tmp/hakios-root.img; P=/dev/block/by-name/hakios
[ -n "$E" ] || { echo "usage: $0 <sha256>"; exit 1; }
[ "$(readlink -f $P)" = /dev/block/sdc83 ] || { echo "hakios is not sdc83, abort"; exit 1; }
S=$(stat -c %s $F); PS=$(blockdev --getsize64 $P)
BLK=$(awk -v s=$S -v p=$PS 'BEGIN { if (s % 4096 == 0 && s < p) printf "%d", s / 4096; else print "BAD" }')
[ "$BLK" != BAD ] || { echo "bad size $S (partition $PS)"; exit 1; }
echo "size $S = $BLK blocks (partition $PS)"
H=$(sha256sum $F | cut -d' ' -f1); echo "file   $H"
[ "$H" = "$E" ] || { echo "file hash mismatch, not writing"; exit 1; }
dd if=$F of=$P bs=4194304 conv=fsync,notrunc 2>&1 | tail -1
sync; blockdev --flushbufs $P; echo 3 > /proc/sys/vm/drop_caches
R=$(dd if=$P bs=4096 count=$BLK 2>/dev/null | sha256sum | cut -d' ' -f1); echo "readback $R"
[ "$R" = "$E" ] && echo "HAKIOS ROOT WRITE MATCH" || { echo "MISMATCH"; exit 1; }
rm $F
