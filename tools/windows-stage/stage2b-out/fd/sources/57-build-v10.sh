#!/bin/bash
# Stage 2 v10 (UniXNU-Build): the v9 FD (DarwinBoot Entry.S hand-off fix, already applied in work-v9db1) plus ONLY
# DarwinBoot.c changed (darwinboot-ebs-wdt.patch: arm the TOPRGU watchdog, 31 s, at the boot request and right before
# ExitBootServices). See notes/unixnu-analysis/stage2-v10-build.md.
#   57-build-v10.sh alpha        /root/stage2b/work-v9db1      -> /root/stage2b/work-v10db        (the device FD)
#   57-build-v10.sh qemu-alpha   /root/stage2b/work-qemu-v9db1 -> /root/stage2b/work-qemu-v10db   (QEMU only)
# The new directory names have the same length as the old ones, so 54-compare-fd.py can map the build paths.
set -euo pipefail
KIND=${1:?alpha | qemu-alpha}
case $KIND in alpha) OLD=work-v9db1; NEW=work-v10db ;; qemu-alpha) OLD=work-qemu-v9db1; NEW=work-qemu-v10db ;; *) exit 2 ;; esac
B=/root/stage2b
SRC=$B/$OLD
W=$B/$NEW
P=/mnt/c/Users/<user>/Desktop/HakiOS/stage2-out/device-tb375fc-17/fd-patches/darwinboot/darwinboot-ebs-wdt.patch
mkdir -p $B/logs
exec > >(tee $B/logs/57-v10-$KIND.log) 2>&1
rm -rf "$W"
mkdir -p "$W"
cp -a "$SRC/tree" "$SRC/Mu-Silicium" "$W/"
[ -d "$SRC/orig1d" ] && cp -a "$SRC/orig1d" "$W/"
rm -rf "$W/Mu-Silicium/Build" "$W/edk2-conf"
cmp "$W/tree/drivers/DarwinBoot/DarwinBootPkg/Driver/Entry.S" "${P%/*}/Entry.S"              # v9's hand-off fix is there
cmp "$W/tree/drivers/DarwinBoot/DarwinBootPkg/Driver/DarwinBoot.c" "${P%/*}/DarwinBoot.c.orig"
patch -p1 -d "$W/tree/drivers/DarwinBoot" < "$P"
cmp "$W/tree/drivers/DarwinBoot/DarwinBootPkg/Driver/DarwinBoot.c" "${P%/*}/DarwinBoot.c"
echo "DarwinBoot patched: $(sha256sum "$W/tree/drivers/DarwinBoot/DarwinBootPkg/Driver/DarwinBoot.c" | cut -c1-16)"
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
      -D FD_BASE=0x40000000 -D FD_SIZE=0x800000 -D FD_BLOCKS=2048 > "$B/logs/firmware-v10-$KIND.log" 2>&1
rc=$?
set -e
echo "build rc=$rc"
grep -E ': error|error:' "$B/logs/firmware-v10-$KIND.log" | head -20 || true
FD=$M/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd
[ $rc -eq 0 ] && sha256sum "$FD"
exit $rc
