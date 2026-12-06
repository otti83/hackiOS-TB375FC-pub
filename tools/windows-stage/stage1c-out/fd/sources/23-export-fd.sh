#!/bin/bash
# UniXNU-Build: put the logging FD, its sources/diff and the QEMU evidence into stage1c-out.
set -euo pipefail
B=/root/stage1c
C=/mnt/c/Users/<user>/AppData/Local/Temp/unixnu-stage1c
D=/mnt/c/Users/<user>/Desktop/HakiOS/stage1c-out
M=$B/work/Mu-Silicium
mkdir -p "$D/fd" "$D/fd/sources" "$D/fd/logs" "$D/qemu"
cp "$M/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd" "$D/SILICIUM_UEFI-log.fd"
cp "$B/stage1c-vs-stage0b.diff" "$D/fd/"
cp -r "$M/Platforms/Lenovo/tb375fcPkg/Library/RamoopsSerialPortLib" "$D/fd/sources/"
cp "$M/Platforms/Lenovo/tb375fcPkg/tb375fc.dsc" "$M/Platforms/Lenovo/tb375fcPkg/Library/MemoryMapLib/MemoryMapLib.c" \
   "$M/Silicon/MediaTek/MT6897Pkg/Library/PlatformSecLib/PlatformSec.c" \
   "$M/Silicon/MediaTek/MT6897Pkg/Library/PlatformSecLib/AArch64/PlatformHelper.S" "$D/fd/sources/"
cp "$C"/*.sh "$C"/*.py "$D/fd/sources/"
cp "$B/logs/"*.log "$D/fd/logs/"
cp "$M/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/Guid.xref" "$D/fd/logs/"
for c in a-empty b-seeded c-wrapend d-straddle; do
  cp "$B/qemu/$c-text.txt" "$D/qemu/$c-ring-text.txt"
  cp "$B/qemu/$c-decoded.txt" "$D/qemu/$c-decoded.txt"
  cp "$B/qemu/$c-after.bin" "$D/qemu/$c-pmsg-zone-after.bin"
done
cp "$B/qemu/zone-"*.bin "$D/qemu/"
echo "== FD strings (SEC is uncompressed in FVMAIN_COMPACT)"
grep -a -o '\[HAKIOS-UEFI\][^\\]*SEC: _ModuleEntryPoint[^)]*)' "$D/SILICIUM_UEFI-log.fd" | head -2
sha256sum "$D/SILICIUM_UEFI-log.fd"
