#!/bin/bash
# Build HakiosEbs.efi (UniXNU-Build only): freestanding AArch64 PE/COFF boot-service driver, EDK2 MdePkg headers
# from the stage-1d Mu-Silicium tree, iso_font.c from the patched XNU tree. Output: $1 (default ./HakiosEbs.efi).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=${1:-$HERE/HakiosEbs.efi}
MDE=/root/stage1d/work-alpha/Mu-Silicium/Mu_Basecore/MdePkg/Include
FONT=/root/stage2/xnu-hakios/osfmk/console
W=$(mktemp -d)
/usr/lib/llvm-18/bin/clang -target aarch64-unknown-windows -ffreestanding -fno-builtin -fno-stack-protector -fshort-wchar \
  -mstrict-align -O2 -Wall -Werror -Wno-unused-parameter -I "$MDE" -I "$MDE/AArch64" -I "$FONT" \
  -c "$HERE/HakiosEbs.c" -o "$W/HakiosEbs.obj"
/usr/lib/llvm-18/bin/lld-link /subsystem:efi_boot_service_driver /entry:EfiMain /nodefaultlib /machine:arm64 /Brepro \
  /out:"$OUT" "$W/HakiosEbs.obj"
rm -rf "$W"
ls -l "$OUT"; sha256sum "$OUT"
