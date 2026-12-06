#!/bin/bash
# HakiOS stage 2 v6 (UniXNU-Build): run the stage-2b QEMU-GIC FD at EL1 (virt, virtualization=off) with a payload
# where the loader puts it, so DarwinBoot hands off and the XNU kernel itself runs in QEMU (TCG).
# Same setup as stage2b-out/fd/sources/70-qemu-fd.sh. Every SNAP seconds the PMSG ring (0x480f0000) and the
# framebuffer (0xfc16f000) are saved; the framebuffer as a half-size PNG.
#   PL=<payload.img> OUT=<dir> LIMIT=<s> SNAP=<s> bash 71-qemu-xnu.sh
# What QEMU cannot show: MT6897 (the ADT's GIC 0x0c400000 is not virt's), GenieZone, the TOPRGU watchdog
# (0x1c00a000 is unassigned PCIe space in virt: writes are dropped), the panic reset (PSCI here is HVC, not SMC).
# v10: EL2=1 runs QEMU with virtualization=on and el2shim.bin (QEMU only) dropping to EL1, so PSCI is SMC as on the
# device: XNU's PSCI SYSTEM_RESET pauses the VM (-action reboot=shutdown,shutdown=pause) and the run reports
# "== QEMU RESET (PSCI SYSTEM_RESET) at +Ns". Without EL2=1 nothing changes (virtualization=off, PSCI over HVC).
# Nothing here talks to the device. Outputs contain Apple-derived text: they stay in stage2-out.
set -uo pipefail
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/fd/sources
PL=${PL:?payload}
OUT=${OUT:?output dir}
LIMIT=${LIMIT:-240}
SNAP=${SNAP:-20}
Q=/root/stage2/qemu-xnu-$(basename "$OUT")
rm -rf "$Q"; mkdir -p "$Q" "$OUT"
FD=${QFD:-/root/stage2b/work-qemu-alpha/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd}   # v9: QFD= another QEMU FD
cc -std=gnu11 -O2 -Wall -Wextra -I"$H/uefipl" "$H/uefipl/uefipl_test.c" -o "$Q/uefipl_test"
cp /root/stage0/out/tb375fc.dtb "$Q/lk.dtb"
fdtput -t x "$Q/lk.dtb" /chosen linux,initrd-start 0x66f00000
fdtput -t x "$Q/lk.dtb" /chosen linux,initrd-end 0x68b246ed
SIZE=$(stat -c %s "$PL")
"$Q/uefipl_test" patch "$Q/lk.dtb" "$Q/patched.dtb" 0x66f00000 $((0x66f00000 + SIZE)) > /dev/null
python3 -I -c 'import struct,sys; open(sys.argv[1],"wb").write(struct.pack("<III",0x43474244,0,0)+bytes(0x80000-12))' "$Q/zone.bin"
echo "== FD $(sha256sum "$FD" | cut -c1-64)"
echo "== payload $(sha256sum "$PL" | cut -c1-64)"
if [ "${EL2:-0}" = 1 ]; then
  SHIMRESTORE="restore /root/stage2/el2shim.bin binary 0x4a000000
"; ENTRYPC=0x4a000000; MACH="virt,virtualization=on,gic-version=3"; ACT="-action reboot=shutdown,shutdown=pause"
else
  SHIMRESTORE=""; ENTRYPC=0x40000000; MACH="virt,virtualization=off,gic-version=3"; ACT=""
fi
cat > "$Q/run.gdb" <<EOF
set pagination off
set confirm off
set architecture aarch64
target remote :1271
restore $FD binary 0x40000000
restore $Q/patched.dtb binary 0x47c80000
restore $PL binary 0x66f00000
restore $Q/zone.bin binary 0x480f0000
${SHIMRESTORE}set \$pc = ${ENTRYPC}
set \$x0 = 0x47c80000
detach
quit
EOF
qemu-system-aarch64 -nodefaults -M $MACH $ACT -cpu max ${QSMP:+-smp $QSMP} -m 8G -display none -serial null \
  -monitor unix:$Q/mon.sock,server,nowait -d guest_errors,unimp -D "$Q/qemu-int.log" -S -gdb tcp:127.0.0.1:1271 &
qp=$!
sleep 1
timeout 120 gdb-multiarch -q -batch -x "$Q/run.gdb" > "$Q/gdb.log" 2>&1
echo "== gdb rc $? (FD, tree, payload, ring placed; resumed)"
python3 -I - "$Q" "$OUT" "$LIMIT" "$SNAP" <<'PYEOF'
import socket, struct, sys, time, zlib
Q, OUT, limit, snap = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4])
s = socket.socket(socket.AF_UNIX); s.connect(f'{Q}/mon.sock'); s.settimeout(0.5)
def mon(c):
    s.sendall((c + '\n').encode()); time.sleep(0.3)
    try:
        while s.recv(65536):
            pass
    except socket.timeout:
        pass
