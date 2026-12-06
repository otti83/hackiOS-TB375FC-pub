#!/bin/bash
# Stage 0: copy deliverables to C:\Users\<user>\Desktop\HakiOS\stage0-out (no live FDT copied).
set -euo pipefail
O=/root/stage0/out
D=/mnt/c/Users/<user>/Desktop/HakiOS/stage0-out
S=/root/stage0/src
{
echo "Mu-Silicium      $(git -C $S/Mu-Silicium rev-parse HEAD)"
echo "  Mu_Basecore    $(git -C $S/Mu-Silicium/Mu_Basecore rev-parse HEAD)"
echo "  Common/Mu      $(git -C $S/Mu-Silicium/Common/Mu rev-parse HEAD)  (gitlink in Mu-Silicium: $(git -C $S/Mu-Silicium ls-tree HEAD Common/Mu | awk '{print $3}'))"
echo "  Common/Mu_OEM_Sample $(git -C $S/Mu-Silicium/Common/Mu_OEM_Sample rev-parse HEAD)"
git -C $S/Mu-Silicium/Mu_Basecore submodule status | sed 's/^/  Mu_Basecore sub /'
echo "UniXNU           $(git -C $S/UniXNU rev-parse HEAD)"
echo "  drivers/DarwinBoot $(git -C $S/UniXNU/drivers/DarwinBoot rev-parse HEAD)"
cat /root/stage0/inputs/*-rev.txt
echo "toolchain: $(clang --version | head -1); $(ld.lld --version); $(dtc --version); $(python3 --version); $(qemu-system-aarch64 --version | head -1)"
echo "distro: $(. /etc/os-release; echo $PRETTY_NAME) (WSL distro UniXNU-Build)"
} > "$O/build-info.txt"
mkdir -p "$O/logs"
cp /root/stage0/logs/*.log "$O/logs/"
cp /root/stage0/qemu/gdb.log "$O/logs/11-qemu-gdb.log"
cp /root/stage0/qemu/run.gdb "$O/logs/11-qemu-run.gdb"
cp /root/stage0/work/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/Guid.xref "$O/logs/Guid.xref"
cp /root/stage0/work/Mu-Silicium/Build/tb375fcPkg/DEBUG_CLANGPDB/FV/FVMAIN_COMPACT.Fv.map "$O/logs/"
rm -f "$O/shim.o"
( cd "$O" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS )
grep -rIl -i --exclude=12-collect.sh 'serialno\|androidboot.serial' "$O" && { echo "serial-like string found, abort"; exit 1; } || echo "no serial strings in output"
mkdir -p "$D"; find "$D" -mindepth 1 -delete   # empty in place (the folder itself may be in use on Windows)
cp -a "$O"/. "$D"/
( cd "$D" && sha256sum -c --quiet SHA256SUMS && echo "copied and verified: $D" )
cat "$O/build-info.txt"
ls -la "$D" "$D/logs" | head -60
grep -E 'boot.img|SILICIUM_UEFI.fd|tb375fc.dtb|boot.json' "$O/SHA256SUMS"
