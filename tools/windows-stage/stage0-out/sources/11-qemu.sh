#!/bin/bash
# Stage 0 optional check: run the decompressed kernel field (BootShim + FD) on QEMU aarch64 virt,
# placed exactly where LK puts it (0x40000000), and watch the shim relocate and jump into the FD.
# No device involved. QEMU's own DTB at the RAM base is overwritten by the image, as on hardware.
set -uo pipefail
O=${1:-/root/stage0/out}
Q=/root/stage0/qemu
rm -rf "$Q"; mkdir -p "$Q"
python3 - "$O/boot.img" "$Q/inner.bin" <<'EOF'
import struct, sys, zlib
img = open(sys.argv[1], 'rb').read()
ks, = struct.unpack_from('<I', img, 8)
d = zlib.decompressobj(16 + zlib.MAX_WBITS)
open(sys.argv[2], 'wb').write(d.decompress(img[4096:4096 + ks]))
EOF
SHIM=$(stat -c %s "$O/shim.bin")
cat > "$Q/run.gdb" <<EOF
set pagination off
set confirm off
set architecture aarch64
target remote :1234
restore $Q/inner.bin binary 0x40000000
restore $O/tb375fc.dtb binary 0x47c80000
set \$pc = 0x40000000
set \$x0 = 0x47c80000
printf "== start: pc=%#lx x0=%#lx\n", \$pc, \$x0
info registers cpsr
x/6i 0x40000000
hbreak *0x40870000
continue
printf "== reached relocated copy loop: pc=%#lx x1(src)=%#lx\n", \$pc, \$x1
x/12i 0x40870000
delete
hbreak *0x40000000
continue
printf "== branched to FD_BASE: pc=%#lx x5=%#lx\n", \$pc, \$x5
dump binary memory $Q/after-copy.bin 0x40000000 0x40800000
x/8i \$pc
delete
stepi 2000
printf "== after 2000 more instructions: pc=%#lx\n", \$pc
x/3i \$pc
kill
quit
EOF
qemu-system-aarch64 -nodefaults -M virt -cpu max -m 2G -display none -serial null -monitor none -S -gdb tcp:127.0.0.1:1234 &
QPID=$!
sleep 1
timeout 300 gdb-multiarch -q -batch -x "$Q/run.gdb" 2>&1 | tee "$Q/gdb.log"
kill $QPID 2>/dev/null; wait $QPID 2>/dev/null
echo "== compare memory at 0x40000000 after the copy with SILICIUM_UEFI.fd"
cmp "$Q/after-copy.bin" "$O/SILICIUM_UEFI.fd" && echo "MATCH: 8 MiB at FD_BASE == SILICIUM_UEFI.fd (shim length $SHIM)"
sha256sum "$Q/after-copy.bin" "$O/SILICIUM_UEFI.fd"
