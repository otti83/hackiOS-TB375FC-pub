#!/bin/bash
# Stage 0b: pack + verify the 0xFC16F000 image, attach the 0xFD619000 reference, QEMU, collect.
set -euo pipefail
H=/mnt/c/Users/<user>/AppData/Local/Temp/unixnu-stage0
W=/root/stage0/work
O=/root/stage0/out
R=/root/stage0/out-fd619000
bash "$H/10-pack.sh" > /dev/null
python3 -c "import json;r=json.load(open('$O/verify.json'));print('verify all_ok',r['all_ok'],sum(c['ok'] for c in r['checks']),'/',len(r['checks']))"
grep -n 'bootimg:' /root/stage0/logs/10-pack.log

echo "== reference copies of the 0xFD619000 build"
cp "$R/boot.img" "$O/boot-fd619000.img"
cp "$R/boot.json" "$O/boot-fd619000.json"
cp "$R/verify.json" "$O/verify-fd619000.json"
cp "$R/SILICIUM_UEFI.fd" "$O/SILICIUM_UEFI-fd619000.fd"
cp "$W/memorymaplib-fc16f000.diff" "$O/sources/"
cp "/root/stage0/work/Mu-Silicium/Platforms/Lenovo/tb375fcPkg/Library/MemoryMapLib/MemoryMapLib.c" "$O/sources/"

echo "== memory-map descriptors inside the SEC image (FVMAIN_COMPACT is not compressed)"
python3 - "$O/SILICIUM_UEFI.fd" "$O/SILICIUM_UEFI-fd619000.fd" <<'EOF'
import struct, sys
for p in sys.argv[1:]:
    d = open(p, 'rb').read()
    pat = lambda a, l: struct.pack('<QQ', a, l)
    print(p.split('/')[-1],
          'FC16F000/3E90000:', d.count(pat(0xFC16F000, 0x3E90000)),
          'FC16F000/14AA000:', d.count(pat(0xFC16F000, 0x14AA000)),
          'FD619000/29E6000:', d.count(pat(0xFD619000, 0x29E6000)))
EOF
cmp -l "$O/tb375fc.dtb" "$R/tb375fc.dtb" && echo "DTB identical to previous build"
cmp "$O/shim.bin" "$R/shim.bin" && echo "BootShim identical to previous build"

bash "$H/11-qemu.sh" > /root/stage0/logs/11-qemu.log 2>&1 || true
grep -E 'MATCH|== ' /root/stage0/logs/11-qemu.log
bash "$H/12-collect.sh" > /root/stage0/logs/12-collect.log 2>&1
bash "$H/13-refresh.sh" | head -1
grep -E ' \./(boot|boot-fd619000)\.img$| \./SILICIUM_UEFI(-fd619000)?\.fd$| \./tb375fc\.dtb$| \./boot\.json$' /mnt/c/Users/<user>/Desktop/HakiOS/stage0-out/SHA256SUMS
