#!/bin/bash
# Stage 1c QEMU check: run the logging FD at 0x40000000 (state after BootShim / loader copy),
# with different pre-existing PMSG zones at 0x480F0000, then decode the ring.
# gdb loads memory and sets pc, then detaches (the VM runs); after RUN seconds the QEMU
# monitor stops the VM and saves the pstore region.
set -uo pipefail
C=/mnt/c/Users/<user>/AppData/Local/Temp/unixnu-stage1c
B=/root/stage1c
FD=${FD:-$B/work/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd}
Q=$B/qemu
RUN=${RUN:-20}
rm -rf "$Q"; mkdir -p "$Q"
DTB=/root/stage0/out/tb375fc.dtb
run_case () {   # name, zone-image, gdb port
  local name=$1 zone=$2 port=$3
  cat > "$Q/$name.gdb" <<EOF
set pagination off
set confirm off
set architecture aarch64
target remote :$port
restore $FD binary 0x40000000
restore $DTB binary 0x47c80000
restore $zone binary 0x480f0000
set \$pc = 0x40000000
set \$x0 = 0x47c80000
detach
quit
EOF
  rm -f "$Q/mon.sock"
  qemu-system-aarch64 -nodefaults -M virt -cpu max -m 4G -display none -serial null \
      -monitor unix:$Q/mon.sock,server,nowait -S -gdb tcp:127.0.0.1:$port &
  local qp=$!
  sleep 1
  timeout 60 gdb-multiarch -q -batch -x "$Q/$name.gdb" > "$Q/$name-gdb.log" 2>&1
  sleep "$RUN"
  python3 -I - "$Q/mon.sock" "$Q/$name-after.bin" > "$Q/$name-monitor.log" 2>&1 <<'EOF'
import socket, sys, time
s = socket.socket(socket.AF_UNIX); s.connect(sys.argv[1]); s.settimeout(2)
def cmd(c):
    s.sendall((c + '\n').encode()); time.sleep(1)
    try:
        return s.recv(65536).decode(errors='replace')
    except socket.timeout:
        return ''
cmd('')
print(cmd('stop'))
print(cmd(f'pmemsave 0x480f0000 0x80000 "{sys.argv[2]}"'))   # quoted: HMP would read "/" as a division
print(cmd('info registers'))
cmd('quit')
EOF
  kill $qp 2>/dev/null; wait $qp 2>/dev/null
  echo "== $name: $(grep -o 'PC=[0-9a-f]*' "$Q/$name-monitor.log" | head -1) after ${RUN}s"
  python3 -I "$C/ring.py" decode "$Q/$name-after.bin" "$Q/$name-text.txt" > "$Q/$name-decoded.txt"
  head -2 "$Q/$name-decoded.txt"
  echo "-- HAKIOS lines:"; grep -a 'HAKIOS' "$Q/$name-text.txt" | head -20
  echo
}
python3 -I "$C/ring.py" make-empty   "$Q/zone-empty.bin"
python3 -I "$C/ring.py" make-seeded  "$Q/zone-seeded.bin"
python3 -I "$C/ring.py" make-wrapped "$Q/zone-wrapend.bin" 0x7ffcc      # start = cap - 40: writes wrap at once
python3 -I "$C/ring.py" make-wrapped "$Q/zone-straddle.bin" 1000        # old banner straddles the end
run_case a-empty    "$Q/zone-empty.bin"    1240
run_case b-seeded   "$Q/zone-seeded.bin"   1241
run_case c-wrapend  "$Q/zone-wrapend.bin"  1242
run_case d-straddle "$Q/zone-straddle.bin" 1243
