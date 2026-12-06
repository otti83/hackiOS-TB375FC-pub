#!/bin/bash
# Stage 2 v21 (UniXNU-Build): the v10 FD plus edit-v21.py (boot chain; notes/review-v21/REVIEW-BRIEF.md):
#   MemoryMapLib.c: all 8 GiB of DRAM described (high bank 0x100000000..0x23bbfffff free, every E2 reservation Reserved);
#   DarwinBoot.c: TOPRGU MODE 0x2200007D (was 0x22000081), the window and the memory map logged.
#   57-build-v21.sh alpha        /root/stage2b/work-v10db      -> /root/stage2b/work-v21db        (the device FD)
#   57-build-v21.sh qemu-alpha   /root/stage2b/work-qemu-v10db -> /root/stage2b/work-qemu-v21db   (QEMU only)
# The new directory names have the same length as the old ones, so 54-compare-fd.py / 58-compare-fd-modules.py can map paths.
set -euo pipefail
KIND=${1:?alpha | qemu-alpha}
case $KIND in alpha) OLD=work-v10db; NEW=work-v21db ;; qemu-alpha) OLD=work-qemu-v10db; NEW=work-qemu-v21db ;; *) exit 2 ;; esac
B=/root/stage2b
SRC=$B/$OLD
W=$B/$NEW
E21=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/fd-patches/v21/edit-v21.py
mkdir -p $B/logs
exec > >(tee $B/logs/57-v21-$KIND.log) 2>&1
rm -rf "$W"
mkdir -p "$W"
cp -a "$SRC/tree" "$SRC/Mu-Silicium" "$W/"
[ -d "$SRC/orig1d" ] && cp -a "$SRC/orig1d" "$W/"
rm -rf "$W/Mu-Silicium/Build" "$W/edk2-conf"
python3 "$E21" "$W"
D=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/fd-patches/v21
(cd "$W" && diff -u "$SRC/Mu-Silicium/Platforms/Lenovo/tb375fcPkg/Library/MemoryMapLib/MemoryMapLib.c" Mu-Silicium/Platforms/Lenovo/tb375fcPkg/Library/MemoryMapLib/MemoryMapLib.c > "$D/MemoryMapLib-$KIND.diff" || true)
(cd "$W" && diff -u "$SRC/tree/drivers/DarwinBoot/DarwinBootPkg/Driver/DarwinBoot.c" tree/drivers/DarwinBoot/DarwinBootPkg/Driver/DarwinBoot.c > "$D/DarwinBoot-$KIND.diff" || true)
M=$W/Mu-Silicium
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
      -D FD_BASE=0x40000000 -D FD_SIZE=0x800000 -D FD_BLOCKS=2048 > "$B/logs/firmware-v21-$KIND.log" 2>&1
rc=$?
set -e
echo "build rc=$rc"
grep -E ': error|error:' "$B/logs/firmware-v21-$KIND.log" | head -20 || true
FD=$M/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd
[ $rc -eq 0 ] && sha256sum "$FD"
exit $rc
