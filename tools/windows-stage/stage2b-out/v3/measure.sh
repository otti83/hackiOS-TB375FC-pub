#!/bin/bash
# Stage 2b v3: sizes of what LK inflates, and of the candidates for making it smaller (UniXNU-Build; host only).
set -u
O=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out
PL=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/payload/payload.img
FD=$O/SILICIUM_UEFI-2b-alpha.fd
K=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/kernel/kernel.macho
T=$(mktemp -d); trap 'rm -rf $T' EXIT
sz() { stat -c %s "$1"; }
echo "== tools: $(xz --version | head -1); $(lz4 --version 2>&1 | head -1); $(zstd --version 2>&1); $(ls /opt/unixnu-linux/bin/lzfse 2>/dev/null || which lzfse)"
for f in "$PL" "$FD" "$K"; do
  n=$(basename "$f")
  gzip -9 -n -c "$f" > $T/g; xz -9e --format=lzma -c "$f" > $T/l; xz -9e -c "$f" > $T/x
  lz4 -12 -q -c "$f" > $T/z 2>/dev/null; zstd -19 --long=27 -q -c "$f" > $T/s 2>/dev/null
  echo "$n raw $(sz "$f")  gzip-9 $(sz $T/g)  lzma-alone-9e $(sz $T/l)  xz-9e $(sz $T/x)  lz4-12 $(sz $T/z)  zstd-19-long $(sz $T/s)"
done
python3 -I - "$FD" "$PL" <<'PY'
import sys, zlib
fd = open(sys.argv[1], 'rb').read()
end = len(fd)
while end > 0 and fd[end - 1] == fd[-1]:
    end -= 1
print(f'FD: {len(fd)} bytes, its tail is byte {fd[-1]:#04x} from {end:#x} ({end} bytes used, {len(fd) - end} of fill)')
fv = int.from_bytes(fd[0x20:0x28], 'little')
print(f'FD: FV length field {fv:#x}; erase polarity attr {int.from_bytes(fd[0x2c:0x30], "little"):#x}')
pl = open(sys.argv[2], 'rb').read()
nz = sum(1 for i in range(0, len(pl), 4096) if any(pl[i:i + 4096]))
last = max(i for i in range(0, len(pl), 4096) if any(pl[i:i + 4096]))
print(f'FAT: {len(pl)} bytes, {nz} non-zero 4 KiB blocks = {nz * 4096} bytes, last non-zero block at {last:#x}')
PY
lzfse_bin=$(ls /opt/unixnu-linux/bin/lzfse 2>/dev/null || which lzfse 2>/dev/null)
[ -n "$lzfse_bin" ] && { $lzfse_bin -encode -i "$K" -o $T/k.lzfse 2>/dev/null; echo "kernel.macho lzfse $(sz $T/k.lzfse)"; }
mdir -/ -i "$PL" ::/ 2>/dev/null | grep -v "^$" | head -20
