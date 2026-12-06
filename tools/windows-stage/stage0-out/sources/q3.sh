M=/root/stage0/src/Mu-Silicium
L=/root/stage0/inputs/liim/uefi-tb375fc
cmp "$M/Resources/Scripts/mkbootimg.py" "$L/Resources/Scripts/mkbootimg.py" && echo "mkbootimg.py identical to Mu-Silicium 964a886f"
ls -d "$M/Platforms/Lenovo" "$M/Silicon/MediaTek/MT6897Pkg" 2>&1
ls "$M/Platforms/Lenovo" 2>/dev/null
echo "--- upstream BootShim"; cat "$M/BootShim/BootShim.S"
echo "--- DEVICE_MODEL / packages used in SiliciumPkg.dsc.inc"
grep -n 'DEVICE_MODEL\|!include\|Mu_OEM\|MsBootOptions\|OpensslLib\|Silicium-ACPI\|AcpiPkg' "$M/Silicon/Silicium/SiliciumPkg/SiliciumPkg.dsc.inc" | head -40
echo "--- Common.fdf.inc"; cat "$M/Silicon/Silicium/SiliciumPkg/Common.fdf.inc"
echo "--- MediaTekPkg/Extra.fdf.inc"; cat "$M/Silicon/MediaTek/MediaTekPkg/Extra.fdf.inc"
