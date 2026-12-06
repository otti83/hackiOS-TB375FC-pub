#!/bin/bash
# Stage 0: EDK II build of the TB375FC platform, equivalent to UniXNU scripts/unixnu/firmware.py.
set -euo pipefail
W=/root/stage0/work
M=$W/Mu-Silicium
T=$W/tree
E=$M/Mu_Basecore
LOG=/root/stage0/logs
TARGET=${TARGET:-DEBUG}
exec > >(tee "$LOG/08-build-driver.log") 2>&1

ls -d "$T/drivers/DarwinBoot/DarwinBootPkg" "$T/package/UniXNUPkg"

if [ ! -x "$E/BaseTools/Source/C/bin/GenFw" ]; then
  echo "== building BaseTools"
  make -C "$E/BaseTools/Source/C" -j"$(nproc)" > "$LOG/basetools.log" 2>&1 || { tail -40 "$LOG/basetools.log"; exit 1; }
fi

CONF=$W/edk2-conf
mkdir -p "$CONF"
for n in target tools_def build_rule; do
  [ -f "$CONF/$n.txt" ] || cp "$E/BaseTools/Conf/$n.template" "$CONF/$n.txt"
done
if [ -n "${CPUDXE_WORKAROUND:-}" ] && ! grep -q 'stage0 CpuDxe workaround' "$CONF/tools_def.txt"; then
  # liimagination's tools/build-fd.sh workaround (not published): append the suppression to the
  # CLANGPDB AARCH64 CC flags in the CONF copy only.
  sed -i 's/^\(DEFINE CLANGPDB_WARNING_OVERRIDES *=.*\)$/\1 -Wno-unused-but-set-variable/' "$CONF/tools_def.txt"
  echo "# stage0 CpuDxe workaround: -Wno-unused-but-set-variable appended to CLANGPDB_WARNING_OVERRIDES" >> "$CONF/tools_def.txt"
  grep -n 'CLANGPDB_WARNING_OVERRIDES *=' "$CONF/tools_def.txt"
fi

export WORKSPACE=$M
export EDK_TOOLS_PATH=$E/BaseTools
export CONF_PATH=$CONF
export PACKAGES_PATH=$M:$M/Platforms/Lenovo:$M/Silicon/MediaTek:$M/Silicon/Silicium:$M/Common/Mu:$M/Common/Mu_OEM_Sample:$T/package:$T/drivers/DarwinBoot:$E
export PYTHON_COMMAND=python3
export PATH=$E/BaseTools/BinWrappers/PosixLike:$E/BaseTools/Source/C/bin:$PATH
export CLANG_BIN=/usr/lib/llvm-18/bin/
export SOURCE_DATE_EPOCH=$(git -C "$M" log -1 --format=%ct)
echo "WORKSPACE=$WORKSPACE"; echo "PACKAGES_PATH=$PACKAGES_PATH"; echo "SOURCE_DATE_EPOCH=$SOURCE_DATE_EPOCH"
cd "$M"
set +e
build -p tb375fcPkg/tb375fc.dsc -a AARCH64 -b "$TARGET" -t CLANGPDB -n "$(nproc)" \
      -D FD_BASE=0x40000000 -D FD_SIZE=0x800000 -D FD_BLOCKS=2048 > "$LOG/firmware.log" 2>&1
rc=$?
set -e
echo "build rc=$rc"
tail -40 "$LOG/firmware.log"
FD=$M/Build/tb375fcPkg/${TARGET}_CLANGPDB/FV/SILICIUM_UEFI.fd
[ $rc -eq 0 ] && ls -l "$FD" && sha256sum "$FD"
exit $rc