def status():
    s.sendall(b'info status\n'); time.sleep(0.3)
    out = b''
    try:
        while True:
            d = s.recv(65536)
            if not d:
                break
            out += d
    except socket.timeout:
        pass
    return out.decode('latin-1')
reset_at = None
def ring():
    mon(f'pmemsave 0x480f0000 0x80000 "{Q}/ring.bin"')
    z = open(f'{Q}/ring.bin', 'rb').read()
    sig, start, size = struct.unpack_from('<III', z)
    d = z[12:]
    if sig != 0x43474244 or start > len(d) or size > len(d):
        return f'<bad ring header {sig:#x} {start:#x} {size:#x}>'
    return (d[start:size] + d[:start] if size == len(d) else d[:size]).decode('latin-1')
def png(name):
    mon('stop'); mon(f'pmemsave 0xfc16f000 0x14aa000 "{Q}/fb.bin"'); mon('cont')
    W, H, P = 2944, 1840, 11776
    d = open(f'{Q}/fb.bin', 'rb').read()
    rows = []
    for y in range(0, H, 2):
        line = d[y * P:(y + 1) * P]
        row = bytearray(b'\0')
        for x in range(0, W, 2):
            b, g, r, a = line[4 * x:4 * x + 4]
            row += bytes((r, g, b))
        rows.append(bytes(row))
    def chunk(t, b):
        return struct.pack('>I', len(b)) + t + b + struct.pack('>I', zlib.crc32(t + b) & 0xffffffff)
    open(f'{OUT}/{name}', 'wb').write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', W // 2, H // 2, 8, 2, 0, 0, 0)) +
        chunk(b'IDAT', zlib.compress(b''.join(rows), 6)) + chunk(b'IEND', b''))
t0, next_snap, last = time.time(), snap, ''
while time.time() - t0 < limit:
    time.sleep(2)
    txt = ring()
    if txt != last:
        new = txt[len(last):] if txt.startswith(last) else txt
        for line in new.splitlines():
            if 'HAKIOS-XNU' in line or 'DARWINBOOT' in line:
                print(f'+{time.time() - t0:5.0f}s {line[:160]}', flush=True)
        last = txt
    if time.time() - t0 >= next_snap:
        png(f'fb-{int(next_snap):04d}s.png'); next_snap += snap
    if 'shutdown' in status():
        reset_at = time.time() - t0
        print(f'== QEMU RESET (PSCI SYSTEM_RESET) at +{reset_at:.0f}s: the VM paused on its reset request', flush=True)
        txt = ring()
        new = txt[len(last):] if txt.startswith(last) else txt
        for line in new.splitlines():
            if 'HAKIOS-XNU' in line or 'DARWINBOOT' in line:
                print(f'+{reset_at:5.0f}s {line[:160]}', flush=True)
        last = txt
        break
mon('stop')
open(f'{OUT}/ring.txt', 'w').write(ring())
png('fb-final.png')
import os
if not os.environ.get('GDBSAMPLE'):
    mon('quit')
print(f'== stopped after {time.time() - t0:.0f}s' + ('' if reset_at is None else f' (QEMU reset at +{reset_at:.0f}s)') + ('' if reset_at is not None else ' (NO QEMU RESET seen)'))
PYEOF
if [ -n "${GDBSAMPLE:-}" ]; then
  for i in 1 2 3; do
    timeout 60 gdb-multiarch -q -batch -ex 'set pagination off' -ex 'set architecture aarch64' -ex "file $GDBSAMPLE" -ex 'target remote :1271' -ex 'info registers pc lr sp cpsr' -ex "x/2gx ${ARMCPU_TIMER:-0}" -ex 'bt 25' -ex 'detach' > "$OUT/gdb-sample-$i.txt" 2>&1
    echo "monitor cont" > /dev/null; python3 -I -c "import socket,time; s=socket.socket(socket.AF_UNIX); s.connect('$Q/mon.sock'); s.sendall(b'cont\n'); time.sleep(3); s.sendall(b'stop\n'); time.sleep(0.5)"
  done
fi
kill $qp 2>/dev/null; wait $qp 2>/dev/null
cp "$Q/qemu-int.log" "$OUT/qemu-int.log" 2>/dev/null; cp "$Q/gdb.log" "$OUT/"
echo "== qemu -d guest_errors,unimp lines: $(grep -c . "$Q/qemu-int.log")"; tail -5 "$Q/qemu-int.log"
echo "== ring: XNU lines"; grep -a -c . "$OUT/ring.txt"; grep -a -n 'HAKIOS-XNU' "$OUT/ring.txt" | head -60
