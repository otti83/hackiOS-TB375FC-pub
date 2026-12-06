#!/bin/bash
# Stage 0: pack boot.img with UniXNU bootimg.py, verify independently, collect outputs.
set -euo pipefail
W=/root/stage0/work
M=$W/Mu-Silicium
H=/mnt/c/Users/<user>/AppData/Local/Temp/unixnu-stage0
O=/root/stage0/out
TARGET=${TARGET:-DEBUG}
FD=$M/Build/tb375fcPkg/${TARGET}_CLANGPDB/FV/SILICIUM_UEFI.fd
DTB=$M/Resources/DTBs/tb375fc.dtb
rm -rf "$O"; mkdir -p "$O/logs" "$O/sources"
exec > >(tee /root/stage0/logs/10-pack.log) 2>&1

echo "== UniXNU bootimg.py (5dc00d2) with billyham07 board.toml"
python3 -I "$H/bootimg_stage0.py" /root/stage0/src/UniXNU "$M" "$FD" "$DTB" /root/stage0/inputs/billyham/board.toml "$O"

echo "== compile BootShim separately with the exact bootimg.py flags (reference for the verifier)"
clang --target=aarch64-none-elf -c -DFD_BASE=1073741824 -DFD_SIZE=8388608 -DREQUIRES_KERNEL_HEADER=1 \
      "$M/BootShim/BootShim.S" -o "$O/shim.o"
llvm-objcopy -O binary "$O/shim.o" "$O/shim.bin"
llvm-nm -n "$O/shim.o" > "$O/shim.nm"
llvm-objdump -d "$O/shim.o" > "$O/shim.disasm"
cat "$O/shim.nm"; ls -l "$O/shim.bin"

cp "$FD" "$O/SILICIUM_UEFI.fd"
cp "$DTB" "$O/tb375fc.dtb"
cp "$M/Resources/DTBs/dts/tb375fc.dts" "$M/Resources/DTBs/dts/mt6897.dtsi" "$O/sources/"
cp "$M/BootShim/BootShim.S" "$O/sources/BootShim.S"
cp "$M/Resources/Configs/tb375fc.toml" "$O/sources/"
cp "$W/unixnulib-liim.patch" "$W/tb375fc.dts.diff" "$O/sources/"
cp "$H/bootimg_stage0.py" "$H/verify_stage0.py" "$O/sources/"
for f in "$H"/0*.sh "$H"/1*.sh; do cp "$f" "$O/sources/"; done

echo "== independent verifier"
python3 -I "$H/verify_stage0.py" "$O/boot.img" "$O/SILICIUM_UEFI.fd" "$O/tb375fc.dtb" "$O/shim.bin" > "$O/verify.json" || { cat "$O/verify.json"; exit 1; }
python3 -c "import json;r=json.load(open('$O/verify.json'));print('all_ok',r['all_ok']);[print(('OK  ' if c['ok'] else 'FAIL'),c['check'],c['detail']) for c in r['checks']]"
cat "$O/boot.json"

echo "== FV contents (module list from build report / FV map)"
FVD=$M/Build/tb375fcPkg/${TARGET}_CLANGPDB/FV
ls -l "$FVD"
grep -h '^[A-Za-z].*(' "$FVD"/FVMAIN.inf 2>/dev/null | head -0 || true
grep -o 'EFI_FILE_NAME *= *[^ ]*' "$FVD"/FVMAIN.inf 2>/dev/null | sed 's#.*/##' | sort > "$O/fvmain-modules.txt" || true
wc -l "$O/fvmain-modules.txt"; cat "$O/fvmain-modules.txt"
grep -i 'used\|free\|total' "$FVD"/*.Fv.map 2>/dev/null | head; cat "$FVD"/FVMAIN_COMPACT.Fv.txt "$FVD"/FVMAIN.Fv.txt 2>/dev/null || true
