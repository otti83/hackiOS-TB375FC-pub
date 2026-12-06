#!/bin/bash
# Stage 1c: copy the stage-0b tree, add the ramoops SerialPortLib, apply the patches.
set -euo pipefail
C=/mnt/c/Users/<user>/AppData/Local/Temp/unixnu-stage1c
B=/root/stage1c
W=$B/work
mkdir -p $B/logs
exec > >(tee $B/logs/20-setup.log) 2>&1
rm -rf "$W"
cp -a /root/stage0/work "$W"
rm -rf "$W/edk2-conf"                           # fresh CONF copy for this tree
M=$W/Mu-Silicium
P=$M/Platforms/Lenovo/tb375fcPkg
S=$M/Silicon/MediaTek/MT6897Pkg/Library/PlatformSecLib
mkdir -p "$W/orig"
cp "$P/tb375fc.dsc" "$P/Library/MemoryMapLib/MemoryMapLib.c" "$S/PlatformSec.c" "$S/AArch64/PlatformHelper.S" \
   "$S/PlatformSecLib.inf" "$M/Silicon/Silicium/SiliciumPkg/Sec/Sec.c" \
   "$W/tree/package/UniXNUPkg/Library/UniXNULib/Config.c" "$W/tree/package/UniXNUPkg/Library/UniXNULib/Main.c" "$W/orig/"
cp -r "$C/RamoopsSerialPortLib" "$P/Library/"
cp "$C/PlatformSecLib/PlatformSec.c" "$S/PlatformSec.c"
cp "$C/PlatformSecLib/AArch64/PlatformHelper.S" "$S/AArch64/PlatformHelper.S"
python3 -I "$C/20-patch.py" "$W"
echo "== Sec.inf overrides in SiliciumPkg.dsc.inc (must not pin SerialPortLib):"
grep -n -A6 'Sec/Sec.inf' "$M/Silicon/Silicium/SiliciumPkg/SiliciumPkg.dsc.inc" || true
grep -n 'MOV32\|MOV64' "$M/Mu_Basecore/MdePkg/Include/AArch64/AsmMacroLib.h" "$M/Mu_Basecore/MdePkg/Include/AsmMacroLib.h" 2>/dev/null | head -4 || true
# diff of everything changed against stage 0b
{
  U=$W/tree/package/UniXNUPkg/Library/UniXNULib
  for pair in "tb375fc.dsc:$P/tb375fc.dsc" "MemoryMapLib.c:$P/Library/MemoryMapLib/MemoryMapLib.c" \
              "PlatformSec.c:$S/PlatformSec.c" "PlatformHelper.S:$S/AArch64/PlatformHelper.S" \
              "PlatformSecLib.inf:$S/PlatformSecLib.inf" "Sec.c:$M/Silicon/Silicium/SiliciumPkg/Sec/Sec.c" \
              "Config.c:$U/Config.c" "Main.c:$U/Main.c"; do
    diff -u "$W/orig/${pair%%:*}" "${pair#*:}" || true
  done
  for f in "$P"/Library/RamoopsSerialPortLib/*; do diff -u /dev/null "$f" || true; done
} > "$B/stage1c-vs-stage0b.diff"
wc -l "$B/stage1c-vs-stage0b.diff"
