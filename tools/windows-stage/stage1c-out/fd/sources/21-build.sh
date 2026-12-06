#!/bin/bash
# Stage 1c: EDK II build of the logging variant (same command and environment as stage 0 08-build.sh).
set -euo pipefail
B=/root/stage1c
W=$B/work
M=$W/Mu-Silicium
T=$W/tree
E=$M/Mu_Basecore
LOG=$B/logs
TARGET=DEBUG
exec > >(tee "$LOG/21-build-driver.log") 2>&1
CONF=$W/edk2-conf
mkdir -p "$CONF"
for n in target tools_def build_rule; do
  [ -f "$CONF/$n.txt" ] || cp "$E/BaseTools/Conf/$n.template" "$CONF/$n.txt"
done
export WORKSPACE=$M
export EDK_TOOLS_PATH=$E/BaseTools
export CONF_PATH=$CONF
export PACKAGES_PATH=$M:$M/Platforms/Lenovo:$M/Silicon/MediaTek:$M/Silicon/Silicium:$M/Common/Mu:$M/Common/Mu_OEM_Sample:$T/package:$T/drivers/DarwinBoot:$E
export PYTHON_COMMAND=python3
export PYTHONHASHSEED=0          # PcdDxe database order is otherwise random (set iteration)
export PATH=$E/BaseTools/BinWrappers/PosixLike:$E/BaseTools/Source/C/bin:$PATH
export CLANG_BIN=/usr/lib/llvm-18/bin/
export SOURCE_DATE_EPOCH=$(git -C "$M" log -1 --format=%ct)
cd "$M"
rm -rf "$M/Build"                                  # clean build: library mapping changed for every module
set +e
build -p tb375fcPkg/tb375fc.dsc -a AARCH64 -b "$TARGET" -t CLANGPDB -n "$(nproc)" \
      -D FD_BASE=0x40000000 -D FD_SIZE=0x800000 -D FD_BLOCKS=2048 > "$LOG/firmware.log" 2>&1
rc=$?
set -e
echo "build rc=$rc"
grep -E 'error|Error' "$LOG/firmware.log" | grep -v 'Wno-\|ErrorLevel\|DEBUG_ERROR\|EFI_D_ERROR' | head -20 || true
tail -12 "$LOG/firmware.log"
FD=$M/Build/tb375fcPkg/${TARGET}_CLANGPDB/FV/SILICIUM_UEFI.fd
[ $rc -eq 0 ] && ls -l "$FD" && sha256sum "$FD"
exit $rc
