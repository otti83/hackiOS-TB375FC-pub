#!/bin/bash
# Stage 2b (UniXNU-Build): the stage-1d candidate-B tree (alpha fix + PSCI SYSTEM_RESET), plus the SEC entry-argument HOB.
#   51-setup-build.sh repro       -> /root/stage2b/work-repro       stage-1d alpha tree rebuilt unchanged (must give 8d06b3a8...)
#   51-setup-build.sh alpha       -> /root/stage2b/work-alpha       + HOB: the device FD
#   51-setup-build.sh qemu-alpha  -> /root/stage2b/work-qemu-alpha  + HOB + QEMU virt GIC addresses (QEMU only, never the device)
set -euo pipefail
KIND=${1:?repro | alpha | qemu-alpha}
H=/mnt/c/Users/<user>/Desktop/HakiOS/stage2b-out/fd/sources
B=/root/stage2b
W=$B/work-$KIND
mkdir -p $B/logs
exec > >(tee $B/logs/51-$KIND.log) 2>&1
rm -rf "$W"
cp -a /root/stage1d/work-alpha "$W"
rm -rf "$W/edk2-conf" "$W/Mu-Silicium/Build"
M=$W/Mu-Silicium
S=$M/Silicon/Silicium/SiliciumPkg
mkdir -p "$W/orig1d"
for f in "$S/SiliciumPkg.dec" "$S/Sec/Sec.inf" "$S/Sec/Sec.c" "$S/Sec/AArch64/ModuleEntryPoint.S" \
         "$M/Platforms/Lenovo/tb375fcPkg/Library/MemoryMapLib/MemoryMapLib.c" "$M/Silicon/MediaTek/MT6897Pkg/MT6897Pkg.dsc.inc"; do
  cp "$f" "$W/orig1d/"
done
grep -n "define TB375FC_DISPLAY_ALPHA_OFF" "$M/Silicon/MediaTek/MT6897Pkg/Library/PlatformSecLib/PlatformSec.c"
echo "Tb375fcPsciResetSystemLib in tb375fc.dsc: $(grep -c Tb375fcPsciResetSystemLib "$M/Platforms/Lenovo/tb375fcPkg/tb375fc.dsc")"
if [ "$KIND" != repro ]; then
  python3 -I "$H/50-patch-hob.py" "$W"
fi
if [ "$KIND" = qemu-alpha ]; then
  python3 -I "$H/53-qemu-gic.py" "$W"
fi
: > "$B/stage2b-$KIND-vs-stage1d-alpha.diff"
diff -u --label stage1d-alpha/SiliciumPkg.dec --label "stage2b-$KIND/SiliciumPkg.dec" "$W/orig1d/SiliciumPkg.dec" "$S/SiliciumPkg.dec" >> "$B/stage2b-$KIND-vs-stage1d-alpha.diff" || true
diff -u --label stage1d-alpha/Sec.inf --label "stage2b-$KIND/Sec.inf" "$W/orig1d/Sec.inf" "$S/Sec/Sec.inf" >> "$B/stage2b-$KIND-vs-stage1d-alpha.diff" || true
diff -u --label stage1d-alpha/Sec.c --label "stage2b-$KIND/Sec.c" "$W/orig1d/Sec.c" "$S/Sec/Sec.c" >> "$B/stage2b-$KIND-vs-stage1d-alpha.diff" || true
diff -u --label stage1d-alpha/ModuleEntryPoint.S --label "stage2b-$KIND/ModuleEntryPoint.S" "$W/orig1d/ModuleEntryPoint.S" "$S/Sec/AArch64/ModuleEntryPoint.S" >> "$B/stage2b-$KIND-vs-stage1d-alpha.diff" || true
diff -u --label stage1d-alpha/MemoryMapLib.c --label "stage2b-$KIND/MemoryMapLib.c" "$W/orig1d/MemoryMapLib.c" "$M/Platforms/Lenovo/tb375fcPkg/Library/MemoryMapLib/MemoryMapLib.c" >> "$B/stage2b-$KIND-vs-stage1d-alpha.diff" || true
diff -u --label stage1d-alpha/MT6897Pkg.dsc.inc --label "stage2b-$KIND/MT6897Pkg.dsc.inc" "$W/orig1d/MT6897Pkg.dsc.inc" "$M/Silicon/MediaTek/MT6897Pkg/MT6897Pkg.dsc.inc" >> "$B/stage2b-$KIND-vs-stage1d-alpha.diff" || true
echo "diff lines: $(wc -l < "$B/stage2b-$KIND-vs-stage1d-alpha.diff")"
E=$M/Mu_Basecore
CONF=$W/edk2-conf; mkdir -p "$CONF"
for n in target tools_def build_rule; do cp "$E/BaseTools/Conf/$n.template" "$CONF/$n.txt"; done
export WORKSPACE=$M EDK_TOOLS_PATH=$E/BaseTools CONF_PATH=$CONF PYTHON_COMMAND=python3 PYTHONHASHSEED=0
export PACKAGES_PATH=$M:$M/Platforms/Lenovo:$M/Silicon/MediaTek:$M/Silicon/Silicium:$M/Common/Mu:$M/Common/Mu_OEM_Sample:$W/tree/package:$W/tree/drivers/DarwinBoot:$E
export PATH=$E/BaseTools/BinWrappers/PosixLike:$E/BaseTools/Source/C/bin:$PATH
export CLANG_BIN=/usr/lib/llvm-18/bin/
SOURCE_DATE_EPOCH=$(git -C "$M" log -1 --format=%ct)
export SOURCE_DATE_EPOCH
cd "$M"
set +e
build -p tb375fcPkg/tb375fc.dsc -a AARCH64 -b DEBUG -t CLANGPDB -n "$(nproc)" \
      -D FD_BASE=0x40000000 -D FD_SIZE=0x800000 -D FD_BLOCKS=2048 > "$B/logs/firmware-$KIND.log" 2>&1
rc=$?
set -e
echo "build rc=$rc"
grep -E ': error|error:' "$B/logs/firmware-$KIND.log" | head -20 || true
tail -4 "$B/logs/firmware-$KIND.log"
FD=$M/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd
[ $rc -eq 0 ] && sha256sum "$FD"
exit $rc
