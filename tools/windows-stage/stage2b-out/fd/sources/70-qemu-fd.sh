#!/bin/bash
# Stage 2b (UniXNU-Build): the FD itself in QEMU with the device tree as the loader leaves it, and the payload
# where the loader copies it. QEMU-only FD (work-qemu-alpha: the stage-2b device FD with virt's GIC addresses).
#   - the tree: stage 0's tb375fc.dtb, given LK's two 4-byte /chosen initrd cells (LK's ramdisk 0x66f00000..0x68b246ed)
#     with fdtput, then patched by the loader's own code (uefipl.h, via tests/uefipl_test.c "patch") to the payload
#   - gdb: FD at 0x40000000, the tree at 0x47c80000, payload.img at 0x66f00000, an empty ring at 0x480f0000;
#     pc 0x40000000, x0 0x47c80000 (as the loader's uefi_stub enters it)
#   - a monitor loop saves the ring every 2 s; when the menu is drawn, the framebuffer once (a PNG); it stops at a
#     reset, at XNU's first word in the ring after DarwinBoot, or after LIMIT seconds
# Nothing here talks to the device. The payload stays in this distro and stage2b-out.
set -uo pipefail
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/fd/sources
OUT=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/qemu-fd${VIRT:+-virt-$VIRT}${TAG:+-$TAG}
B=/root/stage2b
Q=$B/qemu-fd${VIRT:+-virt-$VIRT}${TAG:+-$TAG}
LIMIT=${LIMIT:-150}
rm -rf "$Q"; mkdir -p "$Q" "$OUT"
FD=${QFD:-$B/work-qemu-alpha/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd}   # v9: QFD=, PL=, TAG= overrides
PL=${PL:-/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/payload/payload.img}
cc -std=gnu11 -O2 -Wall -Wextra -I"$H/uefipl" "$H/uefipl/uefipl_test.c" -o "$Q/uefipl_test"
"$Q/uefipl_test" | tail -1
cp /root/stage0/out/tb375fc.dtb "$Q/lk.dtb"
fdtput -t x "$Q/lk.dtb" /chosen linux,initrd-start 0x66f00000
fdtput -t x "$Q/lk.dtb" /chosen linux,initrd-end 0x68b246ed
SIZE=$(stat -c %s "$PL")
"$Q/uefipl_test" patch "$Q/lk.dtb" "$Q/patched.dtb" 0x66f00000 $((0x66f00000 + SIZE))
python3 -I -c 'import struct,sys; open(sys.argv[1],"wb").write(struct.pack("<III",0x43474244,0,0)+bytes(0x80000-12))' "$Q/zone.bin"
echo "== FD $(sha256sum "$FD" | cut -c1-64)"
echo "== payload $(sha256sum "$PL" | cut -c1-64)"
cat > "$Q/run.gdb" <<EOF
set pagination off
set confirm off
set architecture aarch64
target remote :1270
restore $FD binary 0x40000000
restore $Q/patched.dtb binary 0x47c80000
restore $PL binary 0x66f00000
restore $Q/zone.bin binary 0x480f0000
set \$pc = 0x40000000
set \$x0 = 0x47c80000
detach
quit
EOF
qemu-system-aarch64 -nodefaults -M virt,virtualization=${VIRT:-on},gic-version=3 -cpu max -m 8G -display none -serial null \
  -monitor unix:$Q/mon.sock,server,nowait -d guest_errors -D "$Q/qemu-int.log" -S -gdb tcp:127.0.0.1:1270 &
qp=$!
sleep 1
timeout 120 gdb-multiarch -q -batch -x "$Q/run.gdb" > "$Q/gdb.log" 2>&1
echo "== gdb rc $? (FD, tree, payload, ring placed; resumed)"
python3 -I - "$Q" "$LIMIT" <<'PYEOF'
import socket, struct, sys, time
Q, limit = sys.argv[1], float(sys.argv[2])
s = socket.socket(socket.AF_UNIX); s.connect(f'{Q}/mon.sock'); s.settimeout(5)
def mon(c):
    s.sendall((c + '\n').encode()); time.sleep(0.3)
    try:
        while s.recv(65536):
            pass
    except socket.timeout:
        pass
def ring():
    mon(f'pmemsave 0x480f0000 0x80000 "{Q}/ring.bin"')
    z = open(f'{Q}/ring.bin', 'rb').read()
    sig, start, size = struct.unpack_from('<III', z)
    d = z[12:]
    return (d[start:size] + d[:start]).decode('latin-1') if sig == 0x43474244 and start <= size <= len(d) else ''
s.settimeout(0.5)
t0, fb, why = time.time(), False, 'limit'
while time.time() - t0 < limit:
    time.sleep(2)
    txt = ring()
    if not fb and 'menu: drawn' in txt:
        mon('stop'); mon(f'pmemsave 0xfc16f000 0x14aa000 "{Q}/fb.bin"'); mon('cont'); fb = True
        print(f'+{time.time() - t0:5.1f}s menu drawn: framebuffer saved')
    if 'reset: ' in txt.split('menu: drawn')[-1] or 'PSCI SYSTEM_RESET 0x84000009' in txt:
        why = 'reset line in the ring'; break
    if 'DarwinBoot' in txt and txt.count('\n') > 0 and time.time() - t0 > 40:
        pass
mon('stop')
txt = ring()
open(f'{Q}/ring.txt', 'w').write(txt)
mon('quit')
print(f'== stopped after {time.time() - t0:.0f}s ({why}); ring {len(txt)} chars')
PYEOF
kill $qp 2>/dev/null; wait $qp 2>/dev/null
if [ -f "$Q/fb.bin" ]; then
python3 -I - "$Q/fb.bin" "$Q/menu-fb.png" <<'PYEOF'
import struct, sys, zlib
W, H, P = 2944, 1840, 11776
d = open(sys.argv[1], 'rb').read()
rows = []
for y in range(0, H, 2):
    row = bytearray(b'\0')
    line = d[y * P:(y + 1) * P]
    for x in range(0, W, 2):
        b, g, r, a = line[4 * x:4 * x + 4]
        row += bytes((r, g, b))
    rows.append(bytes(row))
def chunk(t, b):
    return struct.pack('>I', len(b)) + t + b + struct.pack('>I', zlib.crc32(t + b) & 0xffffffff)
png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', W // 2, H // 2, 8, 2, 0, 0, 0)) + \
      chunk(b'IDAT', zlib.compress(b''.join(rows), 6)) + chunk(b'IEND', b'')
open(sys.argv[2], 'wb').write(png)
print('== menu framebuffer PNG written')
PYEOF
fi
echo "== ring: the lines that matter"
grep -a -E 'HAKIOS-UEFI\] SEC: entry|UNIXNURAMDISK|UNIXNU: (config|menu|boot|action|ui: graphics)|DarwinBoot|DARWINBOOT|NO WINDOW|reset: |ASSERT|Exception' "$Q/ring.txt" | awk '!seen[$0]++' | head -60
cp "$Q/ring.txt" "$OUT/ring.txt"; cp "$Q/gdb.log" "$OUT/gdb.log"
[ -f "$Q/menu-fb.png" ] && cp "$Q/menu-fb.png" "$OUT/menu-fb.png"
grep -c . "$Q/qemu-int.log" | sed 's/^/== qemu -d int lines: /'
grep -a -i 'psci' "$Q/qemu-int.log" | tail -3
