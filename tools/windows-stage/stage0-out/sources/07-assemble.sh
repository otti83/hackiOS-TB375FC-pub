#!/bin/bash
# Stage 0: assemble the build workspace (Mu-Silicium + liimagination overlay + UniXNU tree).
set -euo pipefail
S=/root/stage0/src
I=/root/stage0/inputs
W=/root/stage0/work
H=/mnt/c/Users/<user>/AppData/Local/Temp/unixnu-stage0
L=$I/liim/uefi-tb375fc
exec > >(tee /root/stage0/logs/07-assemble.log) 2>&1
rm -rf "$W"; mkdir -p "$W"
echo "== copy Mu-Silicium (with Mu_Basecore + Common/Mu submodules)"
cp -a "$S/Mu-Silicium" "$W/Mu-Silicium"
M=$W/Mu-Silicium

echo "== overlay liimagination uefi-tb375fc (9ec6f2b)"
mkdir -p "$M/Platforms/Lenovo" "$M/Silicon/MediaTek"
cp -a "$L/Platforms/Lenovo/tb375fcPkg" "$M/Platforms/Lenovo/"
cp -a "$L/Silicon/MediaTek/MT6897Pkg" "$M/Silicon/MediaTek/"
cp -a "$M/BootShim/BootShim.S" "$W/BootShim.upstream.S"
cp -a "$L/BootShim/BootShim.S" "$M/BootShim/BootShim.S"          # board-local shim replaces upstream
cp -a "$L/Resources/Configs/tb375fc.toml" "$M/Resources/Configs/"
mkdir -p "$M/Resources/DTBs/dts"
cmp "$L/Resources/Scripts/mkbootimg.py" "$M/Resources/Scripts/mkbootimg.py"   # identical, nothing to copy

echo "== firmware device tree (created: mt6897.dtsi; patched: tb375fc.dts)"
cp "$H/mt6897.dtsi" "$M/Resources/DTBs/dts/mt6897.dtsi"
cp "$H/tb375fc.dts" "$M/Resources/DTBs/dts/tb375fc.dts"
diff -u "$L/Resources/DTBs/dts/tb375fc.dts" "$M/Resources/DTBs/dts/tb375fc.dts" > "$W/tb375fc.dts.diff" || true
dtc -i "$M/Resources/DTBs/dts" -I dts -O dtb -o "$M/Resources/DTBs/tb375fc.dtb" "$M/Resources/DTBs/dts/tb375fc.dts"
ls -l "$M/Resources/DTBs/tb375fc.dtb"
dtc -I dtb -O dts "$M/Resources/DTBs/tb375fc.dtb" 2>/dev/null | head -80

echo "== UniXNU tree (5dc00d2): package/UniXNUPkg + drivers/DarwinBoot, by copy (no symlinks)"
T=$W/tree
mkdir -p "$T/package" "$T/drivers"
cp -a "$S/UniXNU/package/UniXNUPkg" "$T/package/"
cp -a "$S/UniXNU/drivers/DarwinBoot" "$T/drivers/"
rm -rf "$T/drivers/DarwinBoot/.git"
echo "== apply liimagination UniXNULib diff (package/ hunks only of source-diffs/UniXNU-uncommitted/working-tree.patch)"
awk '/^diff --git a\/package\//{p=1;print;next} /^diff --git /{p=0} p' "$I/liim/source-diffs/UniXNU-uncommitted/working-tree.patch" > "$W/unixnulib-liim.patch"
( cd "$T" && git apply --check -v "$W/unixnulib-liim.patch" && git apply -v "$W/unixnulib-liim.patch" )
grep -n 'timeout = ' "$T/package/UniXNUPkg/Library/UniXNULib/Config.c" | head -3
echo "== done"
